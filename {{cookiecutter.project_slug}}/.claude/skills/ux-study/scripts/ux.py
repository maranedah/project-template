#!/usr/bin/env python3
"""Persistent Selenium driver for the ux-study skill.

Selenium sessions do not survive between shell calls, so `start` spawns one
daemon per agent. The daemon owns an isolated stack (the project's services from
study.json, a static server for the built frontend, a browser) and logs every
action. Other commands talk to it over localhost. See ../SKILL.md.

    ux.py admin init <root> [--port-offset N]  create <root>, its `ux` wrapper and the briefs
                                         (give side-by-side studies different offsets, e.g. 40)
    ux.py admin round <n> <dist-dir|url> select round and build under test (url: external mode,
                                         `{codigo}` -> record_by_agent; login_by_agent signs in first)
    ux.py <agent> start [--browser firefox|chrome] [--size 1440x900]
    ux.py <agent> <command> [args...]    run `ux.py <agent> help` for the list
    ux.py <agent> finish                 run objective checks, stop the stack
"""
from __future__ import annotations

import fcntl
import importlib.util
import http.client
import json
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import tempfile
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
REPO = SKILL_DIR.parents[2]
STUDY_DIR = Path(os.environ.get("UX_STUDY_DIR", REPO / "tools/ux_study"))
ROOT = Path(os.environ.get("UX_ROOT", Path(tempfile.gettempdir()) / f"ux-study-{os.getuid()}"))
FORMS = json.loads((Path(__file__).parent / "forms.json").read_text())
STUDY = json.loads((STUDY_DIR / "study.json").read_text()) if (STUDY_DIR / "study.json").exists() else {}

HELP = """Commands (coordinates are CSS pixels in the page; screenshots use the same scale):
  shot [name]                 save a screenshot, print its path (open it with your Read tool)
  elements                    list visible controls with an index, text, tooltip and rect
  text                        print the visible page text
  click <index|text:...|css:...>   real pointer click on a control
  dbl <index|text:...|css:...>     real double-click on a control
  click-xy X Y [--mod ctrl|shift|alt]    pointer click at a point (canvas or custom widgets)
  dbl-xy X Y [--mod ...]      double-click at a point
  right-xy X Y                right-click at a point
  drag X1 Y1 X2 Y2 [--mod ...]    press, move in steps, release
  hover X Y                   move the pointer
  wheel X Y DY [--mod ...] [--dx DX]   mouse wheel at a point
  type TEXT [--clear]         type into the focused element
  set <index|css:...> VALUE   focus an input, replace its value and press Tab
  choose <index|css:...> LABEL     pick an option in a <select>
  key COMBO                   press keys: Space, ctrl+z, shift+ArrowRight, Delete, Tab
  upload PATH                 hand a file to the page's file input (stands in for the native picker)
  dialog accept|dismiss [TEXT]     answer an open alert, confirm or prompt
  wait MS                     wait, 10000 ms at most
  reload                      reload the page
  errors                      console errors and uncaught exceptions so far
  downloads                   files the browser has downloaded
  task-start ID               begin a task; actions count toward it
  task-end ID pass|partial|fail [NOTE]    end a task with your own verdict
  submit PATH                 validate and store your JSON form
  finish                      run objective checks and stop everything
Testers only: eval JS, api METHOD PATH [JSON], offline on|off, stop-backend, start-backend
"""

TESTER_ONLY = {"eval", "api", "offline", "stop-backend", "start-backend"}
# Personas p01..p15 (users and expert reviewers), testers t01..t10.
AGENT_RE = re.compile(r"^(p(0[1-9]|1[0-5])|t(0[1-9]|10))$")

# Admission control: sessions start only while the machine can hold them, so many
# agents can be launched at once and the machine sets the pace.
MAX_SESSIONS = int(os.environ.get("UX_MAX_SESSIONS", "2"))
MIN_AVAILABLE_MB = int(os.environ.get("UX_MIN_AVAILABLE_MB", "2500"))
MIN_SWAP_FREE_MB = int(os.environ.get("UX_MIN_SWAP_FREE_MB", "512"))
# Above this per-core load a new browser would only make every session time out.
MAX_LOAD_PER_CORE = float(os.environ.get("UX_MAX_LOAD_PER_CORE", "1.0"))
ADMISSION_WAIT_S = 95  # stays inside a default 120 s shell call
# One session normally needs under 800 MB. Above this cap only that session dies.
SESSION_MEMORY_MAX = os.environ.get("UX_SESSION_MEMORY_MAX", "2500M")

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("application/wasm", ".wasm")


def agent_slot(agent: str) -> int:
    return int(agent[1:]) + (15 if agent[0] == "t" else 0)


# Studies that run side by side must not share ports: agent p01 of study A and p01 of
# study B would otherwise talk to the same daemon. `admin init --port-offset N` bakes a
# per-study offset into the root's wrapper (UX_PORT_OFFSET).
PORT_OFFSET = int(os.environ.get("UX_PORT_OFFSET", "0"))


def ports(agent: str) -> dict[str, int]:
    slot = agent_slot(agent) + PORT_OFFSET
    return {"daemon": 9400 + slot, "backend": 9500 + slot, "front": 9600 + slot}


def current() -> dict:
    return json.loads((ROOT / "current.json").read_text())


def run_dir(agent: str) -> Path:
    return ROOT / f"round-{current()['round']}" / agent


# --- client side ---------------------------------------------------------


def call(agent: str, cmd: str, args: list[str], timeout: float = 150) -> dict:
    body = json.dumps({"cmd": cmd, "args": args}).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{ports(agent)['daemon']}/", data=body, method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.loads(res.read())


def meminfo_mb(field: str) -> int:
    for line in open("/proc/meminfo"):
        if line.startswith(f"{field}:"):
            return int(line.split()[1]) // 1024
    return 0


def machine_pressure() -> str | None:
    """Why the machine shouldn't take another browser now, if any reason applies."""
    free = meminfo_mb("MemAvailable")
    if free < MIN_AVAILABLE_MB:
        return f"{free} MB available, {MIN_AVAILABLE_MB} MB needed"
    swap_total, swap_free = meminfo_mb("SwapTotal"), meminfo_mb("SwapFree")
    if swap_total and swap_free < MIN_SWAP_FREE_MB:
        return f"swap nearly full, {swap_free} MB free"
    load = os.getloadavg()[0]
    cores = os.cpu_count() or 1
    if load > MAX_LOAD_PER_CORE * cores:
        return f"load {load:.0f} on {cores} cores"
    return None


def live_sessions() -> int:
    """Daemons running now, counted by whether their control port answers."""
    count = 0
    for prefix, last in (("p", 15), ("t", 10)):
        for n in range(1, last + 1):
            try:
                call(f"{prefix}{n:02d}", "ping", [], timeout=0.3)
                count += 1
            except (urllib.error.URLError, OSError):
                pass
    return count


def admit(lock) -> str | None:
    """Wait for a slot. Returns why not, once the wait runs out. Holds `lock` on success."""
    deadline = time.time() + ADMISSION_WAIT_S
    reason = "another session is starting"
    while time.time() < deadline:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            time.sleep(2)
            continue
        sessions, pressure = live_sessions(), machine_pressure()
        if sessions < MAX_SESSIONS and not pressure:
            return None
        reason = pressure or f"{sessions}/{MAX_SESSIONS} sessions running"
        fcntl.flock(lock, fcntl.LOCK_UN)
        time.sleep(5)
    return reason


def session_command(agent: str, args: list[str]) -> list[str]:
    """The daemon's command line, inside its own memory cap where systemd allows it."""
    command = [sys.executable, __file__, agent, "__daemon__", *args]
    if not shutil.which("systemd-run"):
        return command
    return [
        "systemd-run", "--user", "--scope", "--quiet",
        "-p", f"MemoryMax={SESSION_MEMORY_MAX}", "-p", "MemorySwapMax=256M", *command,
    ]


def client_start(agent: str, args: list[str]) -> int:
    ROOT.mkdir(parents=True, exist_ok=True)
    with open(ROOT / "admission.lock", "w") as lock:
        reason = admit(lock)
        if reason:
            print(f"BUSY: {reason}. This is not an app problem. Run the same start command again.")
            return 1
        # Held until the browser is up, so the next session's memory reading is real.
        return launch(agent, args)


def launch(agent: str, args: list[str]) -> int:
    d = run_dir(agent)
    d.mkdir(parents=True, exist_ok=True)
    log = open(d / "daemon.log", "ab")
    subprocess.Popen(
        session_command(agent, args),
        stdout=log,
        stderr=log,
        start_new_session=True,
    )
    for _ in range(120):
        time.sleep(1)
        try:
            out = call(agent, "ping", [], timeout=3)
        except (urllib.error.URLError, OSError):
            continue
        if out.get("ready"):
            print(out["output"])
            return 0
        if out.get("failed"):
            print(out["output"])
            return 1
    print(f"daemon did not come up; see {d / 'daemon.log'}")
    return 1


def rubric_brief_values() -> dict[str, str]:
    """Brief fragments for the optional study.json `rubric`, `checks` and `login_by_agent`."""
    rubric, checks = STUDY.get("rubric"), STUDY.get("checks")
    values = {"RUBRIC_TEXT": "", "RUBRIC_FORM": "", "CHECKS_TEXT": "", "LOGIN_NOTE": ""}
    form_extra = ""
    if rubric:
        low, high = rubric.get("scale", [1, 7])
        lines = "\n".join(f"  - `{i}`: {text}" for i, text in rubric["items"].items())
        values["RUBRIC_TEXT"] = (
            f"- `rubric`: how far you agree with each statement about the feature under test, "
            f"{low} strongly disagree to {high} strongly agree. Judge only what you used; "
            f"{low} or {high} is fine when earned.\n{lines}"
        )
        items = ",".join(f'"{i}":{low}' for i in rubric["items"])
        form_extra += f',\n  "rubric": {{{items}}}'
    if checks:
        lines = "\n".join(f"  - `{i}`: {text}" for i, text in checks.items())
        values["CHECKS_TEXT"] = (
            "- `checks`: things you verify yourself. Report each as `ok` of `checked` (integers, "
            f"0 <= ok <= checked).\n{lines}"
        )
        items = ",".join(f'"{i}":{{"ok":0,"checked":0}}' for i in checks)
        form_extra += f',\n  "checks": {{{items}}}'
    values["RUBRIC_FORM"] = form_extra
    if STUDY.get("login_by_agent"):
        values["LOGIN_NOTE"] = (
            "- You are already signed in when `start` returns. Signing in is not part of your tasks "
            "unless a task says so; if you are signed out, say so in your comments."
        )
    return values


def render_brief(name: str) -> str:
    """Fill a brief template with this project's description, tasks and notes."""
    tasks = STUDY.get("tasks", {})
    own_goal = f"T{len(tasks) + 1}"
    # Project text first: it may itself mention {{ROOT}}, such as a fixture's path.
    values = {
        "TASKS": "\n".join(f"   - {k} {v['text']}" for k, v in tasks.items()),
        "NOTES": "\n".join(f"- {n}" for n in STUDY.get(f"{name}_notes", [])),
        "UX": str(ROOT / "ux"),
        "ROOT": str(ROOT),
        "REPO": str(REPO),
        "APP": STUDY.get("app_description", "an app"),
        "OWN_GOAL": own_goal,
        "TASK_COUNT": str(len(tasks) + 1),
        "SEQ_JSON": ",".join(f'"{k}":1' for k in [*tasks, own_goal]),
        **rubric_brief_values(),
    }
    text = (SKILL_DIR / "references" / f"brief-{name}.md").read_text()
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def admin(args: list[str]) -> int:
    if args[:1] == ["init"]:
        if not STUDY:
            print(f"missing {STUDY_DIR / 'study.json'}: create it from references/study.example.json")
            return 2
        root = Path(args[1]).resolve()
        offset = args[args.index("--port-offset") + 1] if "--port-offset" in args else "0"
        root.mkdir(parents=True, exist_ok=True)
        wrapper = root / "ux"
        wrapper.write_text(
            f'#!/bin/bash\nexec env UX_ROOT="{root}" UX_STUDY_DIR="{STUDY_DIR}" UX_PORT_OFFSET="{offset}" '
            f'UX_GECKODRIVER="{os.environ.get("UX_GECKODRIVER", "")}" {sys.executable} "{__file__}" "$@"\n'
        )
        wrapper.chmod(0o755)
        global ROOT
        ROOT = root
        for name in ("persona", "tester"):
            (root / f"brief-{name}.md").write_text(render_brief(name))
        print(f"CLI: {wrapper}\nBriefs: {root}/brief-persona.md, {root}/brief-tester.md")
        return 0
    if args[:1] == ["round"]:
        ROOT.mkdir(parents=True, exist_ok=True)
        (ROOT / "current.json").write_text(json.dumps({"round": args[1], "dist": args[2]}))
        print(f"round {args[1]} uses {args[2]}")
        return 0
    print(__doc__)
    return 2


# --- daemon side ---------------------------------------------------------


def make_front_handler(dist: Path, backend_port: int, api_prefix: str):
    """The built app plus an API proxy: what `vite preview` does, without 85 MB of node."""

    class Front(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def respond(self, status: int, headers: list[tuple[str, str]], body: bytes) -> None:
            self.send_response(status)
            for name, value in headers:
                if name.lower() not in ("transfer-encoding", "connection", "content-length"):
                    self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def proxy(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else None
            headers = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "connection")}
            conn = http.client.HTTPConnection("127.0.0.1", backend_port, timeout=150)
            try:
                conn.request(self.command, self.path, body=body, headers=headers)
                res = conn.getresponse()
                self.respond(res.status, res.getheaders(), res.read())
            except OSError:
                self.respond(502, [("Content-Type", "text/plain")], b"backend unreachable")
            finally:
                conn.close()

        def static(self) -> None:
            path = (dist / self.path.split("?")[0].lstrip("/")).resolve()
            if not path.is_relative_to(dist) or not path.is_file():
                path = dist / "index.html"
            kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self.respond(200, [("Content-Type", kind)], path.read_bytes())

        def handle_any(self) -> None:
            if self.path.startswith(api_prefix):
                self.proxy()
            else:
                self.static()

        do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_PATCH = handle_any

        def log_message(self, *a):
            pass

    return Front


class Daemon:
    def __init__(self, agent: str, browser: str, size: tuple[int, int]):
        self.agent = agent
        self.browser = browser
        self.size = size
        self.dir = run_dir(agent)
        self.shots = self.dir / "shots"
        self.shots.mkdir(exist_ok=True)
        self.downloads = self.dir / "downloads"
        self.downloads.mkdir(exist_ok=True)
        self.data = self.dir / "data"
        self.ports = ports(agent)
        # External mode: `admin round <n> <url>` with an http(s) URL drives an app that is
        # already running (e.g. a server-rendered app with its own backend) instead of a
        # static build served by this daemon.
        self.external = str(current()["dist"]).startswith(("http://", "https://"))
        url = str(current()["dist"])
        # `{codigo}` in an external URL picks this agent's own record (study.json
        # "record_by_agent"), so several records can be studied with paired agents.
        url = url.replace("{codigo}", STUDY.get("record_by_agent", {}).get(agent, ""))
        self.url = url if self.external else f"http://localhost:{self.ports['front']}/"
        self.procs: dict[str, subprocess.Popen] = {}
        self.driver = None
        self.ready = False
        self.failed = None
        self.lock = threading.Lock()
        self.task: str | None = None
        self.tasks: dict[str, dict] = {}
        self.seq = 0
        self.problems: list[dict] = []
        self.log_file = open(self.dir / "actions.jsonl", "a")
        self.server: ThreadingHTTPServer | None = None

    # stack ---------------------------------------------------------------

    def spawn(self, name: str, cmd: list[str], env: dict, cwd: Path) -> None:
        log = open(self.dir / f"{name}.log", "ab")
        self.procs[name] = subprocess.Popen(
            cmd, env={**os.environ, **env}, cwd=cwd, stdout=log, stderr=log, start_new_session=True
        )

    def fill(self, text: str) -> str:
        """Expand the placeholders allowed in study.json service definitions."""
        values = {
            "python": sys.executable,
            "agent": self.agent,
            "backend_port": str(self.ports["backend"]),
            "front_port": str(self.ports["front"]),
            "data_dir": str(self.data),
            "study_dir": str(STUDY_DIR),
            "repo": str(REPO),
            "root": str(ROOT),
            "path": os.environ.get("PATH", ""),
        }
        for key, value in values.items():
            text = text.replace("{" + key + "}", value)
        return text

    def start_service(self, service: dict) -> None:
        self.spawn(
            service["name"],
            [self.fill(a) for a in service["cmd"]],
            {k: self.fill(v) for k, v in service.get("env", {}).items()},
            REPO / service.get("cwd", "."),
        )

    def start_backend(self) -> None:
        """(Re)start the service testers may stop, to simulate an outage."""
        self.start_service(next(s for s in STUDY["services"] if s.get("primary")))

    def start_stack(self) -> None:
        self.data.mkdir(exist_ok=True)
        if self.external:
            urllib.request.urlopen(self.url, timeout=60)
            return
        for service in STUDY.get("services", []):
            self.start_service(service)
        front = ThreadingHTTPServer(
            ("127.0.0.1", self.ports["front"]),
            make_front_handler(
                Path(current()["dist"]).resolve(), self.ports["backend"], STUDY.get("api_prefix", "/api")
            ),
        )
        threading.Thread(target=front.serve_forever, daemon=True).start()
        for _ in range(60):
            time.sleep(0.5)
            try:
                urllib.request.urlopen(self.url, timeout=2)
                health = STUDY.get("health_path")
                if health:
                    urllib.request.urlopen(f"http://127.0.0.1:{self.ports['backend']}{health}", timeout=2)
                return
            except (urllib.error.URLError, OSError):
                continue
        raise RuntimeError("stack did not come up")

    def start_browser(self) -> None:
        from selenium import webdriver

        if self.browser == "firefox":
            from selenium.webdriver.firefox.service import Service

            o = webdriver.FirefoxOptions()
            o.add_argument("-headless")
            o.enable_bidi = True
            # Snap's firefox wrapper is rejected by geckodriver; its real binary is not.
            snap_binary = Path("/snap/firefox/current/usr/lib/firefox/firefox")
            binary = os.environ.get("UX_FIREFOX_BINARY") or (str(snap_binary) if snap_binary.exists() else "")
            if binary:
                o.binary_location = binary
            for key, value in {
                "media.navigator.streams.fake": True,
                "media.navigator.permission.disabled": True,
                "media.autoplay.default": 0,
                "midi.prompt.testing": True,
                "midi.testing": True,
                "dom.webmidi.enabled": True,
                # Memory: one content process, small caches, no background services.
                "dom.ipc.processCount": 1,
                "dom.ipc.processCount.webIsolated": 1,
                "fission.autostart": False,
                "browser.cache.disk.enable": False,
                "browser.cache.memory.capacity": 16384,
                "browser.sessionhistory.max_total_viewers": 0,
                "browser.sessionhistory.max_entries": 2,
                "media.memory_cache_max_size": 16384,
                "image.mem.surfacecache.max_size_kb": 32768,
                "browser.safebrowsing.malware.enabled": False,
                "browser.safebrowsing.phishing.enabled": False,
                "toolkit.telemetry.enabled": False,
                "datareporting.healthreport.uploadEnabled": False,
                "app.update.enabled": False,
                "extensions.update.enabled": False,
                "network.prefetch-next": False,
                "network.dns.disablePrefetch": True,
                "browser.newtabpage.enabled": False,
                "browser.download.folderList": 2,
                "browser.download.dir": str(self.downloads),
                "browser.download.useDownloadDir": True,
                "browser.download.always_ask_before_handling_new_types": False,
                "browser.helperApps.neverAsk.saveToDisk":
                    "application/zip,application/pdf,audio/wav,audio/x-wav,audio/mpeg,audio/midi,"
                    "application/octet-stream,application/x-zip-compressed",
            }.items():
                o.set_preference(key, value)
            o.set_capability("unhandledPromptBehavior", "ignore")
            # Not the snap geckodriver: it can't be killed, so each session would leak one.
            self.driver = webdriver.Firefox(options=o, service=Service(os.environ.get("UX_GECKODRIVER") or None))
        else:
            o = webdriver.ChromeOptions()
            o.add_argument("--headless=new")
            o.enable_bidi = True
            o.add_argument("--autoplay-policy=no-user-gesture-required")
            o.add_argument("--use-fake-device-for-media-stream")
            o.add_argument("--use-fake-ui-for-media-stream")
            o.add_experimental_option(
                "prefs",
                {"download.default_directory": str(self.downloads), "download.prompt_for_download": False},
            )
            o.set_capability("unhandledPromptBehavior", "ignore")
            self.driver = webdriver.Chrome(options=o)

        self.driver.script.add_console_message_handler(self.on_console)
        self.driver.script.add_javascript_error_handler(self.on_js_error)
        self.fit_window()
        if self.external:
            self.login()
        self.driver.get(self.url)
        self.wait_for_app()

    def login(self) -> bool:
        """Sign this agent in (external mode, study.json `login_by_agent` + `login`) before handoff."""
        creds = STUDY.get("login_by_agent", {}).get(self.agent)
        if not creds:
            return False
        from urllib.parse import urljoin

        from selenium.webdriver.common.by import By

        spec = {
            "path": "/login",
            "email": "[data-testid=login-email]",
            "password": "[data-testid=login-password]",
            "submit": "[data-testid=login-submit]",
            **STUDY.get("login", {}),
        }
        d = self.driver
        d.get(urljoin(self.url, spec["path"]))
        for _ in range(40):
            if d.find_elements(By.CSS_SELECTOR, spec["email"]):
                break
            time.sleep(0.5)
        else:
            raise RuntimeError(f"login form not found at {spec['path']}")
        d.find_element(By.CSS_SELECTOR, spec["email"]).send_keys(creds["email"])
        d.find_element(By.CSS_SELECTOR, spec["password"]).send_keys(creds["password"])
        d.find_element(By.CSS_SELECTOR, spec["submit"]).click()
        for _ in range(40):
            time.sleep(0.5)
            if spec["path"] not in d.current_url:
                return True
        raise RuntimeError(f"login did not leave {spec['path']}: wrong seeded credentials?")

    def fit_window(self) -> None:
        d, (w, h) = self.driver, self.size
        d.set_window_size(w, h)
        iw, ih = d.execute_script("return [innerWidth, innerHeight]")
        d.set_window_size(w + (w - iw), h + (h - ih))

    def wait_for_app(self) -> None:
        for _ in range(40):
            time.sleep(0.5)
            if self.driver.execute_script("return document.querySelectorAll('button').length") > 0:
                return

    def on_console(self, m) -> None:
        if m.level in ("error", "warn"):
            self.problems.append({"t": round(time.time()), "kind": m.level, "text": str(m.text)[:600]})

    def on_js_error(self, m) -> None:
        self.problems.append({"t": round(time.time()), "kind": "exception", "text": str(m.text)[:600]})

    def shutdown(self) -> None:
        if self.driver:
            try:
                self.driver.quit()
            except Exception:  # noqa: BLE001 - tearing down regardless
                pass
        for proc in self.procs.values():
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except OSError:
                pass

    # helpers ---------------------------------------------------------------

    def dialog_text(self) -> str | None:
        from selenium.common.exceptions import NoAlertPresentException

        try:
            return self.driver.switch_to.alert.text
        except NoAlertPresentException:
            return None

    def elements(self) -> list[dict]:
        return self.driver.execute_script(
            """
            const sel = 'button,input,select,textarea,a,canvas,[role],[tabindex],summary,label';
            const out = [];
            window.__uxEls = [];
            for (const el of document.querySelectorAll(sel)) {
              const r = el.getBoundingClientRect();
              const cs = getComputedStyle(el);
              if (r.width < 1 || r.height < 1 || cs.visibility === 'hidden' || cs.display === 'none') continue;
              if (r.bottom < 0 || r.right < 0 || r.top > innerHeight || r.left > innerWidth) continue;
              // Messages come and go, so listing them would shift every index after them.
              if (el.closest('.toasts') || el.getAttribute('role') === 'status') continue;
              window.__uxEls.push(el);
              out.push({
                i: window.__uxEls.length - 1, tag: el.tagName.toLowerCase(), type: el.type || undefined,
                text: (el.innerText || '').trim().slice(0, 40) || undefined,
                value: el.tagName === 'SELECT' || el.tagName === 'INPUT' ? String(el.value).slice(0, 40) : undefined,
                title: el.title || undefined, aria: el.getAttribute('aria-label') || undefined,
                disabled: el.disabled || undefined,
                x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height),
              });
            }
            return out;
            """
        )

    def locate(self, spec: str):
        from selenium.webdriver.common.by import By

        if spec.isdigit():
            if self.driver.execute_script("return !window.__uxEls") or not self.driver.execute_script(
                "return !!window.__uxEls[arguments[0]]", int(spec)
            ):
                self.elements()
                raise ValueError("stale index: run `elements` again")
            el = self.driver.execute_script("return window.__uxEls[arguments[0]]", int(spec))
            if not self.driver.execute_script("return arguments[0].isConnected", el):
                raise ValueError("stale index: run `elements` again")
            return el
        if spec.startswith("css:"):
            return self.driver.find_element(By.CSS_SELECTOR, spec[4:])
        if spec.startswith("text:"):
            want = spec[5:]
            for el in self.driver.find_elements(By.CSS_SELECTOR, "button,a,label,summary,[role=button]"):
                if el.is_displayed() and el.text.strip() == want:
                    return el
            # A label that starts with the text beats one that merely contains it:
            # "Close" must find "Close ✕", not "Delete + close gap".
            candidates = [
                el for el in self.driver.find_elements(By.CSS_SELECTOR, "button,a,label,summary,[role=button]")
                if el.is_displayed() and want.lower() in el.text.strip().lower()
            ]
            for el in candidates:
                if el.text.strip().lower().startswith(want.lower()):
                    return el
            if candidates:
                return candidates[0]
            raise ValueError(f"no visible control with text {want!r}")
        raise ValueError("target must be an index, text:... or css:...")

    def center(self, el) -> tuple[int, int]:
        # A real user scrolls to a control before clicking it; without this, controls below
        # the fold fail with "move target out of bounds" and read as app faults.
        r = self.driver.execute_script(
            """const el = arguments[0]; let r = el.getBoundingClientRect();
            if (r.bottom < 0 || r.top > innerHeight || r.right < 0 || r.left > innerWidth) {
              el.scrollIntoView({block: 'center', inline: 'nearest'}); r = el.getBoundingClientRect();
            }
            return [r.x + r.width / 2, r.y + r.height / 2]""", el
        )
        return round(r[0]), round(r[1])

    def pointer(self, steps) -> None:
        """Run raw pointer actions, so canvas handlers see real pointer events."""
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.common.actions.action_builder import ActionBuilder
        from selenium.webdriver.common.actions.mouse_button import MouseButton
        from selenium.webdriver.common.actions.pointer_input import PointerInput

        chain = ActionChains(self.driver, duration=30)
        builder = ActionBuilder(self.driver, mouse=PointerInput("mouse", "ux"), duration=30)
        chain.w3c_actions = builder
        p = builder.pointer_action
        for step in steps:
            if step[0] == "move":
                p.move_to_location(step[1], step[2])
            elif step[0] == "down":
                p.pointer_down(step[1] if len(step) > 1 else MouseButton.LEFT)
            elif step[0] == "up":
                p.pointer_up(step[1] if len(step) > 1 else MouseButton.LEFT)
            elif step[0] == "pause":
                p.pause(step[1])
        builder.perform()

    def with_mod(self, mod: str | None, fn) -> None:
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.common.keys import Keys

        key = {"ctrl": Keys.CONTROL, "shift": Keys.SHIFT, "alt": Keys.ALT}.get(mod or "")
        if not key:
            fn()
            return
        ActionChains(self.driver).key_down(key).perform()
        try:
            fn()
        finally:
            ActionChains(self.driver).key_up(key).perform()

    def click_at(self, x: int, y: int, mod: str | None = None, double: bool = False) -> None:
        steps = [("move", x, y), ("down",), ("up",)]
        if double:
            steps += [("down",), ("up",)]
        self.with_mod(mod, lambda: self.pointer(steps))

    def keys(self, combo: str) -> None:
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.common.keys import Keys

        names = {
            "ctrl": Keys.CONTROL, "shift": Keys.SHIFT, "alt": Keys.ALT, "meta": Keys.META,
            "space": Keys.SPACE, "delete": Keys.DELETE, "backspace": Keys.BACKSPACE, "tab": Keys.TAB,
            "enter": Keys.ENTER, "return": Keys.ENTER, "escape": Keys.ESCAPE, "esc": Keys.ESCAPE,
            "pageup": Keys.PAGE_UP, "pagedown": Keys.PAGE_DOWN,
            "arrowleft": Keys.ARROW_LEFT, "arrowright": Keys.ARROW_RIGHT,
            "arrowup": Keys.ARROW_UP, "arrowdown": Keys.ARROW_DOWN,
            "home": Keys.HOME, "end": Keys.END,
            **{f"f{n}": getattr(Keys, f"F{n}") for n in range(1, 13)},
        }
        parts = combo.split("+")
        mods = [names[p.lower()] for p in parts[:-1]]
        last = names.get(parts[-1].lower(), parts[-1])
        chain = ActionChains(self.driver)
        for m in mods:
            chain.key_down(m)
        chain.send_keys(last)
        for m in reversed(mods):
            chain.key_up(m)
        chain.perform()

    # commands --------------------------------------------------------------

    def run(self, cmd: str, args: list[str]) -> str:
        from selenium.webdriver.support.ui import Select

        args, mod, dx = list(args), None, 0
        if "--mod" in args:
            i = args.index("--mod")
            mod = args[i + 1]
            del args[i:i + 2]
        if "--dx" in args:
            i = args.index("--dx")
            dx = int(args[i + 1])
            del args[i:i + 2]

        if cmd == "help":
            return HELP
        if cmd in TESTER_ONLY and self.agent[0] != "t":
            return "not available to personas: use only what a user can see"

        if cmd == "dialog":
            alert = self.driver.switch_to.alert
            if len(args) > 1:
                alert.send_keys(args[1])
            alert.accept() if args[0] == "accept" else alert.dismiss()
            return "dialog answered"
        if cmd in ("finish", "submit", "task-start", "task-end", "errors", "downloads", "wait"):
            pass
        elif (text := self.dialog_text()) is not None:
            return f"BLOCKED by open dialog: {text!r}. Use `dialog accept|dismiss`."

        if cmd == "shot":
            self.seq += 1
            name = re.sub(r"[^\w-]", "_", args[0]) if args else "shot"
            path = self.shots / f"{self.seq:03d}-{name}.png"
            self.driver.save_screenshot(str(path))
            return str(path)
        if cmd == "elements":
            lines = []
            for e in self.elements():
                extra = {k: e[k] for k in ("type", "text", "value", "title", "aria", "disabled") if e.get(k)}
                lines.append(f"{e['i']:>3} {e['tag']} [{e['x']},{e['y']} {e['w']}x{e['h']}] {json.dumps(extra, ensure_ascii=False)}")
            return "\n".join(lines)
        if cmd == "text":
            return self.driver.execute_script("return document.body.innerText")[:6000]
        if cmd in ("click", "dbl"):
            x, y = self.center(self.locate(args[0]))
            self.click_at(x, y, mod, double=cmd == "dbl")
            return f"pointer at {x},{y}"
        if cmd in ("click-xy", "dbl-xy"):
            self.click_at(int(args[0]), int(args[1]), mod, double=cmd == "dbl-xy")
            return "ok"
        if cmd == "right-xy":
            from selenium.webdriver.common.actions.mouse_button import MouseButton

            x, y = int(args[0]), int(args[1])
            self.pointer([("move", x, y), ("down", MouseButton.RIGHT), ("up", MouseButton.RIGHT)])
            return "ok"
        if cmd == "drag":
            x1, y1, x2, y2 = map(int, args[:4])
            path = [("move", x1, y1), ("down",)]
            for n in range(1, 7):
                path += [("move", x1 + (x2 - x1) * n // 6, y1 + (y2 - y1) * n // 6), ("pause", 0.02)]
            self.with_mod(mod, lambda: self.pointer([*path, ("up",)]))
            return "ok"
        if cmd == "hover":
            self.pointer([("move", int(args[0]), int(args[1]))])
            return "ok"
        if cmd == "wheel":
            x, y, dy = int(args[0]), int(args[1]), int(args[2])
            self.with_mod(mod, lambda: self.driver.execute_script(
                """const [x, y, dx, dy, c, s] = arguments;
                document.elementFromPoint(x, y)?.dispatchEvent(new WheelEvent('wheel', {
                  deltaX: dx, deltaY: dy, clientX: x, clientY: y, ctrlKey: c, shiftKey: s,
                  bubbles: true, cancelable: true }));""",
                x, y, dx, dy, mod == "ctrl", mod == "shift",
            ))
            if not mod:
                # A synthetic WheelEvent never scrolls. Scroll what a real wheel would: the
                # nearest scrollable ancestor under the pointer, else the page.
                self.driver.execute_script(
                    """const [x, y, dx, dy] = arguments;
                    let el = document.elementFromPoint(x, y);
                    while (el && el !== document.body) {
                      const st = getComputedStyle(el);
                      if (/(auto|scroll)/.test(st.overflowY) && el.scrollHeight > el.clientHeight) {
                        el.scrollBy(dx, dy); return; }
                      el = el.parentElement;
                    }
                    window.scrollBy(dx, dy);""",
                    x, y, dx, dy,
                )
            return "ok"
        if cmd == "type":
            clear = "--clear" in args
            text = next(a for a in args if a != "--clear")
            el = self.driver.switch_to.active_element
            if clear:
                self.keys("ctrl+a")
                self.keys("Delete")
            el.send_keys(text)
            return "ok"
        if cmd == "set":
            el = self.locate(args[0])
            if el.tag_name == "input" and el.get_attribute("type") in ("range", "color", "date"):
                # Keys cannot type into these. Set the value the way a drag would: through
                # the native setter (so React sees it) plus input + change events.
                self.driver.execute_script(
                    """const [el, v] = arguments;
                    const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
                    set.call(el, v);
                    el.dispatchEvent(new Event('input', {bubbles: true}));
                    el.dispatchEvent(new Event('change', {bubbles: true}));""",
                    el, args[1],
                )
                return f"value now {el.get_attribute('value')!r}"
            x, y = self.center(el)
            self.click_at(x, y)
            self.keys("ctrl+a")
            self.driver.switch_to.active_element.send_keys(args[1])
            self.keys("Tab")
            return f"value now {el.get_attribute('value')!r}"
        if cmd == "choose":
            Select(self.locate(args[0])).select_by_visible_text(args[1])
            return "ok"
        if cmd == "key":
            self.keys(args[0])
            return "ok"
        if cmd == "upload":
            from selenium.webdriver.common.by import By

            inputs = self.driver.find_elements(By.CSS_SELECTOR, "input[type=file]")
            if not inputs:
                return "no file input on the page"
            inputs[0].send_keys(args[0])
            return "file handed to the input"
        if cmd == "wait":
            time.sleep(min(int(args[0]), 10000) / 1000)
            return "ok"
        if cmd == "reload":
            self.driver.refresh()
            self.wait_for_app()
            return "reloaded"
        if cmd == "errors":
            return json.dumps(self.problems[-40:], indent=0) if self.problems else "none"
        if cmd == "downloads":
            return "\n".join(f"{p.name} {p.stat().st_size}" for p in sorted(self.downloads.iterdir())) or "none"
        if cmd == "task-start":
            self.task = args[0]
            self.tasks[args[0]] = {"actions": 0, "started": time.time()}
            return "started"
        if cmd == "task-end":
            t = self.tasks.setdefault(args[0], {"actions": 0, "started": time.time()})
            t.update(verdict=args[1], note=" ".join(args[2:]), seconds=round(time.time() - t["started"]))
            t.pop("started", None)
            self.task = None
            (self.dir / "tasks.json").write_text(json.dumps(self.tasks, indent=1))
            return "recorded"
        if cmd == "submit":
            return self.submit(Path(args[0]))

        # Tester-only -----------------------------------------------------------
        if cmd == "eval":
            return json.dumps(self.driver.execute_script(args[0]), default=str)[:6000]
        if cmd == "api":
            url = f"http://127.0.0.1:{self.ports['backend']}{args[1]}"
            req = urllib.request.Request(url, method=args[0], data=args[2].encode() if len(args) > 2 else None)
            req.add_header("content-type", "application/json")
            try:
                with urllib.request.urlopen(req, timeout=20) as res:
                    return f"{res.status} {res.read()[:6000].decode(errors='replace')}"
            except urllib.error.HTTPError as err:
                return f"{err.code} {err.read()[:2000].decode(errors='replace')}"
        if cmd == "stop-backend":
            os.killpg(self.procs["backend"].pid, signal.SIGTERM)
            return "backend stopped"
        if cmd == "start-backend":
            self.start_backend()
            time.sleep(2)
            return "backend started"
        if cmd == "offline":
            return "use stop-backend/start-backend for outages"
        return f"unknown command {cmd!r}; run help"

    def submit(self, path: Path) -> str:
        form = json.loads(path.read_text())
        problems = validate_form(self.agent, form)
        if problems:
            return "REJECTED:\n" + "\n".join(problems)
        (self.dir / "form.json").write_text(json.dumps(form, indent=1, ensure_ascii=False))
        return "form stored"

    def objective(self) -> dict:
        """The project's own checks of what a session actually achieved, if it has any."""
        path = STUDY_DIR / "objective.py"
        if not path.exists():
            return {}
        spec = importlib.util.spec_from_file_location("ux_objective", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        try:
            return module.check(f"http://127.0.0.1:{self.ports['backend']}", self.downloads)
        except Exception as err:  # noqa: BLE001 - a failed check must not lose the session's form
            return {"error": repr(err)}

    def finish(self) -> str:
        time.sleep(2.5)  # let debounced autosave land
        result = {
            "agent": self.agent, "browser": self.browser, "size": self.size,
            "objective": self.objective(), "tasks": self.tasks, "problems": self.problems,
        }
        (self.dir / "result.json").write_text(json.dumps(result, indent=1, ensure_ascii=False))
        threading.Timer(0.3, self.stop_process).start()
        return json.dumps(result["objective"])

    def stop_process(self) -> None:
        self.shutdown()
        os._exit(0)

    def handle(self, cmd: str, args: list[str]) -> dict:
        if cmd == "ping":
            if self.failed:
                return {"failed": True, "output": self.failed}
            return {"ready": self.ready, "output": f"{self.agent} ready at {self.url} on {self.browser}"}
        with self.lock:
            before = len(self.problems)
            try:
                output = self.finish() if cmd == "finish" else self.run(cmd, args)
                ok = not str(output).startswith(("BLOCKED", "REJECTED"))
            except Exception as err:  # noqa: BLE001 - the agent needs to see any failure
                output, ok = f"ERROR {type(err).__name__}: {str(err).splitlines()[0] if str(err) else ''}", False
            if self.task and cmd not in ("task-start", "task-end", "help", "errors", "downloads", "wait", "elements", "text", "shot"):
                self.tasks[self.task]["actions"] += 1
            self.log_file.write(json.dumps({
                "t": round(time.time(), 2), "cmd": cmd, "args": args, "ok": ok, "task": self.task,
            }) + "\n")
            self.log_file.flush()
            notes = []
            if cmd not in ("finish", "dialog") and self.driver:
                try:
                    if (text := self.dialog_text()) is not None:
                        notes.append(f"DIALOG OPEN: {text!r}")
                except Exception:  # noqa: BLE001 - the browser may be gone after finish
                    pass
            fresh = self.problems[before:]
            if fresh:
                notes.append("NEW CONSOLE PROBLEMS: " + json.dumps(fresh)[:800])
            return {"output": "\n".join([str(output), *notes])}


def validate_rubric(form: dict) -> list[str]:
    """`rubric` is required when study.json defines one; `checks` are optional but must be sane."""
    problems = []
    rubric = STUDY.get("rubric")
    if rubric:
        low, high = rubric.get("scale", [1, 7])
        answers = form.get("rubric")
        if not isinstance(answers, dict):
            return [*problems, "rubric: section required"]
        for item in rubric["items"]:
            value = answers.get(item)
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                problems.append(f"rubric.{item}: integer {low}..{high} required")
    known = STUDY.get("checks", {})
    for cid, c in (form.get("checks") or {}).items():
        ok, checked = (c.get("ok"), c.get("checked")) if isinstance(c, dict) else (None, None)
        if known and cid not in known:
            problems.append(f"checks.{cid}: unknown check")
        elif not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in (ok, checked)) or ok > checked:
            problems.append(f"checks.{cid}: integers with 0 <= ok <= checked required")
    return problems


def validate_form(agent: str, form: dict) -> list[str]:
    spec = FORMS["persona_form"] if agent[0] == "p" else FORMS["tester_form"]
    if agent[0] == "p":
        tasks = [*STUDY.get("tasks", {}), f"T{len(STUDY.get('tasks', {})) + 1}"]
        spec["scales"]["seq"]["items"] = [{"id": t} for t in tasks]
    problems = []
    for section, items in spec["scales"].items():
        answers = form.get(section, {})
        for item in items["items"]:
            value = answers.get(item["id"])
            if not isinstance(value, int) or not items["min"] <= value <= items["max"]:
                problems.append(f"{section}.{item['id']}: integer {items['min']}..{items['max']} required")
    for field in spec["comments"]:
        if not str(form.get("comments", {}).get(field, "")).strip():
            problems.append(f"comments.{field}: required")
    if agent[0] == "p":
        problems += validate_rubric(form)
    if agent[0] == "t":
        for i, issue in enumerate(form.get("issues", [])):
            for field in FORMS["issue_fields"]:
                if not str(issue.get(field, "")).strip():
                    problems.append(f"issues[{i}].{field}: required")
            if issue.get("severity") not in FORMS["severities"]:
                problems.append(f"issues[{i}].severity: one of {FORMS['severities']}")
    return problems


def serve(agent: str, args: list[str]) -> int:
    browser = args[args.index("--browser") + 1] if "--browser" in args else "firefox"
    size = args[args.index("--size") + 1] if "--size" in args else "1440x900"
    w, h = map(int, size.split("x"))
    daemon = Daemon(agent, browser, (w, h))

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            out = json.dumps(daemon.handle(body["cmd"], body["args"])).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", daemon.ports["daemon"]), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: daemon.stop_process())
    try:
        daemon.start_stack()
        daemon.start_browser()
        daemon.ready = True
    except Exception as err:  # noqa: BLE001 - reported to the waiting client
        daemon.failed = f"startup failed: {err!r}"
        daemon.shutdown()
        time.sleep(5)
        return 1
    while True:
        time.sleep(3600)


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    agent, cmd, rest = sys.argv[1], sys.argv[2], sys.argv[3:]
    if agent == "admin":
        return admin([cmd, *rest])
    if not STUDY and cmd == "start":
        print(f"missing {STUDY_DIR / 'study.json'}: create it from references/study.example.json")
        return 2
    if not AGENT_RE.match(agent):
        print("agent must be p01..p15 or t01..t10")
        return 2
    if cmd == "__daemon__":
        return serve(agent, rest)
    if cmd == "start":
        return client_start(agent, rest)
    try:
        print(call(agent, cmd, rest)["output"])
    except (urllib.error.URLError, OSError) as err:
        print(f"no running session for {agent} ({err}); run start first")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

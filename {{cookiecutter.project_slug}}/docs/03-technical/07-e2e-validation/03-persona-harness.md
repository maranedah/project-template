# Persona harness

Read this when: simulated users (`/persona-eval`, `ux-study`) must drive the real UI in a
browser, or you need a load wave of many users at once.

One shared headless system Chrome (Playwright, no browser download), one isolated browser
context per persona. A background server holds the contexts between CLI calls, so each
subagent does one action per Bash call. Code: `tools/personas/`. Complements the Selenium
suite ([01-selenium](01-selenium.md)); the method and scoring live in the
[ux-study skill](../../../.claude/skills/ux-study/SKILL.md).

## Setup

```bash
make personas-venv            # tools/personas/.venv with the pinned playwright + psutil
cp tools/personas/wave.example.json tools/personas/wave.json   # only for load waves
```

Set the project values in `.env` (all `PERSONA_*` listed with defaults in
[`.env.example`](../../../.env.example)): at least `PERSONA_PASSWORD`, plus the login
selectors and `PERSONA_BASE` if they differ from the template's `data-testid`s. Code
reads them through `tools/personas/config.py`; env vars beat `.env`.

| What changes per project | Where |
|---|---|
| App URL, login path, form selectors, landing URL | `PERSONA_BASE`, `PERSONA_LOGIN_PATH`, `PERSONA_SEL_*`, `PERSONA_LANDING_GLOB` |
| Demo password, e-mail domain for bare usernames | `PERSONA_PASSWORD`, `PERSONA_EMAIL_DOMAIN` |
| "Page rendered" marker | `PERSONA_READY_SELECTOR` (template: `data-view-ready="true"`) |
| Locale, timezone, Chrome binary | `PERSONA_LOCALE`, `PERSONA_TIMEZONE`, `PERSONA_CHROME` |
| State dir and browser lock names | `PERSONA_NAMESPACE` (`/tmp/<ns>-personas`, `/tmp/<ns>-browser.lock`) |
| Screenshot and download folder | `PERSONA_OUT_DIR` (default `frontend/e2e/screenshots/personas`, gitignored) |
| Wave users, journey, skipped writes, containers | `wave.json` (`PERSONA_WAVE_FILE`), `PERSONA_CONTAINERS` |

## CLI

`P="tools/personas/.venv/bin/python tools/personas/persona.py -p <P-NN>"`; every reply is
one JSON line (`ok`, `url`, `ms`, `errores`; `ok:false` carries the reason).

```bash
$P abrir --usuario <login> [--movil] [--ronda ronda-N]   # context + login (390x844 phone, 1440x900 desktop)
$P ir /ruta ; $P click <texto|testid|css> [--opcional] ; $P texto [--max N]
$P escribir <campo> <texto> ; $P elegir <campo> <opción> ; $P subir <archivo> [campo]
$P captura <nombre> [--viewport] ; $P descargar <texto|testid> ; $P cerrar
tools/personas/.venv/bin/python tools/personas/persona.py servidor iniciar|parar|estado
```

Targets resolve in this order: `data-testid`, CSS/id, then visible role name or text
(exact before substring). `--opcional` skips a missing control instead of failing.
Screenshots land in `<PERSONA_OUT_DIR>/<ronda>/capturas/<persona>/NN-<nombre>.png`;
the round defaults to the highest existing `ronda-N`. Copy the evidence worth keeping to
`docs/04-findings/ux-study/` (see the skill).

## Capacity (measured)

Per active context about 330-390 MB. 10 contexts: 3.2 GB mean, 3.9 GB peak, navigation
p95 437 ms, no errors. Rules:

- At most **10 personas at once, 8 while the e2e suite runs**; budget 0.4 GB each.
- Check `free -m` first; keep **2 GB available** and stop the wave if it drops lower.
- Heavy browser jobs run under `flock -w 1800 /tmp/<ns>-browser.lock <cmd>`.
- Persona work stays on its own records (a `Ronda<N>-<P-NN>` prefix); lock-out, password
  reset, MFA and admin-settings personas get a dedicated user or run alone.

## Load wave

`ola.py` runs N personas through the journey of `wave.json` for D seconds. Read-only:
steps that change data stay out of the journey and are listed under `saltados`. It prints
Chrome PSS, minimum available RAM, navigation and action p50/p95, per-step latency,
5xx/JS errors and container CPU, writes `<state dir>/ola-N.json`, and aborts under 2 GB.

```bash
flock -w 1800 /tmp/<ns>-browser.lock tools/personas/.venv/bin/python tools/personas/ola.py -n 10 -d 300
```

Journey steps are `{paso, op, ...args, nav}`; `{fila}` expands to `-fila-movil` (phone)
or `-enlace`, `{usuario}` to the login. File the numbers in
[benchmarks/ui_response_time.md](../../04-findings/benchmarks/ui_response_time.md).

## Rubric and signed-in studies

The skill's own session CLI (not this harness) also runs studies against a feature bar:
`study.json` may define a `rubric` (statements rated 1-7 plus a target mean and `min_item`),
`checks` (counts the persona verifies, `ok` of `checked`) and `login_by_agent` (a seeded
login per persona, signed in before the round URL opens). `analyze.py` reports per-item
means, `target_met` and the trend; `/persona-eval rubric=<file>` selects the file. Method:
"Feature rubric and target" and "Signed-in personas" in the
[skill](../../../.claude/skills/ux-study/SKILL.md). Personas driven through this harness
sign in with `abrir --usuario` instead.

## Persona brief (give each subagent)

The app URL, the login, the device, the CLI line above and: act as that user, one action
per call, screenshot after each meaningful step and look at it with Read, no source code
or specs, never touch records you did not create, retry once after 60 s on a connection
error before reporting it as infrastructure. Report and scoring: `/persona-eval`.

## Tests

```bash
python3 -I -m unittest discover -s tools/personas      # settings only; no browser needed
```

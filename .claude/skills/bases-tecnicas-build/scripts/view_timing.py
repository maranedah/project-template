#!/usr/bin/env python3
"""Measure how long each frontend view takes to become usable, against a budget.

    python3 view_timing.py --base http://localhost:3000 --routes /inicio /tarjetas \
        [--routes-file routes.txt] [--budget 500] [--runs 5] [--window 1440x900] \
        [--ready-selector '[data-view-ready="true"]'] \
        [--login-path /login --user U --password P \
         --user-field '#email' --pass-field '#password' --submit 'button[type=submit]']

For every route: one warm-up visit (discarded), then N measured full navigations in a
single headless Chrome session. A view counts as usable when an element matching the
ready selector exists (the app sets it when the main region has its data); if the view
has no marker, Largest Contentful Paint is used instead and the row is flagged.
Prints TTFB, LCP and view time (p50 / worst) per route and exits 1 when the worst
measured run of any route is over the budget.

Measure the production build with the target data volume loaded. A dev server
compiles on demand and tells you nothing. One browser session costs ~700 MB: do not
run several of these at once.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time

INIT_JS = """
(() => {
  const sel = %s;
  window.__vt = { lcp: 0, ready: null };
  try {
    new PerformanceObserver((list) => {
      for (const e of list.getEntries()) window.__vt.lcp = Math.max(window.__vt.lcp, e.startTime);
    }).observe({ type: 'largest-contentful-paint', buffered: true });
  } catch (_) {}
  if (!sel) return;
  const check = () => {
    if (window.__vt.ready === null && document.querySelector(sel)) {
      window.__vt.ready = performance.now();
      return true;
    }
    return false;
  };
  const start = () => {
    if (check()) return;
    const mo = new MutationObserver(() => { if (check()) mo.disconnect(); });
    mo.observe(document.documentElement, { childList: true, subtree: true, attributes: true });
  };
  if (document.documentElement) start(); else document.addEventListener('readystatechange', start, { once: true });
})();
"""

READ_JS = """
const n = performance.getEntriesByType('navigation')[0] || {};
return { ttfb: n.responseStart || 0, dcl: n.domContentLoadedEventEnd || 0,
         load: n.loadEventEnd || 0, lcp: window.__vt ? window.__vt.lcp : 0,
         ready: window.__vt ? window.__vt.ready : null };
"""


def build_driver(window: str):  # noqa: ANN201 - selenium type, imported lazily
    from selenium import webdriver

    width, _, height = window.partition("x")
    opts = webdriver.ChromeOptions()
    for arg in ("--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
                "--ignore-certificate-errors", f"--window-size={width},{height}"):
        opts.add_argument(arg)
    return webdriver.Chrome(options=opts)


def login(driver, args: argparse.Namespace) -> None:  # noqa: ANN001
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as ec
    from selenium.webdriver.support.ui import WebDriverWait

    driver.get(args.base.rstrip("/") + args.login_path)
    wait = WebDriverWait(driver, 60)
    wait.until(ec.visibility_of_element_located((By.CSS_SELECTOR, args.user_field))).send_keys(args.user)
    driver.find_element(By.CSS_SELECTOR, args.pass_field).send_keys(args.password)
    driver.find_element(By.CSS_SELECTOR, args.submit).click()
    wait.until(lambda d: args.login_path not in d.current_url)


def measure(driver, url: str, has_marker: bool, timeout: float) -> dict[str, float | None]:  # noqa: ANN001
    driver.get(url)
    deadline = time.time() + timeout
    data = driver.execute_script(READ_JS)
    while has_marker and data["ready"] is None and time.time() < deadline:
        time.sleep(0.05)
        data = driver.execute_script(READ_JS)
    time.sleep(0.4)  # let the last LCP candidate land
    final = driver.execute_script(READ_JS)
    final["ready"] = final["ready"] if final["ready"] is not None else data["ready"]
    return final


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("--routes", nargs="*", default=[])
    ap.add_argument("--routes-file")
    ap.add_argument("--budget", type=float, default=500.0, help="milliseconds")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--window", default="1440x900")
    ap.add_argument("--ready-selector", default='[data-view-ready="true"]')
    ap.add_argument("--marker-timeout", type=float, default=8.0, help="seconds to wait for the marker")
    ap.add_argument("--login-path")
    ap.add_argument("--user")
    ap.add_argument("--password")
    ap.add_argument("--user-field", default="#email")
    ap.add_argument("--pass-field", default="#password")
    ap.add_argument("--submit", default="button[type=submit]")
    ap.add_argument("--json", help="write the raw results to this file")
    args = ap.parse_args()

    routes = list(args.routes)
    if args.routes_file:
        with open(args.routes_file, encoding="utf-8") as fh:
            routes += [ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")]
    if not routes:
        ap.error("give --routes or --routes-file")

    driver = build_driver(args.window)
    results: dict[str, dict[str, object]] = {}
    over = False
    try:
        driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": INIT_JS % json.dumps(args.ready_selector or "")},
        )
        if args.login_path:
            login(driver, args)
        print(f"budget {args.budget:.0f} ms · {args.runs} runs per view · window {args.window}")
        print(f"{'view':<38}{'ttfb':>7}{'lcp':>7}{'p50':>7}{'worst':>7}  result")
        for route in routes:
            url = args.base.rstrip("/") + route
            measure(driver, url, bool(args.ready_selector), args.marker_timeout)  # warm-up
            runs = [measure(driver, url, bool(args.ready_selector), args.marker_timeout)
                    for _ in range(args.runs)]
            marked = all(r["ready"] is not None for r in runs)
            times = [float(r["ready"]) if marked else float(r["lcp"] or r["dcl"] or 0) for r in runs]
            worst, p50 = max(times), statistics.median(times)
            verdict = "ok" if worst <= args.budget else "OVER"
            over = over or worst > args.budget
            note = "" if marked else "  (no ready marker: LCP used)"
            ttfb = statistics.median(float(r["ttfb"] or 0) for r in runs)
            lcp = statistics.median(float(r["lcp"] or 0) for r in runs)
            print(f"{route:<38}{ttfb:>7.0f}{lcp:>7.0f}{p50:>7.0f}{worst:>7.0f}  {verdict}{note}")
            results[route] = {"runs": runs, "p50": p50, "worst": worst, "marked": marked}
    finally:
        driver.quit()
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"budget_ms": args.budget, "results": results}, fh, indent=2)
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())

"""Bake every profile in profiles.json and run each generated project's checks.

Usage: python tests/bake_test.py [profile ...]   (default: all profiles)

Each profile is generated into .bake/<profile>/; the generated backend's requirements
are installed into this repo's .venv, then ruff, import-linter, the docs lint and the
unit tests run against it, then (when terraform is on PATH) terraform fmt/validate. Exits non-zero on the first failing profile, after printing
which check failed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BAKE = ROOT / ".bake"
BIN = Path(sys.executable).parent


def run(cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> None:
    print(f"  $ {' '.join(cmd)}", flush=True)
    result = subprocess.run(cmd, cwd=cwd, env=env)
    if result.returncode != 0:
        raise SystemExit(f"FAILED in {cwd}: {' '.join(cmd)}")


def bake(name: str, options: dict[str, str]) -> Path:
    out = BAKE / name
    shutil.rmtree(out, ignore_errors=True)
    extra = [f"{k}={v}" for k, v in {"project_name": f"Bake {name}", **options}.items()]
    run([str(BIN / "cookiecutter"), "--no-input", "-o", str(out), str(ROOT), *extra], ROOT)
    (project,) = [p for p in out.iterdir() if p.is_dir()]
    return project


def check(project: Path) -> None:
    backend = project / "backend"
    reqs = ["-r", "requirements.txt", "-r", "requirements-dev.txt"]
    run([str(BIN / "pip"), "install", "-q", *reqs], backend)
    env = {**os.environ, "PYTHONPATH": str(backend)}
    run([str(BIN / "ruff"), "check", "app", "tests"], backend, env)
    run([str(BIN / "lint-imports")], backend, env)
    run([str(BIN / "python"), "docs/lint_docs.py"], project, env)
    run([str(BIN / "python"), "-m", "pytest", "-q", "-p", "no:cacheprovider"], backend, env)


def terraform_check(project: Path) -> None:
    """fmt + validate the root and bootstrap layers (no backend, no credentials)."""
    if shutil.which("terraform") is None:
        print("  (skipping terraform checks: terraform not on PATH)", flush=True)
        return
    cache = BAKE / ".tf-plugins"
    cache.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "TF_PLUGIN_CACHE_DIR": str(cache), "TF_IN_AUTOMATION": "1"}
    run(["terraform", "fmt", "-check", "-recursive"], project / "terraform", env)
    for layer in (project / "terraform", project / "terraform" / "bootstrap"):
        run(["terraform", "init", "-backend=false", "-input=false", "-no-color"], layer, env)
        run(["terraform", "validate", "-no-color"], layer, env)


def main() -> None:
    profiles = json.loads((ROOT / "tests" / "profiles.json").read_text())
    names = sys.argv[1:] or list(profiles)
    for name in names:
        start = time.monotonic()
        print(f"== {name}", flush=True)
        project = bake(name, profiles[name])
        check(project)
        terraform_check(project)
        print(f"== {name} OK ({time.monotonic() - start:.0f}s)", flush=True)
    print(f"all {len(names)} profile(s) OK")


if __name__ == "__main__":
    main()

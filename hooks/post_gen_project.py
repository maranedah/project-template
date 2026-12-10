"""Remove the files of every layer that was not selected.

LAYER_PATHS is the single list of which paths belong to which optional layer. When you
add a file to an optional layer, add its path here (and a bake test in tests/ exercises
both values of the option). Paths are relative to the generated project root.
"""

import shutil
from pathlib import Path

ENABLED = {
    "worker": "{{ cookiecutter.use_worker }}" == "yes",
    "mail": "{{ cookiecutter.mail }}" != "none",
    "mail_smtp": "{{ cookiecutter.mail }}" == "smtp",
    "mail_graph": "{{ cookiecutter.mail }}" == "graph",
    "auth": "{{ cookiecutter.auth }}" == "password",
    "oidc": "yes" in ("{{ cookiecutter.use_entra }}", "{{ cookiecutter.use_claveunica }}"),
    "entra": "{{ cookiecutter.use_entra }}" == "yes",
    "claveunica": "{{ cookiecutter.use_claveunica }}" == "yes",
    "storage": "{{ cookiecutter.use_storage }}" == "yes",
    "firmagob": "{{ cookiecutter.use_firmagob }}" == "yes",
}

# layer -> paths removed when the layer is off. Keep sorted by layer.
LAYER_PATHS: dict[str, list[str]] = {
    "worker": [],
    "mail": [],
    "mail_smtp": [],
    "mail_graph": [],
    "auth": [],
    "oidc": [],
    "entra": [],
    "claveunica": [],
    "storage": [],
    "firmagob": [],
}


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def main() -> None:
    root = Path.cwd()
    for layer, paths in LAYER_PATHS.items():
        if ENABLED[layer]:
            continue
        for rel in paths:
            _remove(root / rel)
    print(
        "\nGenerated {{ cookiecutter.project_slug }}. Next: cd {{ cookiecutter.project_slug }} "
        "&& cp .env.example .env && make verify, then .claude/INIT.md."
    )


if __name__ == "__main__":
    main()

"""Remove the files of every layer that was not selected.

LAYER_PATHS is the single list of which paths belong to which optional layer. When you
add a file to an optional layer, add its path here (and a bake test in tests/ exercises
both values of the option). Paths are relative to the generated project root.
"""

import re
import shutil
from pathlib import Path

MIGRATIONS = Path("backend/db/migrations/versions")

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
    "mail": [
        "backend/app/domain/mail.py",
        "backend/app/application/mail.py",
        "backend/app/infrastructure/mail",
        "backend/db/migrations/versions/0005_mail.py",
        "backend/tests/mail",
        "frontend/e2e/mail.py",
        "frontend/e2e/test_mail.py",
    ],
    "mail_smtp": ["scripts/provision/smtp.sh"],
    "mail_graph": [
        "backend/app/infrastructure/mail/graph.py",
        "backend/tests/mail/test_graph.py",
        "scripts/provision/graph.sh",
        "scripts/provision/graph.ps1",
    ],
    "auth": [],
    "oidc": [],
    "entra": [],
    "claveunica": [],
    "storage": [
        "backend/app/domain/files.py",
        "backend/app/application/files.py",
        "backend/app/application/backup.py",
        "backend/app/backup.py",
        "backend/app/infrastructure/storage",
        "backend/tests/storage",
        "docs/03-technical/01-project-organization/06-storage.md",
    ],
    "firmagob": [
        "backend/app/domain/signature.py",
        "backend/app/application/signature.py",
        "backend/app/infrastructure/signature",
        "backend/tests/signature",
        "fakes/fake-firmagob",
        "docs/03-technical/01-project-organization/05-firmagob.md",
    ],
}


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def _chain_migrations(root: Path) -> None:
    """Relink alembic's chain over the migrations that survived pruning.

    Every migration file is named NNNN_slug.py with `revision = "NNNN"`. Layer
    migrations have fixed numbers (0003 core, 0004 auth, 0005 mail, 0006 storage,
    0007 signature); when a layer is off its file is gone, so each remaining file's
    `down_revision` is rewritten to the previous remaining revision.
    """
    previous = None
    for path in sorted((root / MIGRATIONS).glob("[0-9][0-9][0-9][0-9]_*.py")):
        text = path.read_text()
        value = "None" if previous is None else f'"{previous}"'
        text = re.sub(r"^down_revision = .*$", f"down_revision = {value}", text, count=1, flags=re.M)
        path.write_text(text)
        previous = path.name[:4]


def main() -> None:
    root = Path.cwd()
    for layer, paths in LAYER_PATHS.items():
        if ENABLED[layer]:
            continue
        for rel in paths:
            _remove(root / rel)
    _chain_migrations(root)
    print(
        "\nGenerated {{ cookiecutter.project_slug }}. Next: cd {{ cookiecutter.project_slug }} "
        "&& cp .env.example .env && make verify, then .claude/INIT.md."
    )


if __name__ == "__main__":
    main()

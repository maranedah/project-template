# project-template

Cookiecutter template for a hexagonal FastAPI + React project with docker compose,
GitHub Actions, Terraform on GCP and the Claude Code setup (rules, skills, docs tree).
It carries the reusable layers proven on TrazaCard (gestion-tarjetas-gift-card): mail,
sign-in, file storage, audit, explicit state machines, periodic tasks, integration
checks and local simulators of the external services.

## Generate a project

```bash
pipx install cookiecutter==2.7.1           # or: pip install cookiecutter==2.7.1
cookiecutter /home/mauro/projects/project-template
# non-interactive:
cookiecutter --no-input /home/mauro/projects/project-template \
  project_name="Gestión Municipal" backend_port=8110 frontend_port=3110 db_port=5542 \
  mail=smtp auth=password use_entra=yes use_storage=yes
```

Then follow the printed next step and the generated `.claude/INIT.md`. Locally every
external service has a stand-in in compose (Mailpit, MinIO, a fake OIDC provider for
Entra, Google and ClaveÚnica, a FirmaGob simulator), so `make verify` passes with no accounts.
`python -m app.verify_integrations` checks the real ones from the deployed environment.

## Options

| Option | Values | What it adds |
|---|---|---|
| `backend_port`, `frontend_port`, `db_port`, `mail_port`, `oidc_fake_port`, `storage_port`, `signature_port` | numbers | Host ports. Take the next free +10 per project so stacks run side by side. |
| `use_worker` | no, yes | Lease-queue worker on Postgres. |
| `mail` | smtp, graph, none | Outbound mail port + adapter; a local mail catcher in compose; redirect-all switch for dev. |
| `auth` | password, none | Users, password sign-in, sessions, roles and permissions as data. |
| `use_entra` | no, yes | Microsoft Entra ID sign-in (OIDC); a local fake IdP. Needs `auth=password`. |
| `use_google` | no, yes | Google sign-in (OIDC, verified e-mail, optional Workspace `hd` allow-list); a local fake. Needs `auth=password`. |
| `use_claveunica` | no, yes | ClaveÚnica sign-in (OIDC); a local fake. Needs `auth=password`. |
| `use_storage` | yes, no | File storage on the S3 API (MinIO locally, GCS through HMAC keys). |
| `use_firmagob` | no, yes | FirmaGob advanced signature connector and a local simulator. |

Which files belong to which option: `hooks/post_gen_project.py` (`LAYER_PATHS`).

## Work on the template

```bash
make bake        # generate the default project into .bake/
make test        # generate every option profile and run its lint + unit tests
```

Layout: `cookiecutter.json` (options), `hooks/` (validation and pruning),
`{{cookiecutter.project_slug}}/` (the project), `tests/` (bake tests). Template rules for
maintainers: [CLAUDE.md](CLAUDE.md).

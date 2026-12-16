# Access control (RBAC) & auth

Read this when: adding a protected endpoint, a role or a permission, changing sign-in
settings, or reviewing how a request is authorized.
{%- if cookiecutter.auth == "none" %}

This project was generated **without sign-in** (`auth=none`): every route is open. If it
ever holds personal or restricted data, regenerate with `auth=password` or put the whole
service behind an identity-aware proxy, and write the decision in
[../../01-project-definition/05-decision-log.md](../../01-project-definition/05-decision-log.md).

## Service to service

| | |
|---|---|
| Service → service | Cloud Run IAM invoker or a bearer token (`APP_TASKS_TOKEN` for `/tasks`) |
| CI → GCP | Workload Identity Federation ([01-secrets.md](01-secrets.md)) |
{%- else %}

## Model

Users, roles and permissions are **data**, not code. A permission is a `resource.action`
code (`app/domain/permissions.py`, class `P`); a role is a named set of codes an
administrator edits at runtime (`/api/roles`); a user's permissions are the union of their
roles. Migration 0004 seeds the catalog and three roles: `admin` (all), `editor`
(`items.view`, `items.create`), `viewer` (`items.view`). **Adding a permission** = a constant
in `P`, a row in a new migration, the roles that get it; `tests/auth/test_permissions.py`
keeps the catalog and the seed in sync.

| Role | Can | Cannot |
|---|---|---|
| admin | everything, including users, roles and the sign-in log | — |
| editor | view and create items | manage users or roles |
| viewer | view items | create or change anything |

Fill in the project's own roles here when you add them (least privilege: each role gets only
what its people need; every task's validation gate re-checks this).

## Enforcement points

- **Backend, the only authority:** `Depends(require_permission(P.X))` from
  `app/infrastructure/auth/deps.py` on the route. 401 `not_authenticated` without a valid
  session, 403 `permission_denied` without the permission. The example item routes use it
  (`routes.py`); reviewers check that **no new route skips it**.
- **Frontend:** `RequireAuth` shows the login page to anonymous visitors and `useAuth().can("x.y")`
  hides what the server would refuse. It is convenience, never protection.
- **Service → service:** Cloud Run IAM invoker or a bearer token (`APP_TASKS_TOKEN`).
  CI → GCP: Workload Identity Federation ([01-secrets.md](01-secrets.md)).

## Password accounts

- **Hashing:** Argon2 (`argon2-cffi`). Minimum 10 characters. The unknown-user path verifies
  against a dummy hash so timing does not reveal which e-mails exist.
- **Session:** a random 32-byte token in an **HttpOnly, SameSite=Lax** cookie (`session`,
  `Secure` when `APP_SESSION_COOKIE_SECURE=true`). Only its SHA-256 is stored (`sessions`).
  Lifetime `APP_SESSION_TTL_MINUTES` (default 480). Sign-out, disabling the user and any
  password change delete the user's sessions. A daily task prunes expired rows.
- **Lockout:** `APP_LOGIN_MAX_ATTEMPTS` (5) wrong passwords lock the account for
  `APP_LOGIN_LOCK_MINUTES` (15); it releases by itself and restarts the count, or an
  administrator unlocks it (`PATCH /api/users/{id}` with `unlock`). While locked even the right
  password is refused.
- **Sign-in log:** every attempt (success, wrong password, unknown user, locked, disabled,
  wrong method, rejected identity, sign-out, password set) is a row of `sign_in_events`
  (`GET /api/sign-ins`, permission `signins.view`). Security-relevant changes also go to the
  audit log with the real actor: sign-in, sign-out, lockout, password set, user and role changes.
- **No temporary passwords.** Reset and invitation use a **one-time set-password link**
  (`set_password_tokens`: 32 random bytes, only the SHA-256 stored, 60 min for a reset, 72 h
  for an invite). Issuing a new link invalidates the earlier unused ones; redeeming sets the
  password, marks the token used and deletes the user's sessions in one transaction. The
  request endpoint answers the same whether or not the address exists. Every request is a
  `reset_requested` row in `sign_in_events` (also when limited or unknown); the limit counts
  those rows (3 per address, 20 per IP, 15 min), so it holds across instances.
- **Delivery:** with the mail layer the link goes by mail and the outbox entry is `sensitive`
  (its body is replaced by a placeholder once sent). Without it, the administrator who invites
  a user gets `set_password_link` **once** in the API response; in `local` env it is also logged.
- **First administrator:** `make create-admin ADMIN_EMAIL=you@example.com` (prompts for the
  password; `ADMIN_PASSWORD=` skips the prompt). Re-running it resets that account's password.
- **Demo users:** `python -m app.seed` creates `demo.admin@…` and `demo.viewer@…` when
  `APP_ENV != prod`; the password is `APP_SEED_PASSWORD` or a random one printed once.

## Settings

| | |
|---|---|
| User auth | password accounts{% if cookiecutter.use_entra == "yes" %} + Microsoft Entra ID{% endif %}{% if cookiecutter.use_google == "yes" %} + Google{% endif %}{% if cookiecutter.use_claveunica == "yes" %} + ClaveÚnica{% endif %} |
| Session | HttpOnly cookie + server-side row, `APP_SESSION_TTL_MINUTES` |
| Env vars | `APP_SESSION_*`, `APP_LOGIN_*`, `APP_AUTH_STATE_SECRET` and the provider keys: [.env.example](../../../.env.example) |
| Service→service | Cloud Run IAM invoker / bearer token |
{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" or cookiecutter.use_google == "yes" %}

## External sign-in (OIDC)

Details and the real-tenant steps: [../01-project-organization/04-mail-and-sign-in.md](../01-project-organization/04-mail-and-sign-in.md).
Rules every provider follows:

- Authorization-code flow. A **signed HttpOnly cookie** binds `state`, `nonce` and the provider
  to the browser (10 min); the callback proceeds only if cookie, path provider and `state`
  agree. The `next` path is accepted only if it is a same-origin relative path.
- The `id_token` is verified (signature against the JWKS, issuer, audience, expiry, nonce).
- **Accounts are never created by signing in.** Entra and Google match an existing account by e-mail
  (Google only when `email_verified` is true), ClaveÚnica by RUN (check digit validated, never `sub`). The account's `auth_method` must be
  the provider's; otherwise the attempt is refused and logged.
- A provider is **off until its client id is set** (`APP_ENTRA_CLIENT_ID`,
  `APP_GOOGLE_CLIENT_ID`, `APP_CLAVEUNICA_CLIENT_ID`); `/api/auth/providers` tells the frontend which buttons to show.
{%- endif %}
{%- endif %}

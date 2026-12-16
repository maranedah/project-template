# Mail and Microsoft sign-in

Read this when: wiring outbound/inbound mail, Entra ID / Google sign-in, or the cloud e2e that
depends on them. Reference: TrazaCard `docs/INTEGRACIONES.md`, `scripts/provision/`.

## Outbound mail (layer `mail`: smtp | graph | none)

Code: `app/domain/mail.py` (`MailMessage`, `Mailer`, outbox types), `app/application/mail.py`
(`MailService`), `app/infrastructure/mail/` (adapters). `APP_MAIL_BACKEND=smtp|graph|memory`
picks the adapter at runtime ([.env.example](../../../.env.example) lists every key).

- **Send through the outbox.** A feature calls `MailService.enqueue(message)` (stored in
  `mail_outbox`, migration 0005); a periodic task calls `flush()`: claim with a lease,
  send, then `sent`, `failed` (retried after 1, 5, then 15 min) or `exhausted` after 4 attempts
  (`retry(id)` is the manual way back). Never send fire-and-forget after a commit: a relay
  hiccup then loses the mail silently, with no row to retry.
- **Local:** Mailpit in compose (`mailpit`, SMTP 1025 inside the network, UI and REST API on
  `APP_MAIL_PORT`). Nothing leaves the machine.
- **Cloud, SMTP:** Google Workspace relay (`smtp-relay.gmail.com:587`, STARTTLS + auth).
  Admin console > Gmail > Routing > SMTP relay: allowed senders "only my domains", require
  authentication and TLS. The account needs 2-step verification and an **app password**
  (spaces stripped); the From domain's SPF must include `_spf.google.com`.
  `scripts/provision/smtp.sh` writes `.env.smtp` and can load the secret into Secret
  Manager. A new or trial Microsoft 365 tenant can block outbound mail (`550 5.7.708`) for
  days; do not wait, use the relay. Rotation: [../08-security/01-secrets.md](../08-security/01-secrets.md).
- **Cloud, Graph (mail=graph):** `GraphMailer` posts `/users/{sender}/sendMail` with a
  client-credentials token (cached, refreshed on 401, `Retry-After` honoured on 429 so
  throttling does not drop mail). Attachments go inline up to 3 MB; above that it raises.
  Custom headers must start with `X-`.
- **Check it:** `make verify-integrations` runs `app/infrastructure/mail/check.py`
  (config, SMTP login or Graph token and roles); add `--send-to <address>` to send a real
  test message through the same path as the app.

## Graph mail, scoped to two mailboxes

Do not grant tenant-wide `Mail.Send` / `Mail.ReadWrite`: they reach every mailbox.
`scripts/provision/graph.sh` (+ `graph.ps1`) creates the app registration and uses
**Exchange RBAC for Applications**:

1. Shared mailboxes (`<alias>-noreply`, `<alias>-capture`) tagged `-CustomAttribute1 <alias>-app`.
2. `New-ServicePrincipal`, `New-ManagementScope -RecipientRestrictionFilter
   "CustomAttribute1 -eq '<alias>-app'"`, then `New-ManagementRoleAssignment -App <appId>
   -Role "Application Mail.Send"` and `"Application Mail.ReadWrite"` with that
   `-CustomResourceScope`. New tenants are "dehydrated": `Enable-OrganizationCustomization`
   once, and retry on "being upgraded" for hours.
3. Confirm with `Test-ServicePrincipalAuthorization` (`InScope`), then **delete** any
   tenant-wide Entra consent for the mail roles (the script does).

**Custom domain:** verify it in Entra with `supportedServices` including `Email`, wait for
it to appear as an Exchange accepted domain, then set it as the mailboxes' primary
address. **DKIM:** `New-DkimSigningConfig` prints a non-terminating warning ("couldn't be
found") and creates nothing while the domain is still propagating; guard it (try/catch,
re-read `Get-DkimSigningConfig` until both selector CNAME targets exist, then write the
DNS records and enable).

## Dev mail capture

`APP_MAIL_REDIRECT_TO` wraps the mailer (`redirect.py`): every message goes to one capture
mailbox, keeps the real recipients in `X-Original-To` / `X-Original-Cc` and a
` [para: <address>]` subject suffix. `frontend/e2e/mail.py` finds a test's message by that
suffix (each test uses a unique address) in Mailpit locally, or in the capture mailbox through
Graph in the cloud (`E2E_MAIL_READER=graph`, `E2E_MAIL_MAILBOX`). Both readers follow
pagination and delete what they consume. **Use the tenant's `*.onmicrosoft.com` address:** a
mailbox on a domain outside the tenant gives `ErrorInvalidUser`.

{%- if cookiecutter.use_entra == "yes" or cookiecutter.use_claveunica == "yes" or cookiecutter.use_google == "yes" %}
## External sign-in (OIDC)

Rules and the model: [../08-security/02-access.md](../08-security/02-access.md). Code:
`app/infrastructure/auth/` (`oidc.py` shared, `entra.py`, `google.py`, `claveunica.py`, `routes_oidc.py`).
Routes: `GET /api/auth/{provider}/start` and `/callback` (`provider` = `entra` | `google` | `claveunica`).
The redirect URI to register is `<APP_PUBLIC_BASE_URL>/api/auth/<provider>/callback`; it is
served through the frontend's `/api` proxy, so the session cookie is first-party.

**Local fake IdP.** Compose service `fake-oidc` (`fakes/fake-oidc/`, browser port
`APP_OIDC_FAKE_PORT`) emulates the enabled providers with real discovery, JWKS and RS256 id_tokens,
so the backend runs the production verification path. Uncomment the `fake:` lines of
[.env.example](../../../.env.example) and restart the backend. The fake's screens say they are
simulated and accept any password; its issuer is the in-network URL while the browser is sent
to `localhost:<port>` (`APP_CLAVEUNICA_PUBLIC_ISSUER`, or the discovery document for Entra).
`frontend/e2e/test_oidc.py` signs in through it and skips when the provider is off.
`make verify-integrations` runs `app/infrastructure/auth/check.py` (client config, discovery).
{%- if cookiecutter.use_entra == "yes" %}

**Entra ID.** App registration with the redirect URI above, a client secret, and
`APP_ENTRA_TENANT_ID` (the `tid` claim must match; with a `common`/`organizations` authority
it is mandatory). The e-mail comes from the first of `email`, `preferred_username`, `upn`; if
UPNs are not real addresses add the optional `email` claim in Token configuration. The
account must exist with method `entra`.

**Real Entra sign-in in e2e.** A dedicated test account (`*.onmicrosoft.com`, an app user with
method `entra`) with **security-defaults MFA**. Register its authenticator on the first run:
open the sign-in page, choose "different authenticator app", read the displayed secret key,
store it in a mode-600 git-ignored file, and answer later prompts with a TOTP computed with
the stdlib only (`hmac` + `base64.b32decode` + SHA-1 over `time // 30`). Handle the
interrupts that may follow (skip MFA registration, "stay signed in?"). Only `localhost` may
use `http` in a redirect URI.
{%- endif %}
{%- if cookiecutter.use_google == "yes" %}

**Google.** OAuth client of type "Web application" in the Google Cloud console (consent screen
"Internal" for a Workspace-only app), with the redirect URI above; set `APP_GOOGLE_CLIENT_ID`
and the secret (`google-client-secret` in Secret Manager). Discovery is read from
`APP_GOOGLE_ISSUER` (default `https://accounts.google.com`). The e-mail is the `email` claim
and **must have `email_verified: true`**, otherwise the sign-in is refused. To restrict sign-in
to Workspace organisations list their domains in `APP_GOOGLE_ALLOWED_DOMAINS` (comma
separated): the `hd` claim must match, so personal `@gmail.com` accounts are refused (one
domain also adds the `hd` hint to the account picker). The account must exist with method
`google`. No Google API is called on the user's behalf and no refresh token is requested.
Locally the fake IdP signs in any address; one whose local part starts with `unverified.`
returns `email_verified: false`.
{%- endif %}
{%- if cookiecutter.use_claveunica == "yes" %}

**ClaveÚnica.** Contract and credentials: [../../../.claude/skills/bases-tecnicas-build/references/integrations-chile.md](../../../.claude/skills/bases-tecnicas-build/references/integrations-chile.md).
In this app: the account is keyed by **RUN** (method `claveunica`), never auto-created;
`APP_CLAVEUNICA_ISSUER` is the server-side base, `..._PUBLIC_ISSUER` the browser one. The
ClaveÚnica session lasts 60 s, so **logout is mandatory**: sign-out returns
`logout_url` (the frontend navigates there) and every rejected or cancelled sign-in is
redirected through it first. The text button is a stand-in: **replace it with the official
button** (`ClaveUnicaButton.tsx`) before applying for certification.
{%- endif %}
{%- endif %}

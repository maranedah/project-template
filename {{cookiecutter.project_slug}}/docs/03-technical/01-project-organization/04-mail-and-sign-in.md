# Mail and Microsoft sign-in

Read this when: wiring outbound/inbound mail, Entra ID sign-in, or the cloud e2e that
depends on them. Reference: TrazaCard `docs/INTEGRACIONES.md`, `scripts/provision/`.

## Outbound mail (layer `mail`: smtp | graph | none)

Code: `app/domain/mail.py` (`MailMessage`, `Mailer`, outbox types), `app/application/mail.py`
(`MailService`), `app/infrastructure/mail/` (adapters). `APP_MAIL_BACKEND=smtp|graph|memory`
picks the adapter at runtime ([.env.example](../../../.env.example) lists every key).

- **Send through the outbox.** A feature calls `MailService.enqueue(message)` (stored in
  `mail_outbox`, migration 0005); a periodic task calls `flush()`: claim with a lease,
  send, then `sent`, `failed` (retried next flush) or `exhausted` after 3 attempts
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

## Real Entra sign-in in e2e

A dedicated test account (`*.onmicrosoft.com`, an app user with `entra_id` auth) with
**security-defaults MFA**. Its authenticator is registered by the script on first run:
open the sign-in page, choose "different authenticator app", read the displayed secret
key, store it in a mode-600 git-ignored file, and answer later prompts with a TOTP computed
with the stdlib only (`hmac` + `base64.b32decode` + SHA-1 over `time // 30`; see
`probar_ingreso_entra.py`). Handle the interrupts that may follow (skip MFA registration,
"stay signed in?"). The app's `/…/callback` URL must be a registered redirect URI; `http`
only for `localhost`.

# Mail and Microsoft sign-in

Read this when: wiring outbound/inbound mail, Entra ID sign-in, or the cloud e2e that
depends on them. Reference: TrazaCard `docs/INTEGRACIONES.md`, `scripts/provision/`.

## Outbound mail

- **A new or trial Microsoft 365 tenant can block outbound mail** (`550 5.7.708 traffic
  not accepted from this IP`) for days. Do not wait: use the **Google Workspace SMTP
  relay** (`smtp-relay.gmail.com:587`, STARTTLS + auth). In the Google admin console
  (Gmail > Routing > SMTP relay service): allowed senders "only my domains", require SMTP
  authentication and TLS. The authenticating account needs 2-step verification and an
  **app password** (spaces stripped). The From address must be a Workspace domain whose
  SPF includes `_spf.google.com`. Inbound can stay on Graph.
- Provider is one setting (`…_CORREO_PROVEEDOR=smtp|graph`); the retry states are the same.
  Rotating the app password: [../08-security/01-secrets.md](../08-security/01-secrets.md).

## Graph mail, scoped to two mailboxes

Do not grant tenant-wide `Mail.Send` / `Mail.ReadWrite`: they reach every mailbox.
Use **Exchange RBAC for Applications**, in PowerShell (`graph.ps1`):

1. Shared mailboxes (noreply, help desk) with `Set-Mailbox -CustomAttribute1 <app-tag>`.
2. `New-ServicePrincipal`, `New-ManagementScope -RecipientRestrictionFilter
   "CustomAttribute1 -eq '<app-tag>'"`, then `New-ManagementRoleAssignment -App <appId>
   -Role "Application Mail.Send"` and `"Application Mail.ReadWrite"` with that
   `-CustomResourceScope`. New tenants are "dehydrated": `Enable-OrganizationCustomization`
   once, and retry on "being upgraded" for hours.
3. Confirm with `Test-ServicePrincipalAuthorization` (`InScope`), then **delete** any
   tenant-wide Entra consent for the mail roles.

**Custom domain:** verify it in Entra with `supportedServices` including `Email`, wait for
it to appear as an Exchange accepted domain, then set it as the mailboxes' primary
address. **DKIM:** `New-DkimSigningConfig` prints a non-terminating warning ("couldn't be
found") and creates nothing while the domain is still propagating; guard it (try/catch,
re-read `Get-DkimSigningConfig` until both selector CNAME targets exist, then write the
DNS records and enable).

Inbound help desk: a worker job reads unread mail, dedupes by `internetMessageId` in a
table with explicit states (received → processed|rejected → archived), one run record each.

## Dev mail capture

A `mail_redirect_to` setting wraps the mail port: every outbound message goes to one
capture mailbox, keeps the real recipient in an `X-<App>-Original-To` header and a
`[para: <address>]` subject suffix. The cloud e2e reads that mailbox through Graph
(client credentials; the suite finds its message by the unique address in the suffix).
**Use the tenant's `*.onmicrosoft.com` address:** a mailbox on a domain outside the tenant
gives `ErrorInvalidUser`.

## Real Entra sign-in in e2e

A dedicated test account (`*.onmicrosoft.com`, an app user with `entra_id` auth) with
**security-defaults MFA**. Its authenticator is registered by the script on first run:
open the sign-in page, choose "different authenticator app", read the displayed secret
key, store it in a mode-600 git-ignored file, and answer later prompts with a TOTP computed
with the stdlib only (`hmac` + `base64.b32decode` + SHA-1 over `time // 30`; see
`probar_ingreso_entra.py`). Handle the interrupts that may follow (skip MFA registration,
"stay signed in?"). The app's `/…/callback` URL must be a registered redirect URI; `http`
only for `localhost`.

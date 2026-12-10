# Connectors

Read this when: adding or debugging an integration with an external API.

One section per connector. Env vars live in `.env.example` (link, don't restate).
Rate limits and quirks belong in [04-findings](../../04-findings/00-index.md) — link the
finding id here. Adapter code goes in `backend/app/infrastructure/<connector>/`.

## Fakes, switching and verifiers (apply to every connector)

Reference: TrazaCard `fakes/`, `scripts/provision/`, `services/verificar_integraciones.py`.

- **A fake copies the real contract exactly**: paths, auth (JWT/OTP rules, signing), error
  statuses and messages, response shapes, limits (e.g. lockout after 5 bad OTPs). The
  backend then has one code path; only the base URL changes. Test the fake itself
  (`make test-fakes`).
- **Name a fake after what it emulates.** TrazaCard's `fake-claveunica` actually emulates
  Microsoft Entra ID, and the route and service kept the old name; everyone was misled.
  Rename when the target changes.
- **Deploy a fake to dev when the cloud e2e needs it** (`fake-firmagob` for attended-OTP
  signing, internal ingress, one instance, shared token from bootstrap). The verifier job
  still checks the real sandbox, so the fake never hides a broken real integration.
- **Switch with one command:** `scripts/provision/usar.sh <integration> real|fake`. `real`
  reads git-ignored `.env.<integration>` (written by that integration's provisioning
  script, mode 600, secrets prompted with `read -s`, never echoed); `fake` takes the
  values from `.env.example`. It rewrites only that integration's keys in `.env`
  (`env_set.py`) and recreates the services that read them. Integrations that share a key
  (graph and smtp both set the mail provider) document which one wins.
- **A live verifier per integration**, `python -m <pkg>.services.verificar_integraciones
  [integration…]`, using the same adapters and settings as the API: prints OK / AVISO /
  FALLA / OMITIDA per integration, never a secret, exit 1 on any FALLA, writes nothing to
  the DB. `make verificar-integraciones`, and the same image runs as a Cloud Run job.
- Real credentials never go through chat; one pasted there is rotated at once
  ([../08-security/01-secrets.md](../08-security/01-secrets.md)).
- Mail and sign-in specifics: [04-mail-and-sign-in.md](04-mail-and-sign-in.md).

{%- if cookiecutter.mail != "none" %}
## Mail ({{ "SMTP relay" if cookiecutter.mail == "smtp" else "Microsoft Graph" }})

| | |
|---|---|
| Purpose | Outbound mail through the outbox (`MailService`); retries and status in `mail_outbox` |
| Auth | `APP_SMTP_USER` / `APP_SMTP_PASSWORD`{% if cookiecutter.mail == "graph" %}, or Graph client credentials `APP_GRAPH_*`{% endif %}; keys in `.env.example` |
| Docs | [04-mail-and-sign-in.md](04-mail-and-sign-in.md) |
| Limits | Workspace relay quotas apply{% if cookiecutter.mail == "graph" %}; Graph throttles with 429 (`Retry-After` honoured), ~3 MB inline attachments{% endif %} |
| Offline fallback | `InMemoryMailer` (`APP_MAIL_BACKEND=memory`); locally the Mailpit catcher |
| Update command | `make verify-integrations` (add `--send-to <address>` for a real message) |

{%- endif %}

## <!-- FILL: connector name (e.g. Gemini, BrightData, Mercado Público, GitHub) -->

| | |
|---|---|
| Purpose | <!-- FILL: what we use it for --> |
| Auth | <!-- FILL: key/OAuth/none + which env var in .env.example --> |
| Docs | <!-- FILL: official docs URL --> |
| Limits | <!-- FILL: rate/quota + link to finding if measured --> |
| Offline fallback | <!-- FILL: fixture/Null adapter used when offline --> |
| Update command | <!-- FILL: command that refreshes the offline backup/fixtures --> |

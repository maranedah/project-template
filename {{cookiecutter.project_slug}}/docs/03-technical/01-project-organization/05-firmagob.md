# FirmaGob: environments, credentials and who asks for them

Read this when: turning on FirmaGob signing, moving from the test environment to
production, or asking an institution for access. The connector entry (limits, code map) is
in [02-connectors.md](02-connectors.md); variables are in `.env.example`
(`APP_FIRMAGOB_*`). Reference: TrazaCard `docs/INTEGRACIONES.md` section 1.

## Three environments, one code path

| `APP_FIRMAGOB_ENVIRONMENT` | Base URL | Legal value | Credentials |
|---|---|---|---|
| `simulator` | `fake-firmagob` (compose, `http://localhost:{{ cookiecutter.signature_port }}/firma/v2`) | none | `fake-key`, `fake-firmagob-secret`, OTP `123456` |
| `test` | `https://api.firma.cert.digital.gob.cl/firma/v2` | none (signatures say "ambiente de pruebas") | published in the official guide, no paperwork |
| `production` | `https://api.firma.digital.gob.cl/firma/v2` | full | issued to the public body after registration |

Only the base URL, the credentials and `APP_FIRMAGOB_ENVIRONMENT` change. The adapter refuses
`production` with the development secret or with `APP_FIRMAGOB_TEST_RUN` set.

## Test environment (no paperwork)

The guide publishes `api_token_key`, the secret, the entity name, two test RUNs (attended
`11111111`, unattended `22222222`) and a QR with the OTP seed: scan it with Google
Authenticator or any TOTP app. Set them in `.env`, plus `APP_FIRMAGOB_TEST_RUN=11111111` so
the test RUN signs for any user. `make verify-integrations` then signs a generated PDF with
the unattended test RUN, a real round trip to the provider's certification environment.

## Production: the public body asks, not the vendor

Access belongs to the **public body** (organismo) that signs, never to the company that
builds the software: the credentials are issued to the institution's registered application
and its legal representative requests them.

1. The body does the registration procedure
   (<https://gobdigital.cerofilas.gob.cl/tramites/informativo/1627>). It receives the `api_token_key` and the application secret
   and registers its **purposes**: one for attended signing (the default `Propósito General`)
   and, if wanted, one unattended purpose for an institutional seal.
2. The body's Registration Authority operator enrolls each signer by RUN and enables the OTP
   app. A signer without a certificate for the purpose gets `signer_without_certificate`.
3. The vendor receives the secrets through the body's secret channel, stores them in Secret
   Manager (`APP_FIRMAGOB_API_TOKEN`, `APP_FIRMAGOB_SECRET`), and sets
   `APP_FIRMAGOB_ENTITY` to the exact registered entity name and the purpose names the body
   registered. Never paste them in chat or tickets ([secrets](../08-security/01-secrets.md)).
4. Verify: `python -m app.verify_integrations signature --run <RUN with an unattended
   certificate>`. Without `--run` the production check is skipped on purpose: a production
   signature is a legal act.

## What the contract demands

- JWT HS256 with `entity`, `run` (no dots, dash or check digit), `expiration` (**Chile local
  time**, whatever `APP_TIMEZONE` says; the adapter uses 5 minutes) and `purpose`.
- Attended: the holder's code in the `OTP` header. Unattended: no header.
- The adapter checks `checksum_original`, that the answer is a PDF, and its checksum.
- Error mapping: 412 or any OTP message is `otp_invalid`; 429 is `otp_blocked` (five wrong
  codes: the signer is blocked until a correct one); 404 with "certificado" is
  `signer_without_certificate`; other 4xx are `signature_config` (a configuration problem,
  not the signer's), 5xx is a connector error.
- Attended signing needs a person: it cannot be checked by a job. Try it by hand in the
  test environment with the QR's OTP before the first production signature.

## Simulator

`fakes/fake-firmagob/` copies the contract, including the five-wrong-OTP lockout, and marks
the PDF as simulated. Rule from [connectors](02-connectors.md): a fake copies the real
contract; do not add behaviours the real service lacks.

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

{% if cookiecutter.use_storage == "yes" -%}
## File storage (S3 API)

| | |
|---|---|
| Purpose | Private object store: uploaded documents, generated files, database backups |
| Auth | Access key + secret (`APP_STORAGE_ACCESS_KEY`, `APP_STORAGE_SECRET_KEY`) in `.env.example`; empty keys use the cloud's default credential chain |
| Docs | S3 API; GCS interoperability: <https://cloud.google.com/storage/docs/interoperability> |
| Limits | Presigned URLs live at most 7 days; one `put` carries `Content-MD5`; uploads over 8 MB go multipart |
| Offline fallback | `InMemoryFileStorage` in tests; MinIO in compose (`make up`) |
| Update command | `make verify-integrations` (`storage`: write, read, presign, delete a probe object) |

Code: port `app/domain/files.py`, adapter `app/infrastructure/storage/s3.py`. Keys are
`/`-separated; `content_key(namespace, data)` gives `<namespace>/<sha256>` so equal bytes are
stored once. Objects are never public: no ACL is ever sent, and browsers get presigned URLs
(`APP_STORAGE_PUBLIC_ENDPOINT` is the host that signs them when it differs from the
backend's, as in compose).

**Same adapter on three providers**, only `.env` changes:

| | `APP_STORAGE_ENDPOINT` | `APP_STORAGE_REGION` | Keys |
|---|---|---|---|
| MinIO (local) | `http://localhost:{{ cookiecutter.storage_port }}` | any | compose root user |
| GCS | `https://storage.googleapis.com` | `auto` | HMAC key of a service account |
| AWS S3 | empty | the bucket's region | IAM role (empty keys) |

GCS setup (bucket, service account, HMAC key):

```bash
gcloud storage buckets create gs://BUCKET --project=P --location={{ cookiecutter.gcp_region }} \
  --uniform-bucket-level-access --public-access-prevention
gcloud iam service-accounts create storage --project=P
for ROLE in roles/storage.objectUser roles/storage.legacyBucketReader; do
  gcloud storage buckets add-iam-policy-binding gs://BUCKET \
    --member=serviceAccount:storage@P.iam.gserviceaccount.com --role=$ROLE
done
gcloud storage hmac create storage@P.iam.gserviceaccount.com   # shows the secret once
```

Lessons (from TrazaCard `docs/INTEGRACIONES.md` section 5):

- **GCS rejects boto3's "flexible" checksums** (`x-amz-checksum-*`, `aws-chunked` bodies):
  with a custom endpoint the adapter sends them only when required, and relies on
  `Content-MD5` plus the object's own SHA-256.
- `storage.objectUser` alone is not enough for the verifier: it also needs
  `legacyBucketReader` to read bucket metadata.
- GCS always encrypts with Google-managed keys: do not send server-side-encryption headers
  (use the bucket's default CMEK key if the policy asks for one).
- Rotate the HMAC key by creating the new one, redeploying, then deactivating the old one
  (`gcloud storage hmac update ID --deactivate`).
- Backups: `python -m app.backup` ([backup-restore](../05-deployment/03-backup-restore.md)).

{% endif -%}
{% if cookiecutter.use_firmagob == "yes" -%}
## FirmaGob (advanced electronic signature)

| | |
|---|---|
| Purpose | Sign PDFs with the holder's advanced electronic signature (attended, with OTP) or an institutional seal (unattended) |
| Auth | `api_token_key` + HS256 secret (`APP_FIRMAGOB_API_TOKEN`, `APP_FIRMAGOB_SECRET`), a short-lived JWT per request |
| Docs | <https://wikiguias.digital.gob.cl/Manuales/integracion-api-firma> |
| Limits | 5 MB per request; FirmaGob keeps no copy of signed documents; 5 wrong OTPs block the signer (429) |
| Offline fallback | `fake-firmagob` in compose (attended OTP `123456`), `InMemoryPdfSigner` in tests |
| Update command | `make verify-integrations` (`signature`: signs a generated PDF unattended) |

Environments, credentials and who must request them:
[05-firmagob.md](05-firmagob.md). Code: port `app/domain/signature.py`, adapter
`app/infrastructure/signature/firmagob.py`, simulator `fakes/fake-firmagob/`. The simulator
copies the contract (paths, JWT rules, error statuses and messages), and
`backend/tests/signature/` runs the real adapter against the simulator's own code, so the two
cannot drift apart unnoticed.

{% endif -%}
## <!-- FILL: connector name (e.g. Gemini, BrightData, Mercado Público, GitHub) -->

| | |
|---|---|
| Purpose | <!-- FILL: what we use it for --> |
| Auth | <!-- FILL: key/OAuth/none + which env var in .env.example --> |
| Docs | <!-- FILL: official docs URL --> |
| Limits | <!-- FILL: rate/quota + link to finding if measured --> |
| Offline fallback | <!-- FILL: fixture/Null adapter used when offline --> |
| Update command | <!-- FILL: command that refreshes the offline backup/fixtures --> |

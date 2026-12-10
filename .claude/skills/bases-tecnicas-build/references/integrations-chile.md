# Chilean government integrations

Bases técnicas usually name the same external services. For each one the build delivers
four things, not just an adapter: a **faithful fake** (the demo, e2e and CI run on it), a
**live verifier** (OK / AVISO / FALLA / OMITIDA, no secrets printed, exit 1 on FALLA,
also runnable as a cloud job), a **switch** (`usar.sh <integration> real|fake`) and a
doc written from the **official source**, with the URL. Never write a contract from
memory: read the official guide, then copy it into the fake (paths, auth, errors, shapes,
limits). Name the fake after what it emulates. The generic pattern, switching and
verifier rules are in the template's `docs/03-technical/01-project-organization/02-connectors.md`;
Microsoft and Google mail, Entra and e2e specifics in `04-mail-and-sign-in.md` there.

| Integration | Fake | Real | Verifier |
|---|---|---|---|
| ClaveÚnica | same paths, `RolUnico` userinfo, 60 s session, logout, picker screen | `accounts.claveunica.gob.cl` OIDC | discovery + JWKS, client credentials accepted |
| FirmaGob attended | JWT + fixed OTP, lockout | API v2 `files/tickets` | no (needs a human OTP); tested by an approval |
| FirmaGob unattended | same fake, no OTP | API v2, sealed purpose | signs a test PDF |
| Outbound mail | MailHog | Graph `sendMail` or Google SMTP relay | sends a test message |
| Inbound mail | `POST` endpoint | Graph mailbox read by a worker job | opens the mailbox |
| Storage | MinIO locally, `moto` in CI | GCS (S3 interop, HMAC) or AWS S3 | write, read, delete, signed URL, unsigned denied |

## ClaveÚnica
Official guide: <https://wikiguias.digital.gob.cl/Manuales/Integraci%C3%B3n_Clave%C3%9Anica>
(also a PDF version; they differ on review times, so re-read the online one). Button
guide: <https://wikiguias.digital.gob.cl/Manuales/Bot%C3%B3nCU>. Official SDK:
<https://github.com/digital-gob-cl/cu-sdk>. Live discovery:
`https://accounts.claveunica.gob.cl/openid/.well-known/openid-configuration`.
- **Contract** (host `accounts.claveunica.gob.cl`, trailing slashes as in the manual):
  `GET /openid/authorize/` (`response_type=code`, `scope=openid run name`, `state` of 30+
  characters); `POST /openid/token/` form-encoded with `client_id`, `client_secret`,
  `redirect_uri`, `grant_type`, `code`, `state` (code: 32 characters, 5 minutes, single
  use); `POST /openid/userinfo/` with Bearer, answering
  `{sub, RolUnico:{numero (int), DV (str), tipo:"RUN"}, name:{nombres[], apellidos[]}}`.
  Key users on the RUN (validate the check digit), never on `sub`.
- **Logout is mandatory:** the ClaveÚnica session lasts 60 s, and the app must send the
  browser through `GET /api/v1/accounts/app/logout?redirect=<registered URI>` on its own
  sign-out **and** when the RUN has no account. Certification checks it.
- **Never auto-create users;** match an active account whose method is ClaveÚnica, and
  record every attempt, rejections included.
- **Credentials:** a staff member of the public body files "Solicitud Credenciales de
  Integración a ClaveÚnica" on CeroFilas (<https://gobdigital.cerofilas.gob.cl/>), with
  the organisation's own URL even for a hosted service. It registers three redirect URIs
  (no localhost, no query string, production on `.gob.cl`) and logout hosts by name.
  Approval gives sandbox, QA and production credentials on the **same endpoints**; sandbox
  and QA accept only the test RUNs 44.444.444-4, 55.555.555-5, 88.888.888-8 and
  99.999.999-9 (password `testing`). Production stays blocked until certified.
- **Button:** the official HTML/CSS, unmodified (`#0F69C4`); the brand is registered.
  Build with a text button and swap in the official one before applying for certification.
- **Undocumented, so handle defensively:** nonce (send it, check it only if it returns),
  whether to validate the id_token (on by default, a setting to turn it off), PKCE,
  cancel and error responses, whether a query string survives the logout redirect.
- **Fake:** the paths, parameters, userinfo shape, logout and 60 s session above, OAuth
  style errors, and a screen to type or pick a RUN. Keep it separate from any Entra fake.
- **Verifier:** discovery and JWKS reachable, client credentials accepted.
- Reference implementation: TrazaCard `docs/INTEGRACIONES.md` § ClaveÚnica.

## FirmaGob
Official guide: <https://wikiguias.digital.gob.cl/Manuales/integracion-api-firma>;
registration: <https://gobdigital.cerofilas.gob.cl/tramites/informativo/1627>.
- **Attended:** the signer types the OTP of their FirmaGob app in the approval dialog;
  the system signs a generated PDF (a "constancia" with the SHA-256 of what is approved).
  An invalid or expired OTP means the approval is not recorded.
- **Unattended:** institutional seal, no OTP, a separate registered purpose.
- Contract the fake copies: JWT HS256 (`entity`, `run` without dots/DV, `expiration` in
  Chile time, `purpose`), PDF in base64 with `checksum`, 5 MB limit, 412 invalid OTP, 429
  after 5 wrong OTPs, 404 signer without certificate. Check `checksum_original` and that
  the answer is a PDF. The published test credentials work only against the test
  environment; its signatures have no legal value and are labelled so.
- Cloud e2e of attended signing needs the fake **deployed to dev**; the verifier job
  keeps checking the real test environment.

## Mail
- Outbound: one provider setting; Graph with application permissions scoped to two
  mailboxes (Exchange RBAC for Applications), or the Google Workspace SMTP relay when a
  new Microsoft 365 tenant blocks outbound mail (5.7.708). Attachments above the provider
  limit (~4 MB for Graph) become signed links.
- Dev/staging: a redirect-all setting with the original recipient kept in a header and
  the subject; the e2e reads that capture mailbox.
- Inbound (help desk): a worker job with persisted state per message, deduplicated by
  `internetMessageId`.

## Storage
S3 API (boto3, SigV4) so one adapter serves MinIO, GCS and AWS. Private objects only,
`Content-MD5` per upload, signed URLs for downloads (max 7 days), a separate backups
bucket with versioning. Do not send flexible checksums to GCS. Deliver the IAM policy
(minimum actions; AWS needs `s3:ListBucket` or a missing object answers 403) in the docs.

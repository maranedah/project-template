# File storage: providers, GCS setup and lessons

Read this when: pointing storage at GCS or AWS S3, rotating its keys, or debugging an upload.
The connector entry is in [02-connectors.md](02-connectors.md); variables are in
`.env.example` (`APP_STORAGE_*`). Reference: TrazaCard `docs/INTEGRACIONES.md` section 5.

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
- Backups use the same bucket and keys: [backup-restore](../05-deployment/03-backup-restore.md).

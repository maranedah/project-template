# Backup, restore & offline mode

Read this when: setting up backups, restoring after data loss, or refreshing offline data.

## Database

```bash
# Backup (run before risky migrations; scheduled daily in prod)
docker compose exec db pg_dump -U app app | gzip > var/backup-$(date +%F).sql.gz
# gsutil cp var/backup-*.sql.gz gs://<bucket>/db-backups/   # prod: push to GCS
# Restore
gunzip -c var/backup-YYYY-MM-DD.sql.gz | docker compose exec -T db psql -U app app
```

{% if cookiecutter.use_storage == "yes" -%}
**Backup to the storage bucket.** `python -m app.backup` (compose:
`docker compose exec backend python -m app.backup`) runs `pg_dump` (custom format) and stores
`<APP_BACKUP_PREFIX>/<UTC timestamp>.dump` in the file-storage bucket. The backend image
carries the PGDG client of the same major version as the `db` image: a dump from a newer
`pg_dump` does not restore on an older server, so bump both together. It also runs daily as the periodic task `database_backup`
(`POST /tasks/periodic/1d`, or the local scheduler). Keep a **separate bucket
with versioning** for backups in production (set `APP_BACKUP_PREFIX`, or point a second
deployment at it), and let a lifecycle rule do the retention: the app never deletes backups.
Restore: download the object (`FileStorage.get_to_file` or `gcloud storage cp`), then
`pg_restore --clean --if-exists --no-owner -d <db> file.dump`.

{% endif -%}
**Run `ANALYZE` after every `pg_restore`/`psql` restore**: a restored database has no
planner statistics, and queries that took milliseconds can take seconds until it runs
(`docker compose exec db psql -U app app -c ANALYZE`). Dump/restore with the
`postgres:<major>` image matching the server, not the runner's newer client.

**Cloud dev DB is disposable**: the Postgres VM keeps data on its boot disk and is not
backed up. Recreating it empties it; redeploy with the `seed` flag. For prod data use
Cloud SQL, or a persistent disk plus scheduled dumps to the file bucket.

**Restore drill**: after the first real backup, restore it into a scratch DB once and
record the result in [04-findings](../../04-findings/00-index.md). An untested backup
is not a backup.

## Offline mode (data-science rule)

- Offline is the default: tests and dev run from committed fixtures/local data.
- **First online connection creates the backup** — the initial fetch writes the
  offline dataset that everything else uses.
- Every connector documents its offline-update command in
  [01-project-organization/02-connectors.md](../01-project-organization/02-connectors.md):
  <!-- FILL: e.g. `make refresh-data` → re-fetches, validates, replaces fixtures -->

## RPO / RTO

<!-- FILL: how much data loss is acceptable (RPO) and how fast restore must be (RTO);
pick the backup schedule from that. -->

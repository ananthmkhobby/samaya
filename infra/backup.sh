#!/usr/bin/env bash
# Daily encrypted logical backup of PostgreSQL (pg_dump custom format) + integrity manifest, copied OFF the instance.
# Run from cron as the deploy user. Never commit secrets: credentials come from the environment / .env (mode 600).
#
# Required env:  PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE      (or run via `docker compose exec db` – see RUNBOOK)
#                BACKUP_AGE_RECIPIENT   age public key (https://age-encryption.org); private key stays OFF the server
# Optional env:  BACKUP_BUCKET (s3://bucket/prefix, private, versioned, separate IAM user with PutObject only)
#                BACKUP_DIR (default /var/backups/samaya), RETENTION_LOCAL_DAYS (default 7), MANIFEST_CMD
set -euo pipefail
umask 077
: "${BACKUP_AGE_RECIPIENT:?BACKUP_AGE_RECIPIENT is required: backups must be encrypted before they leave the host}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/samaya}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BACKUP_DIR"
DUMP="$BACKUP_DIR/samaya-$STAMP.dump.age"
MANIFEST="$BACKUP_DIR/samaya-$STAMP.manifest.json"

# 1) integrity manifest (row counts, audit-chain check) taken just before the dump
${MANIFEST_CMD:-python manage.py backup_manifest} > "$MANIFEST"
# 2) dump -> encrypt in a pipe: plaintext never touches disk
pg_dump --format=custom --no-owner --no-privileges | age -r "$BACKUP_AGE_RECIPIENT" -o "$DUMP"
test -s "$DUMP" || { echo "backup is empty" >&2; exit 1; }
sha256sum "$DUMP" > "$DUMP.sha256" 2>/dev/null || shasum -a 256 "$DUMP" > "$DUMP.sha256"
# 3) off-instance copy (separate credentials; bucket versioning + 30-day lifecycle rule enforce retention)
if [[ -n "${BACKUP_BUCKET:-}" ]]; then
  aws s3 cp "$DUMP" "$BACKUP_BUCKET/" --sse AES256 --only-show-errors
  aws s3 cp "$MANIFEST" "$BACKUP_BUCKET/" --sse AES256 --only-show-errors
  aws s3 cp "$DUMP.sha256" "$BACKUP_BUCKET/" --sse AES256 --only-show-errors
else
  echo "WARNING: BACKUP_BUCKET not set; backup exists only on this instance (NOT a valid backup)." >&2
fi
# 4) prune local copies
find "$BACKUP_DIR" -name 'samaya-*' -mtime +"${RETENTION_LOCAL_DAYS:-7}" -delete
echo "backup ok: $DUMP"
# Alert on failure: cron MAILTO or a dead-man's-switch ping (e.g. healthchecks) after success:  curl -fsS "$HEALTHCHECK_URL" || true

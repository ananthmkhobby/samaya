#!/usr/bin/env bash
# Runs backup.sh against the compose database, with the Django manifest command run in the api image.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
DC=(docker compose -p samaya -f compose.yml -f compose.prod.yml)
export BACKUP_DIR="${BACKUP_DIR:-/var/backups/samaya}"
umask 077; mkdir -p "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
: "${BACKUP_AGE_RECIPIENT:?BACKUP_AGE_RECIPIENT is required}"
"${DC[@]}" run --rm -T api python manage.py backup_manifest > "$BACKUP_DIR/samaya-$STAMP.manifest.json"
"${DC[@]}" exec -T db pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner --no-privileges \
  | age -r "$BACKUP_AGE_RECIPIENT" -o "$BACKUP_DIR/samaya-$STAMP.dump.age"
test -s "$BACKUP_DIR/samaya-$STAMP.dump.age"
if [[ -n "${BACKUP_BUCKET:-}" ]]; then
  aws s3 cp "$BACKUP_DIR/samaya-$STAMP.dump.age" "$BACKUP_BUCKET/" --sse AES256 --only-show-errors
  aws s3 cp "$BACKUP_DIR/samaya-$STAMP.manifest.json" "$BACKUP_BUCKET/" --sse AES256 --only-show-errors
else
  echo "ERROR: BACKUP_BUCKET must be set for deployment backups (off-instance copy)"; exit 1
fi
echo "backup ok: samaya-$STAMP"

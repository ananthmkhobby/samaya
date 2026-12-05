#!/usr/bin/env bash
# Restore a backup into a THROWAWAY database and prove it matches the manifest taken at backup time (T18).
# Never restores over the live database. Run quarterly and before launch.
#
# Usage: restore_drill.sh <dump-file> <manifest.json>
#   dump-file ends in .age  -> needs AGE_IDENTITY_FILE (private key, kept off the server, copied only for the drill)
#   dump-file ends in .dump -> plain custom-format dump (LOCAL TESTING ONLY; refused unless ALLOW_PLAIN_DUMP=1)
# Env: PGHOST PGPORT PGUSER PGPASSWORD  and the Django env (DJANGO_SECRET_KEY, POSTGRES_* pointing at the drill DB is set here)
set -euo pipefail
DUMP="${1:?dump file}"; MANIFEST="${2:?manifest json}"
DRILL_DB="samaya_drill_$(date +%s)"
trap 'dropdb --if-exists "$DRILL_DB" >/dev/null 2>&1 || true' EXIT
case "$DUMP" in
  *.age) : "${AGE_IDENTITY_FILE:?AGE_IDENTITY_FILE required for encrypted dumps}"; READER=(age -d -i "$AGE_IDENTITY_FILE" "$DUMP") ;;
  *.dump) [[ "${ALLOW_PLAIN_DUMP:-0}" == 1 ]] || { echo "plain dump refused (set ALLOW_PLAIN_DUMP=1 for local testing)"; exit 2; }; READER=(cat "$DUMP") ;;
  *) echo "unknown dump type"; exit 2 ;;
esac
createdb "$DRILL_DB"
"${READER[@]}" | pg_restore --no-owner --no-privileges --dbname="$DRILL_DB" --exit-on-error
# Compare the restored data with the manifest (row counts, audit hash chain, approved sheets keep their approved snapshot)
POSTGRES_DB="$DRILL_DB" DB_HOST="${PGHOST:-localhost}" DB_PORT="${PGPORT:-5432}" ${VERIFY_CMD:-python manage.py verify_restore} --manifest "$MANIFEST"
echo "RESTORE DRILL PASSED ($DRILL_DB dropped on exit)"

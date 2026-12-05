#!/usr/bin/env bash
# Pilot deployment on the Lightsail host. Idempotent, stops on the first error, and takes a verified backup BEFORE migrating
# an existing database (a brand-new empty database is detected and does not need one). Never runs `down -v`.
# Run as the deploy user from the checkout directory (e.g. /opt/samaya):
#   ./infra/deploy.sh                      # RELEASE_TAG defaults to the git short SHA (or a timestamp without git)
set -euo pipefail
cd "$(dirname "$0")/.."
RELEASE_TAG="${RELEASE_TAG:-$(git rev-parse --short HEAD 2>/dev/null || date -u +%Y%m%d%H%M%S)}"
[[ "$RELEASE_TAG" != "latest" ]] || { echo "refusing 'latest'"; exit 1; }
export RELEASE_TAG
DC=(docker compose -p samaya -f compose.yml -f compose.prod.yml)

[[ -f .env ]] || { echo ".env missing - run ./infra/make_env.sh <domain> <from-email>"; exit 1; }
[[ "$(stat -c '%a' .env 2>/dev/null || stat -f '%Lp' .env)" == "600" ]] || { echo ".env must be mode 600"; exit 1; }
grep -qE '^DJANGO_SECRET_KEY=.{50,}' .env || { echo "DJANGO_SECRET_KEY missing/short"; exit 1; }
if grep -vE '^\s*#' .env | grep -qiE 'change-me|REPLACE_ME|example\.com'; then echo ".env still has placeholder values"; exit 1; fi
set -a; . ./.env; set +a
APP_URL="${APP_URL:-$APP_BASE_URL}"

"${DC[@]}" config -q
echo "building images ($RELEASE_TAG) - first build takes several minutes"
"${DC[@]}" build
"${DC[@]}" up -d db redis
echo "waiting for database health..."; for i in $(seq 1 40); do "${DC[@]}" ps db | grep -q healthy && break; sleep 2; done
"${DC[@]}" ps db | grep -q healthy || { echo "db not healthy"; exit 1; }

HAS_DATA="$("${DC[@]}" exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "select to_regclass('public.organisation_organisation') is not null")"
if [[ "$HAS_DATA" == "t" ]]; then
  echo "existing database found: pre-migration backup (must succeed)"
  ./infra/backup_in_compose.sh
else
  echo "fresh database: no pre-migration backup needed"
fi
"${DC[@]}" run --rm api python manage.py migrate --noinput
"${DC[@]}" up -d
echo "$RELEASE_TAG" > .release_tag
echo "waiting for the app to answer..."; for i in $(seq 1 40); do curl -fsS -o /dev/null "$APP_URL/health/ready" && break; sleep 3; done
./infra/smoke.sh "$APP_URL"
echo "deployed $RELEASE_TAG"
if [[ "$HAS_DATA" != "t" ]]; then echo "NEXT: ./infra/bootstrap_admin.sh \"<Org name>\" <CODE> \"<Admin name>\" <admin@email>"; fi

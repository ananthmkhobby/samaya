#!/usr/bin/env bash
# Create the first organisation and administrator on a FRESH production database. The admin receives an invitation email
# (and the link is printed here) to set their own password. Usage:
#   ./infra/bootstrap_admin.sh "Acme Pvt Ltd" ACME "Asha Admin" asha@acme.com [Asia/Kolkata]
set -euo pipefail
cd "$(dirname "$0")/.."
: "${RELEASE_TAG:=$(cat .release_tag 2>/dev/null || true)}"; : "${RELEASE_TAG:?run deploy.sh first (it records .release_tag)}"; export RELEASE_TAG
ORG="${1:?org name}"; CODE="${2:?org code}"; NAME="${3:?admin name}"; EMAIL="${4:?admin email}"; TZ_="${5:-Asia/Kolkata}"
docker compose -p samaya -f compose.yml -f compose.prod.yml run --rm api python manage.py bootstrap_org \
  --org-name "$ORG" --org-code "$CODE" --admin-name "$NAME" --admin-email "$EMAIL" --timezone "$TZ_"

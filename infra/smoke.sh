#!/usr/bin/env bash
# Post-deploy smoke tests: HTTPS, readiness, security headers, admin not public, API requires auth.
set -euo pipefail
URL="${1:?base url}"
fail() { echo "SMOKE FAIL: $1"; exit 1; }
code() { curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$@"; }
[[ "$(code "$URL/health/live")" == 200 ]] || fail "live"
[[ "$(code "$URL/health/ready")" == 200 ]] || fail "ready (DB or migrations)"
[[ "$(code "$URL/api/v1/employees/")" == 401 ]] || fail "API must answer 401 without a session"
[[ "$(code "$URL/")" == 200 ]] || fail "SPA index not served"
[[ "$(code "$URL/login")" == 200 ]] || fail "SPA deep link /login must fall back to index.html"
[[ "$(code "$URL/manage/employees")" == 200 ]] || fail "SPA route /manage/* must reach the SPA, not Django admin"
H="$(curl -sI --max-time 10 "$URL/")"
for h in strict-transport-security x-content-type-options content-security-policy; do echo "$H" | grep -qi "^$h" || fail "missing header $h"; done
[[ "$(code "$URL/admin/")" == 403 ]] || fail "/admin must be IP-restricted (expected 403 from outside the allowlist)"
[[ "$(code -I "http://${URL#https://}/health/live")" =~ ^30[18]$ ]] || echo "warn: http->https redirect not confirmed"
echo "smoke ok"

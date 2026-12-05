#!/usr/bin/env bash
# Generate a production .env with fresh random secrets. Usage:  ./infra/make_env.sh samaya.example.com you@example.com [admin-cidr]
# The only things you still fill in by hand afterwards: SMTP credentials (EMAIL_HOST_USER/PASSWORD).
set -euo pipefail
cd "$(dirname "$0")/.."
DOMAIN="${1:?usage: make_env.sh <domain> <from-email-domain-or-address> [admin-cidr]}"; FROM="${2:?from address}"; CIDR="${3:-127.0.0.1/32}"
[[ ! -e .env ]] || { echo ".env already exists; move it away first (refusing to overwrite secrets)"; exit 1; }
[[ "$FROM" == *@* ]] || FROM="no-reply@$FROM"
umask 077
sed -e "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=$(openssl rand -hex 40)|" \
    -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 24)|" \
    -e "s|^DJANGO_ALLOWED_HOSTS=.*|DJANGO_ALLOWED_HOSTS=$DOMAIN|" \
    -e "s|^CSRF_TRUSTED_ORIGINS=.*|CSRF_TRUSTED_ORIGINS=https://$DOMAIN|" \
    -e "s|^APP_DOMAIN=.*|APP_DOMAIN=$DOMAIN|" \
    -e "s|^APP_BASE_URL=.*|APP_BASE_URL=https://$DOMAIN|" \
    -e "s|^ADMIN_ALLOW_CIDR=.*|ADMIN_ALLOW_CIDR=$CIDR|" \
    -e "s|^DEFAULT_FROM_EMAIL=.*|DEFAULT_FROM_EMAIL=\"Samaya <$FROM>\"|" \
    .env.example > .env
chmod 600 .env
echo "Wrote .env (mode 600). Next: set EMAIL_HOST_USER / EMAIL_HOST_PASSWORD in .env, then run ./infra/deploy.sh"

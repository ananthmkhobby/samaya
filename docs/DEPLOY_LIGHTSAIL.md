# Deploying Samaya to AWS Lightsail (Docker)

Everything below is scripted; the commands are the whole procedure. **Status: nothing here has been run on a real Lightsail
host** (the Docker daemon on the dev laptop was unresponsive, so images, Caddy and TLS were never built or started — only
`docker compose config -q` was validated). Do the first deployment on a throwaway instance and run `infra/smoke.sh`.

## 1. What runs where
| Layer | Container | Notes |
|---|---|---|
| Proxy + SPA | `proxy` (Caddy 2, built React bundle baked in) | Automatic TLS, security headers/CSP, `/api` and `/admin` → api, `/admin/` restricted by `ADMIN_ALLOW_CIDR` |
| Backend | `api` (gunicorn, Django 5.2) | Admin static files via WhiteNoise (collected at image build) |
| Async | `worker`, `beat` (Celery) | Reminders, outbox email, leave sheets, retention purge |
| Data | `db` (PostgreSQL), `redis` | Redis is a disposable broker; no ports published for either |

Sizing: **2 GB RAM / 2 vCPU / 60 GB** minimum (Lightsail "$12" plan or larger). Image build needs the 2 GB swap the setup script adds.

## 2. Create the instance (AWS console, once)
1. Lightsail → Create instance → Linux, **Ubuntu 24.04 LTS**, ≥ 2 GB plan, add your SSH key.
2. Networking → **attach a static IP**.
3. Networking → IPv4 firewall: allow **80, 443** from anywhere; **22 only from your IP**. (Docker bypasses `ufw`; this firewall is the real control.)
4. DNS: create an `A` record for your domain → static IP. No domain? Use `<ip-with-dashes>.nip.io` (e.g. `3-110-1-2.nip.io`) — Caddy gets a real certificate for it.
5. Optional but recommended: an S3 bucket (private, versioned, SSE) and an IAM user with `PutObject` only, for off-instance backups; `age-keygen` on your laptop (keep the private key off the server).

## 3. Prepare the host (once)
```bash
scp infra/lightsail_setup.sh ubuntu@<static-ip>:~ && ssh ubuntu@<static-ip> 'sudo bash lightsail_setup.sh'
```
Installs Docker, creates the `deploy` user and `/opt/samaya`, swap, log rotation, fail2ban, unattended upgrades, ufw.

## 4. Ship the code
```bash
rsync -az --exclude node_modules --exclude .git --exclude 'frontend/dist' --exclude .env ./ deploy@<static-ip>:/opt/samaya/
ssh deploy@<static-ip>
cd /opt/samaya
```
(Or `git clone` your repository into `/opt/samaya`.)

## 5. Configure and deploy
```bash
./infra/make_env.sh <domain> <from-address> <your-office-cidr>   # writes .env (600) with fresh random secrets
nano .env                                                         # set EMAIL_HOST / EMAIL_HOST_USER / EMAIL_HOST_PASSWORD (e.g. SES SMTP),
                                                                  # EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend,
                                                                  # BACKUP_AGE_RECIPIENT, BACKUP_BUCKET
./infra/deploy.sh                                                 # build, migrate, start, smoke test
./infra/bootstrap_admin.sh "Your Org" ORG "Admin Name" admin@yourco.com
```
`bootstrap_admin.sh` prints (and emails) an invitation link; the admin sets their own password at `/set-password`.
Then sign in at `https://<domain>/`, and invite employees from **Administration → People**.

`deploy.sh` refuses: missing/loose `.env`, placeholder secrets, `latest` tag. It takes an encrypted off-instance backup before
migrating an existing database, never runs `down -v`, and records the release in `.release_tag`.

**Never run `seed_demo` on this host** (it refuses when `DJANGO_DEBUG` is off or the settings module is `prod`). Demo logins exist only locally — see `docs/TEST_LOGINS.md`.

## 6. Backups
```bash
( crontab -l 2>/dev/null; echo '15 2 * * * cd /opt/samaya && ./infra/backup_in_compose.sh >> /var/log/samaya-backup.log 2>&1' ) | crontab -
./infra/backup_in_compose.sh        # run once now; confirm the object lands in S3
```
Rehearse `infra/restore_drill.sh` before go-live (details in `docs/RUNBOOK.md`).

## 7. Upgrades and rollback
* Upgrade: `rsync` new code → `./infra/deploy.sh` (new tag per run; backup + migrate are automatic).
* Rollback: `RELEASE_TAG=<previous> ./infra/deploy.sh` for code; migrations are forward-only, so restore from backup if a migration must be undone.
* Logs: `docker compose -p samaya -f compose.yml -f compose.prod.yml logs -f api` (JSON, with request ids).

## 8. Readiness checklist
| Area | Ready? | What to do / known gap |
|---|---|---|
| Frontend | Built & tested locally | Bundle is built inside the proxy image; CSP verified locally with an enforcing server |
| Backend | Yes | 153 tests pass; prod settings enforce HTTPS-only cookies, HSTS, secure proxy header |
| Database | Yes | Migrations clean on empty DB; append-only audit triggers; backup/restore drilled locally |
| Auth | Yes | Invite/reset/lockout/session timeouts. **MFA/SSO not built** — recommend before finance/admin use at scale |
| Email | Needs you | Real SMTP credentials; without them invites only print to the container log |
| TLS/proxy | Unverified | First run on a real host; port 80 must be reachable for the certificate |
| Celery worker/beat | Unverified | Check `docker compose ps`; heartbeat task logs every minute |
| Hosted AI | Optional | `AI_PROVIDER=mock` by default; set `AI_PROVIDER=anthropic` + `AI_API_KEY` to enable |
| Postgres RLS | Not built | Scope enforced in the application (tested by the RBAC matrix) |
| Capacity | Local only | Re-run load test on the instance (RUNBOOK §0) |

## 9. First-hour verification on the new host
1. `./infra/smoke.sh https://<domain>` passes.
2. `https://<domain>/` loads, admin invite link sets a password, login works, logout works.
3. From outside: only 80/443 answer (`nmap <ip>`), `/admin/` returns 403 from a non-allowed IP.
4. Invite a test employee, confirm the email arrives, submit/approve one timesheet.
5. Run a backup and a restore drill.

---

# 10. Host that ALREADY runs an application, with a Cloudflare subdomain (use this instead of sections 2–5)

Principle: do not touch the existing app. Samaya runs as its own compose project (`samaya`, own network and volumes) and listens
**only on 127.0.0.1:8080**; the existing proxy (or Cloudflare Tunnel) routes one subdomain to it. Nothing else changes.

### Step 0 — Safety net and inventory (15 min)
1. Lightsail console → instance → **Snapshots → create snapshot** (note the name).
2. `scp infra/inventory.sh ubuntu@<ip>:~ && ssh ubuntu@<ip> bash inventory.sh` — record: free RAM, free disk, who owns 80/443 (nginx / Caddy / Traefik / Apache / a container), Docker present?
3. Go/no-go: **≥ 2 GB RAM free after the existing app, ≥ 10 GB free disk** (Samaya's containers are capped at about 2.7 GB in total; the image build needs extra, so build off-peak). If short, resize the instance first (Lightsail lets you upgrade a snapshot to a bigger plan).
4. `ss -ltn | grep 8080` — if 8080 is taken, pick another port (`SAMAYA_PORT=8081`).

### Step 1 — Cloudflare DNS (subdomain)
Cloudflare dashboard → your domain → DNS → **Add record**: Type `A`, Name `samaya` (→ `samaya.yourdomain.com`), IPv4 = the Lightsail **static IP** (same as the existing app's record), Proxy status **Proxied (orange cloud)**.
SSL/TLS → Overview: mode must be **Full (strict)** (the existing site probably already uses it). If your existing proxy has no valid/Origin certificate for the subdomain, see Step 5.

### Step 2 — Prepare the host (only if Docker is missing)
If `docker compose version` already works, skip. Otherwise run `lightsail_setup.sh` **after reading it**: it installs Docker, ufw, fail2ban, swap and creates the `deploy` user. It does not stop anything, but `ufw --force enable` could change firewall behaviour — if the host has its own firewall rules, install Docker manually instead.

### Step 3 — Ship the code and configure
```bash
ssh deploy@<ip>        # or your existing admin user (must be in the docker group)
git clone https://github.com/ananthmkhobby/samaya.git /opt/samaya && cd /opt/samaya && git checkout prod   # use 'test' for UAT
SHARED_PROXY=1 ./infra/make_env.sh samaya.yourdomain.com no-reply@yourdomain.com <your-office-ip>/32
nano .env      # SMTP settings, BACKUP_AGE_RECIPIENT, BACKUP_BUCKET; check the last 3 lines: PROXY_HTTP / PROXY_HTTPS / SITE_ADDRESS
```
`ADMIN_ALLOW_CIDR` is matched against the *real* client IP (taken from Cloudflare's `CF-Connecting-IP`), so give your office/VPN public IP.

### Step 4 — Deploy Samaya on loopback
```bash
./infra/deploy.sh          # builds, migrates, starts, checks http://127.0.0.1:8080 with the Host header
./infra/bootstrap_admin.sh "Your Org" ORG "Admin Name" admin@yourdomain.com
curl -i -H "Host: samaya.yourdomain.com" http://127.0.0.1:8080/health/ready     # expect 200
```
At this point the existing app is unaffected and Samaya is not yet public.

### Step 5 — Route the subdomain from the existing proxy
Pick the block matching what `inventory.sh` found. **Back up the proxy config first, test it, then reload (never restart).**

*nginx* — new file `/etc/nginx/sites-available/samaya.conf`, symlink into `sites-enabled`, then `sudo nginx -t && sudo systemctl reload nginx`:
```nginx
server {
    listen 443 ssl http2;
    server_name samaya.yourdomain.com;
    ssl_certificate     /etc/letsencrypt/live/samaya.yourdomain.com/fullchain.pem;   # certbot --nginx -d samaya.yourdomain.com, or a Cloudflare Origin cert
    ssl_certificate_key /etc/letsencrypt/live/samaya.yourdomain.com/privkey.pem;
    client_max_body_size 10m;
    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For $http_cf_connecting_ip;
        proxy_set_header CF-Connecting-IP $http_cf_connecting_ip;
        proxy_buffering off;
    }
}
```
*Caddy (existing)* — add to its Caddyfile, `caddy validate` then `caddy reload`:
```
samaya.yourdomain.com {
    reverse_proxy 127.0.0.1:8080
}
```
*Traefik / Apache / other* — route Host `samaya.yourdomain.com` to `http://127.0.0.1:8080`, pass `Host`, and preserve `CF-Connecting-IP`.
*Docker-based proxy* (nginx-proxy-manager etc.): `127.0.0.1` inside that container is not the host — use the host's docker bridge IP (`172.17.0.1:8080`) and change `PROXY_HTTP` to bind `0.0.0.0:8080:80` **only if** the Lightsail firewall blocks 8080 from the internet (it does by default; do not open it).

**Alternative with zero proxy changes — Cloudflare Tunnel:** Zero Trust → Networks → Tunnels → create tunnel, install `cloudflared` on the host (or as its own container), add Public Hostname `samaya.yourdomain.com` → `http://localhost:8080`. Cloudflare creates the DNS record itself (use this *instead of* Step 1's A record).

### Step 6 — Verify from your laptop
```bash
./infra/smoke.sh https://samaya.yourdomain.com
```
Then in a browser: sign in with the admin invite link, log out, log in, create an employee, check the invitation email arrives, and confirm `/admin/` returns 403 from a non-allowed network. Confirm the **existing app still works**.

### Step 7 — Backups, then hand over
Cron + first backup + restore drill as in section 6. Take a fresh Lightsail snapshot after the first good deploy.

### Rollback (the existing app is untouched by design)
```bash
cd /opt/samaya && docker compose -p samaya -f compose.yml -f compose.prod.yml down      # NO -v: keeps the database volume
```
Remove the proxy server block and reload, delete the DNS record. Restore the Lightsail snapshot only if the host itself misbehaves.

### Things specific to this setup
* Cloudflare is the WAF/DDoS layer; keep the origin firewall to 80/443 (+22 from your IP). Optionally restrict 443 to Cloudflare IP ranges.
* Real client IP is needed for login throttling and the `/admin` allow-list. Behind two proxies without `CF-Connecting-IP`, all users would share one throttle bucket (10 logins/min in total) — verify by logging in from two networks.
* Cloudflare caches nothing by default for `/api`; do not add page rules that cache it.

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

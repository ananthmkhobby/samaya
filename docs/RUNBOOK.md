# Samaya — pilot runbook (M6)

Status: written and partly rehearsed locally (see "What was actually verified"). Nothing here has been run on the Lightsail
instance. Authority: REQUIREMENTS.md §17–§19, §21 (M6); design in DESIGN.md.

## 0. What was actually verified (local, 5 Dec 2026)
| Item | Result |
|---|---|
| Backend tests (clean DB migrate + 117 tests) | pass |
| `seed_demo` (251 employees, 2000 sheets) | works; refuses when `DJANGO_DEBUG` is off or settings is `prod` |
| `backup.sh` → age-encrypted dump + manifest | works locally (plain text never written to disk) |
| `restore_drill.sh` encrypted and plain | restored to a throwaway DB; row counts, audit hash-chain and approved-snapshot checks matched (T18-style); a doctored manifest was rejected (exit 1) |
| Load test, 60 users × 45 s, gunicorn 3 workers, laptop, PG 16, 250 employees | 2768 requests, 0 errors; p95 ≤ 12 ms for common reads and draft saves (heaviest: project/task list 125 ms); compliance/utilisation/allocation reports 0.18–0.4 s |
| Frontend `npm ci && npm run build` | builds (tsc strict + vite) |
| Frontend in a real browser (Vite + local Django, seeded data) | verified: employee login, autosave grid, shortage-reason submit/recall, Ask Samaya preview→confirm→grid updated, manager pending list, approve, team compliance, role-based nav, logout |
| Shell scripts | syntax-checked only |
| **Not verified** | Docker images/compose (Docker daemon was unresponsive), Caddy config, TLS, SMTP, Redis/Celery worker+beat, the hosted LLM adapter, anything on Lightsail, load on Lightsail hardware |

The laptop load numbers are **not** a capacity claim for Lightsail. Repeat on the real instance with 10× data (§6).

## 1. Remaining items before a real pilot
Done since first draft: admin screens, invite/reset email flow, Django admin static files (WhiteNoise), build-on-host compose, one-command deploy.
Step-by-step host procedure: **docs/DEPLOY_LIGHTSAIL.md**. Coverage: docs/COVERAGE.md. Test evidence: docs/TEST_REPORT.md.
1. First real run of the Docker images, Caddy/TLS, SMTP and Celery worker/beat (never exercised so far).
2. MFA for admin/finance (required by design) and optional SSO — not built.
3. Postgres row-level security backstop (DESIGN §4.3) — not built; scope is enforced in the application and tested.
4. Hashed dependency lockfile and pinned image digests.
5. Manual accessibility audit (automated axe is clean) and automated browser tests.
6. Decisions in REQUIREMENTS §22 (employee count, timezone/holiday policy, overtime law, retention, SSO, email provider, backup budget).

## 2. Inventory (read-only)
Copy `infra/inventory.sh` to the instance and run it. Record: OS/arch, RAM/CPU/disk, Docker + Compose versions, running containers,
who owns ports 80/443, DNS, existing backups. **Do not proceed** if free disk < 10 GB or RAM < 2 GB without resizing.
Take a Lightsail **snapshot** first (the snapshot complements but does not replace DB backups).

## 3. Network / proxy decision
* Port 80/443 free → Samaya's Caddy owns them (default `compose.prod.yml`). Set `APP_DOMAIN`, DNS A record → static IP.
* Another proxy owns 80/443 → in `compose.prod.yml` change the proxy `ports` to `['127.0.0.1:8080:80']`, route the subdomain from the
  existing proxy to `127.0.0.1:8080`, and let that proxy terminate TLS (Caddy inside then serves plain HTTP; keep `X-Forwarded-Proto: https`
  set by the outer proxy). Never stop or overwrite the existing proxy.
* Lightsail firewall: allow 80/443 to the world, 22 only from trusted IPs. Docker publishes ports through iptables and can bypass `ufw`;
  verify from outside with `nmap` that only 80/443 answer. DB and Redis publish **no** ports.
* `ADMIN_ALLOW_CIDR` must be your office/VPN range (Caddy returns 403 to everyone else on `/admin/`).

## 4. First deployment
Use `docs/DEPLOY_LIGHTSAIL.md` (sections 3-5): `lightsail_setup.sh`, `make_env.sh`, `deploy.sh`, `bootstrap_admin.sh`.
The first admin gets an invitation link and sets their own password; no `createsuperuser` or shell work is needed. `seed_demo` must never be run on this host.

## 5. Backups and restore drills
* Cron (deploy user, 02:15 UTC): `15 2 * * * cd /opt/samaya && ./infra/backup_in_compose.sh && curl -fsS $HEALTHCHECK_URL`.
* Bucket: private, versioned, SSE, lifecycle 30 days, separate IAM user with `PutObject` only for the server; a different identity reads.
  The age **private key never lives on the server** (store in a password manager + offline copy).
* Drill before launch and quarterly: download a backup + manifest to a scratch machine, then
  `AGE_IDENTITY_FILE=... ./infra/restore_drill.sh samaya-<ts>.dump.age samaya-<ts>.manifest.json`. Record date, result, time taken (RTO 4 h target).
* Rollback: previous image tag only if the schema is compatible (migrations are expand/contract); otherwise restore the pre-migration
  backup with downtime and a written data-loss assessment. **Never** `docker compose down -v` on production.

## 6. Load test (repeat on the instance)
```sh
cd backend && DJANGO_DEBUG=1 python manage.py seed_demo --employees 2500 --weeks 26      # staging copy only, never production
python manage.py loadtest_sessions --out sessions.json --count 50
python ../loadtest/run.py --base https://staging.example.com --sessions sessions.json --seconds 300
```
Targets: 50 concurrent, p95 reads < 2 s, draft save < 1 s, zero 5xx. Also test the heavy reports (compliance, utilisation) with 10× data;
they loop per employee (capped at 500 employees / 13 weeks) and need a rollup table if they approach 2 s. SSE chat streaming and the
hosted LLM are not in this script.

## 7. Monitoring and alerts (to set up)
Disk, memory, CPU; HTTP 5xx and 4xx anomaly rate; DB connections; Celery queue depth and failed outbox rows (`notifications_outbox.status='failed'`);
backup age (> 26 h); certificate expiry; scheduler heartbeat (`beat:heartbeat` cache key older than 5 min); failed-login spikes;
role-grant changes (`audit_auditevent`). `/health/ready` returns 503 while migrations are pending or the DB is down.
Nightly job: `python manage.py shell -c "from apps.audit.services import verify_chain; print(verify_chain())"` must print `None`.

## 8. UAT checklist (when the UI exists)
T01–T33 each need an executable test; the API-level ones are automated in `backend/tests` (T01–T17, T20–T30, T32, T33 in some form).
Not yet automated: T18 end-to-end on a clean host (script exists), T19 restart-all, T31 via UI, UI/accessibility (WCAG 2.2 AA), mobile entry.
Owner sign-off is required before launch (REQUIREMENTS §21).

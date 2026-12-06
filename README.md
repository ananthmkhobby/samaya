# Samaya — timesheet platform
Django 5.2 + DRF backend, PostgreSQL, Celery/Redis, React 19 + TypeScript + Vite frontend, Caddy proxy. Requirements: `docs/REQUIREMENTS.md`, design: `docs/DESIGN.md`. See "Current status" at the bottom and `docs/COVERAGE.md`.

## Run locally (the path that has been tested)
Prerequisites: Python 3.13, Node 20+ (24 used), PostgreSQL 16+ (real Postgres is required: exclusion constraints and audit triggers). Redis is **not** needed for local use.

**1. Database**
```sh
createdb samaya_dev          # or: psql -c "create database samaya_dev"; use any role you own
```

**2. Backend** (terminal 1)
```sh
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
export DJANGO_SETTINGS_MODULE=config.settings.local DJANGO_DEBUG=1
export DJANGO_SECRET_KEY=local-dev-secret-key-change-me-0123456789abcdef0123456789
export POSTGRES_DB=samaya_dev POSTGRES_USER=$USER POSTGRES_PASSWORD= DB_HOST=127.0.0.1 DB_PORT=5432
export CSRF_TRUSTED_ORIGINS=http://localhost:5173
python manage.py migrate
python manage.py seed_demo            # demo data + role logins (empty DB only; refuses in production)
python manage.py runserver 127.0.0.1:8000
```
Adjust the `POSTGRES_*`/`DB_*` values to your Postgres (set `POSTGRES_PASSWORD` if your role needs one).

**3. Frontend** (terminal 2)
```sh
cd frontend
npm ci
VITE_API_TARGET=http://127.0.0.1:8000 npm run dev
```
Open http://localhost:5173 and sign in with a demo account, e.g. `admin@samaya.demo` / `Samaya-Demo-2026!`. All role logins are in [docs/TEST_LOGINS.md](docs/TEST_LOGINS.md).

Notes: with no SMTP configured, invitation and reset emails are printed in the backend terminal (console email backend). Ask Samaya uses the built-in mock provider unless `AI_PROVIDER=anthropic` and `AI_API_KEY` are set.

**Tests and checks**
```sh
cd backend && DJANGO_SETTINGS_MODULE=config.settings.test python -m pytest -q   # same DB env vars; 153 tests
cd backend && ruff check .
cd frontend && npm run build
```

**Docker alternative (not verified on the author's machine, since Docker was unavailable)**
Copy `.env.example` to `.env`, replace the placeholder secrets (`openssl rand -hex 32`), then `make up` and `make migrate`. Create the first admin with `docker compose -f compose.yml -f compose.local.yml run --rm api python manage.py bootstrap_org --org-name "Demo" --org-code DEMO --admin-name "Admin" --admin-email you@example.com` (an invite link is printed). Stop with `docker compose down` (never `-v` unless you want to delete data).

For server deployment see `docs/DEPLOY_LIGHTSAIL.md`.

## Tests
`make test` (needs a reachable PostgreSQL via the POSTGRES_*/DB_HOST env vars; exclusion constraints and audit triggers need real Postgres 16+).

## M1 status
Done and tested locally (23 tests passing against PostgreSQL 16): custom user, hardened session login with lockout, scope-based authorisation, organisation/employee master with effective-dated reporting lines, scoped employee API (T01, T02, T12-style transfer), append-only hash-chained audit, idempotency keys, uniform errors, prod settings guard.
Not done: PostgreSQL row-level security, invite/reset email flow, MFA/SSO, frontend screens, hashed dependency lockfile, Docker build/run (Docker not exercised), Celery/worker/beat.

## M2 status
Added and tested (42 tests passing in total, PostgreSQL 16): projects, planned and ad hoc tasks, activity types; effective-dated allocations with peak-load capacity check and override reason, and planned-minutes calculation (75% of 40h = 30h, mid-week starts); holidays and approved leave with holiday precedence and no double counting; weekly timesheet grid (one sheet per employee/week, atomic replace, optimistic revision, owner-only edits, eligibility and 24h checks, expected/credited/capacity/shortage/overtime summary). Covers T03, T07, T09, T13, T17 (edit rejected when not editable), scoping cases.
Not done: submit/approve/return state machine and deadlines (M3), copy-previous-week, half-day UI, per-location calendars, frontend, row-level security, project-level approval.

## M3 status
Added and tested (70 tests passing in total, PostgreSQL 16): workflow state machine (submit, recall, approve, return, reopen, lock) with revision checks, immutable events and snapshots (DB triggers), DB-enforced no self-approval, delegation and absent-manager escalation, bulk approval with exceptions, period lock/unlock; leave-aware deadline engine (T04, T05, holiday), correction deadlines, late flag; leave-only sheet generation (T06, idempotent, auto-approve off by default); notifications inbox, transactional outbox with retry/backoff/dead-letter, idempotent reminder scan with quiet-hours/leave/completion suppression and escalation (T15), manager-scoped manual reminders; Celery tasks, beat schedule and singleton advisory locks; worker/beat in compose.prod.yml.
Not done/not verified: Celery worker and Beat were not run against a real Redis broker (tasks are only unit-tested in-process); SMTP delivery not exercised; project-level approval; digest/push; concurrent-approval race is tested sequentially, not with parallel DB sessions; frontend.

## M4 status
Added and tested (96 tests passing in total, PostgreSQL 16): Ask Samaya employee chat. Conversation/ChatMessage (redacted, retention timestamp, owner-only), allowlisted strict-schema tools (read: projects, tasks, timesheet; propose: time booking, entry change/delete, ad hoc task, submit, recall, undo), deterministic booking engine (even distribution with chronological remainder, increments, leave/holiday-aware, add vs replace, daily limit, overtime/shortage policy; never trims requested hours), shared validation with the grid, proposals bound to actor + canonical payload hash + sheet revision + 10-minute expiry, trusted confirm/cancel gateway (idempotent, stale/expired/cancelled/tampered/blocked rejected, DB guard that blocked proposals cannot succeed), undo as a compensating revision, mock provider for CI, hosted Anthropic adapter, per-user quotas, AI usage events, prompt-injection handling (unknown tools refused, strict args, untrusted data wrapping). Covers T21-T30, T32, T33 for employees.
Not done / not verified: the hosted adapter has NOT been run against the live API (use synthetic data first; check provider data terms); responses are plain JSON, not SSE streaming (needs the ASGI service); the mock parser handles a small set of phrases only; copy-previous-week; frontend chat UI; manager/admin chat tools (M5); retention purge job not yet scheduled; conversation content is redacted for emails/long numbers only.

## M5 status
Added and tested (117 tests passing in total, PostgreSQL 16): scoped SQL-aggregated reports (effort with grouping/filters, utilisation, compliance, planned-vs-actual allocation) with draft/submitted/approved never mixed (default approved, finance forced to approved), distinct task counts by ID, zero-denominator = null, department as of the work date (effective-dated); CSV exports with formula-injection guard, metadata row, hourly rate limit, owner-only download that rechecks authority and expiry, 24h purge; admin-only audit log view and chain verification; manager/admin read-only chat tools (team compliance, team timesheets, one report's task effort, team allocation) gated by role, with out-of-scope and non-existent employees indistinguishable (T02, T20); chat/export retention purge task.
Security pass: bandit (1 false positive on a fixed https URL, annotated) and pip-audit. pip-audit found 5 known vulnerabilities in djangorestframework 3.16.1; upgraded to 3.18.x and re-tested. Re-run both in CI (already configured for pip-audit).
Not done: XLSX export (CSV only); manager/admin chat WRITE actions (approve/return/allocate/remind via chat) remain off, behind a future feature flag, because their tests are not written; utilisation and compliance reports loop per employee (capped at 500 employees and 13 weeks) and need a precomputed rollup for larger orgs; exports run synchronously; no frontend, so accessibility (WCAG 2.2 AA) is untested; no DAST scan.

## M6 status
Added: `seed_demo` (local only), `backup_manifest`/`verify_restore`, `loadtest_sessions`, `infra/` backup, restore-drill, deploy, smoke and inventory scripts, proxy image with the built SPA, `/health/ready` now fails while migrations are pending, and `docs/RUNBOOK.md`. Rehearsed locally: encrypted backup, restore drill (pass and deliberate-fail cases), and a 60-user load test (0 errors, all targets met on a laptop). NOT done: anything on Lightsail, Docker/compose (daemon unavailable), Caddy/TLS, UAT (no UI yet). See RUNBOOK section 1 for the blockers before a real pilot.

## Verification status (older note, partly superseded by M1 status above)
Python syntax checked; dependency installation unavailable in authoring environment, Docker absent. No migrations, runtime, browser, integration or security tests executed. npm dependencies are not locked. Do not deploy to AWS until these gates are complete. Production configuration and deployment are intentionally deferred pending local acceptance and existing server inspection.

## Frontend (React 19 + TypeScript + Vite)
Screens: sign-in, weekly timesheet grid (decimal or H:MM entry, debounced autosave with optimistic revision and conflict banner, submit/recall with shortage/overtime reason, ad hoc tasks, mobile day tabs), history, approvals (review, approve/return, bulk approve with skipped-item report), team compliance, notifications, Ask Samaya (preview card, reason, confirm/cancel), admin audit log with chain verification. Role-based nav is UX only; the server enforces every permission.
Run locally: `VITE_API_TARGET=http://127.0.0.1:8000 npm run dev` in `frontend/`, and start Django with `CSRF_TRUSTED_ORIGINS=http://localhost:5173`. Production CSP is set in `infra/Caddyfile` (not exercised: Docker/Caddy unverified).
Verified manually in a browser against seeded data (see RUNBOOK). NOT done: automated UI tests, WCAG 2.2 AA audit, admin screens for employees/projects/allocations/holidays/leave, activity-type (leave/training) rows in the grid (no list endpoint yet), copy-previous-week, half-day UI, dashboards/charts, utilisation/effort report screens, CSV export buttons, manager reminder UI.

## Current status (5 Dec 2026) and where to look
* **Built:** backend M1–M6, full React UI incl. seven admin screens, invite/reset auth, Docker/Caddy deployment scripts. 153 backend tests pass.
* **Docs:** [COVERAGE](docs/COVERAGE.md) (requirements vs built) · [TEST_REPORT](docs/TEST_REPORT.md) · [TEST_LOGINS](docs/TEST_LOGINS.md) (demo accounts per role) · [DEPLOY_LIGHTSAIL](docs/DEPLOY_LIGHTSAIL.md) · [RUNBOOK](docs/RUNBOOK.md).
* **Deploy:** `lightsail_setup.sh` → `make_env.sh` → `deploy.sh` → `bootstrap_admin.sh`. Images/TLS/SMTP have not yet been run on a real host.
* Older per-milestone "Not done" lists above are historical; COVERAGE.md is authoritative.

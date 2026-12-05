# Samaya — Technical design v0.2

Requirements authority: `REQUIREMENTS.md` v1.1 (section numbers below, e.g. §6, refer to it).
Status: design baseline. M1 backend foundation is implemented (see README 'M1 status'); everything else here is still design. Not load-tested; RLS, MFA, invite flow not yet built. Deviation: UUIDv4 primary keys (Python 3.13 has no UUIDv7).

## 1. Design principles

1. **One authoritative write path.** Grid, chat, and later WhatsApp/MCP all call the same domain services. No channel has its own business rules.
2. **Deny by default, enforce at the data layer.** Every query is scoped by a server-built `Scope` object; permissions are never derived from request payloads, prompts, or the client.
3. **Immutable history.** Approved/submitted data, audit events and revisions are append-only; corrections are compensating records.
4. **Boring, scalable-enough stack.** Modular monolith, PostgreSQL as the only source of truth, Redis disposable. Scale vertically first, then horizontally by running more stateless API/worker containers. No microservices.
5. **Integer minutes, local dates, UTC instants, UUID keys** everywhere (§14).

## 2. System architecture

```
Browser (React SPA)
   │ HTTPS, same-origin session cookie
Caddy 2 (TLS, headers, rate limits, static SPA)  ← only public service
   │ private compose network
   ├── api      Django + DRF  (Gunicorn WSGI, N workers)
   ├── stream   Django ASGI (Uvicorn) — SSE for /assistant only
   ├── worker   Celery (queues: default, reports, notifications, ai)
   ├── beat     Celery Beat (singleton, DB-locked)
   ├── db       PostgreSQL 17  (private)
   └── redis    broker / cache / rate-limit counters (private, disposable)
```

Deployment context: existing Lightsail instance — reuse its ingress if present (loopback bind + subdomain route), otherwise Samaya's Caddy owns 80/443 (§18). Single instance is *not* HA; the design keeps every service stateless so it can move to a larger host or managed Postgres without code change.

### Backend module layout (§14)

`backend/apps/`: `identity, organisation, projects, allocations, calendar, timesheets, approvals, compliance, notifications, reports, audit, integrations, assistant`.

Layering inside each app — dependencies point downward only:

```
api (DRF views/serializers)  ─┐
assistant tools               ├─►  services (domain logic, transactions)  ─►  selectors (scoped reads)  ─►  models
celery tasks                  ─┘
```

- `services/` take an explicit `actor` + `Scope` and never import HTTP types.
- `selectors/` are the only place that build querysets, and always call `scope.apply(qs)`.
- Cross-app calls go through each app's `services`/`selectors` public module, enforced with `import-linter` in CI.

## 3. Identity, authentication, session

- Custom `User` model before the first migration (§14). Login by unique email; Argon2id password hashing.
- Invite-only accounts: single-use, hashed, expiring (48h) invite/reset tokens; no self-registration. Contractor access auto-expires at `contract_end`.
- Session cookie: `HttpOnly; Secure; SameSite=Lax`, idle timeout 30 min, absolute 12 h, rotated on login and privilege change; server-side sessions in Postgres (Redis cache-backed read-through is optional). Sessions revocable per user/device.
- CSRF: Django token on all unsafe methods via `/auth/csrf`; SPA stores no tokens in JS-accessible storage.
- Login throttling: per-IP and per-account (Redis counters, fail-closed to a DB fallback), exponential lockout, uniform error messages (no user enumeration), constant-time compare.
- MFA: TOTP (`django-otp`) mandatory for admin/finance, optional for others; SSO (OIDC) adapter behind a feature flag. Recovery codes hashed.
- Django admin: reachable only on an internal path/IP allowlist at Caddy, superuser-only until scoped admin is built (as in 0.1).

## 4. Authorisation model (the core security control)

### 4.1 Roles and grants
`RoleGrant(user, role, scope_type, scope_id, effective_from, effective_to)`; roles: admin, manager, project_manager, finance, employee. Role switching only among real grants (§16). Employee is implicit for everyone.

### 4.2 Scope resolution
`ScopeResolver(actor, at_date) → Scope`, computed once per request and cached for the request only:

| Role | Employee visibility | Source |
|---|---|---|
| employee | self | `actor.employee_id` |
| manager | direct reports **effective on the date queried**, plus delegated reports | `ReportingAssignment`, `Delegation` |
| project_manager | project/task effort only, no unrelated employee records | `Project.owner`, grants |
| finance | approved data, cost fields | `RoleGrant` |
| admin | all in organisation | `RoleGrant` |

`Scope.apply(queryset)` returns a filtered queryset; `Scope.assert_can(action, obj)` is used for single-object mutations. **Inaccessible objects return 404, not 403**, to avoid existence leaks (§16).

### 4.3 Enforcement layers (defence in depth)
1. DRF permission classes — coarse role check, default `DenyAll` (explicit opt-in per view).
2. Selectors — row scoping; there is no un-scoped queryset exported to views.
3. Services — state/ownership checks inside the transaction (e.g. no self-approval, locked period, revision match).
4. **PostgreSQL row-level security** as a backstop on `timesheet`, `time_entry`, `approval_event`, `leave_record`, `conversation`: app sets `SET LOCAL app.actor_employee_id / app.scope_ids` per transaction; policies reject cross-scope rows even if application code has a bug. App DB role is non-owner, no `BYPASSRLS`, no DDL.
5. Tests: matrix test generates (role × endpoint × foreign-object) and asserts 404/403; maps to T02, T20, T26.

Specific rules: manager cannot approve own sheet (DB `CHECK approver_id <> employee_id` on `ApprovalEvent`); manager cannot elevate roles; field-level serializers hide `cost_rate` and leave detail from non-finance/non-owner; effective-dated manager history means a transferred employee's old reports keep their historical manager, while *current* access follows policy (T12).

## 5. Data design

Entities follow §15. Design additions for integrity, security and scale:

- **Keys & types:** UUIDv7 primary keys (time-ordered → index locality, safe to expose); `*_minutes` as `integer CHECK (>= 0)`; dates as `date`; instants as `timestamptz`; rates `numeric(12,4)`.
- **Constraints:** `EXCLUDE USING gist` on effective-dated tables (`ReportingAssignment`, `EmploymentHistory`, `Allocation`) to forbid overlapping intervals; `UNIQUE (employee_id, week_start)` on `Timesheet`; `UNIQUE (timesheet_id, work_date, task_id)` on `TimeEntry` (unless splits enabled); `CHECK (work_date BETWEEN week_start AND week_start+6)` enforced via trigger; hierarchy-cycle prevention via trigger on `OrgUnit`/manager; `ON DELETE PROTECT` for historical rows; no hard deletes of domain data (status = archived/inactive).
- **Revisioning:** `Timesheet.revision int` bumped on every mutation; writes use `UPDATE … WHERE id=? AND revision=?` (optimistic) plus `SELECT … FOR UPDATE` inside submit/approve/lock transitions. `TimesheetRevision` stores an immutable JSON snapshot incl. department, manager, policy version and allocation basis at submission (reports never rely on current profile — §15).
- **Audit:** `AuditEvent` append-only: DB role has INSERT/SELECT only (no UPDATE/DELETE); monthly hash-chain row (`prev_hash`) to make tampering detectable; redacted before/after; correlation ID ties request → tool call → proposal → execution. Partitioned by month.
- **Outbox:** `Outbox(id, event, payload, dedupe_key UNIQUE, status, attempts, next_attempt_at)` written in the same transaction as the state change; worker claims rows with `FOR UPDATE SKIP LOCKED`.
- **PII minimisation:** no national IDs, DOB, address, bank data. `cost_rate` and leave *type* in separate tables with restricted grants. Column-level encryption (pgcrypto/app-level, key in secret store) for `cost_rate` and integration tokens.
- **Chat data:** `Conversation`/`ChatMessage` hold redacted content with `retention_expires_at`; purge job daily. Messages readable only by owner (RLS) — admins cannot read others' chats without an audited break-glass.

### Indexing (initial set; verify with `EXPLAIN` on representative data)
- `timesheet (employee_id, week_start)` unique; `(status, deadline_at)` partial `WHERE status IN ('submitted','draft')` for compliance jobs; `(approver_id, status)`.
- `time_entry (task_id, work_date)`, `(timesheet_id)`; covering index for effort reports `(project_id, work_date) INCLUDE (minutes)`.
- `reporting_assignment (manager_id, effective_range)` GiST; `allocation (employee_id, effective_range)` GiST.
- `notification (recipient_id, read_at) WHERE read_at IS NULL`; `audit_event (object_type, object_id, created_at DESC)`.

## 6. Workflow engine (§5, §6, §13)

Single `TimesheetStateMachine` service; allowed transitions table is data-driven and unit-tested exhaustively:

```
NotStarted → Draft → Submitted → Approved → Locked
                  ↑      │  └─ Returned ─┘(edit→resubmit)
                  └ Recalled  Locked → Reopened → Submitted
```

Every transition: `BEGIN; SELECT … FOR UPDATE; verify expected_revision, actor scope, no-self-approval, period lock; apply; insert ApprovalEvent + AuditEvent + Outbox; COMMIT`. Stale revision → 409 (T11, T25). Bulk approve = explicit ID list + revision per item, atomic by default.

**Leave-aware deadlines** (`compliance` app): pure functions `effective_deadline(employee, week, policy_version)` and `expected_minutes(employee, week)` with no I/O beyond calendar/leave inputs; property-tested against T03–T07, T09. Persist original/effective deadline + policy version (LV-07). Full-absence sheets generated idempotently by `(employee, week_start, source='leave')` unique key (T06).

## 7. Conversational engine — "Ask Samaya" (§9)

```
React chat ─► POST /assistant/conversations/{id}/messages (SSE)
             ─► Orchestrator ─► LLM adapter (hosted | mock)
                     │ tool calls (typed, allowlisted)
                     ▼
              Tool registry ─► shared domain services/selectors (actor+scope injected by server)
                     ▼
              ActionProposal (state: proposed→awaiting_confirmation)
 trusted UI event ─► POST /assistant/actions/{id}/confirm ─► ActionGateway ─► service commit
```

Security-critical design points:

- **Identity & scope are server context.** Tool functions have signature `tool(ctx, args)`; `ctx.actor` is never a model-visible argument. Args validated by Pydantic with `extra="forbid"`; ids must resolve inside `ctx.scope` or the call fails.
- **The model can only *propose*.** `confirm_action`/`cancel_action` are not in the tool registry; they exist only as REST endpoints invoked by a user click carrying CSRF + idempotency key (T24, T32).
- **Proposal binding:** `ActionProposal` stores actor, scope hash, canonical-JSON payload + `sha256`, sheet revision, policy/calendar versions, `expires_at = now+10m`, `idempotency_key UNIQUE`. Confirm recomputes the payload hash, rechecks authz and rules inside the commit transaction, rejects on revision drift (409 → regenerate preview). `ActionExecution` stores the result; a repeated confirm returns it (T24).
- **Deterministic maths in code, not in the LLM:** distribution (e.g. 1200+1500 min → 240+300/day), rounding remainder by chronological date, leave/holiday exclusion, add-vs-replace — all in `timesheets.services.distribution`, golden-tested for T21, T23, T33. The LLM only extracts intent/entities.
- **Prompt-injection isolation (T30):** task descriptions/external text are passed in a delimited data channel, never as system instructions; tool results are size-limited and stripped of tool-call syntax; the registry is role-filtered per request (employee never even sees manager tools); no tool performs a write directly, so injected text cannot cause a mutation without a user click on a server-rendered preview.
- **Data minimisation to provider:** send only task/project labels, dates, minutes; never emails, leave type, cost, other employees' names for employee chats; redaction layer unit-tested; provider ZDR/no-training terms checked before enabling `AI_ENABLED`.
- **Failure behaviour:** timeout/malformed output/cancelled stream → no proposal committed, UI shows manual-grid link (T27). Per-user token budget + request quota in Redis (fallback DB), global circuit breaker on provider.
- **Streaming scale:** SSE served by a separate ASGI service so long-lived streams never consume Gunicorn workers; per-user max 2 concurrent streams; heartbeat every 15 s; Caddy `flush_interval -1` for that path.

## 8. API layer (§16)

- `/api/v1`, DRF, drf-spectacular OpenAPI → generated TS types in CI (fail on drift).
- Uniform error `{code,message,field_errors,request_id}`; DRF exception handler maps domain errors → 400/403/404/409.
- Pagination mandatory (cursor for large lists, e.g. entries/audit; page-size cap 100). No unbounded list endpoints; report endpoints are async beyond a row threshold.
- `Idempotency-Key` header honoured on confirm, submit, approve, export, reminder POSTs (table `IdempotencyRecord(key, actor, request_hash, response)`, 24 h TTL).
- Input hardening: serializers with explicit field lists (no `__all__`), strict date/minutes validators, request body ≤ 1 MB (≤ 10 MB CSV import), no mass-assignment of `role`, `manager`, `status`.
- `ETag`/`If-Match` for the timesheet grid PUT (maps to `revision`).
- Exports (CSV/XLSX): async job, permission **rechecked at download**, signed short-lived URL, cells beginning `= + - @ \t \r` prefixed with `'` (formula injection), file auto-expires in 24 h, export audited.

## 9. Frontend design

- React 19 + TS + Vite; TanStack Query (single cache shared by grid and chat → T28); React Hook Form + Zod; routes per §16 with role guards (UX only — never trusted).
- Security: strict CSP (`default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'; connect-src 'self'`), no `dangerouslySetInnerHTML`, chat output rendered through a markdown sanitiser with link allowlist, no tokens in `localStorage`, `Referrer-Policy: same-origin`, SRI/no third-party scripts.
- Weekly grid: virtualised rows for large task lists, debounced autosave sending `If-Match`, conflict banner with "reload theirs / re-apply mine", sticky totals, WCAG 2.2 AA, mobile daily-entry view.
- Chat preview rendered from server `ActionProposal` JSON (not from model prose); Confirm button only enabled when `blocking_errors` is empty and proposal unexpired.
- Code-split per role area; bundle budget enforced in CI.

## 10. Notifications, scheduling, background work (§7)

- Celery queues separated by workload (`default`, `notifications`, `reports`, `ai`) with per-queue concurrency and `task_acks_late`, `reject_on_worker_lost`, visibility timeout > longest task, retry with jitter, dead-letter table.
- **Beat is a singleton** (one container, `restart: unless-stopped`) with a Postgres advisory lock inside each periodic task so an accidental second Beat can't double-fire; heartbeat metric alerts on stall (T19).
- Reminder dedupe key `(recipient, event, week_start, stage)` UNIQUE on `Notification`/`Outbox` (T15). Quiet hours/timezone evaluated per recipient.
- Compliance scan processes employees in keyset-paginated batches (e.g. 500) so cost scales linearly and never loads the org into memory.
- Email via SMTP provider; templates contain no sensitive leave detail; deep links only.

## 11. Reporting and analytics (§8)

- All reports built from selectors that take `Scope` and a **status basis** (draft/submitted/approved); finance defaults to approved.
- Historical correctness: reports join effective-dated tables and submission snapshots, never current profile.
- Scale path (in order): proper indexes → `GROUP BY` in SQL (never in Python) → weekly rollup table `effort_fact(employee, week, project, task, billable, minutes, status, dept_at_submission, manager_at_submission)` maintained by the approval/submit transition → materialised views refreshed `CONCURRENTLY` by Celery → read replica. For 250 employees (~65k entries/year) plain indexed SQL suffices; the rollup exists so the design holds at 10–50× that.
- Long reports run in the `reports` queue with statement timeout 30 s on web connections, 5 min in workers.

## 12. Security controls summary

| Area | Control |
|---|---|
| Transport | TLS 1.2+, HSTS (1 y, preload after validation), HTTP→HTTPS redirect; private network between services |
| Headers | CSP, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `frame-ancestors 'none'`; `Server` header stripped |
| AuthN | Argon2id, invite-only, MFA for privileged, lockout, session rotation/expiry |
| AuthZ | Deny-by-default DRF, scoped selectors, service checks, Postgres RLS backstop |
| Input | Serializer allowlists, size caps, parameterised ORM only (no raw SQL without review), CSV import in sandboxed worker with row-level limits |
| Output | Sanitised markdown, CSV formula-injection guard, no stack traces (DEBUG=false), generic 5xx with `request_id` |
| Secrets | Env/secret files mode 600, never in image or repo; separate DB roles (migrator vs app vs read-only reports); integration tokens encrypted at rest, rotated, revocable |
| Rate limiting | Caddy per-IP (auth, exports, chat), app-level per-user quotas, AI token budgets |
| Audit | Append-only, hash-chained, covers master data, allocations, timesheets, approvals, exports, admin/AI actions, break-glass |
| Supply chain | Locked deps (`pip-compile --generate-hashes`, `package-lock.json`), image digests pinned, `pip-audit`, `npm audit`, Trivy, Dependabot/Renovate, SBOM, non-root minimal images |
| Containers | non-root, read-only rootfs where possible, `cap_drop: ALL`, `no-new-privileges`, resource limits, no source mounts in prod |
| Backups | Daily `pg_dump -Fc`, client-side encrypted (age/GPG) to private off-instance bucket with separate credentials, 30-day retention, restore drill quarterly + pre-launch (T18) |
| Privacy | Retention jobs (chat 90 d proposed, exports 24 h), anonymise-on-leave policy, DSAR export per employee, access reviews quarterly |
| Monitoring | Failed-login spikes, 403/404 anomaly rate, privilege/role-grant changes alert, queue depth, backup age, cert expiry |

Threats explicitly covered (STRIDE-lite): IDOR/cross-team access → §4; CSRF/session theft → §3, §9; prompt injection/AI exfiltration → §7; replay/double-submit → idempotency + revisions; stale approvals → revision locking; DoS via expensive reports/chat → async queues, quotas, timeouts; insider tampering → append-only audit + RLS + separated DB roles; backup theft → encryption at rest.

## 13. Scalability and performance plan

Targets (§19, subject to load test): 250 employees, 50 concurrent, p95 reads < 2 s, draft save < 1 s, 99.9 % availability.

| Concern | Design |
|---|---|
| Stateless services | API/stream/worker hold no local state; sessions in DB; scale with `--scale api=N` behind Caddy |
| DB connections | `CONN_MAX_AGE` + PgBouncer (transaction mode; server-side cursors/`SET LOCAL` RLS vars handled within transaction) once API replicas > 2 |
| N+1 | `select_related/prefetch_related` in selectors; `django-assert-num-queries` tests on every list endpoint |
| Hot path | Grid load = 1 timesheet + entries + eligible-task list (cached 60 s per employee/week, keyed by revision/allocation version); draft save is one UPSERT batch |
| Caching | Redis for read-through of org/policy/calendar (invalidate by version bump); never authoritative; system works if Redis is flushed |
| Heavy work | Exports, imports, report builds, compliance scan, AI calls off the request thread |
| Write contention | Row locks are per-timesheet (small); bulk approval locks rows in id order to avoid deadlocks |
| Table growth | `AuditEvent`, `Notification`, `ChatMessage` partitioned by month; detach/archive old partitions; `time_entry` stays unpartitioned until >50 M rows |
| Capacity upgrade path | 1) tune/indexes → 2) bigger Lightsail plan → 3) managed Postgres (RDS/Lightsail DB) + read replica for reports → 4) separate worker host → 5) multi-AZ with ALB. No code changes needed between steps (12-factor config) |
| Multi-company future | `organisation_id` on every scoped table, included in all composite indexes and RLS policies, so tenant isolation can be switched on later |
| Verification | Locust/k6 scenarios (grid load/save, submit, bulk approve, reports, chat), seeded with 10× target data; results gate release |

## 14. Reliability and observability

- `/health/live` (process), `/health/ready` (DB + migrations applied); worker/beat health via Celery heartbeat metric.
- Structured JSON logs (`request_id`, `actor_id`, route, latency, status); secret/PII scrubbing filter; no leave details or chat content in logs.
- Metrics (Prometheus-compatible endpoint, internal only) and alerts per §19; error tracking self-hosted or with PII scrubbing.
- Migrations: expand/contract (backward-compatible first) so rollback to previous image is safe; migration job runs separately from app start; pre-migration backup is mandatory in the runbook.
- Graceful degradation: Redis down → rate limits fall back to DB, sessions unaffected; AI down → chat disabled banner, grid fully functional; email down → outbox retries.

## 15. Environments and delivery pipeline

- Compose files: `compose.yml` (base), `compose.local.yml` (Vite dev server, runserver, Mailpit, DB on 127.0.0.1), `compose.prod.yml` (pinned images, limits, healthchecks, no mounts). Project name `samaya`.
- CI (GitHub Actions or equivalent): lint (ruff, mypy, eslint, tsc) → pytest with ephemeral Postgres (incl. migration-from-clean and from-previous-release) → Vitest → Playwright role workflows → OpenAPI/TS drift check → dependency + image scans → build/tag immutable images → manual approval → deploy.
- Seed/demo command refuses to run when `DEBUG=false` or `ENV=production`.
- Production env validated at boot: app refuses to start if `DEBUG`, default secret, wildcard `ALLOWED_HOSTS`, or missing `CSRF_TRUSTED_ORIGINS` are detected.

## 16. Test strategy mapped to requirements

| Layer | Coverage |
|---|---|
| Unit/property | distribution & rounding, expected-minutes/deadline calculators (T03–T07, T09, T13, T21, T23, T33), state machine transitions |
| Authorisation matrix | role × endpoint × foreign object; RLS tests with a deliberately buggy view (T02, T12, T20, T26) |
| Concurrency | parallel approvals, double confirm, stale revision (T11, T24, T25) using real Postgres |
| Jobs | reminder dedupe, Beat double-fire, leave sheet idempotency (T06, T15, T19) |
| AI | deterministic mock provider in CI; adversarial prompt-injection corpus; malformed/timeout tool outputs (T27, T30) |
| Security | SAST (bandit, semgrep), DAST (ZAP baseline on staging), CSV injection, header checks, dependency audit |
| Ops | restore drill (T18), restart-all (T19), load test against targets |

## 17. Delivery plan (aligned to §21)

| Milestone | Design deliverables |
|---|---|
| M1 | Custom user, `apps/` layout, Scope/permission framework, RLS scaffolding, audit + idempotency infra, CI, compose local/prod skeleton, org/employee master with scoped manager creation (T01, T02) |
| M2 | Projects/tasks, effective-dated allocations (GiST exclusion), calendars/leave, grid API + UI with revision locking |
| M3 | State machine, revisions, deadline engine, outbox, Celery/Beat, notifications (T04–T17) |
| M4 | Assistant: tool registry, proposal/confirm gateway, mock + hosted adapter, SSE service (T21–T33 employee) |
| M5 | Reports/rollups, async exports, audit UI, accessibility pass, manager chat tools, security review |
| M6 | Local UAT, backup/restore, load test, Lightsail pilot behind existing/own Caddy |

## 18. Gaps vs. the 0.1 scaffold (to fix in M1)

- `requirements.txt`: unlocked ranges → add hashed lockfile; add `argon2-cffi`, `django-otp`, `celery`, `redis`, `drf-spectacular`, `pydantic`, `psycopg[c]`.
- `settings.py`: split into base/local/prod; add `SECURE_HSTS_*`, `SESSION_COOKIE_AGE`, `SESSION_COOKIE_SAMESITE`, DRF throttling, `DEFAULT_PERMISSION_CLASSES = DenyAll`-style default for new views, startup safety checks; `CONN_MAX_AGE` ok.
- `core/models.py`: `Employee.manager` single FK and `department` FK lose history → replace with effective-dated `EmploymentHistory`/`ReportingAssignment`; add `organisation_id`, UUID PK on `Department`, status instead of boolean.
- `urls.py`: `/api/v1/me/` exposes `is_superuser` only; expand to roles/scopes; `health` should split live/ready.
- `compose.yml`: dev-only (runserver, source mounts, `npm install` at start, floating `postgres:17`) — keep as local, add prod override with pinned digests, non-root, limits, redis, worker, beat, caddy.
- Add: `.env.example`, `Makefile`, `tests/e2e`, `infra/Caddyfile`.

## 19. Open decisions that affect the design

Employee count and growth (drives PgBouncer/replica timing), hosted LLM provider and data terms, SSO/MFA mandate, retention periods, overtime/unpaid-leave policy, existing Lightsail proxy/resources, historical-manager-access after transfers, backup bucket and budget. Defaults used above are those in §22 of the requirements.

# Samaya — Product requirements and technical specification
Version 1.1 | Conversational-first development baseline | 5 December 2026

Change log: v1.1 adds employee conversational transactions, scoped manager/admin actions, tool contracts, confirmation lifecycle, chat data/API design, security and acceptance tests; preserves v1.0 core requirements and Docker/Lightsail plan.

## 1. Purpose and scope
Samaya provides weekly time accounting, resource planning, compliance and effort analytics for a single organisation with multiple departments. Employees should be able to book and submit a normal week through natural-language chat or a traditional grid. Both modes share the same authoritative records and business services. Managers own their teams and allocations; administrators own global governance. It is not initially a payroll engine or employee surveillance system.

Priority: P0 = production foundation; P1 = enterprise enhancements; P2 = external channels. All requirements below are proposed unless explicitly requested. Prototype coverage is identified separately.

## 2. Roles and authority (P0)
- Admin: organisation, policies, department hierarchy, employee directory, all projects, allocations, audit, exports, integrations and authorised reopening.
- Reporting manager: create and edit direct reports, assign authorised projects, manage allocations, review weekly sheets, send reminders, view team history and reports. Cannot elevate roles or change organisation policies. Transfers between managers require authorised handoff; preserve historical reporting relationships.
- Project manager: maintain assigned projects and tasks, review project effort and optionally approve project lines; cannot see unrelated employee records.
- Employee: view own profile, assigned projects, book planned and ad hoc tasks, submit, recall before approval, correct returned sheets, view history and notifications.
- Finance/auditor: scoped read-only approved data and cost reports; payroll export only when granted. No self-approval; delegate to next authorised manager. Enforce all permissions server-side, including exports and AI queries.

## 3. Organisation and employee master (P0)
Organisation name, code, logo, timezone, locations, business units, nested departments, teams, designations and reporting relationships. Prevent hierarchy cycles. Employee fields: immutable internal ID, unique employee number and email, name, joining date, designation, department, team, reporting manager, employment type (full-time, part-time, contractor, intern), location, weekly capacity, work calendar, status and optional contract end date. Optional cost rate and currency restricted to finance. Effective-date transfers, employment changes and termination; deactivate rather than delete. Bulk CSV import with preview, duplicate checks and row-level errors. Employee can request profile corrections; manager/admin authorises changes. Contractor access expires on end date. Invitations and password reset or SSO.

Acceptance: manager can add a direct report without admin assistance; duplicate employee number is rejected; employee cannot edit protected profile fields; previous reports retain historical department and manager.

## 4. Projects, tasks and resource allocation (P0/P1)
Project master: unique code, name, client, owner, type, start/end, status, budget hours, optional cost budget, billing classification and permitted departments. Archive completed projects without deleting historical entries. Planned tasks: name, project, owner, assignees, estimate, dates, status, external ID. Employee-created ad hoc tasks require project and name; allow reuse, merge duplicates with audit, and manager review within weekly approval. Default activities: company holiday, leave, sick leave, training, administration, meetings, bench and business development. Separate time off from productive and billable hours.
Managers create, edit and end allocations for their own team on authorised projects. Allocation records contain employee, project, start/end, percentage or weekly hours, approver and change history. Calculate available capacity by work calendar, joining/end date, part-time schedule and approved leave. Warn on overlapping allocations above capacity; allow authorised override with reason. Show future demand, unallocated capacity, planned versus actual and cross-team conflicts. Project owner can request resources; reporting manager confirms. P1: forecast by week, skills and scenario planning.

Acceptance: manager changes own team's allocation; another team's records are denied; past allocations remain unchanged; 75% of a 40-hour available week equals 30 planned hours.

## 5. Weekly timesheets (P0)
Monday-start default, configurable timezone and working week. Employee selects week, sees assigned tasks and default activities, enters decimal hours or HH:MM, adds ad hoc tasks inline, copies eligible previous-week tasks without hours, deletes draft rows, saves automatically, adds remarks, views daily and weekly totals. Store duration in integer minutes. One weekly header per employee and week; unique task/date lines unless policy permits split entries. Validate nonnegative time, daily maximum 24h, active employment, eligible project/task dates, future booking policy, duplicates and required remarks. Display expected, booked, shortage, overtime, time off and productive hours. Support zero-hour exempt weeks with reason. Holiday calendar by location; prepopulate eligible holidays and approved leave without double counting. Allow half-day leave. Manual leave booking is not leave approval or balance management.
Expected accounting hours = scheduled hours adjusted for employment dates; paid holiday/leave can count toward accounting hours, but reduce productive capacity. Do not subtract leave from target and count it again as booked time. Configurable treatment for unpaid leave. Shortage = max(0, expected accounting hours - eligible booked hours). Overtime is separately flagged, not automatically payable. Configurable submission policy: warn or block shortages, require reason for overtime, allow manager exception.

## 6. Approval and period control (P0)
States: Not started, Draft, Submitted, Returned, Approved, Locked, Reopened. Employee submits weekly snapshot; assigned reporting manager reviews daily detail, project/task totals, time off, shortages and late flags. Return requires reason; employee edits and resubmits same week with revision history. Recall only before approval. Approve individually or bulk with explicit selection and validation. Optional project-level review followed by reporting-manager final approval. Delegate with effective dates; no self-approval. Finance/admin close periods, reopen with reason and preserve prior approved version. Capture actor, timestamp, previous/new status, remarks and revision. Concurrency control prevents approval of stale revisions.

## 7. Notifications and compliance (P0/P1)
In-app inbox with unread count, read state, deep links and event history. Events: employee invitation, allocation change, submission, approval, return, resubmission, overdue sheet, shortage, overtime, approaching contract end, period closure. Default deadline Friday 18:00 organisation timezone, configurable by calendar and policy. Track first and latest submission timestamp, deadline and overdue duration. A returned sheet has its own correction deadline. Distinguish never submitted, submitted late and awaiting approval. Configurable scheduled reminders before deadline, after deadline and escalation to manager/department head. Suppress reminders for exempt employees, completed sheets and inactive accounts; deduplicate per recipient/event/week; respect quiet hours and channel preferences. Server scheduler, durable outbox, retries, delivery logs and email provider required. P1: digest, push and escalation rules. Manual reminders must be scoped to team.

## 8. Dashboards and reports (P0/P1)
Employee: current week, expected/booked/short hours, status, remarks, history by week and status, personal project/task breakdown. Manager: team size, submission compliance, pending approvals, late/short employees, allocation, available capacity, overtime, time off, project and task effort; drill down to any authorised employee's historical weekly grid. Admin: organisation/department/project dashboards, compliance trends, utilisation, budget variance and allocation forecasts. Reports: employee-week, employee-project-task, task count and effort, planned/ad hoc, billable/nonbillable, leave/holiday, allocation vs actual, missing sheets, approval ageing, budget and optional cost. Filters: week/date range, employee, department, manager, project, task, status, employment type. Separate draft/submitted/approved hours and default finance reports to approved. Distinct task count uses task IDs, not names. Export CSV/XLSX with filters, timestamp, timezone and access controls; protect against spreadsheet formula injection. Definitions: submission compliance = eligible submitted or approved / eligible employees; productive utilisation = productive hours / available productive capacity; billable utilisation = billable hours / available productive capacity; zero denominator shown as N/A. Historical reporting uses effective-dated records.

## 9. Ask Samaya — conversational transaction engine (P0 employee; P1 manager/admin)
### 9.1 Scope and user experience
CHAT-01: Provide a shared /ask workspace with role-aware suggestions, conversation history, structured previews, editable tables, confirmation buttons, cancellation, clear success/failure messages and links to the underlying grid or report. Employee chat is part of the initial release, not a reporting-only enhancement. Traditional UI remains fully functional without AI. Support follow-up instructions and explicit week selection; show interpreted dates, project/task IDs and whether hours are added or replaced. Default to selected week, otherwise current local week, visibly stated. Never infer employee identity from text; use authenticated session. Support mobile and keyboard navigation.

| Role | Initial supported intents | Later extensions |
|---|---|---|
| Employee | Book daily/weekly hours, search tasks, create ad hoc tasks, edit/delete draft entries, copy previous week, check shortage, view history, submit, recall, correct and resubmit | Voice and WhatsApp |
| Manager | Scoped task/employee reports, compliance, allocation and approval inbox | Confirm allocations, reminders, approve/return individually or in bulk |
| Admin | Organisation reports and exceptions | Confirm master-data creation, policy changes and period closure |

### 9.2 Booking example and deterministic rules
Employee: “Book 20 hours for Task A and 25 hours for Task B this week.” Resolve eligible tasks against dated allocations; if multiple matches, ask user to select. Read current sheet, working calendar, approved leave and policy. Convert to 1200 and 1500 minutes. For an empty five-day week with no leave, an even distribution proposes 240 and 300 minutes per day, 540 minutes daily, 2700 weekly. Display 45h total and 5h excess against 40h target. If policy blocks overtime or daily limits, refuse that distribution and ask for correction; otherwise request required justification and confirmation. Never silently reduce requested hours to 40h. If existing entries exist, show before/after totals and clarify add versus replace when ambiguous. No assumed work on leave, holidays or future dates contrary to policy.

CHAT-02: Weekly aggregate input requires explicit daily distribution or confirmation of a proposed distribution. Offer even distribution over eligible dates or user-specified daily hours; respect existing bookings, daily limits, allocation eligibility, time increments and approved absence. Allocate rounding remainder deterministically by chronological date; if exact total cannot be represented under policy, ask for correction. Never invent work dates as factual history: employee confirms the proposed dates. For 32h work plus 8h approved Friday leave, distribute only across eligible Monday–Thursday dates and preserve leave credits. Manual statements of leave do not approve leave. Full-week exempt sheets follow section 13.

CHAT-03: Support explicit add, replace, move, delete and undo semantics. Copy previous week defaults to task structure only; copying hours requires confirmation and fresh eligibility checks. Undo is an audited compensating transaction on an editable revision, not deletion of audit history. Submitted, approved and locked sheets cannot be edited via chat except through normal recall/return/reopening workflows. Rejected sheets retain original revisions and manager remarks.

### 9.3 Confirmation and action lifecycle
Read-only queries execute without confirmation. Default all writes to preview then explicit confirmation; optional quick booking for unambiguous low-risk draft additions only, disabled initially. Always confirm inferred weekly distributions, deletions, replacements, submissions, resubmissions, approvals, returns, allocations, bulk reminders and administrative changes. Confirmation is bound to actor, scope, exact normalized payload, sheet revision, policy/calendar versions and expiry (proposed 10 minutes). User edits invalidate preview. Confirmation must be a trusted UI event or explicit unambiguous channel reply bound to a single pending action; model output alone cannot confirm. Recheck authorization, current state and rules at commit. On stale revision, return conflict and regenerate preview; do not auto-commit changed content.

Lifecycle: proposed -> awaiting_confirmation -> executing -> succeeded / failed / expired / cancelled. Use atomic database transactions, row locks or optimistic revisions, unique idempotency keys and transactional outbox. Repeated confirmation returns original result, not duplicate booking. Bulk actions preview exact records and exclusions; default atomic commit, or explicitly labelled per-item outcomes if policy permits partial processing. No success message until durable commit. Grid and chat invalidate/refetch the same query cache after mutation.

### 9.4 Tool catalogue and contracts
All tools receive authenticated actor and scope from server context, never model-supplied identity. Validate typed arguments using Pydantic/JSON Schema. Use integer minutes and ISO local dates. No unrestricted SQL, shell, arbitrary URLs or direct model database access.

| Tool | Contract / behaviour |
|---|---|
| get_my_projects, search_tasks | Eligible IDs, labels, dates; scoped search |
| get_working_calendar, get_approved_leave | Scheduled and eligible absence minutes by date |
| get_timesheet | Week, revision, entries, status and totals |
| preview_time_booking | Task IDs, minutes, dates/distribution, add/replace mode; returns proposal ID, before/after and violations |
| preview_entry_change, preview_adhoc_task, preview_copy | Validated draft mutations and impact |
| preview_submission, preview_recall | Workflow checks and expected revision |
| get_team_timesheets, get_employee_task_effort, get_team_allocation | Scoped reporting with date/status filters and source rows |
| preview_approval, preview_return, preview_allocation, preview_reminder | Manager-scoped action previews, mandatory reasons where applicable |
| preview_policy_change, preview_period_lock | Admin-only impact previews |
| confirm_action, cancel_action | Trusted application gateway only; not independently callable by model |

Example normalized proposal input:
```json
{"week_start":"2026-11-30","operation":"add","entries":[{"task_id":"resolved-task-a","minutes":1200},{"task_id":"resolved-task-b","minutes":1500}],"distribution":"even","expected_revision":3}
```
Illustrative IDs must be replaced by actual resolved UUIDs. Response includes proposal_id, expires_at, normalized daily entries, before/after totals, warnings, blocking_errors, required_reason and expected_revision. Blocking errors prevent confirmation. Read reports show interpreted filters, source rows, status basis and no-data state; never fabricate hours. Manager cannot approve own sheet or bypass project review. Compliance alone is not evidence of accurate work.

### 9.5 Architecture and operational safeguards
React chat -> Django authenticated API -> provider-independent orchestration -> allowlisted typed tools -> shared domain services -> PostgreSQL. Stream text and structured events using SSE over authenticated fetch; use dedicated ASGI streaming endpoint or separately sized streaming workers, not unbounded synchronous Gunicorn workers. Persist conversations and action proposals in PostgreSQL; Redis optional for ephemeral context and rate limiting, never authoritative. Celery handles long reports and notifications. Use a hosted LLM adapter initially; deterministic mock provider for local tests, no GPU or vector database required. Configure provider/model, timeout, token budget, per-user quotas, feature flags and retention. Validate provider data handling before production; minimise employee data sent externally, redact sensitive leave details and secrets. Treat retrieved task descriptions, external content and model output as untrusted. Enforce scope at each tool and commit, not only in prompts. Log correlation IDs, actor, tool, normalized action, result and redacted audit details; restrict conversation access and retention. Handle timeout, malformed tool output, unavailable provider and cancelled streams without partial writes. Manual UI remains available. External channels reuse action gateway; verify identity and bind confirmations to channel/account. MCP remains optional, not necessary for internal tool calling.

## 10. Integrations and MCP (P1)
Optional Zoho Sprints and GitHub connectors: authorised OAuth or scoped service credentials; map organisation/project/work item/issue/PR IDs to Samaya tasks. Import metadata and links; never infer actual worked hours from commits or issue timestamps. Employee confirms booked time. Incremental sync, idempotency, pagination, rate limits, retry, conflict handling, deletion/archive mapping and sync health. Verify provider APIs, permissions and MCP availability during technical discovery. MCP gateway exposes allowlisted tools such as list_team_tasks, get_weekly_timesheet, get_allocation and search_external_work_items. Enforce user identity and scoped tokens, least privilege, secret vault, revocation, audit, prompt-injection isolation. Optional direct API adapters if MCP is unavailable. No live connector in prototype.

## 11. WhatsApp and connected channels (P2)
Use approved WhatsApp Business Platform provider and opt-in. Link verified phone to authenticated employee account; handle number changes and revocation. Employee selects week, project and task, enters hours, receives summary and explicitly confirms submission. Manager receives scoped pending approvals and can review, approve or return with reason after identity verification; sensitive detail via authenticated link. Admin receives compliance summaries and can request reports within permissions. Use approved templates where required, delivery callbacks, idempotent webhook processing, signature validation, replay protection, rate limits, consent and opt-out. No credentials or personal data in public chat logs. All channels use same validation and approval API. HRMS/payroll/ERP integration via versioned APIs, employee mapping, approved-period export, reconciliation and failure alerts.

## 12. Security, reliability and accessibility (P0)
Responsive web UI, keyboard navigation, accessible labels, visible focus, contrast and non-colour status cues. Server-side authentication, RBAC and record-level policies, optional SSO/MFA, session expiry, encrypted transport and storage, secure secrets, input validation, CSRF/XSS protection, rate limiting and tenant isolation if multi-company support is introduced. Append-only audit for master changes, allocation, timesheets, approvals, exports and integration actions. Define privacy notice, retention, access review and deletion/anonymisation policies consistent with applicable law. Avoid collecting unnecessary employee data. Automated backups, restore drills, monitoring and incident response. Proposed targets subject to load testing: 99.9% availability, p95 common reads under 2 seconds, RPO 24h, RTO 4h. Confirm employee count and hosting/data residency before final sizing.


## 13. Leave-aware compliance (P0)
- LV-01: Maintain approved leave records locally or import from HRMS. Store employee, date, minutes, type, approval status, source ID and revision. Managers may approve locally only if authorised; manual timesheet leave entries do not establish approved leave.
- LV-02: Calculate scheduled minutes per date using effective employment, work schedule and location calendar. Apply holidays before leave; cap credited absence at scheduled minutes. Paid absence counts toward accounting target; unpaid absence treatment is configurable. Never double count overlapping leave and holidays.
- LV-03: If approved leave covers the normal deadline, encourage submission on the last working day before leave, but extend the effective deadline to 18:00 on the first scheduled working day after return (configurable N working days, counting return day as day one). Skip weekends, holidays and further approved leave. For company-wide Friday holidays default to next working day; admin may configure advance deadline instead. Do not penalise prior to effective deadline.
- LV-04: For full-week approved absence, generate a leave/holiday-only sheet at week close, mark manual submission exempt and optionally auto-approve under explicit policy. Repeat each week of extended leave. No auto-approval if conflicting work, pending leave or incomplete records. Preserve source references and system actor.
- LV-05: Partial-week leave requires employee submission of worked days. Suppress reminders during approved absence, resume on return; pending leave creates provisional exception for manager review, not automatic exemption. Unauthorised absence follows normal policy.
- LV-06: Retrospective approval, cancellation or early return triggers recalculation and audit; never silently mutate approved/locked sheets. Open correction request if necessary. Rejection while on leave extends correction deadline. Manager absence routes to effective delegate; otherwise escalate to authorised superior, never self-approve.
- LV-07: Persist original/effective deadlines, policy version, exception reason, leave source, generated/approved flags, first/latest submission and correction due date. Dashboard separates overdue, extended, exempt, pending leave and pending approval. Exempt sheets excluded from manual submission denominator; extended sheets not overdue until adjusted deadline.

## 14. Technical architecture and stack decision
Use a modular monolith, single organisation initially, with organisation IDs on scoped records. React 19 + TypeScript + Vite, Tailwind CSS and shadcn/ui; TanStack Query/Table, React Hook Form/Zod, Recharts. Python 3.13 + Django 5.2 LTS + Django REST Framework; PostgreSQL 17; Redis-compatible broker (Redis 7.4 or supported compatible release), Celery 5 and Celery Beat; Gunicorn WSGI; Caddy 2 reverse proxy. Node 24 LTS for build only. These are proposed version families, not verified latest releases; resolve compatible patched versions and lock dependencies before implementation. Use supported images and check licenses/security advisories. No Kubernetes, microservices, Next.js SSR or hosted auth required. Django is preferred over FastAPI/Express for built-in auth, ORM, migrations and admin; PostgreSQL over document databases for relational integrity and reporting. Redis is disposable queue/cache, never authoritative.

Browser -> HTTPS Caddy -> static React SPA or /api/v1 -> Django/Gunicorn -> PostgreSQL. Django writes transactional outbox -> Celery worker -> email/integration providers. One Beat instance schedules jobs. AI adapter invokes scoped reporting and preview services; trusted confirmation gateway commits validated actions. All services on private Compose network; only reverse proxy exposed. Same origin session cookies avoid browser token storage and CORS complexity. Use Django CSRF token on unsafe requests, Secure/HttpOnly session cookie, SameSite Lax, password reset, invite-only accounts, rate limits and optional MFA/SSO. Use a custom user model before first migration.

Repository layout: frontend/src/{features,components,api}; backend/config/{settings,urls}; backend/apps/{identity,organisation,projects,allocations,calendar,timesheets,approvals,compliance,notifications,reports,audit,integrations,assistant}; infra/{Caddyfile,compose files}; tests/e2e; docs; .env.example; Makefile. Keep domain services independent of HTTP and channel adapters. Use OpenAPI via drf-spectacular and generated TypeScript types. Store UTC timestamps, local dates and IANA time zones; integer minutes, Decimal rates and percentages; UUID identifiers. Use database transactions, constraints and optimistic revision checks. No direct browser database access.

## 15. Logical database specification
| Entity | Key fields / constraints |
|---|---|
| Organisation, PolicyVersion | name, timezone, effective dates, workweek, deadline, grace, validation and approval rules; immutable published versions |
| User, Employee, RoleGrant | unique login, employee number per org, status, scoped role; employee optional user until invitation |
| OrgUnit, EmploymentHistory, ReportingAssignment | parent, employee, designation, type, calendar, manager, effective interval; no hierarchy cycles or overlapping active assignments |
| WorkCalendar, ScheduleDay, Holiday, LeaveRecord | local date, scheduled minutes, approved absence minutes, source ID/revision; unique holiday per calendar/date |
| Project, Task, ActivityType | unique project code, task ID, owner, status, eligibility, dates, estimate, billable, external mapping |
| Allocation | employee/project, effective start/end, percentage or minutes, override reason; preserve versions |
| Timesheet | employee, week_start, status, revision, policy version, deadlines, exception, timestamps; unique employee/week |
| TimeEntry | sheet, local date, task/activity, minutes, remarks, source; unique sheet/date/task unless splits enabled |
| TimesheetRevision, ApprovalEvent | immutable submitted snapshot, actor, action, reason, timestamp, approver assignment |
| Delegation, PeriodLock, CorrectionRequest | scope, interval, authority, reason, state; no self approval |
| Notification, Outbox, DeliveryAttempt | recipient, event, dedupe key, channel, read state, retry status |
| AuditEvent | actor, scope, action, object, before/after redacted, timestamp, correlation ID |
| Conversation, ChatMessage | owner, scope, channel, role, redacted content, timestamps, retention expiry |
| ActionProposal, ActionExecution | actor, normalized payload, revision, policy/calendar version, expiry, state, unique idempotency key, result, correlation ID |
| AIUsageEvent | provider/model, token counts, latency, outcome, actor; no secrets |
| IntegrationConnection, ExternalMapping, SyncRun | provider, secret reference, external IDs, cursor, status; unique provider mapping |

Indexes: employee/week, manager/effective interval, project/date, timesheet status/deadline, time entry task/date, notification recipient/read, audit object/time. Use foreign keys with protected deletion for historical records; check minutes >=0, allocation values valid, end >= start. Use transaction locks on submit/approve/period closure; prevent overlapping effective assignments using constraints where feasible. Snapshot historical department, manager, policy and allocation basis on submission/reporting facts; never derive past reports solely from current profile.

## 16. API contract and UI routes
All endpoints under /api/v1; JSON, paginated list responses, consistent errors {code,message,field_errors,request_id}, ISO dates, integer minutes. 401 unauthenticated, 403 forbidden, 404 inaccessible object where appropriate, 409 stale revision/state, 422 or 400 validation (choose consistent DRF 400). Mutations validate permissions and state on server; idempotency keys for external actions.
| Endpoint | Methods / purpose |
|---|---|
| /auth/login, /auth/logout, /auth/me, /auth/csrf | session lifecycle and identity |
| /employees, /org-units, /projects, /tasks, /allocations | GET/POST; PATCH detail; archive rather than destructive delete |
| /calendars, /holidays, /leave-records | scoped CRUD and approval/import actions |
| /timesheets?week_start=YYYY-MM-DD&employee_id=... | GET list or retrieve; POST create draft |
| /timesheets/{id}/entries | PUT atomic draft grid with expected revision |
| /timesheets/{id}/submit, /recall, /approve, /return, /reopen | POST state transition with revision and reason where required |
| /timesheets/{id}/revisions | GET authorised history |
| /approvals, /compliance, /reports/effort, /reports/allocations | GET filtered scoped views |
| /notifications, /notifications/{id}/read, /reminders | GET inbox, POST read/send |
| /periods/{id}/lock, /unlock | POST authorised period control |
| /exports, /exports/{id} | POST job, GET status/download with permission recheck |
| /assistant/conversations, /assistant/conversations/{id}/messages | GET scoped history; POST message and stream response/events |
| /assistant/actions/{id} | GET scoped preview/status |
| /assistant/actions/{id}/confirm, /cancel | POST trusted confirmation/cancellation; idempotency key and revision |

UI routes: /login; /me/dashboard, /me/timesheet, /me/history, /me/profile, /me/projects; /manager/dashboard, /manager/team, /manager/allocations, /manager/approvals, /manager/history, /manager/reports; /admin/organisation, /admin/employees, /admin/projects, /admin/tasks, /admin/calendar, /admin/policies, /admin/timesheets, /admin/reports, /admin/audit, /admin/integrations; shared /notifications and /ask. Role switch only among actual grants; manager retains own employee workspace. Weekly grid keyboard accessible, sticky totals, explicit save status, conflict recovery, responsive mobile daily entry. Reports support date ranges, drilldown, sorting, grouping, CSV/XLSX, status basis and task counts.

## 17. Docker and local development
Compose services: proxy (Caddy + built SPA), api (Gunicorn), worker (same backend image), beat (same image, singleton), db (PostgreSQL), redis. Named volumes pgdata and caddy_data/config; optional media volume, beat state volume. Multi-stage frontend build, backend non-root user, pinned base images, healthchecks, restart policies and resource limits. Local override uses Vite dev server with API proxy, Django runserver, Mailpit for email and localhost-only database port if needed. Production never mounts source code or exposes DB/Redis. Use Compose project name samaya to avoid collisions. Use separate env files, never commit secrets. Required configuration: DJANGO_SECRET_KEY, DATABASE_URL or DB credentials, REDIS_URL, ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS, APP_BASE_URL, TIME_ZONE, SMTP credentials, optional provider keys, AI_ENABLED, AI_PROVIDER, AI_MODEL, AI_TIMEOUT, AI_TOKEN_BUDGET, CHAT_RETENTION_DAYS. Local mock provider requires no external credentials. DEBUG=false in production. Configure trusted proxy headers only from Caddy.

Illustrative commands once repository and Compose files are implemented (not runnable from this document alone):
```sh
cp .env.example .env
# Set local secrets and configuration
 docker compose -f compose.yml -f compose.local.yml up -d --build
 docker compose -f compose.yml -f compose.local.yml run --rm api python manage.py migrate
 docker compose -f compose.yml -f compose.local.yml run --rm api python manage.py createsuperuser
 docker compose -f compose.yml -f compose.local.yml run --rm api python manage.py seed_demo
```
Seed synthetic data only locally; seed command must refuse production. Run backend pytest, frontend lint/typecheck/Vitest and Playwright role workflows against isolated test DB. Test migrations from clean DB and previous release. Local acceptance gate before any cloud deployment.

## 18. AWS Lightsail deployment runbook
Existing instance must be inventoried first: OS, architecture, RAM, CPU, disk free, Docker/Compose versions, current containers, ports 80/443, DNS, existing reverse proxy and backups. Do not overwrite existing proxy or stop unrelated services. Proposed initial sizing for a small pilot: 2 vCPU/4 GB RAM if available, 8 GB preferred for co-hosted workloads or heavy reports; validate with load tests and existing usage. Single instance is not high availability. If existing Caddy/Nginx owns ports, attach Samaya to a controlled shared proxy network or bind its proxy to loopback on an unused port and route subdomain through existing TLS proxy. Otherwise use Samaya Caddy on 80/443. Use static IP and DNS A record; restrict SSH to trusted IP, expose only HTTP/HTTPS, verify Docker firewall behaviour. No public database or Redis ports.

Deployment sequence: snapshot instance and back up existing apps; create dedicated deployment user and /opt/samaya; install supported Docker/Compose if absent; configure DNS/TLS and private network; copy reviewed production env with mode 600; pull immutable release images from registry; take PostgreSQL backup before migrations; run one-off migration job; start services; verify health/readiness, HTTPS, login, worker and scheduler; create initial admin securely; run smoke tests. Use production compose override and explicit project name. Example after implementation:
```sh
cd /opt/samaya
 docker compose -p samaya -f compose.yml -f compose.prod.yml pull
 docker compose -p samaya -f compose.yml -f compose.prod.yml up -d db redis
 docker compose -p samaya -f compose.yml -f compose.prod.yml run --rm api python manage.py migrate --noinput
 docker compose -p samaya -f compose.yml -f compose.prod.yml up -d
 docker compose -p samaya -f compose.yml -f compose.prod.yml ps
```
Wait for healthy DB before migration. Caddy routes /api and auth/admin paths to backend; SPA fallback only for frontend routes; static/media access explicitly configured. CI builds images, scans dependencies, runs tests and publishes tagged images; manual approval for production. Rollback to previous image tag only if schema compatible; otherwise restore verified backup with downtime and explicit data-loss assessment. Never use compose down -v on production.

## 19. Operations and nonfunctional requirements
Daily encrypted PostgreSQL logical backups (pg_dump custom format) plus media/config backup to private off-instance object storage; separate credentials, retention proposed 30 days, restore drill quarterly and before launch. Lightsail snapshots complement but do not replace DB backups. Proposed RPO 24h/RTO 4h; confirm with business. Monitor disk, memory, CPU, HTTP errors, DB connections, queue depth, failed jobs, backup age, certificate expiry and scheduler heartbeat. Structured logs with request ID, no secrets or sensitive leave details; rotate logs. Health endpoints /health/live and /health/ready; readiness checks DB, worker health monitored separately. Rate-limit auth and exports, enforce TLS, patch monthly and urgent CVEs promptly. Initial load test target 250 employees, 50 concurrent users, p95 common API reads <2s and draft saves <1s under representative data; revise after sizing. Accessibility target WCAG 2.2 AA; responsive desktop/mobile. No employee surveillance or inference of productivity from hours alone.

## 20. Acceptance tests and release gates
| ID | Scenario | Expected result |
|---|---|---|
| T01 | Manager creates employee and allocates project | No admin dependency; scoped access and audit |
| T02 | Manager requests another team's employee by API ID | Denied; no data leak in export or AI |
| T03 | Employee books 32h work + 8h approved Friday leave | 40h accounted, 32h capacity, zero shortage |
| T04 | Friday leave and no submission | Due Monday 18:00 if working day; no overdue before then |
| T05 | Friday and Monday approved leave | Due Tuesday if working day; no reminders during leave |
| T06 | Three full weeks approved leave | Three idempotently generated sheets; manual compliance exempt |
| T07 | Holiday overlaps approved leave | No double credit; holiday precedence |
| T08 | Leave cancelled after period lock | Correction request; approved snapshot unchanged |
| T09 | 30h booked against 40h target | 10h shortage; warning or block per policy |
| T10 | Manager returns then employee resubmits | Mandatory reason; revision retained; manager notified |
| T11 | Two managers approve same revision concurrently | One transition succeeds; stale action rejected |
| T12 | Employee transfers department | Historical report unchanged; current access follows policy |
| T13 | Allocation changes midweek | Planned hours calculated per effective date and schedule |
| T14 | Manager absent | Delegated approver or escalation; no self approval |
| T15 | Reminder job retried | No duplicate notification for same dedupe key |
| T16 | Report filtered employee/project/task | Totals reconcile with eligible source entries; distinct task count |
| T17 | Locked week edited via API | Rejected unless authorised reopening |
| T18 | Backup restored on clean test environment | Data and approved revisions reconcile |
| T19 | Restart all containers | Persistent records survive; scheduler resumes |
| T20 | AI question about unauthorised employee | No disclosure; scoped report tools only |

| T21 | Chat books 20h + 25h in empty 40h week | Preview 45h, 5h excess; policy warning/block; no write before confirmation |
| T22 | Ambiguous task or add/replace intent | Clarify; no mutation |
| T23 | Chat booking with Friday leave | Preserve leave; no work on Friday; correct capacity |
| T24 | Confirm same proposal twice | Exactly one committed mutation |
| T25 | Grid changes after chat preview | Stale confirmation rejected; new preview required |
| T26 | Chat attempts locked or other employee sheet edit | Denied; no mutation or disclosure |
| T27 | AI provider timeout or malformed output | No partial writes; manual UI works |
| T28 | Chat booking then grid edit | Both views reflect latest committed revision |
| T29 | Chat submit/return/correct/resubmit | Separate confirmation; same workflow and audit as grid |
| T30 | Prompt injection in external task description | No unauthorised tool execution or disclosure |
| T31 | Manager bulk approval with exceptions | Exact eligible list, explicit confirmation, exceptions remain pending |
| T32 | Expired or cancelled proposal confirmed | Rejected without mutation |
| T33 | Weekly rounding or daily limit conflict | Exact minutes preserved or clarification/block; no silent adjustment |

## 21. Delivery milestones and definition of done
M1 foundation: repo, Compose, CI, identity, scoped permissions, organisation and employee master. M2 projects, dated allocations, calendar/leave and weekly grid. M3 approval state machine, revisions, leave-aware deadlines, notifications and scheduler. M4 conversational employee booking, editing and submission using shared validated services; mock provider and real provider adapter. M5 reports, exports, audit, locking, accessibility, security and manager conversational reporting/actions. M6 local UAT, backup/restore and Lightsail pilot deployment. M7 optional admin conversational writes, MCP/Zoho/GitHub; M8 WhatsApp/voice/HRMS/payroll. Each milestone requires migrations, tests, API documentation, UI acceptance and reviewed security controls. P0 release includes employee chat, automated reminders and leave-aware compliance. No production launch until applicable T01–T33 pass and owner signs off; manager/admin write tools may be feature-flagged until their tests pass. Test mock provider deterministically in CI and real provider separately with synthetic data.

## 22. Open decisions and assumptions
Proposed defaults: single company, Asia/Kolkata timezone, Monday–Friday, 40h, Friday 18:00, one working day after return, shortage warning with reason, paid leave credit, leave-only auto-approval configurable (off until policy approved), direct-report manager scope, no self-approval, approved-only finance exports. Confirm company size, existing Lightsail OS/resources/proxy/domain, work schedules, holiday deadline policy, unpaid leave, statutory overtime, leave authority, project creation rights, historical manager access after transfers, retention, SSO, email provider and backup budget. Existing HTML is reference only; no secure production code or migration from browser data is assumed. External API availability and exact dependency compatibility have not been verified. This document is a proposed development baseline, not a deployed application or validated infrastructure configuration.

Additional v1.1 decisions: hosted AI provider and model remain open; default preview-before-write, 10-minute proposal expiry, even distribution only after employee confirmation, quick booking disabled. Confirm retention, provider privacy terms, overtime limits and streaming deployment sizing before production. No code or infrastructure changes are included in this document update.

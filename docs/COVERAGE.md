# Requirements coverage audit (REQUIREMENTS v1.1 vs. what is built)

Audit date 5 Dec 2026. Legend: ✅ built and tested · 🟡 partial · ❌ not built. "UI" = React screen; "API" = backend only.

## 1. Roles
| Role | Built as | Status |
|---|---|---|
| Employee | Default; own timesheet, history, notifications, Ask Samaya, profile | ✅ |
| Manager | `manager` grant + reporting line; approvals, team compliance, delegations, team chat tools | ✅ |
| Project manager | Label; real rights come from **project ownership**; **Project effort** screen (by person, task, week, budget burn; drafts never shown; other projects look non-existent) | ✅ (optional project-level approval of lines: ❌) |
| Finance | `finance` grant; approved-only org-wide reports/exports, read-only | ✅ |
| Administrator | `admin` grant; people, projects, allocations, holidays/leave, organisation/policy, roles, audit | ✅ |
| Delegate / acting approver | Delegations (UI + API), absent-manager escalation | ✅ |
| System (scheduler) | Celery beat + outbox | ✅ code, ❌ not run live |

Authorisation is a server-built Scope; out-of-scope IDs return 404 (no existence leak). `tests/test_rbac_matrix.py` asserts every endpoint × role.

## 2. Features by requirement area
| Area | Status | Notes |
|---|---|---|
| Identity: login, logout, session timeouts, lockout, uniform errors | ✅ | |
| Identity: invite, forgot/reset, change password, password policy | ✅ | HMAC tokens, single-use, 3-day |
| Identity: MFA (admin/finance), SSO | ❌ | Design requires MFA; recommended before go-live |
| Organisation: units, employees, effective-dated reporting lines, history | ✅ | UI: People, Organisation & policy |
| Organisation: locations, bulk CSV import, org-unit transfer API, profile-correction requests | ❌ | |
| Projects/tasks/activities (planned, ad hoc, default activities) | ✅ | UI: Projects & tasks; timesheet "+ Add activity" and "Ad hoc task" |
| Allocations: effective-dated %, peak-load capacity check, override reason | ✅ | UI: Allocations |
| Cost rates, budget variance dashboards | ❌ | |
| Holidays, leave, leave-sheet generation | ✅ | UI: Holidays & leave |
| Timesheet grid: autosave, optimistic revision, expected/booked/shortage/overtime, shortage reason | ✅ | |
| Timesheet: copy previous week | ✅ | Fills empty cells only; skips time-off rows |
| Timesheet: exempt-week UI, per-entry remarks UI | 🟡 | API/rules partly present; UI missing |
| Workflow: submit, recall, approve, return, reopen, lock, no self-approval | ✅ | Sheet-level reopen UI and project-level approval: ❌ |
| Deadlines, late flag, reminders, escalation, quiet hours | ✅ | Scheduler not run live |
| Notifications inbox + email outbox (retry/dead-letter) | ✅ | SMTP not tested live |
| Reports: effort, utilisation, compliance, planned-vs-actual; CSV export with formula guard | ✅ | Employee/project filters in UI, XLSX, approval-ageing/leave reports: ❌ |
| Ask Samaya (propose → confirm gateway, undo, quotas, injection handling) | ✅ | Mock provider tested; hosted LLM adapter not run live |
| Audit: hash-chained, append-only (DB triggers), admin view + verify | ✅ | |
| Integrations / MCP (P1), WhatsApp (P2) | ❌ | Out of current scope |
| Accessibility | 🟡 | axe-core WCAG A/AA clean on checked pages; no manual screen-reader audit |
| Security: CSRF, idempotency, CSP, headers, Argon2id, rate limits, no secrets in repo | ✅ | Postgres RLS ❌ |
| Backups, restore drill, runbook | ✅ | Drilled locally only |
| Deployment (compose, Caddy, scripts, CI) | 🟡 | Config validated; images never built here |

## 2b. Role flow checklist (verified by tests/test_role_flows.py and in the browser)
| Flow | Status |
|---|---|
| Admin: add people, grant/revoke roles, create projects/tasks/allocations, send password setup or reset link (link shown to the admin only when email fails, audited), deactivate and reactivate, change reporting line | ✅ |
| Manager: create projects (becomes owner), add tasks, allocate team members, add team members in own department, deactivate own reports, book own timesheet, approve/return team sheets, dashboard with team status and hours | ✅ |
| Team member: fill/submit/recall timesheet, copy last week, history, notifications, profile and change password, Ask Samaya, forgot password | ✅ |
| Gaps: managers cannot reset a password link into their own hands by design; self-service profile edits are limited to password (name, joining date and reporting line are managed by a manager/admin) | by design |

## 3. Screens
Employee: Dashboard, My timesheet, History, Ask Samaya, Notifications, Profile. Manager: Approvals, Team compliance, Delegations.
Insight: Reports & exports, Project effort (project owners, finance, admin). Administration (admin): People, Projects & tasks, Allocations, Holidays & leave, Organisation & policy,
Roles & access, Audit log. Auth: Login, Forgot, Set password. All routes are role-gated in the SPA and, independently, on the API.

## 4. Main gaps to decide on (ranked)
1. MFA for admin/finance. 2. Build and run the Docker images on a real host (first deploy). 3. SMTP configured and verified.
4. Postgres RLS backstop. 5. Remaining P0/P1 screens listed ❌/🟡 above. 6. Manual accessibility audit and automated browser tests.

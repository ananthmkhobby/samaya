# Test report

Run 5 Dec 2026 on a developer laptop (macOS, Python 3.13, PostgreSQL 16, Node, Vite 7). Not run on Lightsail.

## 1. Automated
| Check | Command | Result |
|---|---|---|
| Backend tests | `make test` (pytest, real PostgreSQL) | **161 passed** (10 s; includes project-effort scope tests, review-account command tests and per-role end-to-end flows in `tests/test_role_flows.py`) |
| RBAC matrix | `tests/test_rbac_matrix.py` — every endpoint × every role, in-scope vs out-of-scope (404) | pass |
| Admin API | `tests/test_admin.py` — employees, invites, projects, allocations, holidays/leave, org policy, roles, audit | pass |
| Auth | login/lockout, uniform forgot response, invite/reset single-use + weak-password rejection, change password | pass |
| Lint | `ruff check .` | clean |
| Dependency audit | `pip-audit -r requirements.txt` | no known vulnerabilities |
| Static security scan | `bandit -r apps config` | 2 low findings, both in the demo seeder (demo password constant, seeded RNG) — accepted |
| Frontend build | `npm run build` (tsc strict + vite) | passes; JS 395 kB (119 kB gz), CSS 16 kB |
| Compose | `docker compose config -q` for base + prod | valid |

## 2. Manual browser walkthrough (built-in browser, seeded data)
| Area | Result |
|---|---|
| Employee: login, autosave grid, shortage reason, submit/recall, add activity row (Training 2:00 saved and Booked updated), Ask Samaya preview → confirm, history, notifications | pass |
| Manager: pending approvals, approve, team compliance | pass |
| Admin: all seven administration screens; invite → set-password → login flow end-to-end; role-based navigation; logout | pass |
| Not exercised in browser this round | finance and project-manager sessions (covered by API RBAC tests), mobile viewport, Firefox/Safari |

## 3. Accessibility and CSP
* axe-core (WCAG 2.x A/AA) on checked pages: **0 violations** after fixing contrast tokens, status colours, avatar and progressbar name.
* Strict CSP (`script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'`) verified with a local CSP-enforcing server: no violations.
* Status uses text plus symbol, never colour alone; dialogs are native `<dialog>`.

## 4. Earlier milestone evidence
Backup/restore drill (encrypted, manifest tamper rejected), load test (60 users × 45 s, 0 errors, p95 ≤ 12 ms common reads on a laptop) — see RUNBOOK §0.

## 5. NOT tested (be aware)
Docker image builds and containers; Caddy config and automatic TLS; real SMTP delivery; Celery worker/beat running; hosted LLM adapter;
anything on Lightsail; load on Lightsail hardware; MFA/SSO/RLS (not built); automated end-to-end UI tests (none written);
manual screen-reader and keyboard-only audit; cross-browser; mobile devices.

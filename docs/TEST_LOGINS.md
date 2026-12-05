# Test logins (local / UAT demo data only)

Created by `python manage.py seed_demo` on an **empty** database with `DJANGO_DEBUG=1` on a non-production settings module.
The command refuses to run in production. Never create these accounts on a real deployment — production uses
`bootstrap_org` + email invitations.

Shared demo password for every account: `Samaya-Demo-2026!`

| Role | Email | Name | What to try |
|---|---|---|---|
| Administrator | admin@samaya.demo | Asha Admin | All screens incl. People, Projects, Allocations, Holidays & leave, Organisation & policy, Roles & access, Audit log; invite/deactivate users; grant roles |
| Manager | manager@samaya.demo | Manoj Manager | Approvals queue, Team compliance, Delegations; direct reports include employee@ and employee2@ |
| Manager | manager2@samaya.demo | Meera Manager | Second team — verifies a manager cannot see Manoj's reports (404) |
| Project manager | pm@samaya.demo | Priya ProjectManager | Owns project P01: project-scoped views; no org-wide admin |
| Finance | finance@samaya.demo | Farid Finance | Reports & exports (org-wide, read-only); no approvals/admin writes |
| Employee | employee@samaya.demo | Esha Employee | Timesheet grid, history, Ask Samaya, notifications, profile |
| Employee | employee2@samaya.demo | Eli Employee | Second employee for cross-user isolation checks |

Other seeded people (`user0000@demo.example` …) have unusable passwords.

## Reproduce
```bash
cd backend && export DJANGO_DEBUG=1 DJANGO_SETTINGS_MODULE=config.settings.local   # plus DB env vars per README
python manage.py migrate && python manage.py seed_demo
```
Frontend: `cd frontend && npm run dev` (proxies `/api` to the local backend), open the printed URL.

## Auth behaviours to verify
* 5 wrong passwords in 15 min → account locked (uniform error message).
* `/forgot` always replies the same text, whether or not the email exists.
* Invite/reset links are single-use and expire after 3 days; passwords must be ≥ 12 chars and pass Django validators.
* Idle session expires after 30 min; absolute limit 12 h; change-password keeps the current session only.

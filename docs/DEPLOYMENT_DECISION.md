# Deployment decision record: where to host Samaya

Status: decided (December 2026). Owner: platform/admin. Review again if usage, data sensitivity or the number of internal tools changes.

## 1. Context
* Samaya (timesheets) is a Docker Compose stack: PostgreSQL, Redis, Django API, Celery worker, Celery beat, Caddy proxy serving the React app.
* It holds timesheet, approval and audit data about employees (HR-adjacent, sensitive). A performance-management tool of similar sensitivity is planned next.
* Existing AWS Lightsail estate: a company website (about $20/month) and a CRM (about $20/month). The instance we first looked at has **1 GB RAM, 2 vCPU, 40 GB SSD** and already runs an application.
* DNS is in Cloudflare; the public name is `samaya.xperimentor.science`.

## 2. Options considered
| # | Option | Verdict |
|---|---|---|
| A | Co-host Samaya on the existing 1 GB Lightsail instance (shared-proxy mode) | Rejected |
| B | New dedicated Lightsail instance for Samaya (2 GB or 4 GB) | **Chosen** |
| C | EC2 + Docker | Not now; revisit if we need IAM roles, VPC, load balancer or autoscaling |
| D | ECS/Fargate, App Runner, Kubernetes | Rejected: poor fit (database, Redis, worker and scheduler) and more effort than two internal tools justify |
| E | One shared larger instance for both HR tools | Possible later for small tools; not preferred |

## 3. Why not the existing 1 GB instance (option A)
* **Capacity:** Samaya's containers are capped at about 2.7 GB in total, and the first image build needs more than 1 GB. On 1 GB RAM the build or the stack would run out of memory.
* **Blast radius:** an out-of-memory event would take the existing application down with it. Swap would hide the problem and make both apps slow.
* **Data mixing:** the existing apps are customer-facing or public; Samaya holds employee data. We do not want a bug or compromise in the public apps to sit next to it.
* A shared-proxy mode was added to the repo (loopback port 8080, real client IP through Cloudflare) so co-hosting remains possible on a larger host, but it is not the choice here.

## 4. Why a new dedicated Lightsail instance (option B)
### Cost
* Lightsail is a flat per-instance price that includes SSD, a data-transfer allowance and a static IP while attached; the monthly bill is predictable.
* A comparable EC2 2 GB instance is billed in parts (compute, EBS disk, public IPv4, data transfer) and usually lands in the same range or higher, unless a 1- or 3-year Savings Plan is used. Reservations only pay off for stable, long-lived servers across many instances.
* At our size (two internal tools) two 2 GB instances cost about the same as one 4 GB instance, so isolation costs little extra.
* Prices change: verify against the current Lightsail plan list and the AWS EC2 pricing calculator for the region before ordering.

### Maintenance
* Per-instance upkeep is real (OS patches, backups, monitoring, renewals), so we standardise: Ubuntu 24.04, `infra/lightsail_setup.sh`, the same Compose layout, automatic security updates, Lightsail automatic snapshots plus encrypted S3 backups (`infra/backup_in_compose.sh`), an uptime alert, and one inventory list (instance, subdomain, static IP, owner).
* Upgrades and rollbacks are isolated: a bad Samaya release cannot break the website or CRM, and any instance can be resized or removed independently.
* Because everything is containerised, moving to EC2 or another host later is a redeploy, not a rewrite.

### Security
* Separate machine, firewall and secrets for employee data; compromise or misconfiguration elsewhere does not reach it.
* Firewall: 80 and 443 open, SSH only from trusted IPs, the database and Redis publish no ports (verified in `compose.prod.yml`).
* Samaya's own Caddy terminates TLS and applies HSTS, a strict CSP and an IP allow-list on `/admin/`.
* A static IP removes the risk of the address changing on restart, which would break DNS.

## 5. Implications and settings chosen
* Instance: Ubuntu 24.04 LTS, at least 2 GB RAM (4 GB if comfortable headroom is wanted), 40 GB or more SSD, static IP attached.
* Cloudflare record: `A samaya` to the static IP, set to **DNS only (grey cloud)** at first. With the orange (proxied) cloud, the app would see Cloudflare's addresses as client IPs, which weakens login throttling and the `/admin` allow-list. Proxying can be enabled later after adding Cloudflare's IP ranges to the trusted proxies.
* Deploy from the `test` branch first, then `prod`; steps are in `docs/DEPLOY_LIGHTSAIL.md` (standard mode, sections 1-9).

## 6. Known risks that remain
* Single server: an instance failure means downtime until restore from snapshot or backup.
* PostgreSQL runs in a container on the same host. Before the data is business-critical, move to a managed database (Lightsail Managed Database or RDS) for automated backups and point-in-time recovery; Samaya needs only a `DB_HOST` and credentials change.
* The Docker images, TLS issuance, SMTP and the Celery worker have not yet been run on a real host (see `docs/TEST_REPORT.md`); the first deploy is the rehearsal.
* MFA is not built; the app database role is a superuser (should become a least-privilege role); row-level security is not built (see `docs/COVERAGE.md`).

## 7. When to revisit
* A second internal tool of similar size (e.g. performance management): keep a separate instance unless it is small and low-risk.
* More than a few hundred active users, or a need for high availability: move the database to a managed service, then consider EC2 with a load balancer.
* Many instances with steady load: reservations or Savings Plans on EC2 may become cheaper than per-instance Lightsail plans.

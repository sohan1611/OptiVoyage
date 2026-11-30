# Security and operations

What the API enforces today, how to configure it, and the drills to run before connecting
real supplier or customer data. The public demo holds only simulated inventory and no
personal data.

## Request protection

| Control | Default | Setting (`OPTIVOYAGE_…`) |
|---|---|---|
| Request body limit (JSON) | 1 MB | `MAX_REQUEST_BYTES` |
| Upload limit (imports) | 20 MB total, 20 files | `IMPORT_MAX_BYTES`, `IMPORT_MAX_FILES` |
| Requests per client per minute | 1,200 | `RATE_LIMIT_REQUESTS_PER_MINUTE` (0 disables) |
| Changes (POST/DELETE) per client per minute | 120 | `RATE_LIMIT_WRITES_PER_MINUTE` (0 disables) |
| Concurrent compute | bounded worker pool and queue | `JOB_WORKERS`, `JOB_QUEUE_CAPACITY` |
| Assistant | per-client and per-server daily limits | `ASSISTANT_*` |

Oversized bodies are rejected with `413` before parsing; limits return `429` with
`Retry-After`. Clients are identified by the first `X-Forwarded-For` hop (set by the
hosting proxy), else the socket address. Long computations run as jobs with progress,
cancellation and a retention TTL rather than as long requests. Limits are in-process; run
one API instance per limit domain or move them to a shared store when scaling out.

## Browser and transport

- CORS allows only `CORS_ORIGINS`, the methods GET/POST/DELETE/OPTIONS and the headers the
  console sends; credentials are never allowed.
- Every response carries `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, a restrictive `Permissions-Policy`, a
  `Content-Security-Policy` of `default-src 'none'` (except the interactive API docs) and,
  when `ENVIRONMENT=prod`, `Strict-Transport-Security`.

## Logging and monitoring

- Access log lines record method, route template, status, duration and a request ID
  (`X-Request-ID`, echoed or generated). They never contain bodies, query values,
  credentials or uploaded content.
- Job failures log `Job failed job_id=… kind=…` at error level: alert on that line.
- `GET /api/v1/health` is liveness (process up). `GET /api/v1/ready` is readiness: dataset
  loaded, database reachable, job workers running, plus job totals (active, succeeded,
  failed, canceled). Render's health check uses readiness.

## Secrets

Secrets live only in the hosting provider's environment variables, never in the repository:
the database URL and the assistant endpoint keys. Keys are held as secret strings,
redacted from assistant traffic and never logged.

## Backups and restore drill

```bash
python -m optivoyage_api.backup export --database-url "$OPTIVOYAGE_DATABASE_URL" --out backup.jsonl
python -m optivoyage_api.backup restore --database-url sqlite:///restore-check.db --source backup.jsonl
```

Export writes a header with per-table row counts; restore loads into an empty, migrated
database in one transaction and fails if counts differ or the target is not empty.
`api/tests/test_security.py::test_backup_restore_drill` runs this drill in CI. PostgreSQL
deployments should also schedule native `pg_dump` backups and rehearse a restore monthly.

## Identity, roles and tenants

`OPTIVOYAGE_AUTH_MODE=off` (the public demo) puts every request in the `demo` tenant and
takes the role from the `X-OptiVoyage-Demo-Role` header (default `buyer`). It exists so
reviewers can walk through approvals; it is not authentication.

`OPTIVOYAGE_AUTH_MODE=token` requires `Authorization: Bearer <token>`. Configure tokens as
SHA-256 digests only, for example:

```bash
OPTIVOYAGE_AUTH_TOKENS='[{"tenant":"acme","user":"asha","role":"buyer","token_sha256":"<sha256 hex>"}]'
```

| Role | Can |
|---|---|
| analyst | read, create plans and analyses |
| buyer | analyst + operate live sessions, draft and submit orders |
| approver | read, approve or reject orders, read the audit trail |
| admin | everything, including publishing imported datasets |

Plans, frontiers, backtests, sessions, jobs, orders and audit entries belong to a tenant;
another tenant's records answer `404`. Precomputed sample reports are shared read-only.
Each tenant may run at most `MAX_ACTIVE_JOBS_PER_TENANT` computations at once (`429`).
`GET /api/v1/me` returns the caller's tenant, role and permissions.

## Procurement approvals

`POST /api/v1/orders` drafts one order per supplier from a saved plan (idempotent with
`Idempotency-Key`). Submitting approves automatically below `APPROVAL_THRESHOLD_INR`
(default ₹10 L); larger orders wait for an approver, who can never be the person who
drafted or submitted them. Rejections need a reason. Every transition checks
`expected_version` and revalidates that no offer expired before the as-of week. Approved
orders are decision records: supplier submission stays disabled until an authorized
integration exists.

## Audit trail

Every create and transition appends an entry with tenant, user, role and a SHA-256 hash
chained to the previous entry. Database triggers reject UPDATE and DELETE on `audit_log`.
`GET /api/v1/audit` (approver, admin) returns the tenant's entries and whether the whole
chain verifies.

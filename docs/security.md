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

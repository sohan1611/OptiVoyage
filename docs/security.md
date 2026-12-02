# Security and operations

What the API enforces today, how to configure it, and the drills to run before connecting
real supplier or customer data. The public demo workspace holds simulated inventory.
Signed-in accounts are stored separately in their own workspaces.

## Request protection

| Control | Default | Setting (`OPTIVOYAGE_…`) |
|---|---|---|
| Request body limit (JSON) | 1 MB | `MAX_REQUEST_BYTES` |
| Upload limit (imports) | 20 MB total, 20 files | `IMPORT_MAX_BYTES`, `IMPORT_MAX_FILES` |
| Requests per client per minute | 1,200 | `RATE_LIMIT_REQUESTS_PER_MINUTE` (0 disables) |
| Changes (POST/PATCH/DELETE) per client per minute | 120 | `RATE_LIMIT_WRITES_PER_MINUTE` (0 disables) |
| Concurrent compute | bounded worker pool and queue | `JOB_WORKERS`, `JOB_QUEUE_CAPACITY` |
| Assistant | per-client and per-server daily limits | `ASSISTANT_*` |

Oversized bodies are rejected with `413` before parsing; limits return `429` with
`Retry-After`. Clients are identified by the first `X-Forwarded-For` hop (set by the
hosting proxy), else the socket address. Long computations run as jobs with progress,
cancellation and a retention TTL rather than as long requests. Limits are in-process; run
one API instance per limit domain or move them to a shared store when scaling out.

## Browser and transport

- CORS allows only `CORS_ORIGINS`, the methods GET/POST/PATCH/DELETE/OPTIONS and the headers the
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
the database URL, account signing secret and assistant endpoint keys. Render generates
and stores the account signing secret. The deployment guide covers the pooled database
URL and direct migration fallback. [Neon Postgres](deploy.md#neon-postgres)

## Backups and restore drill

```bash
python -m optivoyage_api.backup export --database-url "$OPTIVOYAGE_DATABASE_URL" --out backup.jsonl
python -m optivoyage_api.backup restore --database-url sqlite:///restore-check.db --source backup.jsonl
```

Export writes a header with per-table row counts; restore loads into an empty, migrated
database in one transaction and fails if counts differ or the target is not empty.
`api/tests/test_security.py::test_backup_restore_drill` runs this drill in CI. PostgreSQL
deployments on Neon Free have a short point-in-time restore window. [Neon Free plan](https://neon.com/blog/neon-free-plan-1-gb-per-project)

Keep periodic exports outside Neon and rehearse a restore monthly. Restrict and encrypt
the backup files since they contain account emails and password hashes. Use the direct
URL for native `pg_dump` backups.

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
`GET /api/v1/me` returns the caller's sign-in state, email where applicable, tenant,
role and permissions.

### Built-in accounts

Set `OPTIVOYAGE_AUTH_MODE=accounts` to offer optional sign-in. Requests without
`Authorization` use the demo identity and its role header. An invalid, expired or
revoked Bearer token returns `401`. `GET /api/v1/meta` reports account sign-in at
`capabilities.accounts.available` and registration at
`capabilities.accounts.signup_available`.

- `POST /api/v1/auth/register` takes an email and password and creates a personal
  `user-<12 hex>` workspace with the admin role. Set `OPTIVOYAGE_ALLOW_SIGNUP=false`
  to close registration. Passwords must have 10 or more characters and pass a common
  password check. The API stores salted scrypt hashes.
- `POST /api/v1/auth/login` issues a signed access token for 12 hours. Five failed
  attempts lock an account for 15 minutes. Wrong passwords, unknown accounts and
  locked accounts receive the same error as accounts without a password. Per-client
  rate limits also apply.
- `POST /api/v1/auth/password` takes `current_password` and `new_password`.
  A signed-in account without a password can send just `new_password` to set its
  first password. Both operations revoke all sessions. `POST /api/v1/auth/logout`
  also revokes all sessions for the caller.

### Google sign-in

1. In Google Cloud Console, configure an **External** OAuth consent screen with the
   app name **OptiVoyage**, a support email, and the `openid`, `email` and `profile` scopes.
2. Under **Credentials**, create an **OAuth client ID** for a **Web application**.
   Add `https://optivoyage-web.onrender.com` and `http://localhost:5173` as Authorized
   JavaScript origins.
3. Set the public ID as `OPTIVOYAGE_GOOGLE_CLIENT_ID` on the Render API service
   with `OPTIVOYAGE_AUTH_MODE=accounts`. No client secret is needed.
   [Google Identity Services setup](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid)

`POST /api/v1/auth/google` exchanges a Google ID token for an OptiVoyage session.
The API verifies the RS256 signature against Google's cached signing keys and
checks the audience, issuer, expiry, issue time, subject and verified email.
Returning users are identified by their Google subject. A first Google sign-in
links a previously unlinked account with the same lower-cased email. Any
stored password is removed, all prior sessions are revoked, and the audit trail
records the link. Password registration does not verify email ownership, so
retaining the old password would let someone who registered that email before
its owner keep access.

Google's verified-email claim for a third-party address can reflect earlier
verification even after mailbox ownership changes. The automatic linking policy
uses that claim for those addresses too.
[Google ID token verification](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token)

With public sign-up closed, users can still sign into linked accounts or link
existing accounts. Google sign-in uses the normal per-client rate limits.
`GET /api/v1/meta` advertises the capability and public client ID, and
`GET /api/v1/me` lists the account's configured sign-in methods.

### Team membership and account recovery

An account admin can list members with `GET /api/v1/admin/users` and change their
roles with `PATCH /api/v1/admin/users/{id}` within the admin's own workspace.

For cross-tenant moves or password recovery, first enroll an operator account with an
email the operator controls and verify the returned account ID by signing in. Then set
`OPTIVOYAGE_BOOTSTRAP_ADMIN_EMAIL` to that enrolled admin's email in Render and redeploy.
Signup does not verify email ownership. Confirm the operator controls the existing
account before assigning bootstrap access. The configured address is reserved from
further registration.

- To promote a user to a team, look up their account ID and have the bootstrap admin
  send `PATCH /api/v1/admin/users/{id}` with a body such as
  `{"tenant":"acme","role":"buyer"}`. The change revokes existing tokens. After signing
  in again, the user sees the team workspace. Existing records stay with their
  original workspace. The `demo` tenant is publicly accessible.
- For a forgotten password, verify the user's identity through an established
  channel. Have the bootstrap admin send the same PATCH request with `new_password`
  set to a unique temporary password. The API clears lockout and revokes the user's
  tokens. Share the temporary password privately and have the user sign in and
  change it immediately. There is no password-reset email.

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
chain verifies. Account creation, successful and failed sign-ins, password changes,
and role changes add audit entries without credential data.

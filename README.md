# DB Sentinel

DB Sentinel is an internal **Database Health & Operations Monitoring Portal** for a banking Platform Engineering team. It provides a single place to catalogue PostgreSQL instances, verify connectivity, and run read-only health checks and review platform and monitoring status.

> **Release 1 is PostgreSQL-only.** Step 3 adds the PostgreSQL health check engine and manual health checks (via API). Scheduled checks, alerting, and the Health Checks UI are **not** implemented yet.

## Current status — Step 3: PostgreSQL Health Check Engine

This repository contains the completed Steps 1–2 plus Step 3:

- **Database inventory** — `database_profiles` table and REST endpoints (`GET/POST /api/databases`, `GET/PUT/DELETE /api/databases/{id}`, `POST /api/databases/{id}/test-connection`) with Pydantic validation, SQLAlchemy models, a repository layer, and a service layer.
- **Credential security** — passwords are encrypted at rest with Fernet (`CREDENTIAL_ENCRYPTION_KEY`) or replaced by external secret references (`env:VARIABLE_NAME`); credentials are never returned by the API and never logged.
- **Outbound connection policy** — every destination is checked against `ALLOWED_DATABASE_HOSTS` and `ALLOWED_DATABASE_PORTS` at registration and again when testing or running a health check; connections use a bounded timeout and the profile's TLS mode (`disable`, `prefer`, `require`, `verify-full`).
- **Real connection testing** — Test Connection opens a short-lived `psycopg` connection to the registered PostgreSQL instance and reports success/failure, latency, server version, and a sanitized error code and explanation.
- **Health check engine (Step 3)** — modular read-only diagnostic engine running seven checks (connectivity, connection utilization, database size, long-running queries, blocking sessions, replication health, database activity). Manual runs are persisted in `health_check_runs` / `health_check_results` and exposed via `POST/GET /api/databases/{id}/health-checks` and `GET /api/databases/{id}/health-checks/{runId}`. Each check returns name, category, status, actual value, expected threshold, description, recommendation, execution timestamp, execution duration, and error details.
- **Read-only and bounded** — every health-check SQL statement passes a read-only allowlist guard (single `SELECT`/`WITH`/`SHOW`, no data-changing keywords or administrative functions), the monitoring session sets `default_transaction_read_only = on`, and queries are bounded by statement, lock, and connection timeouts. Missing privileges are reported as `UNKNOWN` with a clear explanation, never as a database failure.
- **Database Inventory page** — searchable/filterable table (name, environment, hostname, port, database type, connection status, monitoring status, last checked, actions), Add/Edit modals, Delete confirmation, Test Connection action and result dialog.
- **Demo mode** — `DEMO_MODE=true` seeds six fictional, read-only mock profiles that are clearly labelled Mock; mock results are simulated and never mixed with live results.

## Architecture

```
Browser
  │  http://localhost:8080
  ▼
frontend container (nginx + built React SPA)
  │  /api/*  (reverse proxy, internal network "edge")
  ▼
backend container (FastAPI / uvicorn, runs `alembic upgrade head` on start)
  │  postgresql+psycopg  (internal network "app")
  ▼
db container (PostgreSQL 17, named volume "postgres-data")
```

- Only the frontend port is published to the host. The API and database are not exposed by Compose.
- The backend stays a single deployable modular monolith: routes → services → repositories → SQLAlchemy models, with adapters isolating outbound connections (`MockConnectionTester`, `PostgresConnectionTester`, `PostgresHealthAdapter`, `MockHealthAdapter`) and `app/health/` holding the check engine, SQL-free check modules, error classification, query masking, and status aggregation.
- The frontend never talks to a monitored database; it only consumes DB Sentinel's own API. The backend only opens an outbound PostgreSQL connection when **Test Connection** or a manual health check is requested for a live profile.

## Repository layout

```
.
├── backend/
│   ├── alembic/                  # Alembic environment and versions
│   ├── app/
│   │   ├── adapters/             # mock.py, postgres.py, postgresql.py, base.py (connection test + health data adapters)
│   │   ├── api/routes/           # health.py, overview.py, databases.py, health_checks.py
│   │   ├── core/                 # config, logging, errors, middleware, credentials, policies
│   │   ├── db/                   # base, session, models/ (database_profile, health_check, app_setting)
│   │   ├── health/              # engine.py, models.py, protocols.py, errors.py, sanitize.py, utils.py
│   │   │   └── checks/           # connectivity, connections, storage, queries, locks, replication, activity
│   │   ├── repositories/         # database_profiles.py, health_checks.py
│   │   ├── schemas/              # Pydantic request/response models (camelCase JSON)
│   │   ├── services/             # database_profiles.py, health_checks.py, overview.py
│   │   └── main.py               # create_app(), lifespan, demo seeding, handlers
│   ├── scripts/start.sh          # migrate, then start uvicorn
│   ├── tests/                    # pytest suite
│   ├── Dockerfile
│   └── pyproject.toml
├── frontend/
│   ├── src/
│   │   ├── api/                  # fetch client, types, TanStack Query hooks
│   │   ├── app/                  # AppShell, Sidebar, Topbar, navigation, queryClient
│   │   ├── components/           # DemoBanner, MockBadge, EmptyState, status, ui/ (dialog, input, select…)
│   │   ├── features/
│   │   │   ├── inventory/        # InventoryPage, DatabaseFormDialog, DeleteDatabaseDialog, TestConnectionDialog
│   │   │   └── overview, health-checks, settings, not-found
│   │   ├── lib/                  # cn, env, formatters
│   │   ├── test/                 # Vitest + Testing Library setup and tests
│   │   ├── router.tsx
│   │   └── App.tsx, main.tsx, index.css
│   ├── Dockerfile, nginx.conf
│   └── package.json, vite.config.ts, tsconfig.json, components.json
├── ops/monitored-db/             # Reserved for local "monitored" database assets
├── docker-compose.yml
├── .env.example
└── README.md
```

## Quick start with Docker Compose

**Prerequisites:** Docker Engine with the Compose v2 plugin (`docker compose version`). Docker is not installed on the current development machine, so Compose has not been executed yet; the steps below are the intended workflow.

1. Create your local environment file, set a strong `POSTGRES_PASSWORD`, and replace the sample `CREDENTIAL_ENCRYPTION_KEY` with your own Fernet key:

   ```bash
   cp .env.example .env
   # edit .env:
   #   POSTGRES_PASSWORD=...
   #   CREDENTIAL_ENCRYPTION_KEY=$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
   ```

2. Build and start all services:

   ```bash
   docker compose up --build
   ```

   Startup order is enforced by health checks: `db` becomes healthy → `backend` runs `alembic upgrade head`, seeds demo profiles when `DEMO_MODE=true`, and becomes healthy on `/api/health` → `frontend` starts.

3. Open the portal at **http://localhost:8080** (change `FRONTEND_PORT` in `.env` to use another port).

4. Verify connectivity:

   ```bash
   curl http://localhost:8080/api/health
   ```

   Example response with `DEMO_MODE=true` and a reachable application database:

   ```json
   {
     "status": "ok",
     "service": "DB Sentinel API",
     "version": "0.3.0",
     "environment": "development",
     "mockMode": true,
     "dataSource": "mock",
     "database": { "status": "connected" },
     "timestamp": "2026-12-17T04:20:09.317106Z"
   }
   ```

### Useful Compose commands

```bash
docker compose ps                      # service and health status
docker compose logs -f backend         # structured JSON logs
docker compose exec backend alembic current
docker compose exec backend alembic check
docker compose down                    # stop, keep the database volume
docker compose down -v                 # stop and delete the database volume (destructive)
```

The database volume is named `db-sentinel-postgres-data`, so profiles, connection-test results, and settings survive `docker compose down`, rebuilds, and container restarts. On restart with `DEMO_MODE=true` the six demo profiles are looked up by name and not duplicated.

## Environment variables

| Variable | Default | Used by | Purpose |
| --- | --- | --- | --- |
| `APP_ENV` | `development` | backend | `development`, `test`, `staging`, or `production`; reported by `/api/health` |
| `LOG_LEVEL` | `INFO` | backend | `CRITICAL`, `ERROR`, `WARNING`, `INFO`, or `DEBUG` |
| `DOCS_ENABLED` | `true` | backend | Serves Swagger UI at `/docs` and OpenAPI at `/openapi.json` (local development only; set `false` for shared environments) |
| `DEMO_MODE` | `false` (`.env.example`: `true`) | backend | When `true`, seeds and displays fictional read-only mock profiles and reports `mockMode: true` / `dataSource: "mock"` |
| `CREDENTIAL_ENCRYPTION_KEY` | *(none; required for password credentials and Compose)* | backend | Fernet key used to encrypt live profile passwords; validate with `Fernet(key)` at startup |
| `ALLOWED_DATABASE_HOSTS` | `localhost,127.0.0.1,::1` | backend | Comma-separated outbound allowlist: exact hostnames, `*.wildcard.suffix`, IPs, or CIDRs |
| `ALLOWED_DATABASE_PORTS` | `5432` | backend | Comma-separated outbound port allowlist: single ports or `low-high` ranges |
| `CONNECTION_TIMEOUT_SECONDS` | `5` (1–30) | backend | Connect timeout for live Test Connection and health-check sessions |
| `HEALTH_CHECK_STATEMENT_TIMEOUT_MS` | `5000` (100–60000) | backend | Per-query `statement_timeout` applied to the health-check monitoring session (also sets a ≤2 s `lock_timeout`) |
| `CONNECTION_UTILIZATION_WARN_PCT` / `CONNECTION_UTILIZATION_CRITICAL_PCT` | `70` / `85` | backend | Connection utilization warning (≥) and critical (>) thresholds; warn must be lower than critical |
| `LONG_RUNNING_QUERY_WARN_SECONDS` / `LONG_RUNNING_QUERY_CRITICAL_SECONDS` | `60` / `300` | backend | Long-running query warning (>) and critical (>) thresholds for non-idle client queries |
| `BLOCKING_SESSION_CRITICAL_SECONDS` | `300` | backend | Blocking duration above which the blocking-sessions check becomes CRITICAL (any blocking is WARNING) |
| `REPLICATION_LAG_WARN_SECONDS` / `REPLICATION_LAG_CRITICAL_SECONDS` | `30` / `120` | backend | Replication lag thresholds applied to the largest of write/flush/replay lag |
| `REPLICATION_WAL_RETENTION_WARN_BYTES` / `REPLICATION_WAL_RETENTION_CRITICAL_BYTES` | `1073741824` / `5368709120` | backend | Retained WAL thresholds per replication slot (1 GiB / 5 GiB); warn must be lower than critical |
| `FRONTEND_PORT` | `8080` | compose | Host port published for the frontend container |
| `VITE_APP_ENV` | `development` | frontend build | Environment pill shown in the topbar |
| `POSTGRES_DB` | `db_sentinel` | db, backend | Application database name |
| `POSTGRES_USER` | `sentinel` | db, backend | Application database user |
| `POSTGRES_PASSWORD` | *(required)* | db, backend | Application database password; Compose refuses to start without it |
| `POSTGRES_HOST` | `localhost` | backend (local dev) | Compose overrides this to `db` |
| `POSTGRES_PORT` | `5432` | backend (local dev) | Compose overrides this to `5432` on the internal network |

Additional backend-only settings (not needed for Compose): `DATABASE_URL` (takes precedence over the discrete `POSTGRES_*` values; accepts `postgresql://` or `postgresql+psycopg://`), `CORS_ORIGINS` (comma-separated), and `API_PREFIX` (default `/api`).

No credentials are hard-coded in source, Dockerfiles, or Compose. `.env` is git-ignored; only `.env.example` with placeholder/sample values is tracked.

## API

All endpoints are mounted under `/api`.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Service and application-database health, plus `mockMode` / `dataSource` reflecting `DEMO_MODE`. |
| `GET` | `/api/overview` | Overview snapshot: `mockMode`, `dataSource`, `generatedAt`, `summary` counts, `attention` items, and `recentChecks`. |
| `GET` | `/api/databases` | List active profiles. Query params: `search` (name, host, database name, owner team; `%`/`_` are matched literally), `environment` (`production`/`uat`/`development`), `connectionStatus` (`CONNECTED`/`FAILED`/`UNKNOWN`). Returns `{ items, total, demoMode, generatedAt }`. |
| `POST` | `/api/databases` | Register a live PostgreSQL profile (201). Requires exactly one of `password` or `secretReference` (`env:VARIABLE_NAME`). |
| `GET` | `/api/databases/{id}` | Fetch one profile (404 if archived, unknown, or a mock profile while `DEMO_MODE=false`). |
| `PUT` | `/api/databases/{id}` | Partially update a profile. Changing host/port/database/username/TLS mode or rotating the credential resets connection-test state. Demo profiles return `403 demo_profile_read_only`. |
| `DELETE` | `/api/databases/{id}` | Soft-delete (archive) a profile and return `204`. Demo profiles return `403 demo_profile_read_only`. |
| `POST` | `/api/databases/{id}/test-connection` | Test connectivity. Live profiles are re-checked against the outbound policy, then connected to with `psycopg`. Returns `{ profileId, success, latencyMs, serverVersion, errorCode, errorMessage, dataSource, simulated, testedAt }` and persists the result on the profile. Mock profiles use the mock adapter only. |
| `POST` | `/api/databases/{id}/health-checks` | Run a manual health check (201). Live profiles are re-checked against the outbound policy (403 `destination_not_allowed`), connect with the read-only monitoring session, execute all seven checks, and persist the run plus per-check results. Mock profiles use the simulated adapter only. Disabled profiles return `409 database_disabled`. |
| `GET` | `/api/databases/{id}/health-checks` | List persisted runs for a profile, newest first. Query param: `limit` (1–50, default 20). Returns `{ items, total }`, each item including its ordered `results`. |
| `GET` | `/api/databases/{id}/health-checks/{runId}` | Fetch one run with all per-check results (404 `health_check_not_found` for unknown runs, 404 `database_not_found` for unknown/hidden profiles). |
| `GET` | `/docs`, `/openapi.json` | Interactive docs when `DOCS_ENABLED=true` (available on `http://localhost:8000` during local backend development, not published by Compose). |

### Connection test error codes

`connection_timeout`, `authentication_failed`, `database_not_found`, `insufficient_privileges`, `server_unavailable`, `too_many_connections`, `dns_failure`, `tls_error`, `connection_refused`, `network_unreachable`, `connection_failed`, `credential_unavailable` (no encryption key configured), `credential_decryption_failed`, and `secret_unavailable` (referenced environment variable missing/empty). Error messages are sanitized and never include the password; policy denials at test time return `403 destination_not_allowed`.

Errors use `application/problem+json` (RFC 7807 style) with `type`, `title`, `status`, `detail`, `code`, `instance`, and `requestId`; validation errors add a sanitized `errors` list. Unhandled errors return a generic message and never leak internals. Every response carries an `X-Request-ID` header, and each request logs a single JSON line with method, path, status, duration, and request ID.

## Health checks (Step 3)

`POST /api/databases/{id}/health-checks` runs every registered check in a fixed order and stores a `health_check_runs` row plus seven `health_check_results` rows. Each result carries the normalized fields required for review: check name, category, status, actual value, expected threshold, description, recommendation, execution timestamp (`executedAt`), execution duration (`durationMs`), and error details (`errorCode` / `errorDetails`), plus numeric value/unit/thresholds and structured `details` for the UI.

| # | Check (`metric_key`) | Category | Source | Outcome logic |
| --- | --- | --- | --- | --- |
| 1 | Connectivity (`connectivity`) | Availability | `SELECT 1` + session metadata | `HEALTHY` when the probe succeeds within the connect timeout; reports latency, PostgreSQL version, and server identity (database, username, address, port, start time). Metadata failures do not hide proven availability. |
| 2 | Connection utilization (`connection_utilization`) | Capacity | `pg_stat_activity`, `pg_settings` | `(current_connections / max_connections) * 100`. `HEALTHY` below 70%, `WARNING` 70–85%, `CRITICAL` above 85% (configurable). Reports current, active, idle, idle-in-transaction, and max connections. |
| 3 | Database size (`database_size`) | Capacity | `pg_database_size()` | `HEALTHY` (informational). Reports database name, total bytes, and human-readable size and explicitly notes this is logical database size, not host filesystem capacity. |
| 4 | Long-running queries (`long_running_queries`) | Performance | `pg_stat_activity` | `HEALTHY` none above 60 s, `WARNING` above 60 s, `CRITICAL` above 300 s (configurable). Reports PID, username, application name, client address, query start, duration, state, wait event, and a masked query preview. Excludes the monitoring session (`pid <> pg_backend_pid()`) and masks string, dollar-quoted, and numeric literals. |
| 5 | Blocking sessions (`blocking_sessions`) | Concurrency | `pg_stat_activity`, `pg_blocking_pids()` | `HEALTHY` when none; `WARNING` for any blocking pair; `CRITICAL` when blocking duration exceeds 300 s (configurable). Reports blocking/blocked PIDs, usernames, wait event, blocking and blocked durations, number of blocked sessions, and masked query previews. |
| 6 | Replication health (`replication_health`) | Replication | `pg_stat_replication`, `pg_replication_slots` | `NOT_APPLICABLE` when both catalogs are empty (replication not configured). Detects non-streaming replicas, write/flush/replay lag (warning >30 s, critical >120 s, configurable), inactive slots (warning), `wal_status = unreserved` (warning), `wal_status = lost` (critical), and excessive retained WAL (warning >1 GiB, critical >5 GiB, configurable). Reports connections, state, sync state, all lag values, slot names, active flag, retained WAL bytes, and `wal_status`. |
| 7 | Database activity (`database_activity`) | Activity | `pg_stat_activity`, `pg_stat_database` | `HEALTHY` (informational, with the informational `UNKNOWN` fallback only when required columns are unavailable). Reports database name, active sessions, committed/rolled-back transactions, and deadlocks where available (retries without the deadlocks column on PostgreSQL versions that lack it). |

**Read-only guarantees.** Check SQL lives only in `app/health/checks/*` modules, never in route handlers. Before execution, `PostgresQuerySession` enforces `assert_read_only_sql`: a single statement starting with `SELECT`, `WITH`, or `SHOW`; no `;`; no data-changing or administrative keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `GRANT`, …); and no administrative functions such as `pg_terminate_backend`, `set_config`, `lo_import`, or `dblink`. As a second line of defence the monitoring session runs with `default_transaction_read_only = on`, `statement_timeout` from `HEALTH_CHECK_STATEMENT_TIMEOUT_MS`, and a `lock_timeout` capped at 2 s. Parameters are always bound (`%s`), never interpolated.

**Error isolation and classification.** A connection failure marks `connectivity` `CRITICAL` (or `UNKNOWN` for credential/privilege configuration problems) with the sanitized error code/message, and marks the remaining checks `UNKNOWN` with `errorCode: not_evaluated`; the run is still persisted as `SUCCEEDED` history. Each check runs inside its own guard, so one failing query cannot abort the rest. Query errors are classified as `statement_timeout`, `insufficient_privileges` (SQLSTATE 42501), or `query_failed` with a safe message. Checks that can only see other sessions with monitoring privileges (long-running queries, blocking sessions, replication) first verify `rolsuper` / `pg_monitor` / `pg_read_all_stats`; a role without them receives `UNKNOWN` with `errorCode: insufficient_privileges` and a recommendation to grant `pg_monitor`, instead of a misleading `HEALTHY` or a false database failure. Credentials are resolved with the same rules as Test Connection; missing encryption keys or unresolvable secrets become `UNKNOWN` with `credential_unavailable`, `credential_decryption_failed`, or `secret_unavailable`.

**Statuses and aggregation.** `HEALTHY`, `WARNING`, `CRITICAL`, `UNKNOWN`, and `NOT_APPLICABLE` are used throughout. Overall run status is the most severe result using the order `NOT_APPLICABLE` < `HEALTHY` < `UNKNOWN` < `WARNING` < `CRITICAL`; `summary` contains counts per status plus `total` and `checksNeedingAttention` (warning + critical). A successful manual run also updates the profile: `lastStatus`, `lastCheckedAt`, and the connectivity state fields (`connectionStatus`, `lastConnectionCheckedAt`, `lastConnectionLatencyMs`, `lastServerVersion`, `lastConnectionErrorCode`, `lastConnectionErrorMessage`). `GET /api/databases` now returns `lastStatus` and `lastCheckedAt` as well.

## Application database schema

| Table | Purpose |
| --- | --- |
| `app_settings` | Singleton row (`id = 1`) of global monitoring defaults: check interval, thresholds, retention days, worker concurrency, stuck-run timeout. Seeded by the initial migration. |
| `database_profiles` | PostgreSQL inventory profiles: name, environment (`production`/`uat`/`development`), owner team, description, `engine` (`postgresql`), `data_source` (`mock`/`live`), nullable `scenario_key` (mock only), `host`, `port`, `database_name`, `username`, encrypted `password_ciphertext` and/or `secret_reference`, `tls_mode`, `connection_status` (`UNKNOWN`/`CONNECTED`/`FAILED`) with last checked time, latency, server version, and sanitized error code/message, plus interval, enabled flag, future scheduling fields (`next_check_at`, `last_status`, `last_checked_at`), and `archived_at` for soft deletion. Check constraints enforce credential exclusivity, a credential for live profiles, environment values, TLS modes, and connection status. Partial unique indexes keep active names and `(host, port, database_name)` targets unique. |
| `health_check_runs` | Execution history: database FK, trigger (`scheduled`/`manual`), execution status, overall five-state status, `data_source`, `scenario_key`, JSONB summary, safe error fields, queued/started/finished timestamps, duration. A partial unique index allows at most one active (`QUEUED`/`RUNNING`) run per database. |
| `health_check_results` | Normalized per-check results: run FK (cascade), `metric_key`, category, label, five-state status, numeric/text values, unit, warning/critical thresholds, reason code/message (Text), description, recommendation, expected threshold, execution timestamp, execution duration, JSONB details, display order. |

Health states used throughout: `HEALTHY`, `WARNING`, `CRITICAL`, `UNKNOWN`, `NOT_APPLICABLE`.

Migrations: `430639cee931_initial_schema.py` creates the base schema; `9b7e4f2a1c3d_database_profiles_inventory.py` renames `monitored_databases` to `database_profiles` and adds the inventory/credential/connection-test columns; `b7f3c9d1e2a4_health_check_engine_results.py` adds description, recommendation, expected threshold, execution timestamp, and duration to `health_check_results` and widens `reason_message` to `Text`. Migrations are applied automatically when the backend container starts and can be run manually:

```bash
cd backend
alembic upgrade head      # apply
alembic check             # verify models and schema agree
alembic downgrade -1      # roll back one revision
```

## Security notes

- **Passwords are never returned.** `DatabaseProfileResponse` exposes only `hasPassword`, `credentialType`, and `secretReference` (the reference name, never the resolved value). Ciphertext stays in the database and is never logged; request logs contain only method, path, status, duration, and request ID.
- **Encryption at rest.** Passwords are encrypted with Fernet using `CREDENTIAL_ENCRYPTION_KEY` before storage. If the key is not configured, creating a password profile returns `503 credential_encryption_unavailable`; secret-reference profiles still work. An invalid key fails fast at startup. Rotating the key does not transparently re-encrypt existing ciphertexts, so rotate credentials by updating each profile.
- **External secret references.** Profiles may store `env:VARIABLE_NAME` instead of a password. The backend resolves the variable from its own process environment only when testing the connection; the value is never persisted or returned. Missing variables produce `secret_unavailable`.
- **Outbound destination policy.** Hostnames are normalized (lowercased, IPv4/IPv6 canonicalized, basic DNS label validation) and checked against `ALLOWED_DATABASE_HOSTS` (exact names, `*.suffix` wildcards, IPs, CIDRs) and `ALLOWED_DATABASE_PORTS` (ports/ranges) both at registration and again before every live test. Stored profiles that no longer satisfy a tightened policy are blocked with `403 destination_not_allowed`. The defaults only allow loopback hosts on port 5432; add approved internal targets explicitly in `.env`.
- **Timeouts and TLS.** Live tests set `connect_timeout` (rounded up from `CONNECTION_TIMEOUT_SECONDS`) and wrap the attempt in an `asyncio.wait_for` guard. Health-check sessions additionally set `statement_timeout` (`HEALTH_CHECK_STATEMENT_TIMEOUT_MS`) and `lock_timeout` (≤2 s), and open with `default_transaction_read_only = on`. TLS mode maps directly to PostgreSQL `sslmode`; `verify-full` requires a server certificate and hostname that validate against the backend's trusted CAs (self-signed test servers fail with `tls_error`).
- **Read-only health checks and least privilege.** Only predefined check SQL in `app/health/checks/` is executed; it must pass the `assert_read_only_sql` allowlist (single `SELECT`/`WITH`/`SHOW`, no `;`, no write/DDL keywords, no administrative functions) in addition to server-enforced read-only transactions. Use a dedicated monitoring role (for example a login with `GRANT pg_monitor` and `CONNECT` only, no write privileges). Query previews for long-running and blocking sessions strip string, dollar-quoted, and numeric literals before storage/return, and the monitoring session excludes itself with `pg_backend_pid()`. Stored plans are never executed against monitored databases.
- **Health-check error handling.** Timeouts, permission denials, and missing metadata are captured as structured `UNKNOWN` results with safe messages; raw driver tracebacks never reach API responses. Missing privileges are reported as `insufficient_privileges` rather than a `CRITICAL` database failure (though a role lacking `CONNECT` produces a classified connection failure).
- **Least exposure.** Compose publishes only the frontend port. The backend and database share an `internal: true` network; the database has no host port mapping. The backend image runs as a non-root `sentinel` user; nginx disables server tokens and sends `X-Content-Type-Options`, `X-Frame-Options`, and `Referrer-Policy` headers.
- **Application database secrets** come from environment variables / `.env`; Compose interpolation fails fast if `POSTGRES_PASSWORD` or `CREDENTIAL_ENCRYPTION_KEY` is unset; passwords are held as `SecretStr` in settings and never logged.

## Demo mode

When `DEMO_MODE=true`:

- At startup the backend seeds six fictional profiles (`data_source = 'mock'`, fixed `scenario_key`s covering healthy, high connection utilisation, long-running queries, unreachable, insufficient privileges, inactive replication slots) if they are not already present. Seeding is idempotent.
- Mock profiles appear with **Mock** badges and a permanent **DEMO MODE** banner. They are read-only: `PUT`/`DELETE` return `403 demo_profile_read_only`, and the UI disables Edit/Delete.
- `POST /api/databases/{id}/test-connection` for a mock profile uses `MockConnectionTester` only; it opens no socket and returns `simulated: true`, `dataSource: "mock"`, simulated latency, and a version string marked `(simulated)`. The result dialog labels it "Simulated demo result".
- `POST /api/databases/{id}/health-checks` for a mock profile uses `MockHealthAdapter` only (no socket). Each scenario returns deterministic fictional results with `simulated: true`, `dataSource: "mock"`, and `details.simulated: true`: `core-banking-prod` → `HEALTHY`; `payments-uat` → `WARNING` (78% connection utilization); `reporting-dev` → `WARNING` (inactive replication slot retaining WAL); `cards-prod` → `CRITICAL` (simulated `connection_timeout`, remaining checks `not_evaluated`); `analytics-uat` → `UNKNOWN` (`insufficient_privileges`, remaining checks `not_evaluated`). The disabled `legacy-reports-dev` profile returns `409 database_disabled` for manual runs.
- Live profiles registered while demo mode is on are stored normally (`data_source = 'live'`), remain editable, use the real `PostgresConnectionTester`, and return `simulated: false`, `dataSource: "live"`. Mock and live results are never mixed.
- When `DEMO_MODE=false`, mock profiles are hidden from list/detail/test/overview and `/api/health` and `/api/overview` report `mockMode: false`, `dataSource: "live"`.

## Local development (without Docker)

**Prerequisites:** Python 3.11+ and PostgreSQL (14+; `gen_random_uuid()` is built in). Node.js 20+ (Node 22 is used in the frontend image).

### Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

Create a database in your local PostgreSQL, export the connection settings, then migrate and run:

```bash
export POSTGRES_HOST=localhost POSTGRES_PORT=5432 POSTGRES_USER=sentinel
export POSTGRES_PASSWORD=your-local-password POSTGRES_DB=db_sentinel APP_ENV=development
export DEMO_MODE=true
export CREDENTIAL_ENCRYPTION_KEY=$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
export ALLOWED_DATABASE_HOSTS=localhost,127.0.0.1,::1 ALLOWED_DATABASE_PORTS=5432 CONNECTION_TIMEOUT_SECONDS=5
export HEALTH_CHECK_STATEMENT_TIMEOUT_MS=5000
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Check it with `curl http://localhost:8000/api/health`. Run the tests with `pytest` against a **dedicated test database** — the suite truncates `database_profiles`, `health_check_runs`, and `health_check_results` before every test and some tests open real connections to the configured PostgreSQL instance.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Vite serves the app at **http://localhost:5173** and proxies `/api` to `http://localhost:8000` by default. Override the target with `VITE_API_PROXY_TARGET` if the backend runs elsewhere. To call a different API origin directly, set `VITE_API_BASE_URL` at build time.

Scripts:

| Command | What it does |
| --- | --- |
| `npm run dev` | Start the Vite dev server with the `/api` proxy |
| `npm run typecheck` | `tsc --noEmit` |
| `npm test` | Run Vitest + Testing Library once |
| `npm run build` | Type-check and build the production bundle to `dist/` |
| `npm run preview` | Serve the built bundle locally |

## Testing

| Suite | Command | Coverage |
| --- | --- | --- |
| Backend (from `backend/`, env configured) | `pytest` | Health/overview flags, request-ID handling, 404/422/500 problem responses, log formatting; database profile create/list/get/update/delete, field validation and outbound policy, duplicate name/target conflicts and reuse after delete, real PostgreSQL connection tests (success, missing database, TLS `verify-full` failure), secret-reference resolution and failure, policy re-check at test time, state reset and password rotation, missing encryption key, demo seeding/filtering/read-only/hiding, and mock/live result separation; **Step 3:** read-only SQL allowlist and forbidden-function guard, mocked live adapter session setup/timeouts/row mapping/cleanup, query literal masking and previews, every check’s thresholds/statuses/details/privilege gate/deadlocks fallback, engine error isolation and connection-failure handling, all nine simulated mock scenarios, real manual health-check runs against PostgreSQL (all seven checks, persistence, history, profile updates), unreachable target isolation, policy re-check before runs, restricted role → `UNKNOWN insufficient_privileges` with no `CRITICAL`, real `statement_timeout` cancellation, demo-mode simulated runs, and mock-profile hiding when demo mode is off |
| Frontend (from `frontend/`) | `npm test` | Overview and navigation; inventory table columns and live metadata, search/environment/status filters and clear, add form defaults and PostgreSQL port auto-population, client/validation error mapping, edit preserving stored credential and password rotation, delete confirmation, live test result dialog (success/latency/version/error explanation), demo read-only/mock/simulated labels, inventory error state with Retry |

## Troubleshooting

- **Compose exits immediately with `Set POSTGRES_PASSWORD in .env` or `Set CREDENTIAL_ENCRYPTION_KEY in .env`** — copy `.env.example` to `.env` and set both values.
- **`/api/health` returns 503 with `disconnected`** — the backend cannot reach PostgreSQL. Check `docker compose ps` and `docker compose logs db`; the backend waits for the database health check before starting.
- **Creating a password profile returns 503 `credential_encryption_unavailable`** — set `CREDENTIAL_ENCRYPTION_KEY` on the backend, or register the profile with an external `env:VARIABLE_NAME` secret reference.
- **Registering or testing returns 422/403 policy errors** — add the exact host or `*.suffix`/CIDR to `ALLOWED_DATABASE_HOSTS` and the port/range to `ALLOWED_DATABASE_PORTS`. Remember `ALLOWED_DATABASE_PORTS` defaults to `5432` only.
- **Test Connection fails with `tls_error`** — `verify-full` requires a certificate trusted by the backend's CA store whose SAN matches the profile hostname. Use `require`/`prefer` only where the network path is trusted.
- **Test Connection fails with `secret_unavailable`** — export the referenced `env:VARIABLE_NAME` in the backend container's environment and retest.
- **Health checks return `UNKNOWN insufficient_privileges`** — the monitoring role cannot see other sessions or replication metadata. Grant `pg_monitor` (recommended; includes `pg_read_all_stats`) or `pg_read_all_stats` to the role, then re-run the health check. This is a privilege configuration issue, not a database outage.
- **Health checks return `UNKNOWN statement_timeout`** — the target was busy or a check query exceeded `HEALTH_CHECK_STATEMENT_TIMEOUT_MS`. Re-run when load subsides or raise the setting within its 100–60000 ms range.
- **Manual health check returns `409 database_disabled`** — the profile is paused (`isEnabled: false`); enable it before running checks.
- **`alembic check` reports new operations after pulling Step 3** — run `alembic upgrade head`; the Step 3 revision `b7f3c9d1e2a4` adds result metadata columns.
- **Port 8080 already in use** — change `FRONTEND_PORT` in `.env` and restart Compose.
- **Frontend shows "Database inventory is unavailable"** — the API could not be reached; start the backend or check `docker compose logs backend`, then use **Retry** on the page.
- **Schema out of date after changing models** — in the backend container or local environment run `alembic upgrade head`; generate a new revision with `alembic revision --autogenerate -m "describe change"`.

# DB Sentinel

DB Sentinel is an internal **Database Health & Operations Monitoring Portal** for a banking Platform Engineering team. It provides a single place to catalogue PostgreSQL instances, verify connectivity, and (in later steps) run health checks and review platform and monitoring status.

> **Release 1 is PostgreSQL-only.** Step 2 adds a real PostgreSQL database inventory and real, on-demand connectivity tests. Scheduled monitoring metrics and health-check execution are **not** implemented yet.

## Current status — Step 2: PostgreSQL Database Inventory

This repository contains the completed Step 1 foundation plus Step 2:

- **Database inventory** — `database_profiles` table and six REST endpoints (`GET/POST /api/databases`, `GET/PUT/DELETE /api/databases/{id}`, `POST /api/databases/{id}/test-connection`) with Pydantic validation, SQLAlchemy models, a repository layer, and a service layer.
- **Credential security** — passwords are encrypted at rest with Fernet (`CREDENTIAL_ENCRYPTION_KEY`) or replaced by external secret references (`env:VARIABLE_NAME`); credentials are never returned by the API and never logged.
- **Outbound connection policy** — every destination is checked against `ALLOWED_DATABASE_HOSTS` and `ALLOWED_DATABASE_PORTS` at registration and again when testing; connections use a bounded timeout and the profile's TLS mode (`disable`, `prefer`, `require`, `verify-full`).
- **Real connection testing** — Test Connection opens a short-lived `psycopg` connection to the registered PostgreSQL instance and reports success/failure, latency, server version, and a sanitized error code and explanation.
- **Database Inventory page** — searchable/filterable table (name, environment, hostname, port, database type, connection status, monitoring status, last checked, actions), Add/Edit modals, Delete confirmation, Test Connection action and result dialog.
- **Demo mode** — `DEMO_MODE=true` seeds six fictional, read-only mock profiles that are clearly labelled Mock; mock results are simulated and never mixed with live connection results.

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
- The backend stays a single deployable modular monolith: routes → services → repositories → SQLAlchemy models, with adapters isolating outbound connections (`MockConnectionTester`, `PostgresConnectionTester`).
- The frontend never talks to a monitored database; it only consumes DB Sentinel's own API. The backend only opens an outbound PostgreSQL connection when **Test Connection** (or a future health check) is requested for a live profile.

## Repository layout

```
.
├── backend/
│   ├── alembic/                  # Alembic environment and versions
│   ├── app/
│   │   ├── adapters/             # mock.py, postgres.py, base.py (connection test adapters)
│   │   ├── api/routes/           # health.py, overview.py, databases.py
│   │   ├── core/                 # config, logging, errors, middleware, credentials, policies
│   │   ├── db/                   # base, session, models/ (database_profile, health_check, app_setting)
│   │   ├── repositories/         # database_profiles.py
│   │   ├── schemas/              # Pydantic request/response models (camelCase JSON)
│   │   ├── services/             # database_profiles.py, overview.py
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
     "version": "0.2.0",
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
| `CONNECTION_TIMEOUT_SECONDS` | `5` (1–30) | backend | Connect timeout for live Test Connection attempts |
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
| `GET` | `/docs`, `/openapi.json` | Interactive docs when `DOCS_ENABLED=true` (available on `http://localhost:8000` during local backend development, not published by Compose). |

### Connection test error codes

`connection_timeout`, `authentication_failed`, `database_not_found`, `insufficient_privileges`, `server_unavailable`, `too_many_connections`, `dns_failure`, `tls_error`, `connection_refused`, `network_unreachable`, `connection_failed`, `credential_unavailable` (no encryption key configured), `credential_decryption_failed`, and `secret_unavailable` (referenced environment variable missing/empty). Error messages are sanitized and never include the password; policy denials at test time return `403 destination_not_allowed`.

Errors use `application/problem+json` (RFC 7807 style) with `type`, `title`, `status`, `detail`, `code`, `instance`, and `requestId`; validation errors add a sanitized `errors` list. Unhandled errors return a generic message and never leak internals. Every response carries an `X-Request-ID` header, and each request logs a single JSON line with method, path, status, duration, and request ID.

## Application database schema

| Table | Purpose |
| --- | --- |
| `app_settings` | Singleton row (`id = 1`) of global monitoring defaults: check interval, thresholds, retention days, worker concurrency, stuck-run timeout. Seeded by the initial migration. |
| `database_profiles` | PostgreSQL inventory profiles: name, environment (`production`/`uat`/`development`), owner team, description, `engine` (`postgresql`), `data_source` (`mock`/`live`), nullable `scenario_key` (mock only), `host`, `port`, `database_name`, `username`, encrypted `password_ciphertext` and/or `secret_reference`, `tls_mode`, `connection_status` (`UNKNOWN`/`CONNECTED`/`FAILED`) with last checked time, latency, server version, and sanitized error code/message, plus interval, enabled flag, future scheduling fields (`next_check_at`, `last_status`, `last_checked_at`), and `archived_at` for soft deletion. Check constraints enforce credential exclusivity, a credential for live profiles, environment values, TLS modes, and connection status. Partial unique indexes keep active names and `(host, port, database_name)` targets unique. |
| `health_check_runs` | Execution history: database FK, trigger, execution status, overall five-state status, `data_source`, `scenario_key`, JSONB summary, safe error fields, timestamps, duration. |
| `health_check_results` | Normalized per-metric results: run FK (cascade), `metric_key`, category, label, five-state status, values, unit, thresholds, reason code/message, JSONB details, display order. |

Health states used throughout: `HEALTHY`, `WARNING`, `CRITICAL`, `UNKNOWN`, `NOT_APPLICABLE`.

Migrations: `430639cee931_initial_schema.py` creates the base schema; `9b7e4f2a1c3d_database_profiles_inventory.py` renames `monitored_databases` to `database_profiles` and adds the inventory/credential/connection-test columns. Both are applied automatically when the backend container starts and can be run manually:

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
- **Timeouts and TLS.** Live tests set `connect_timeout` (rounded up from `CONNECTION_TIMEOUT_SECONDS`) and wrap the attempt in an `asyncio.wait_for` guard. TLS mode maps directly to PostgreSQL `sslmode`; `verify-full` requires a server certificate and hostname that validate against the backend's trusted CAs (self-signed test servers fail with `tls_error`).
- **Least exposure.** Compose publishes only the frontend port. The backend and database share an `internal: true` network; the database has no host port mapping. The backend image runs as a non-root `sentinel` user; nginx disables server tokens and sends `X-Content-Type-Options`, `X-Frame-Options`, and `Referrer-Policy` headers.
- **Application database secrets** come from environment variables / `.env`; Compose interpolation fails fast if `POSTGRES_PASSWORD` or `CREDENTIAL_ENCRYPTION_KEY` is unset; passwords are held as `SecretStr` in settings and never logged.

## Demo mode

When `DEMO_MODE=true`:

- At startup the backend seeds six fictional profiles (`data_source = 'mock'`, fixed `scenario_key`s covering healthy, high connection utilisation, long-running queries, unreachable, insufficient privileges, inactive replication slots) if they are not already present. Seeding is idempotent.
- Mock profiles appear with **Mock** badges and a permanent **DEMO MODE** banner. They are read-only: `PUT`/`DELETE` return `403 demo_profile_read_only`, and the UI disables Edit/Delete.
- `POST /api/databases/{id}/test-connection` for a mock profile uses `MockConnectionTester` only; it opens no socket and returns `simulated: true`, `dataSource: "mock"`, simulated latency, and a version string marked `(simulated)`. The result dialog labels it "Simulated demo result".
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
| Backend (from `backend/`, env configured) | `pytest` | Health/overview flags, request-ID handling, 404/422/500 problem responses, log formatting; database profile create/list/get/update/delete, field validation and outbound policy, duplicate name/target conflicts and reuse after delete, real PostgreSQL connection tests (success, missing database, TLS `verify-full` failure), secret-reference resolution and failure, policy re-check at test time, state reset and password rotation, missing encryption key, demo seeding/filtering/read-only/hiding, and mock/live result separation |
| Frontend (from `frontend/`) | `npm test` | Overview and navigation; inventory table columns and live metadata, search/environment/status filters and clear, add form defaults and PostgreSQL port auto-population, client/validation error mapping, edit preserving stored credential and password rotation, delete confirmation, live test result dialog (success/latency/version/error explanation), demo read-only/mock/simulated labels, inventory error state with Retry |

## Troubleshooting

- **Compose exits immediately with `Set POSTGRES_PASSWORD in .env` or `Set CREDENTIAL_ENCRYPTION_KEY in .env`** — copy `.env.example` to `.env` and set both values.
- **`/api/health` returns 503 with `disconnected`** — the backend cannot reach PostgreSQL. Check `docker compose ps` and `docker compose logs db`; the backend waits for the database health check before starting.
- **Creating a password profile returns 503 `credential_encryption_unavailable`** — set `CREDENTIAL_ENCRYPTION_KEY` on the backend, or register the profile with an external `env:VARIABLE_NAME` secret reference.
- **Registering or testing returns 422/403 policy errors** — add the exact host or `*.suffix`/CIDR to `ALLOWED_DATABASE_HOSTS` and the port/range to `ALLOWED_DATABASE_PORTS`. Remember `ALLOWED_DATABASE_PORTS` defaults to `5432` only.
- **Test Connection fails with `tls_error`** — `verify-full` requires a certificate trusted by the backend's CA store whose SAN matches the profile hostname. Use `require`/`prefer` only where the network path is trusted.
- **Test Connection fails with `secret_unavailable`** — export the referenced `env:VARIABLE_NAME` in the backend container's environment and retest.
- **Port 8080 already in use** — change `FRONTEND_PORT` in `.env` and restart Compose.
- **Frontend shows "Database inventory is unavailable"** — the API could not be reached; start the backend or check `docker compose logs backend`, then use **Retry** on the page.
- **Schema out of date after changing models** — in the backend container or local environment run `alembic upgrade head`; generate a new revision with `alembic revision --autogenerate -m "describe change"`.

# Synth — Research Intelligence API

Synth is a research intelligence backend that uses Large Language Models (LLMs) to extract structured summaries and key entities from scientific research abstracts. It supports manually provided abstracts and automatic retrieval from arXiv.

## Current Progress

### Level 0 — Baseline <badge>Complete</badge>

- FastAPI application and API endpoints.
- LLM-based extraction using OpenRouter.
- arXiv abstract retrieval.
- Pydantic response validation and end-to-end testing.
- Release: `v0.0-baseline`.

### Level 1 — PostgreSQL Persistence <badge>Complete</badge>

- [x] PostgreSQL database integration.
- [x] Async SQLAlchemy connection using `asyncpg`.
- [x] Four database models: `users`, `sources`, `documents`, and `extractions`.
- [x] Initial Alembic schema migration.
- [x] Three migrations for `extractions.review_status` (nullable → backfill → NOT NULL).
- [x] Persistent storage of extraction results.
- [x] Extraction metrics: token count and processing latency.
- [x] Review status tracking (`pending`, `approved`, `rejected`).
- [x] Document retrieval endpoints with category filtering.
- [x] Persistence verification across application restarts.
- [x] Fresh database migration, downgrade, and re-upgrade verification.

**Level 1 fixes:**

- [x] arXiv title and primary category are saved, so `/documents?category=` returns results.
- [x] Duplicate arXiv ingestion prevented: unique constraint on `sources (source_type, source_identifier)`, and `/extract` returns the stored extraction for an already-ingested ID.
- [x] Blocking arXiv and LLM calls run in a worker thread (`asyncio.to_thread`) so the event loop stays responsive.
- [x] Release: `v0.1.1-postgres` (`v0.1-postgres` is Level 1 before these fixes).

### Level 2 — Layered FastAPI Architecture <badge>Complete</badge>

- [x] Configuration centralized in `core/config.py` (`Settings(BaseSettings)`, secrets as `SecretStr`); no `os.getenv` elsewhere.
- [x] Database engine/session in `core/database.py`; models split into a `models/` package.
- [x] Request/response shapes in `schemas/`, read straight from ORM objects (`from_attributes`).
- [x] All SQL in `repositories/document_repository.py`.
- [x] arXiv and LLM code in `clients/`; they raise app errors (`core/exceptions.py`), not `HTTPException`.
- [x] Business logic in `services/` (`IngestionService`, `DocumentService`).
- [x] Thin routes in `routers/`, with services injected through `Depends` (`core/dependencies.py`).
- [x] One error handler maps app errors to status codes (`core/error_handlers.py`).
- [x] `GET /config-check` reports the active environment without secrets.
- [x] Same behaviour before and after: smoke test 11/11 at every step.
- [x] Verified the app runs on SQLite by changing only `DATABASE_URL`.
- [x] Release: `v0.2-layered-arch`.

### Level 3 — Authentication & RBAC <badge>Complete</badge>

- [x] Passwords stored only as Argon2id hashes (`pwdlib`); refresh tokens stored only as SHA-256 hashes.
- [x] Short-lived JWT access tokens (15 min, `PyJWT`, HS256) and long-lived refresh tokens (7 days).
- [x] Refresh token rotation: each refresh token works once and returns a new pair.
- [x] Reuse detection: replaying a rotated refresh token revokes that whole session (token family).
- [x] Data-driven permissions: tables `roles`, `permissions`, `user_roles`, `role_permissions`, seeded by a data migration.
- [x] Routes declare a permission (`require_permission("ingest:document")`), never a role name.
- [x] `POST /extract` records who ingested each paper (`sources.user_id`).
- [x] Curators review extractions (`PATCH /extractions/{id}/review`); admins manage users and roles (`/admin/users`).
- [x] Same error and similar timing for unknown email vs wrong password; racing refreshes can't both succeed.
- [x] Exit condition proved live: a replayed refresh token kills its session; `revoke_sessions.py` logs a user out everywhere; a new `auditor` role made with SQL only worked with zero code changes.
- [x] Smoke test (`smoke_test_for_L3.py`) 22/22.
- [x] Release: `v0.3-auth`.

## Technology Stack

Python · FastAPI · Pydantic · pydantic-settings · OpenRouter · arXiv API · PostgreSQL · SQLAlchemy (async) · asyncpg · Alembic · Uvicorn · PyJWT · pwdlib (Argon2)

## Architecture

Each request passes through layers that each have one job:

```text
Router  ──►  Service  ──►  Repository  ──►  PostgreSQL
(HTTP)       (logic)   │   (SQL)
                       └──►  Clients  ──►  arXiv API / OpenRouter LLM
```

| Layer | Folder | Knows about | Never does |
|---|---|---|---|
| Routers | `routers/` | HTTP: paths, request bodies, `Depends` | SQL, business rules |
| Services | `services/` | the use case: which input, duplicate check, fetch, LLM, save | HTTP status codes, SQL |
| Repositories | `repositories/` | SQLAlchemy queries and transactions | business rules |
| Clients | `clients/` | outside APIs | HTTP status codes, the database |
| Schemas | `schemas/` | API request/response shapes | database access |
| Models | `models/` | database tables | API shapes |
| Core | `core/` | settings, DB session, errors, dependency wiring | — |

Errors: clients and services raise `SynthError` subclasses (`core/exceptions.py`); `core/error_handlers.py` turns them into status codes in one place.

## Authentication & Permissions

### How it works

```text
POST /auth/login (email + password)
   → access token  (JWT, 15 min)   send on every request:  Authorization: Bearer <access_token>
   → refresh token (random, 7 days) send to /auth/refresh when the access token expires

Every protected request:
   get_current_user      → token signature + expiry → user        (401 if missing/bad/expired)
   require_permission(p) → user's roles → permissions contain p?   (403 if not)
```

- The server never stores access tokens; it only checks their signature and expiry. They can't be revoked early, which is why they're short.
- Refresh tokens are stored as SHA-256 hashes so they can be revoked. Each one works once (rotation). Reusing one revokes every token from that login.
- Permissions are read from the database on every request, so role changes apply immediately, even with an existing token.
- Logout (`POST /auth/logout` with the refresh token) ends that session; the access token expires on its own.

### Roles and permissions

| Permission | contributor | curator | admin | Used by |
|---|:-:|:-:|:-:|---|
| `read:document` | ✅ | ✅ | ✅ | `GET /documents`, `GET /documents/{id}` |
| `ingest:document` | ✅ |  | ✅ | `POST /extract` |
| `review:extraction` |  | ✅ | ✅ | `PATCH /extractions/{id}/review` |
| `manage:users` |  |  | ✅ | `/admin/users` |
| `view:config` |  |  | ✅ | `GET /config-check` |

Roles are rows in the database (seeded by migration `1d3e21a001be`). Adding a role needs no code change:

```sql
INSERT INTO roles (name) VALUES ('auditor');
INSERT INTO role_permissions (role_id, permission_id)
  SELECT r.id, p.id FROM roles r, permissions p
  WHERE r.name = 'auditor' AND p.name = 'read:document';
```

Then assign it with `POST /admin/users/{id}/roles {"role": "auditor"}`.

### First login

```bash
python scripts/create_admin.py you@example.com   # password is typed hidden
uvicorn main:app --reload
```

In `/docs`: call `POST /auth/login`, copy `access_token`, click **Authorize** and paste it (without `Bearer`).

## Project Structure

```text
synth/
├── main.py                   # creates the app, registers error handlers, includes routers
├── core/
│   ├── config.py             # Settings(BaseSettings), get_settings()
│   ├── database.py           # async engine, SessionLocal, Base, get_db
│   ├── dependencies.py       # providers + get_current_user (401) + require_permission (403)
│   ├── security.py           # Argon2 hashing, JWT create/decode, refresh-token hashing
│   ├── exceptions.py         # SynthError and its subclasses
│   └── error_handlers.py     # SynthError -> HTTP status code
├── routers/
│   ├── health.py             # /, /health (public), /config-check (view:config)
│   ├── auth.py               # /auth/login, /refresh, /logout, /me
│   ├── extraction.py         # POST /extract (ingest:document)
│   ├── documents.py          # GET /documents, /documents/{id} (read:document)
│   ├── extractions.py        # PATCH /extractions/{id}/review (review:extraction)
│   └── admin.py              # /admin/users (manage:users)
├── services/
│   ├── ingestion_service.py  # extract: lookup -> fetch -> LLM -> save
│   ├── document_service.py   # list / get documents, review extractions
│   └── auth_service.py       # login, refresh rotation + reuse detection, logout, users
├── repositories/
│   ├── document_repository.py
│   ├── user_repository.py    # users, roles, permissions (one JOIN)
│   └── token_repository.py   # refresh tokens: add, find, rotate, revoke
├── clients/
│   ├── arxiv_client.py       # fetch_arxiv_paper
│   └── llm_client.py         # extract_research (OpenRouter)
├── schemas/
│   ├── extraction.py         # ResearchRequest, ResearchExtraction, ExtractionResponse, ReviewRequest
│   ├── document.py           # DocumentResponse
│   └── auth.py               # LoginRequest, TokenResponse, UserResponse, ...
├── models/
│   ├── user.py  source.py  document.py  extraction.py
│   ├── role.py               # Role + user_roles, role_permissions link tables
│   ├── permission.py  refresh_token.py
├── alembic.ini
├── alembic/
│   ├── env.py
│   └── versions/
├── scripts/
│   ├── check_db.py           # can we reach the database?
│   ├── create_admin.py       # create a user (admin by default)
│   ├── revoke_sessions.py    # log a user out everywhere
│   ├── show_roles.py         # print roles and their permissions
│   ├── smoke_test_for_L3.py  # every endpoint with auth + permissions
│   └── smoke_test_for_L2.py  # Level 2 version (now gets 401 on protected routes)
├── docs/
│   ├── roadmap.html  branch-map.html  architecture-map_before_L2.html
│   ├── post-extract-flow.html  database-map.html
├── requirements.txt
├── .env.example
└── README.md
```

## Setup

### 1. Create and activate a virtual environment

**Windows (PowerShell):**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure PostgreSQL

Create a PostgreSQL database named `synth`.

### 4. Configure environment variables

Copy `.env.example` to `.env` and configure:

```env
OPENROUTER_API_KEY=your_api_key
DATABASE_URL=postgresql+asyncpg://username:password@localhost:5432/synth
ENVIRONMENT=dev
JWT_SECRET_KEY=generate-with-the-command-below
```

Generate the JWT key with `python -c "import secrets; print(secrets.token_urlsafe(64))"`. Token lifetimes default to `ACCESS_TOKEN_MINUTES=15` and `REFRESH_TOKEN_DAYS=7`.

`DATABASE_URL` and `JWT_SECRET_KEY` are required: the app won't start without them. `ENVIRONMENT` must be `dev`, `staging` or `prod`. Optional overrides (`LLM_MODEL`, `OPENROUTER_BASE_URL`, `ARXIV_API_BASE_URL`) and their defaults are in `core/config.py`. Real environment variables take priority over `.env`.

Keep `.env` private and never commit credentials. Check what the app picked up with `GET /config-check`.

### 5. Run database migrations

```bash
alembic upgrade head
```

This also seeds the `contributor`, `curator` and `admin` roles. Then create your first user:

```bash
python scripts/create_admin.py you@example.com
```

### 6. Start the API

```bash
uvicorn main:app --reload
```

API documentation: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

## API Endpoints

| Method | Endpoint | Permission | Purpose |
|---|---|---|---|
| GET | `/` | public | Welcome message |
| GET | `/health` | public | Application health |
| POST | `/auth/login` | public | Email + password → access + refresh token |
| POST | `/auth/refresh` | refresh token | New token pair (rotation) |
| POST | `/auth/logout` | refresh token | End this session |
| GET | `/auth/me` | logged in | Current user, roles, permissions |
| GET | `/documents` | `read:document` | Stored documents, optionally filtered by category |
| GET | `/documents/{id}` | `read:document` | A document and its extractions |
| POST | `/extract` | `ingest:document` | Extract summary and key entities and persist results |
| PATCH | `/extractions/{id}/review` | `review:extraction` | Approve/reject an extraction, optionally correct it |
| GET | `/config-check` | `view:config` | Active environment and settings, without secrets |
| GET | `/admin/users` | `manage:users` | List users with roles |
| POST | `/admin/users` | `manage:users` | Create a user (default role: contributor) |
| POST | `/admin/users/{id}/roles` | `manage:users` | Add a role |
| DELETE | `/admin/users/{id}/roles/{role}` | `manage:users` | Remove a role (not your own admin role) |

### Extraction Input

`POST /extract` accepts exactly one of:

- `abstract`: Manually supplied research abstract.
- `arxiv_id`: arXiv paper identifier.

Sending both or neither returns `400`. Re-submitting an `arxiv_id` that was already ingested returns the stored extraction without calling arXiv or the LLM.

### Errors

| Status | When |
|---|---|
| 400 | both/neither input, a malformed arXiv ID, a too-short password, or removing your own admin role |
| 401 | no token, bad or expired token, wrong email/password, or a reused refresh token |
| 403 | logged in but missing the permission the route needs |
| 404 | unknown arXiv ID, paper without abstract, or unknown document, extraction, user or role |
| 409 | a user with that email already exists |
| 422 | request body fails validation (e.g. empty `abstract`) |
| 500 | `OPENROUTER_API_KEY` not configured |
| 502 | arXiv or the LLM could not be reached or returned unusable output |

Every error body has the form `{"detail": "..."}`.

### Extraction Persistence

A successful extraction is stored across three related tables:

- `sources`: Records the source and its identifier.
- `documents`: Stores the research abstract and document information.
- `extractions`: Stores the generated summary, key entities, token count, latency, and review status.

### Document Retrieval

- `GET /documents?category=cs.LG` retrieves documents matching a category.
- `GET /documents/{id}` retrieves an individual document with its associated extractions.

## Roadmap

| Level | Focus | Status |
|---|---|---|
| 0 | FastAPI and LLM extraction | Complete |
| 1 | PostgreSQL and persistent storage | Complete |
| 2 | Modular FastAPI architecture | Complete |
| 3 | Authentication and authorization | Complete |
| 4 | Testing, logging and CI | Next |
| 5 | Docker and deployment | Planned |
| 6+ | Background jobs, ETL, ML workflows and RAG | Planned |

## Development

Development follows an issue → branch → commit → pull request workflow.

Releases are tagged at each level: `v0.0-baseline`, `v0.1.1-postgres`, `v0.2-layered-arch`, `v0.3-auth`.

- Check the database connection: `python scripts/check_db.py`
- Check every endpoint with auth (server must be running): `python scripts/smoke_test_for_L3.py`
- Show roles and permissions: `python scripts/show_roles.py`
- Log a user out everywhere: `python scripts/revoke_sessions.py someone@example.com`
- The full roadmap is in [docs/roadmap.html](docs/roadmap.html).

The next level adds automated tests (pytest), structured logging and CI (Level 4).

Never commit `.env`, `.venv/`, API keys, or database credentials.

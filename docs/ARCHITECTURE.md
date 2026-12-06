# Architecture Overview

This document serves as a living architectural reference for **AI Calling Campaign Manager**, enabling developers and AI agents to rapidly understand where code lives, how components interact, and what invariants govern the system. Update this document as the codebase evolves.

---

## 1. Project Structure

The repository is organized as a **Single-Node Python Modular Monolith** with server-side rendered (SSR) HTML views, isolated provider adapters, and campaign-specific domain rules.

```text
AI Calling Campaign/
├── app/                              # Core application package (layered modular monolith)
│   ├── main.py                       # FastAPI entrypoint (mounts dashboard + POST /webhooks/retell)
│   ├── config.py                     # Environment loading (.env / OS env)
│   ├── db/                           # Persistence & consent ledger layer
│   │   ├── database.py               # Engine factory, PRAGMA foreign_keys=ON, BEGIN IMMEDIATE helper
│   │   ├── models.py                 # SQLAlchemy 2.0 ORM models (5 tables + DB constraints)
│   │   └── repositories.py           # Contact registration and deterministic consent ledger queries
│   ├── orchestration/                # Queueing, dispatch, webhook lifecycle & recovery layer
│   │   ├── dispatch_queue.py         # Two-phase claim/send reservations, quotas, calling windows, slot caps
│   │   ├── worker.py                 # Contact enrollment and single-tick dispatch execution
│   │   ├── reconciliation.py         # Ambiguous/accepted call recovery against Retell API
│   │   ├── webhooks.py               # Monotonic provider lifecycle handler & call_id correlation
│   │   └── post_call.py              # Post-call extraction persistence & opt-out suppression cascade
│   ├── providers/                    # External telephony/AI provider adapters & local simulator
│   │   ├── base.py                   # Shared provider data types and exceptions
│   │   ├── mock.py                   # Deterministic zero-network local call simulator
│   │   ├── retell.py                 # Read-only Retell agent, LLM, and call reader
│   │   ├── retell_outbound.py        # Opt-in Retell outbound create-call & v3 metadata recovery
│   │   ├── retell_telemetry.py       # Provider duration, latency, and cost extraction
│   │   └── retell_webhook.py         # HMAC-SHA256 x-retell-signature verification (±300 s)
│   └── web/                          # SSR operator dashboard & reporting layer
│       ├── dashboard.py              # FastAPI router serving the 6 SSR operator dashboard views
│       ├── reporting.py              # Read-only metrics aggregation, contact masking, conflict detection
│       ├── templates/                # Jinja2 HTML views & macros (Tabler v1.4 layout)
│       └── static/                   # Custom dashboard CSS and vendored Tabler v1.4 assets
├── campaigns/                        # Campaign-specific business domain rules
│   └── mortgage_refinancing/         # Indonesian KPR refinancing schema & routing domain
│       ├── extraction.py             # Strict 9-field Pydantic validation & safe HH:MM hint parser
│       └── routing.py                # Deterministic lead / callback / review / opt-out router
├── migrations/                       # Alembic schema migrations (0001 through 0006)
├── scripts/                          # Operational CLI commands, seeders, and reproducible benchmarks
│   ├── run_mock_campaign.py          # Local simulation runner
│   ├── run_retell_campaign.py        # Opt-in Retell outbound batch runner & --reconcile-only CLI
│   ├── check_retell_connection.py    # Authenticated read-only Retell diagnostic
│   ├── seed_dashboard.py             # Synthetic dashboard demo seeder (with sample audio/transcripts)
│   ├── run_cloud_demo.py             # Ephemeral read-only Cloud Run dashboard entrypoint
│   ├── run_cloud_server.py           # Full Cloud Run server entrypoint (Neon PostgreSQL + webhooks)
│   ├── build_assessment_site.py      # Static GitHub Pages landing-page builder
│   ├── validate_campaign.py          # Local mock simulation validator
│   └── validate_outbound.py          # Mocked-HTTP 100-contact outbound concurrency benchmark
├── site/                             # Static assessment landing-page template & CSS
├── samples/voice_recordings/         # Qualitative browser-test audio recordings & transcripts
├── tests/                            # Automated pytest regression suite (9 modules, 58 tests)
├── docs/                             # Architecture, user stories, data flow, prompts, validation docs
├── .github/workflows/                # Manual GitHub Pages publishing workflow
├── Dockerfile                        # Read-only Cloud Run synthetic dashboard container
├── pyproject.toml                    # Python 3.12 dependencies and pytest configuration
├── README.md                         # Project overview and quick start
└── docs/ARCHITECTURE.md              # This document
```

---

## 2. High-Level System Diagram

**Role Split:** Retell AI acts solely as the **single-call voice execution engine** (Agent *Ardi*); this repository acts as the **campaign orchestrator, consent ledger, deterministic post-call router, and operator dashboard**.

![AI Calling Campaign Manager — High-Level Architecture](images/system-architecture.jpg)

*Editable source:* [`docs/diagrams/system-architecture.excalidraw`](diagrams/system-architecture.excalidraw)

---

## 3. Core Components

### 3.1. Frontend

- **Name:** Operator Dashboard (Server-Side Rendered Web UI)
- **Description:** Read-only web interface exposing 6 views (`Overview`, `Campaigns`, `Contacts`, `Call History`, `Call Detail`, `Review Queue`), HTML5 audio playback & turn-by-turn transcripts on `/calls/{id}`, and privacy-safe CSV export at `/reviews/export.csv` (`?queue=all|leads|callbacks`).
- **Technologies:** Jinja2 templates, vendored Tabler v1.4 CSS/JS (`app/web/static/vendor/tabler/`), custom stylesheet (`app/web/static/dashboard.css`).
- **Deployment:** Served directly by FastAPI locally (`127.0.0.1:8000`) or on Google Cloud Run (`scripts/run_cloud_demo.py` for ephemeral demo; `scripts/run_cloud_server.py` for Neon-backed live service).

### 3.2. Backend Services

#### 3.2.1. Web Application & Webhook Receiver (`app/main.py`, `app/orchestration/webhooks.py`, `app/web/dashboard.py`, `app/web/reporting.py`)

- **Name:** FastAPI Monolith Web Server
- **Description:** Serves the SSR dashboard routes and ingests signed Retell lifecycle events (`call_started`, `call_ended`, `call_analyzed`) at `POST /webhooks/retell`, enforcing payload size limits, HMAC verification, monotonic state updates, and contact masking.
- **Technologies:** Python 3.12, FastAPI, Uvicorn, Starlette threadpool dispatch, SQLAlchemy 2.0.
- **Deployment:** Single-host Uvicorn process (local loopback for development; HTTPS reverse proxy / VPS required for live Retell webhooks; isolated read-only demo on Google Cloud Run).

#### 3.2.2. Campaign Orchestrator & Reconciliation Worker (`app/orchestration/worker.py`, `app/orchestration/dispatch_queue.py`, `app/orchestration/reconciliation.py`)

- **Name:** Outbound Dispatch & Recovery Worker
- **Description:** Finite CLI batch worker that enrolls eligible contacts, enforces local calling windows, daily unique-contact/attempt quotas, and a 1–5 active slot cap using two-phase SQLite reservations (`claim_attempt` → `commit_send`), runs provider HTTP outside DB write locks, handles bounded retries, and reconciles `ambiguous` attempts.
- **Technologies:** Python 3.12, SQLAlchemy 2.0 (`BEGIN IMMEDIATE`), `ThreadPoolExecutor`, HTTPX.
- **Deployment:** CLI execution on the same host as the SQLite database (`scripts/run_mock_campaign.py` or `scripts/run_retell_campaign.py`).

#### 3.2.3. Mortgage Domain & Post-Call Router (`campaigns/mortgage_refinancing/`, `app/orchestration/post_call.py`)

- **Name:** KPR Extraction Validator & Deterministic Router
- **Description:** Strictly validates Retell's 9-field post-call extraction via Pydantic v2 (`MortgageExtraction`), normalizes `-1` duration sentinels to `None`, extracts at most one unambiguous `HH:MM` callback hint, routes outcomes (`lead_review`, `callback_review`, `review`, `suppressed`, `none`), and cascades cross-campaign opt-out suppression.
- **Technologies:** Python 3.12, Pydantic v2.
- **Deployment:** Embedded in-process within both the Web Server (webhook path) and Worker CLI (mock path).

---

## 4. Data Stores

### 4.1. Primary Relational Database

- **Name:** Campaign State & Consent Database (`campaigns.sqlite3` locally / **Neon PostgreSQL** in Cloud Run)
- **Type:** SQLite (local/test default) or PostgreSQL via `psycopg` v3 (Neon cloud target), managed with SQLAlchemy 2.0 and Alembic migrations (`0001`–`0006`).
- **Purpose:** Single source of truth for contacts, append-only consent history, campaign rules, durable call attempt reservations/telemetry, and 1:1 post-call analyses (including `transcript` and `recording_url`). `write_transaction()` uses `BEGIN IMMEDIATE` on SQLite and `pg_advisory_xact_lock` on PostgreSQL to preserve atomic slot/quota guarantees across concurrent workers or Cloud Run containers.
- **Key Schemas/Tables:** `contacts`, `consent_events`, `campaigns`, `call_attempts`, `call_analyses` (see [Data Flow & Database Design](DATA_FLOW.md) for the full ERD and constraints).

### 4.2. Static Media & Validation Artifacts

- **Name:** Local Static Assets & Evidence Storage
- **Type:** Repository filesystem (`samples/voice_recordings/`, `output/validation/`)
- **Purpose:** Stores qualitative browser-test recordings/transcripts (`audio1.wav`, `audio2.wav`, `example1.txt`) and reproducible synthetic benchmark JSON outputs (`final_release_benchmark.json`). Excluded from live application DB state today.

---

## 5. External Integrations / APIs

- **Service Name:** Retell AI (`https://api.retellai.com`)
- **Purpose:** Conversational voice agent execution (Indonesian KPR persona *Ardi* using `retell-llm` and `eleven_multilingual_v2`), PSTN telephony placement, call status recovery, and 9-field post-call analysis.
- **Integration Method:**
  - Outbound REST via HTTPX (`POST /v2/create-phone-call` with `idempotency_key` and `honor_internal_dnc: true`).
  - Recovery & read-only diagnostics via HTTPX (`GET /get-agent`, `GET /get-retell-llm`, `GET /v2/get-call/{id}`, `POST /v3/list-calls`).
  - Inbound signed webhooks (`POST /webhooks/retell` verified via `x-retell-signature` HMAC-SHA256).
  - Local fallback adapter (`MockVoiceProvider`) enables full zero-network simulation and testing.

---

## 6. Deployment & Infrastructure

- **Cloud Provider:** Google Cloud Platform (Cloud Run) + **Neon** (managed serverless PostgreSQL) + GitHub Pages (static landing site).
- **Key Services Used:**
  - **Google Cloud Run (`asia-southeast2`):**
    - *Demo mode (default `CMD`):* `scripts/run_cloud_demo.py` serves the read-only synthetic dashboard with an ephemeral SQLite DB and sample audio.
    - *Live / Neon mode (`CMD` override):* `scripts/run_cloud_server.py` serves the full FastAPI app (Dashboard + CSV Export + signed `POST /webhooks/retell`) backed by Neon PostgreSQL (`DATABASE_URL`, optional `AUTO_MIGRATE=true`).
  - **Neon PostgreSQL:** Serverless Postgres database shared between the Cloud Run Web Service and any Cloud Run Job / local CLI worker (`scripts/run_retell_campaign.py`).
  - **GitHub Pages:** Hosts the static assessment landing page built from `site/` and `output/validation/final_release_benchmark.json`.
- **CI/CD Pipeline:** Manual GitHub Actions workflow (`.github/workflows/assessment-pages.yml`) for Pages publishing; Cloud Build GitHub trigger for the Cloud Run demo container (`Dockerfile`).
- **Monitoring & Logging:** Uvicorn access logging disabled (`--no-access-log`) to avoid leaking PII; structured JSON summaries emitted by CLI runners (`run_retell_campaign.py`, `validate_outbound.py`). Automated alerting is not yet implemented.

---

## 7. Security Considerations

- **Authentication:**
  - Retell API calls authenticate via `Authorization: Bearer <RETELL_API_KEY>`.
  - Inbound webhooks authenticate via `x-retell-signature` HMAC-SHA256 over raw body + timestamp within a ±300 s replay window (2 MB request cap).
  - Operator dashboard has **no authentication yet** and is strictly loopback-bound (`127.0.0.1`) locally; hosted demo exposes only synthetic data with `/webhooks/retell` and `/openapi.json` removed.
- **Authorization:**
  - Live outbound calling is disabled by default (`CALL_PROVIDER=mock`, `LIVE_CALLS_ENABLED=false`) and gated behind explicit CLI authorization (`--authorize-test-dispatch`), E.164 `RETELL_TEST_NUMBER_ALLOWLIST`, agent-ID matching, and active consent ledger checks.
- **Data Encryption & Privacy:**
  - TLS/HTTPS in transit for all Retell API and production webhook traffic (`follow_redirects=False`).
  - Dashboard masks raw E.164 numbers to `C-xxxx`, withholds raw callback text (except one validated `HH:MM` hint), and sets `Cache-Control: no-store`.
  - Secrets (`.env`), SQLite databases, and raw provider exports (`private/`) are excluded via `.gitignore`, `.dockerignore`, and `.gcloudignore`.
- **Key Security Practices / Architectural Invariants:**
  - Never perform external HTTP I/O inside an open SQLite write transaction.
  - Never allow LLM extraction output to directly bypass consent checks or auto-schedule calls; all routing passes through `decide_route()`.
  - Never auto-retry `ambiguous` post-send attempts without confirmed provider reconciliation.

---

## 8. Development & Testing Environment

- **Local Setup Instructions:** See [Setup and Reproduction Guide](SETUP_GUIDE.md). Quick start (Python 3.12 + `uv`, zero credentials required):
  ```powershell
  uv sync --locked
  uv run --locked pytest -q
  uv run --locked python -m scripts.run_cloud_demo
  ```
- **Testing Frameworks:** `pytest` (58 automated tests across 9 modules covering persistence/migrations, worker quotas, multi-threaded concurrency, Retell read/outbound HTTP mocks, signed webhooks, reliability, dashboard rendering, and hosted demo isolation).
- **Code Quality & Verification Tools:** `alembic check` for schema drift, HTTPX `MockTransport` for deterministic outbound HTTP verification, and reproducible JSON benchmark scripts (`scripts/validate_outbound.py`).

---

## 9. Future Considerations / Roadmap

- **Continuous Scheduler & Alerting (To-Be):** Run `scripts/run_retell_campaign.py` on a Cloud Scheduler + Cloud Run Job (or lightweight background loop) during active calling windows, with alerting for stuck `ambiguous` slots and elevated 429/5xx rates.
- **Operator Auth & Review Workflow (To-Be):** Add authenticated roles, review resolution actions (with HTMX/forms + audit trail), and PII retention/deletion policies before exposing live customer data publicly on Cloud Run.
- **Live PSTN Pilot & Semantic Benchmark (To-Be):** Complete Retell KYC/sender provisioning, publish Agent *Ardi* with the aligned `deferred` selector, configure the Cloud Run HTTPS webhook URL in Retell, and run an allowlisted PSTN pilot plus a labeled Indonesian extraction benchmark.

---

## 10. Project Identification

- **Project Name:** AI Calling Campaign Manager (`ai-calling-campaign-manager`)
- **Repository URL:** Local workspace (`D:\01_Work\AI Calling Campaign`) — configure public GitHub URL prior to external publishing
- **Primary Contact/Team:** Project Owner (`Muhammad Rifqi Maruf`)
- **Date of Last Update:** 2026-12-06

---

## 11. Glossary / Acronyms

- **KPR:** *Kredit Pemilikan Rumah* — Indonesian residential mortgage loan.
- **E.164:** International telephone number format (e.g., `+6281234567890`).
- **PSTN:** Public Switched Telephone Network (real cellular/landline telephony, as opposed to browser Web Calls or local mocks).
- **Consent Ledger:** Append-only `consent_events` history (`granted`, `denied`, `opt_out`) governing outbound dialing eligibility.
- **Two-Phase Dispatch:** Separating atomic SQLite slot/quota reservations (`claim_attempt`, `commit_send`) from lock-free external provider HTTP requests.
- **Ambiguous State:** Attempt state entered when a provider create-call outcome is uncertain after `send_started_at` (e.g., timeout/5xx); holds its slot until reconciled to prevent duplicate dials.
- **Reconciliation:** Polling Retell (`v2/get-call` or `v3/list-calls` by `metadata.dispatch_id`) to recover missed webhooks or resolve `ambiguous` attempts.
- **SSR:** Server-Side Rendering — HTML generated on the server via Jinja2 + Tabler instead of a separate client-side SPA.
- **HMAC-SHA256:** Cryptographic signature check (`x-retell-signature`) verifying webhook authenticity and replay freshness (±300 s).

---
[README](../README.md) · [User Stories](USER_STORIES.md) · [Data Flow & Diagrams](DATA_FLOW.md) · [Main Workflow](WORKFLOW.md) · [Setup Guide](SETUP_GUIDE.md)

# AI Calling Campaign Manager

A consent-aware outbound calling campaign prototype built for the **99 Group AI Aptitude Assessment**. It automates contacting up to **100 eligible people per day** to identify active Indonesian mortgages (KPR) and refinancing interest while strictly separating **refinancing interest**, **automated callback permission**, **human follow-up permission**, and **opt-out suppression**.

## Core capabilities

- **Consent & quota enforcement:** Evaluates an immutable consent ledger (`opt_out` > `denied` > `granted` with optional expiry), campaign-local timezones and calling windows, daily unique-contact and attempt quotas, and a 1–5 active slot cap before any dispatch.
- **Two-phase safe dispatch:** Splits SQLite `BEGIN IMMEDIATE` reservation and send authorization from external HTTP I/O, preventing duplicate sends and holding ambiguous outcomes for reconciliation instead of blind retries.
- **Pluggable voice providers:** Defaults to a deterministic local mock provider; includes an explicit opt-in Retell outbound adapter (`idempotency_key`, E.164 test-number allowlist, `honor_internal_dnc`) and a read-only diagnostic client.
- **Verified lifecycle & deterministic routing:** Validates signed Retell webhooks (HMAC-SHA256 + 5-minute replay window), shares lifecycle transitions with API-based reconciliation, validates 9 structured KPR fields with strict Pydantic models, and routes outcomes to `lead_review`, `callback_review`, `review`, `suppressed`, or `none`.
- **Operator dashboard:** Read-only FastAPI + Jinja2 interface styled with local **Tabler v1.4** (`@tabler/core`), displaying masked contact aliases (`C-0001`), campaign quotas, telemetry, and triage queues.

```mermaid
flowchart LR
    C["Consent ledger & campaigns"] --> W["Worker & SQLite reservations"]
    W --> P["Mock or opt-in Retell adapter"]
    P --> A["Strict post-call validation & routing"]
    H["Signed Retell webhooks"] --> A
    R["Reconciliation lookup"] --> A
    A --> D["Read-only Tabler dashboard"]
```

## Dashboard preview

![Tabler operator dashboard seeded with synthetic contacts and mock activity](docs/images/dashboard-simulation.png)

*Screenshot generated from the synthetic dashboard seed (`scripts/seed_dashboard.py`). The 100-contact outbound concurrency benchmark runs separately.*

## Validation summary

| Area | Result |
| --- | --- |
| Automated regression | **58 tests passed** (`pytest -q`, zero Retell credentials required), including all 6 seeded dashboard routes and local Tabler static assets. |
| Daily capacity | **100 of 150 eligible synthetic contacts** dispatched and completed; **50 deferred** cleanly at the daily quota boundary. |
| Concurrency | **5 overlapping mock HTTP requests** and **5 simulated ongoing calls** measured independently; **20 extra ticks** blocked by the slot cap. |
| Safety | **0** duplicate requests, **0** missing-consent dispatches, **0** opt-out dispatches, **0** real phone calls; ambiguous timeout issued **1** create request across restart and reconciliation. |
| Retell read-only | Agent v1 and one associated ended browser call retrieved; **9/9** extraction fields passed local schema validation. |

See [Testing and Validation Results](docs/TEST_RESULTS.md) and [latest benchmark JSON](output/validation/final_release_benchmark.json).

## Quick start

Requires Python 3.12 and `uv`. Run from the repository root (no Retell credentials or real phone calls required):

```powershell
uv sync --locked
$env:DATABASE_URL = 'sqlite:///dashboard-demo.sqlite3'
uv run --locked alembic upgrade head
uv run --locked python -m scripts.seed_dashboard
uv run --locked uvicorn app.main:app --host 127.0.0.1 --no-access-log
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/) for the read-only operator dashboard.

## Repository layout

| Path | Contents |
| --- | --- |
| [`app/`](app/) | FastAPI entrypoint, SQLAlchemy models, dispatch queue, worker, webhook/reconciliation handlers, providers, reporting, Jinja2 templates, and local Tabler assets. |
| [`campaigns/mortgage_refinancing/`](campaigns/mortgage_refinancing/) | Strict Pydantic extraction schema (`MortgageExtraction`) and deterministic business routing (`decide_route`). |
| [`migrations/`](migrations/) | 5 Alembic schema migrations (`0001_initial` → `0005_dispatch_reservations`). |
| [`scripts/`](scripts/) | Dashboard seeder, mock/Retell runners, outbound benchmark, read-only Retell diagnostic, Cloud Run synthetic demo, and static Pages builder. |
| [`tests/`](tests/) | 9 pytest suites covering persistence, concurrency, reliability, webhooks, worker, Retell adapters, dashboard, and hosted demo. |
| [`samples/voice_recordings/`](samples/voice_recordings/) | Manual Indonesian browser voice-test recordings (`audio1.wav`, `audio2.wav`) and conversation transcripts (`example1.txt`, `example2.txt`). |
| [`docs/workflows/`](docs/workflows/) | Importable Retell AI agent workflow export ([`retell-kpr-refinancing-poc-v1.json`](docs/workflows/retell-kpr-refinancing-poc-v1.json)). |
| [`docs/`](docs/) | Architecture, workflow, AI/prompt specifications, engineering review, validation evidence, experiment log, limitations, and setup guide. |

## Documentation index

| Document | Scope |
| --- | --- |
| [System Architecture](docs/ARCHITECTURE.md) | Component boundaries, data model, two-phase transactions, security, and UI stack. |
| [End-to-End Workflow](docs/WORKFLOW.md) | Execution modes, enrollment-to-review lifecycle, routing rules, and failure recovery. |
| [AI Usage and Implementation Decisions](docs/AI_USAGE.md) | Retell/LLM/voice configuration, AI-assisted engineering boundaries, and deterministic policy split. |
| [Voice Agent Prompts](docs/AGENT_PROMPTS.md) | Verbatim retrieved Retell system prompt, welcome message, 9 extraction specs, and evaluation criteria. |
| [Engineering Review and Acceptance Criteria](docs/ENGINEERING_REVIEW.md) | Requirement traceability matrix, architectural trade-offs, residual risks, and privacy review. |
| [Testing and Validation Results](docs/TEST_RESULTS.md) | Current 58-test suite, outbound HTTP benchmark, reliability checks, and historical runs. |
| [Experiment Log](docs/EXPERIMENT_LOG.md) | Owner browser voice experiments, archived recordings, and Phase 1–9 engineering progression. |
| [Known Limitations and Future Improvements](docs/LIMITATIONS.md) | Explicit current boundaries and prioritized production roadmap. |
| [Setup and Reproduction Guide](docs/SETUP_GUIDE.md) | Installation, local dashboard, tests, benchmarks, optional Retell diagnostics, and troubleshooting. |

Additional references: [Assessment Submission](docs/ASSESSMENT_SUBMISSION.md) · [Hosted Demo Setup](docs/DEPLOY_DEMO.md)

## Key limitations

Live PSTN telephony, production webhook delivery, and five simultaneous real phone calls remain unverified; validation relies on deterministic fixtures, HTTPX mock transport, and one read-only historical browser call. Semantic extraction accuracy requires a broader human-labeled Indonesian dataset, and the local dashboard has no operator authentication. See [Known Limitations](docs/LIMITATIONS.md).

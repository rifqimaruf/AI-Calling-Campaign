# System Architecture

A modular Python 3.12 monolith designed for deterministic local state, safe external call dispatch, and zero-credential reproducibility.

- **API & UI:** FastAPI serves signed Retell webhook ingestion (`POST /webhooks/retell`) and a read-only Jinja2 dashboard styled with vendored **Tabler v1.4** (`app/static/vendor/tabler/`).
- **Persistence:** SQLAlchemy 2.0 + SQLite with `PRAGMA foreign_keys=ON`, `BEGIN IMMEDIATE` write transactions, and 5 Alembic migrations (`migrations/versions/`).
- **Transport & validation:** HTTPX isolates Retell API calls for `MockTransport` testing; strict Pydantic v2 models validate post-call extraction independently of provider transport.

```mermaid
flowchart LR
    CLI["CLI / Benchmark"] --> W["Worker (app/worker.py)"]
    W --> Q["2-Phase Queue (app/dispatch_queue.py)"]
    Q --> DB[("SQLite + Alembic")]
    W --> M["Mock Provider"]
    W --> O["Retell Outbound Adapter"]
    O --> R["Retell API"]
    M --> A["Post-Call Validation & Routing"]
    R --> H["Signed Webhook (/webhooks/retell)"]
    H --> L["Shared Lifecycle Handler"]
    RC["Reconciliation CLI"] --> R
    RC --> L
    L --> A
    A --> DB
    DB --> D["Read-Only Tabler Dashboard"]
    DIAG["Read-Only Diagnostic"] --> R
```

## Component boundaries

| Component | Module(s) | Responsibility |
| --- | --- | --- |
| **Queue & Worker** | [`app/worker.py`](../app/worker.py), [`app/dispatch_queue.py`](../app/dispatch_queue.py) | Contact enrollment, timezone calling windows, daily unique-contact/attempt quotas, 1–5 concurrency slot caps, two-phase claim/send authorization, stale-claim reclamation, and bounded retries. |
| **Consent Ledger** | [`app/repositories.py`](../app/repositories.py) | E.164 contact registration and deterministic consent evaluation (`opt_out` always wins; `denied` beats `granted` on equal timestamps; supports `expires_at`). |
| **Provider Adapters** | [`app/providers/mock.py`](../app/providers/mock.py), [`retell.py`](../app/providers/retell.py), [`retell_outbound.py`](../app/providers/retell_outbound.py), [`retell_telemetry.py`](../app/providers/retell_telemetry.py), [`retell_webhook.py`](../app/providers/retell_webhook.py) | Deterministic local simulation; read-only Retell agent/LLM/call inspection; opt-in outbound `POST /v2/create-phone-call` with `idempotency_key` and `honor_internal_dnc`; metadata lookup (`POST /v3/list-calls`); HMAC-SHA256 signature verification; and telemetry parsing. |
| **Lifecycle & Recovery** | [`app/webhooks.py`](../app/webhooks.py), [`app/reconciliation.py`](../app/reconciliation.py) | Associates provider events and recovered calls by `provider_call_id` or validated `dispatch_id` metadata; advances attempt state monotonically without reopening terminal states. |
| **Mortgage Domain** | [`campaigns/mortgage_refinancing/`](../campaigns/mortgage_refinancing/), [`app/post_call.py`](../app/post_call.py) | Strict 9-field schema validation (`MortgageExtraction`), deterministic review routing (`decide_route`), safe clock-time hint parsing, and automatic opt-out suppression. |
| **Reporting & Dashboard** | [`app/reporting.py`](../app/reporting.py), [`app/dashboard.py`](../app/dashboard.py), [`app/templates/`](../app/templates/), [`app/static/`](../app/static/) | Aggregates persisted state into masked contact aliases (`C-0001`), separates mock vs. provider telemetry, detects `consent_conflict`, and renders 6 read-only Tabler views. |

## Data model

```mermaid
erDiagram
    CONTACT ||--o{ CONSENT_EVENT : records
    CONTACT ||--o{ CALL_ATTEMPT : receives
    CAMPAIGN ||--o{ CALL_ATTEMPT : schedules
    CALL_ATTEMPT ||--o| CALL_ANALYSIS : records
```

- **`contacts`**: Unique E.164 phone number and `synthetic` boolean flag.
- **`campaigns`**: Provider, `agent_reference`, IANA `timezone`, calling window (`window_start_minute`..`window_end_minute`), `daily_contact_limit`, `daily_attempt_limit`, `max_attempts_per_contact`, and `paused`.
- **`consent_events`**: Append-only ledger (`granted`, `denied`, `opt_out`), `source`, UTC Unix `recorded_at`, optional `expires_at`.
- **`call_attempts`**: Unique on `(campaign_id, contact_id, attempt_number)` and `(provider, provider_call_id)`; unique `dispatch_id`; state enum (`queued`, `submitting`, `ambiguous`, `accepted`, `finished`, `failed`, `cancelled`); reservation timestamps (`dispatch_day`, `reserved_at`, `send_started_at`, `dispatch_agent`); nullable provider telemetry (`provider_status`, `connected_at`, `duration_ms`, `latency_ms`, `provider_cost`).
- **`call_analyses`**: 1:1 keyed by `attempt_id` (`route`, sanitized `report` JSON, `received_at`, optional `callback_time_hint`), preventing duplicate review items on repeated webhook deliveries.

See [`app/models.py`](../app/models.py) and [`migrations/versions/0005_dispatch_reservations.py`](../migrations/versions/0005_dispatch_reservations.py).

## Transaction and concurrency boundaries

1. **Claim transaction (`BEGIN IMMEDIATE`)**: Reclaims stale `submitting` rows (>90 s), verifies campaign state/window, enforces local-day unique-contact and attempt limits plus the shared provider slot cap (1–5 across `submitting`/`ambiguous`/`accepted`), prevents concurrent claims for the same contact across campaigns, and writes `dispatch_id`, `dispatch_day`, `reserved_at`, and `dispatch_agent`.
2. **Send authorization transaction (`BEGIN IMMEDIATE`)**: Re-verifies claim ownership, campaign/agent match, calling window, current consent, and synthetic/allowlist eligibility. Records `send_started_at` and commits before any outbound I/O.
3. **External provider execution**: Runs HTTP **outside** SQLite write transactions so up to 5 provider requests can overlap while short DB writes remain atomic. Result recording, webhook updates, and reconciliation each run in separate short transactions.
4. **Ambiguous-send hold**: If a request times out or returns an uncertain response after `send_started_at`, the attempt moves to `ambiguous` and retains its slot until confirmed provider evidence resolves it.

## Security and privacy boundaries

- **Outbound opt-in**: Disabled by default (`CALL_PROVIDER=mock`, `LIVE_CALLS_ENABLED=false`). Live dispatch requires explicit CLI authorization (`--authorize-test-dispatch`), matching campaign `agent_reference`, valid sender, E.164 test-number allowlist, and active outbound consent.
- **Webhook verification**: Reads raw request body (2 MB cap), validates `x-retell-signature` HMAC-SHA256 over `body + timestamp` within ±300 s, and correlates unknown call IDs strictly against `dispatch_id`, `attempt_id`, `agent_id`, and `to_number`.
- **Dashboard & artifacts**: Binds to loopback (`127.0.0.1`) locally; masks phone numbers to `C-xxxx`; withholds raw callback text except one validated `HH:MM` unconfirmed hint; serves `Cache-Control: no-store`; and keeps credentials, SQLite databases, and raw exports out of public artifacts.

---
[README](../README.md) · [End-to-End Workflow](WORKFLOW.md) · [Engineering Review](ENGINEERING_REVIEW.md) · [Limitations](LIMITATIONS.md)

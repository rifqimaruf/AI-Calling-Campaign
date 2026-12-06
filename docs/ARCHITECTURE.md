# System architecture

The application is a modular Python 3.12 monolith. FastAPI serves signed event ingestion and a read-only Jinja2 dashboard. SQLAlchemy and SQLite keep campaign state local and reproducible, with Alembic migrations for schema changes. HTTPX separates Retell transport from orchestration and allows request-level testing with mock transport. Pydantic validates extraction, while uv locks dependencies and pytest runs regressions.

```mermaid
flowchart LR
    CLI["Campaign CLI or benchmark"] --> W["Worker"]
    W --> Q["SQLite claim and authorization"]
    Q --> DB[("SQLite")]
    W --> M["Mock voice provider"]
    W --> O["Retell outbound adapter"]
    O --> R["Retell API"]
    M --> A["Post-call validation and routing"]
    R --> H["FastAPI signed webhook"]
    H --> L["Shared lifecycle handler"]
    RC["Reconciliation command"] --> R
    RC --> L
    L --> A
    A --> DB
    DB --> D["Read-only operator dashboard"]
    DIAG["Read-only diagnostic"] --> R
```

The reconciliation command shares lifecycle handling with signed webhook ingestion. It retrieves provider evidence using its own authenticated HTTP requests; it does not post synthetic events to the public webhook endpoint.

## Component boundaries

| Component | Responsibility |
| --- | --- |
| [Worker](../app/worker.py) and [queue claims](../app/dispatch_queue.py) | Enrollment, local-time eligibility, quota and slot enforcement, dispatch authorization, and bounded retries. |
| Provider adapters | [Mock](../app/providers/mock.py) supplies deterministic outcomes. [Retell reader](../app/providers/retell.py) looks up existing records. [Retell outbound adapter](../app/providers/retell_outbound.py) handles authenticated create requests, response validation, and provider lookup for reconciliation. |
| [Lifecycle handling](../app/webhooks.py) and [reconciliation](../app/reconciliation.py) | Associate provider events and recovered calls with local attempts and advance lifecycle state. |
| [Mortgage module](../campaigns/mortgage_refinancing/) and [post-call service](../app/post_call.py) | Validate structured extraction and apply campaign-specific review and suppression rules. Provider transport stays outside these rules. |
| [Reporting](../app/reporting.py) and [dashboard](../app/dashboard.py) | Query persisted outcomes and show masked contacts, quota use, and review status. |

## Data model

```mermaid
erDiagram
    CONTACT ||--o{ CONSENT_EVENT : records
    CONTACT ||--o{ CALL_ATTEMPT : receives
    CAMPAIGN ||--o{ CALL_ATTEMPT : schedules
    CALL_ATTEMPT ||--o| CALL_ANALYSIS : records
```

A contact stores its normalized number and whether it is synthetic. Consent events record explicit decisions and effective times. A campaign stores provider and agent selection, timezone, calling window, and separate daily limits for unique contacts and attempts.

An attempt is unique by campaign, contact, and attempt number. The reservation adds a unique dispatch ID, recorded quota day, reservation time, and send-authorization time. A unique provider-and-call-ID pair prevents duplicate association. Analysis is keyed by attempt, so duplicate events can update lifecycle state without creating another review item. [SQLAlchemy models](../app/models.py) · [Dispatch migration](../migrations/versions/0005_dispatch_reservations.py)

## Transaction and concurrency boundaries

1. **Claim transaction.** SQLite's immediate write transaction reserves one place under the campaign's local-day quotas and a provider slot. It prevents simultaneous claims for the same contact across campaigns. The active cap is shared by workers using the same SQLite database and provider. Processes should use the same configured limit, from one to five.
2. **Send authorization transaction.** The worker verifies that it still owns the reservation, the campaign remains valid for the current date and window, and the contact remains eligible under the consent ledger and applicable test-number allowlist. It records the send marker and commits.
3. **Provider execution.** The adapter performs HTTP outside the write transaction. A result transaction records a validated provider call ID and outcome. Webhook handlers and reconciliation updates each use separate short transactions.

A reservation consumes quota before the send marker. The dispatched metric distinguishes authorized sends from unsent claims. SQLite still serializes the short writes, while provider requests can overlap. An ambiguous result continues to occupy a slot until confirmed provider evidence resolves it. See [workflow recovery](WORKFLOW.md#failures-and-recovery) for the state transitions and [test results](TEST_RESULTS.md) for observed concurrency.

## Security and reporting boundaries

The webhook endpoint verifies the signature over the original request body and checks timestamp freshness. State changes require a matching provider call ID or a validated correlation against the reserved attempt. Duplicate deliveries use a single persisted analysis, and late events do not reopen terminal attempts. Opt-out can suppress pending review items and queued or unsent attempts.

Outbound defaults to disabled. The authorized path requires a matching campaign agent, test-number allowlist, and valid outbound consent. The dashboard uses contact aliases, omits raw callback text, and keeps provider call metrics separate from mock completions. Recognizable callback times remain unconfirmed hints. Raw configuration snapshots, credentials, local databases, transcripts, and recordings are outside the public evidence. The local dashboard binds to loopback because operator authentication is outside this implementation. [Setup and reproduction](SETUP_GUIDE.md) · [Limitations](LIMITATIONS.md)

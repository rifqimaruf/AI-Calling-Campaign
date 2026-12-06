# Data Flow & Database Design

This document defines the data flows, interaction sequences, attempt lifecycle states, and database schema for **AI Calling Campaign Manager**. Current implementation (**As-Is**) and planned extensions (**To-Be**) are explicitly distinguished where applicable.

---

## 1. DFD Level 0 — Context Data Flow

High-level view of data entering and leaving the system boundary.

```mermaid
flowchart LR
    CM["Campaign Manager"]
    OP["Operations / Sales Reviewer"]
    RETELL["Retell AI Platform"]

    P0(("0.0\nAI Calling\nCampaign Manager"))

    CM -->|"Contacts (E.164), consent records,\ncampaign rules, CLI trigger"| P0
    P0 -->|"Outbound dial request\n(from, to, agent_id, dispatch_id)"| RETELL
    P0 -->|"Recovery lookup\n(call_id or dispatch_id)"| RETELL
    RETELL -->|"Signed call events, telemetry,\n9-field analysis, transcript & audio URL"| P0
    P0 -->|"Masked KPIs, call history, CSV export,\nreview queues, transcript & audio player"| OP
```

---

## 2. DFD Level 1 — Decomposed Processes & Data Stores

Shows the three core data pipelines (**Flow A: Outbound**, **Flow B: Inbound & Recovery**, **Flow C: Operator Reporting**) and which database tables each process reads or writes.

```mermaid
flowchart TB
    CM["Campaign Manager"]
    OP["Operator Browser"]
    RETELL["Retell AI API"]

    subgraph Processes["Core Processes"]
        P1(("1.0\nEnroll &\nClaim Quota"))
        P2(("2.0\nAuthorize &\nDispatch Call"))
        P3(("3.0\nIngest Webhook\n& Reconcile"))
        P4(("4.0\nValidate &\nRoute Outcome"))
        P5(("5.0\nAggregate &\nRender UI"))
    end

    subgraph DataStores["SQLite Data Stores"]
        D1[("D1: contacts &\nconsent_events")]
        D2[("D2: campaigns")]
        D3[("D3: call_attempts")]
        D4[("D4: call_analyses")]
    end

    CM -->|"Contacts, consent, campaign config"| D1
    CM -->|"Campaign limits & windows"| D2

    D1 -->|"Eligible contacts"| P1
    D2 -->|"Window, daily caps, slot cap"| P1
    P1 -->|"Create queued / claim submitting"| D3

    D1 -->|"Fresh consent recheck"| P2
    D3 -->|"Claimed attempt + dispatch_id"| P2
    P2 -->|"Commit send_started_at / accepted / ambiguous"| D3
    P2 -->|"POST /v2/create-phone-call"| RETELL

    RETELL -->|"POST /webhooks/retell (HMAC)"| P3
    P3 <-->|"GET /v2/get-call or POST /v3/list-calls"| RETELL
    P3 -->|"Update state, telemetry, provider_call_id"| D3
    P3 -->|"Raw call_analysis, transcript & audio URL"| P4

    D1 -->|"Current outbound consent"| P4
    P4 -->|"Route, 9-field JSON, transcript & audio URL"| D4
    P4 -->|"Append opt_out (if requested)"| D1
    P4 -->|"Cancel unsent attempts (if opt_out)"| D3

    D1 -->|"Masked C-xxxx & consent status"| P5
    D2 -->|"Campaign quotas"| P5
    D3 -->|"Attempt history & active slots"| P5
    D4 -->|"Review queues & call detail"| P5
    P5 -->|"Rendered HTML (Cache-Control: no-store)"| OP
```

---

## 3. UML Sequence Diagrams

### 3.1 Flow A + B — Happy-Path Outbound Dispatch & Signed Webhook Lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant W as Worker (worker.py)
    participant DB as SQLite (BEGIN IMMEDIATE)
    participant R as Retell API
    participant WH as FastAPI (/webhooks/retell)
    participant DOM as Domain Rules (post_call + routing)

    W->>DB: claim_attempt() — check window, quota, slot <= 5
    DB-->>W: Reserved (state=submitting, dispatch_id)

    W->>DB: commit_send() — recheck consent & allowlist, set send_started_at
    DB-->>W: Authorized (phone_e164, dispatch_id)

    Note over W,R: External HTTP runs OUTSIDE SQLite write locks
    W->>R: POST /v2/create-phone-call (idempotency_key=dispatch_id, metadata)
    R-->>W: 201 Created (call_id, call_status=registered)

    W->>DB: bind_retell_call(call_id) -> state=accepted

    Note over R: Voice Agent "Ardi" conducts Bahasa Indonesia KPR call

    R->>WH: POST /webhooks/retell (call_started + x-retell-signature)
    WH->>WH: Verify 2 MB limit & HMAC-SHA256 (+/-300s)
    WH->>DB: apply_retell_update() -> provider_status=ongoing, connected_at
    WH-->>R: 204 No Content

    R->>WH: POST /webhooks/retell (call_ended + telemetry)
    WH->>DB: state=finished, duration_ms, latency_ms, provider_cost
    WH-->>R: 204 No Content

    R->>WH: POST /webhooks/retell (call_analyzed + 9 fields)
    WH->>DOM: record_mortgage_analysis()
    DOM->>DOM: Validate MortgageExtraction (-1 -> None) & decide_route()
    DOM->>DB: Insert CallAnalysis (route, 9 fields, transcript, recording_url)
    WH-->>R: 204 No Content
```

### 3.2 Mid-Call Opt-Out Suppression Cascade

```mermaid
sequenceDiagram
    autonumber
    participant R as Retell AI
    participant WH as FastAPI (/webhooks/retell)
    participant PC as Post-Call Service (post_call.py)
    participant DB as SQLite

    R->>WH: POST /webhooks/retell (call_analyzed, opt_out_requested=true)
    WH->>PC: record_mortgage_analysis()
    PC->>DB: Append ConsentEvent(decision="opt_out", source="retell_analysis")
    PC->>DB: Cancel all queued & unsent submitting CallAttempts across all campaigns
    PC->>DB: Update prior CallAnalysis rows for this contact -> route="suppressed"
    PC->>DB: Insert current CallAnalysis(route="suppressed")
    WH-->>R: 204 No Content
```

### 3.3 Network Timeout & Ambiguous-Send Reconciliation

```mermaid
sequenceDiagram
    autonumber
    participant W as Worker
    participant DB as SQLite
    participant R as Retell API
    participant RC as Reconciliation CLI (--reconcile-only)

    W->>DB: commit_send() -> send_started_at recorded
    W->>R: POST /v2/create-phone-call (idempotency_key=dispatch_id)
    R--xW: Network timeout / HTTP 5xx (outcome unknown)

    W->>DB: Mark state="ambiguous" (keeps concurrency slot; NO auto-retry)

    Note over RC: Operator or scheduled job triggers recovery
    RC->>DB: Query attempts in ambiguous / accepted / stale submitting
    RC->>R: POST /v3/list-calls (filter agent_id + metadata.dispatch_id)
    R-->>RC: Exactly 1 matching call (has_more=false, call_id, status=ended)
    RC->>DB: bind_retell_call() & apply_retell_update() -> state="finished"
    Note over RC,DB: Slot released; zero duplicate calls issued
```

---

## 4. Call Attempt State Machine

State transitions are strictly monotonic once an attempt reaches a terminal state (`finished`, `failed`, `cancelled`).

```mermaid
stateDiagram-v2
    [*] --> queued: enroll eligible contact
    queued --> submitting: claim_attempt (quota + slot)
    submitting --> queued: paused / outside window / stale pre-send (>90s)
    submitting --> cancelled: consent revoked or opt-out before send
    submitting --> accepted: provider 201 or webhook match
    submitting --> ambiguous: timeout / 5xx / crash after send_started_at
    submitting --> failed: definite 4xx / 429 rejection (retry queued if 429)
    ambiguous --> accepted: reconciled / webhook ongoing
    ambiguous --> finished: reconciled / webhook ended
    ambiguous --> failed: reconciled / webhook error or not_connected
    accepted --> finished: call_ended / call_analyzed (ended)
    accepted --> failed: error / not_connected
```

---

## 5. Entity-Relationship Diagram (ERD) & Data Dictionary

### 5.1 Entity-Relationship Diagram (ERD)

```mermaid
erDiagram
    CONTACTS ||--o{ CONSENT_EVENTS : "records"
    CONTACTS ||--o{ CALL_ATTEMPTS : "receives"
    CAMPAIGNS ||--o{ CALL_ATTEMPTS : "schedules"
    CALL_ATTEMPTS ||--o| CALL_ANALYSES : "produces"

    CONTACTS {
        int id PK
        string phone_e164 UK
        boolean synthetic
    }

    CONSENT_EVENTS {
        int id PK
        int contact_id FK
        string decision "granted | denied | opt_out"
        string source
        int recorded_at "UTC Unix seconds"
        int expires_at "Nullable; granted only"
    }

    CAMPAIGNS {
        int id PK
        string name
        string campaign_type "mortgage_refinancing"
        string provider "mock | retell"
        string agent_reference "Nullable Retell agent_id"
        string timezone "IANA timezone"
        int daily_contact_limit
        int daily_attempt_limit
        int window_start_minute "0..1439"
        int window_end_minute "1..1440"
        int max_attempts_per_contact
        boolean paused
    }

    CALL_ATTEMPTS {
        int id PK
        int campaign_id FK
        int contact_id FK
        int attempt_number
        string provider
        string provider_call_id "Unique per provider"
        string state "queued|submitting|ambiguous|accepted|finished|failed|cancelled"
        int created_at
        int available_at "Nullable retry schedule"
        string dispatch_day "YYYY-MM-DD campaign-local"
        string dispatch_id UK "32-char hex idempotency key"
        int reserved_at
        int send_started_at
        string dispatch_agent
        string provider_status
        int connected_at
        int duration_ms
        float latency_ms
        float provider_cost
    }

    CALL_ANALYSES {
        int attempt_id PK,FK
        string route "lead_review|callback_review|review|suppressed|none"
        json report "Validated 9-field extraction payload"
        int received_at
        string callback_time_hint "Optional HH:MM unconfirmed hint"
        string transcript "Optional conversation text"
        string recording_url "Optional https:// or /media/samples/ URL"
    }
```

### 5.2 Key Integrity Constraints (`app/db/models.py` & `migrations/`)

| Table | Key Constraints & Guarantees |
| --- | --- |
| `contacts` | `phone_e164` unique; validated against strict E.164 format (`+[1-9][0-9]{1,14}`). |
| `consent_events` | Append-only; `expires_at` allowed only when `decision='granted'` and `expires_at > recorded_at`; indexed on `(contact_id, recorded_at, id)`. |
| `campaigns` | `daily_contact_limit > 0`, `daily_attempt_limit > 0`, `max_attempts_per_contact >= 1`, `0 <= window_start_minute < window_end_minute <= 1440`. |
| `call_attempts` | Unique `(campaign_id, contact_id, attempt_number)`, unique `(provider, provider_call_id)`, unique `dispatch_id`; indexed for queue polling, daily quota counting, and active-slot enforcement. |
| `call_analyses` | 1:1 with `call_attempts` via primary key `attempt_id`, guaranteeing duplicate webhook deliveries never create duplicate review items. |

### 5.3 Structured 9-Field Extraction Payload (`call_analyses.report`)

| Field | Allowed Values / Type | Purpose in Routing (`decide_route`) |
| --- | --- | --- |
| `conversation_consent` | `granted` \| `denied` \| `deferred` \| `unknown` | Distinguishes willingness to talk now vs. temporarily busy vs. refused. |
| `has_active_kpr` | `yes` \| `no` \| `unknown` | Confirms whether caller holds an active Indonesian mortgage. |
| `mortgage_duration_months` | `int >= 0` \| `null` (`-1` normalized to `null`) | Records elapsed mortgage duration when known. |
| `primary_concern` | `high_interest_rate` \| `high_monthly_installment` \| `long_tenor` \| `none` \| `other` \| `unknown` | Captures main refinancing pain point for human consultant context. |
| `refinancing_interest` | `interested` \| `not_interested` \| `unsure` \| `unknown` | Measures interest separately from follow-up permission. |
| `follow_up_consent` | `granted` \| `denied` \| `unknown` | Required (`granted`) before routing to `lead_review`. |
| `callback_requested` | `boolean` | Routes to `callback_review` only when `true`, `opt_out_requested=false`, and consent is valid. |
| `opt_out_requested` | `boolean` | When `true`, triggers immediate cross-campaign `opt_out` suppression; missing/non-boolean routes to `review`. |
| `callback_preferred_time` | `string` (raw; parsed separately to optional `HH:MM` hint) | Raw text is never displayed verbatim in dashboard; at most one unambiguous `HH:MM` unconfirmed hint is stored. |

---
[README](../README.md) · [User Stories](USER_STORIES.md) · [System Architecture](ARCHITECTURE.md) · [End-to-End Workflow](WORKFLOW.md)

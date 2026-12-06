# User Stories

Product requirements for **AI Calling Campaign Manager**, documented using the standard User Story format (`As a / I want / So that`, **Acceptance Criteria**, and **Definition of Done**).

## Context — Why Retell AI Alone Is Not Enough

Retell AI executes individual voice conversations (Agent *Ardi* in Bahasa Indonesia) and returns post-call extractions, but it does not own campaign-level governance or internal operations. **AI Calling Campaign Manager** supplies the missing layers:

- **Cross-campaign consent ledger:** Enforces append-only `granted`, `denied`, and permanent `opt_out` rules across all campaigns.
- **Scheduling & quota orchestration:** Enforces local calling windows, 100 unique contacts/day limits, bounded retries, and 1–5 active call slots.
- **Deterministic post-call routing:** Separates refinancing interest, AI callback permission, human follow-up permission, and opt-out suppression.
- **Safe failure recovery:** Prevents duplicate calls on timeouts via two-phase SQLite reservations and metadata reconciliation.
- **Self-contained operator workspace:** Gives internal ops/sales one dashboard for quotas, review queues, and (planned) transcripts and audio playback without logging into Retell.

---

## Epic 1 — Consent Governance & Campaign Configuration

### US-01: Register Contacts with Auditable Consent *(As-Is)*

**As a Campaign Manager,**
**I want to register E.164 contacts alongside an append-only consent ledger (`granted`, `denied`, `opt_out`, and optional `expires_at`),**
**So that every outbound call is backed by verifiable permission and permanent opt-outs are never overwritten.**

**Acceptance Criteria:**
- [x] Criteria 1: Phone numbers are validated against strict E.164 format and stored uniquely in `contacts`.
- [x] Criteria 2: An `opt_out` event always takes precedence over any `granted` or `denied` event regardless of timestamp.
- [x] Criteria 3: On equal timestamps, `denied` takes precedence over `granted`, and expired grants (`expires_at <= now`) evaluate as ineligible.

**Definition of Done:**
- [x] All acceptance criteria are met.
- [x] Code is reviewed and approved.
- [x] Necessary tests are written and pass (`tests/test_persistence.py`).
- [x] Documentation is updated, if applicable.
- [ ] Feature is deployed to the live production environment (verified locally and in ephemeral simulation demo).

---

### US-02: Configure Campaign Guardrails *(As-Is)*

**As a Campaign Manager,**
**I want to configure timezone, calling window, daily unique-contact limit, daily attempt limit, max attempts per contact, and pause state per campaign,**
**So that outbound volume strictly respects operational and compliance boundaries.**

**Acceptance Criteria:**
- [x] Criteria 1: Database constraints enforce positive limits, `max_attempts_per_contact >= 1`, and valid calling windows (`0 <= start < end <= 1440`).
- [x] Criteria 2: Paused campaigns or ticks outside the campaign-local calling window dispatch zero calls.
- [x] Criteria 3: Once 100 unique contacts are dispatched on a campaign-local day, additional contacts are deferred while same-day retries reuse the contact's quota slot within `daily_attempt_limit`.

**Definition of Done:**
- [x] All acceptance criteria are met.
- [x] Code is reviewed and approved.
- [x] Necessary tests are written and pass (`tests/test_worker.py`, `tests/test_reliability.py`).
- [x] Documentation is updated, if applicable.
- [ ] Feature is deployed to the live production environment (verified locally and in synthetic benchmarks).

---

## Epic 2 — Outbound Orchestration & Reliability

### US-03: Bounded Concurrent Outbound Dispatch *(As-Is)*

**As a Campaign Orchestrator,**
**I want to reserve daily quota and a concurrency slot (1–5) in SQLite before executing provider HTTP requests outside the database write lock,**
**So that up to 5 calls can overlap safely without ever double-dialing a contact.**

**Acceptance Criteria:**
- [x] Criteria 1: Active slot cap (1–5) is enforced atomically across `submitting`, `ambiguous`, and `accepted` states; a 6th concurrent tick returns `concurrency_limit`.
- [x] Criteria 2: Consent, allowlist, calling window, and claim ownership are re-verified in `commit_send` immediately before HTTP; revoked consent cancels the attempt with zero network I/O.
- [x] Criteria 3: Live Retell dispatch is disabled by default (`CALL_PROVIDER=mock`, `LIVE_CALLS_ENABLED=false`) and requires explicit CLI authorization (`--authorize-test-dispatch`).

**Definition of Done:**
- [x] All acceptance criteria are met.
- [x] Code is reviewed and approved.
- [x] Necessary tests are written and pass (`tests/test_concurrency.py`, `tests/test_retell_outbound.py`).
- [x] Documentation is updated, if applicable.
- [ ] Feature is deployed to the live PSTN pilot environment (verified via mocked HTTP transport).

---

### US-04: Safe Failure Handling & Ambiguous-Send Reconciliation *(As-Is)*

**As a Campaign Orchestrator,**
**I want uncertain post-send failures (timeouts or HTTP 5xx) to remain held in `ambiguous` until reconciled via Retell API or webhook,**
**So that transient network errors never trigger duplicate phone calls.**

**Acceptance Criteria:**
- [x] Criteria 1: Timeouts, 5xx responses, or crashes after `send_started_at` move the attempt to `ambiguous`, retain its slot, and block re-dialing that contact.
- [x] Criteria 2: Running `--reconcile-only` queries `v2/get-call` or `v3/list-calls` by `agent_id` + `metadata.dispatch_id` (requiring an exact unique match) and advances state monotonically.
- [x] Criteria 3: HTTP `429` responses mark the attempt `failed` and schedule a bounded retry honoring `Retry-After` (120–86,400 s) when `attempt_number < max_attempts_per_contact`.

**Definition of Done:**
- [x] All acceptance criteria are met.
- [x] Code is reviewed and approved.
- [x] Necessary tests are written and pass (`tests/test_retell_outbound.py`).
- [x] Documentation is updated, if applicable.
- [ ] Feature is deployed to the live PSTN pilot environment (verified via mocked HTTP transport).

---

### US-05: Automated Continuous Scheduling *(To-Be)*

**As a Campaign Manager,**
**I want an automated scheduler or background worker loop to execute dispatch and reconciliation ticks during active calling windows,**
**So that campaigns run continuously without manual CLI invocations.**

**Acceptance Criteria:**
- [ ] Criteria 1: Active unpaused campaigns are polled automatically during their configured local calling window.
- [ ] Criteria 2: Periodic reconciliation resolves stale `submitting` and `ambiguous` attempts automatically and surfaces unresolved items for operator alert.
- [ ] Criteria 3: Scheduler shutdown is graceful and leaves no orphaned claims.

**Definition of Done:**
- [ ] All acceptance criteria are met.
- [ ] Code is reviewed and approved.
- [ ] Necessary tests are written and pass.
- [ ] Documentation is updated, if applicable.
- [ ] Feature is deployed to the target server environment.

---

## Epic 3 — Post-Call Processing, Opt-Out Suppression & Routing

### US-06: Authenticated Webhook Ingestion & Deterministic Routing *(As-Is)*

**As a Campaign Orchestrator,**
**I want to verify Retell webhook signatures, strictly validate the 9 extracted KPR fields, and apply deterministic routing rules,**
**So that AI ambiguity never bypasses consent rules or creates duplicate review records.**

**Acceptance Criteria:**
- [x] Criteria 1: `POST /webhooks/retell` enforces a 2 MB payload cap and verifies `x-retell-signature` (HMAC-SHA256 over `body + timestamp` within ±300 s), rejecting invalid requests with HTTP `401`.
- [x] Criteria 2: Duplicate or out-of-order events never reopen terminal attempt states or create duplicate `call_analyses` rows.
- [x] Criteria 3: `decide_route()` routes qualified interested callers with explicit `follow_up_consent="granted"` to `lead_review`, callback requests to `callback_review` (with at most one safe `HH:MM` unconfirmed hint), and incomplete/conflicting payloads to `review`.

**Definition of Done:**
- [x] All acceptance criteria are met.
- [x] Code is reviewed and approved.
- [x] Necessary tests are written and pass (`tests/test_webhooks.py`).
- [x] Documentation is updated, if applicable.
- [ ] Feature is deployed to a public HTTPS endpoint receiving live Retell webhooks (verified locally with signed synthetic events).

---

### US-07: Immediate Cross-Campaign Opt-Out Suppression *(As-Is)*

**As a Customer,**
**I want any opt-out request during a call to immediately block future calls and suppress my follow-up records across all campaigns,**
**So that I am never contacted again after withdrawing consent.**

**Acceptance Criteria:**
- [x] Criteria 1: When `opt_out_requested=True` is received, an `opt_out` event is appended to `consent_events`.
- [x] Criteria 2: All `queued` and unsent `submitting` attempts for that contact across all campaigns are immediately updated to `cancelled`.
- [x] Criteria 3: Current and prior `call_analyses` records for that contact are updated to `route="suppressed"` with `callback_time_hint` cleared.

**Definition of Done:**
- [x] All acceptance criteria are met.
- [x] Code is reviewed and approved.
- [x] Necessary tests are written and pass (`tests/test_webhooks.py`, `tests/test_dashboard.py`).
- [x] Documentation is updated, if applicable.
- [ ] Feature is deployed to the live production environment.

---

## Epic 4 — Operator Dashboard & Self-Contained Call Evidence

### US-08: Monitor Campaign Health, Review Queues & Export CSV *(As-Is)*

**As an Operations / Sales Reviewer,**
**I want a privacy-safe dashboard displaying daily quotas, masked contact eligibility, call history, categorized review queues, and CSV export,**
**So that I can monitor campaign progress and hand off qualified leads/callbacks from one screen.**

**Acceptance Criteria:**
- [x] Criteria 1: All 6 views (`/`, `/campaigns`, `/contacts`, `/calls`, `/calls/{id}`, `/reviews`) render with local Tabler v1.4 assets and return `Cache-Control: no-store`.
- [x] Criteria 2: Raw phone numbers are masked to `C-xxxx` aliases and simulation telemetry is visually separated from provider telemetry.
- [x] Criteria 3: Qualified leads and callbacks can be exported via `GET /reviews/export.csv` (`?queue=all|leads|callbacks`) excluding `suppressed` contacts and neutralizing CSV formula injection.

**Definition of Done:**
- [x] All acceptance criteria are met.
- [x] Code is reviewed and approved.
- [x] Necessary tests are written and pass (`tests/test_dashboard.py`, `tests/test_hosted_demo.py`).
- [x] Documentation is updated, if applicable.
- [x] Feature is deployed to the synthetic Cloud Run assessment demo environment.

---

### US-09: View Call Transcript & Play Audio Recording in the App *(As-Is)*

**As an Operations / Sales Reviewer,**
**I want each call's conversation transcript and audio recording persisted in our application and playable on `/calls/{id}`,**
**So that I can verify AI extraction accuracy and review customer tone without logging into Retell.**

**Acceptance Criteria:**
- [x] Criteria 1: `call_analyses` stores `transcript` and `recording_url` (validated `https://` or `/media/samples/...`) via Alembic migration `0006_call_media`.
- [x] Criteria 2: `POST /webhooks/retell` (`call_analyzed` / `call_ended`) and reconciliation persist transcript and recording metadata without breaking idempotency or leaking raw text into `report`.
- [x] Criteria 3: The Call Detail view (`/calls/{id}`) displays the turn-by-turn conversation transcript and an embedded HTML5 `<audio controls>` player alongside the 9 extracted fields.

**Definition of Done:**
- [x] All acceptance criteria are met.
- [x] Code is reviewed and approved.
- [x] Necessary tests are written and pass (`tests/test_persistence.py`, `tests/test_webhooks.py`, `tests/test_dashboard.py`).
- [x] Documentation is updated, if applicable.
- [ ] Feature is deployed to the live Cloud Run + Neon environment (verified locally and in synthetic seed).

---

### US-10: Operator Review Actions & Browser Voice Simulation *(To-Be)*

**As an Operations / Sales Reviewer,**
**I want authenticated actions to resolve lead/callback review items and an optional browser Web Call test trigger (`POST /v2/create-web-call`),**
**So that I can close review workflows and test voice conversations end-to-end inside the application.**

**Acceptance Criteria:**
- [ ] Criteria 1: Operator routes are protected by authentication and role-based access before non-loopback deployment.
- [ ] Criteria 2: Reviewers can approve callbacks, mark leads followed up, or close review items with an auditable timestamp and reviewer ID.
- [ ] Criteria 3: Authorized testers can initiate an optional Retell Web Call session in the browser without requiring PSTN telephony.

**Definition of Done:**
- [ ] All acceptance criteria are met.
- [ ] Code is reviewed and approved.
- [ ] Necessary tests are written and pass.
- [ ] Documentation is updated, if applicable.
- [ ] Feature is deployed to the target environment.

---
[README](../README.md) · [System Architecture](ARCHITECTURE.md) · [Data Flow & Diagrams](DATA_FLOW.md) · [End-to-End Workflow](WORKFLOW.md)

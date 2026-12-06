# End-to-End Workflow

## Execution modes

| Mode | Trigger | External effect |
| --- | --- | --- |
| **Mock / Simulation** | `scripts/run_mock_campaign.py`, `scripts/seed_dashboard.py`, `scripts/validate_outbound.py` | Zero network or telephony calls. `validate_outbound.py` exercises the real Retell outbound adapter through HTTPX `MockTransport`. |
| **Retell read-only** | `scripts/check_retell_connection.py` | Authenticated `GET` of an existing agent, response engine, and ended historical call. Optional `--export-agent` writes only to ignored `private/`. |
| **Retell outbound (opt-in)** | `scripts/run_retell_campaign.py --authorize-test-dispatch` | Requires `CALL_PROVIDER=retell`, `LIVE_CALLS_ENABLED=true`, allowlisted E.164 destinations, and valid consent. Validated via mocked HTTP; live PSTN pilot remains pending. |
| **Reconciliation** | `scripts/run_retell_campaign.py --reconcile-only` | Polls Retell (`v2/get-call` or `v3/list-calls` by `dispatch_id`) and feeds confirmed calls into the shared lifecycle handler. |

## Campaign execution lifecycle

```mermaid
stateDiagram-v2
    [*] --> queued: enroll eligible contact
    queued --> submitting: claim_attempt (quota + slot)
    submitting --> queued: paused / outside_window / stale pre-send
    submitting --> cancelled: consent revoked / opt-out before send
    submitting --> accepted: provider 201 or webhook match
    submitting --> ambiguous: timeout / 5xx / crash post-send
    submitting --> failed: definite 4xx / 429 rejection
    ambiguous --> accepted: reconciled / webhook ongoing
    ambiguous --> finished: reconciled / webhook ended
    ambiguous --> failed: reconciled / webhook error
    accepted --> finished: call_ended / call_analyzed (ended)
    accepted --> failed: error / not_connected
```

1. **Enroll contacts (`enqueue_contacts`)**: Selects synthetic contacts (mock) or allowlisted E.164 contacts (Retell) with active consent and no existing attempt for that campaign, creating attempt #1 in `queued`.
2. **Claim quota and slot (`claim_attempt`)**: Checks pause state, campaign-local calling window, daily unique-contact and attempt quotas, and the 1–5 shared provider slot cap. Same-day retries reuse the contact's quota slot while consuming an attempt slot.
3. **Revalidate and authorize send (`commit_send`)**: Rechecks claim ownership, agent match, calling window, consent, and allowlist right before HTTP. Revoked consent or opt-out cancels the attempt and releases the reservation; otherwise `send_started_at` is committed.
4. **Execute provider call**: Outside any DB write lock, `RetellOutboundProvider.create_call()` posts to `/v2/create-phone-call` with `override_agent_version: "latest_published"`, `idempotency_key: dispatch_id`, `metadata: {dispatch_id, attempt_id}`, and `honor_internal_dnc: true`. The Retell voice workflow ([`docs/workflows/retell-kpr-refinancing-poc-v1.json`](workflows/retell-kpr-refinancing-poc-v1.json)) runs persona **Ardi** (`id-ID`, `tell-1`, `eleven_multilingual_v2`) with `interruption_sensitivity: 0.9`, `begin_message_delay_ms: 800`, voicemail hangup, and the `end_call` tool (`speak_after_execution: true`). Confirmed creation binds `provider_call_id` and moves state to `accepted`, keeping the slot occupied until a terminal state arrives.
5. **Ingest lifecycle events (`process_retell_event`)**: Verified webhooks (`call_started`, `call_ended`, `call_analyzed`) and reconciliation share `apply_retell_update()`. Late or duplicate events never reopen terminal states or create duplicate analyses.

## Post-call extraction and deterministic routing

`summarize_analysis()` strictly validates 9 fields (`MortgageExtraction`) and normalizes `-1` duration sentinels to `None`. `decide_route()` applies deterministic business rules:

| Route | Trigger conditions | Operational effect |
| --- | --- | --- |
| **`suppressed`** | `opt_out_requested=True` or contact already opted out in ledger | Appends `opt_out` to consent ledger, cancels queued/unsent attempts across campaigns, and marks prior analyses suppressed. |
| **`callback_review`** | `callback_requested=True`, `opt_out_requested=False`, valid outbound consent, and `conversation_consent` in `{granted, deferred}` | Queued for operator callback triage; extracts at most one unambiguous 24-hour `HH:MM` unconfirmed hint. |
| **`lead_review`** | `has_active_kpr="yes"`, `refinancing_interest="interested"`, `conversation_consent="granted"`, `follow_up_consent="granted"`, `callback_requested=False`, `opt_out_requested=False` | Queued for human mortgage-consultant follow-up review. Refinancing interest alone never grants permission. |
| **`review`** | Incomplete/invalid fields, missing opt-out boolean, non-ended analysis, or conflicting signals (e.g., `conversation_consent="denied"` with `follow_up_consent="granted"`) | Queued under *Ambiguous or incomplete* or *Consent conflicts* in the dashboard. |
| **`none`** | Explicit decline, no active KPR, or denied follow-up without conflict or callback | Closed with no follow-up action. |

## Failure handling and recovery

| Failure scenario | System behavior |
| --- | --- |
| **429 rate limit** | Marks attempt `failed`, releases slot, schedules bounded retry (`attempt_number < max_attempts_per_contact`) honoring `Retry-After` (minimum 120 s, capped at 86,400 s). |
| **400 / 401 / 403 / 404 / 422** | Marks attempt `failed`, releases slot, no automatic retry. |
| **Network timeout, 5xx, malformed 201, or crash after `send_started_at`** | Moves to `ambiguous` (or reclaimed from `submitting` after 90 s). Retains slot and blocks re-dialing the contact until resolved via webhook or `--reconcile-only`. |
| **Crash before `send_started_at`** | Stale claim (>90 s) is reset to `queued` with reservation fields cleared; original worker fails `commit_send` with `claim_lost`. |
| **Missed webhook** | `--reconcile-only` queries `v2/get-call` (if `provider_call_id` exists) or `v3/list-calls` filtered by `agent_id` + `metadata.dispatch_id` (requires exactly 1 match with `has_more: false`). |
| **Consent withdrawn after authorization** | Blocks all subsequent attempts and suppresses review queues; `honor_internal_dnc` provides defense-in-depth at the provider boundary. |

---
[System Architecture](ARCHITECTURE.md) · [Voice Agent Prompts](AGENT_PROMPTS.md) · [Setup Guide](SETUP_GUIDE.md)

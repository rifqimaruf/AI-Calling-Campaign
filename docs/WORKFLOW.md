# Main Workflow Example

A simple end-to-end walkthrough of how one contact (`C-0001`) moves through **AI Calling Campaign Manager**. For full technical diagrams and database rules, see [Data Flow & Database Design](DATA_FLOW.md).

## Walkthrough: Qualifying Contact `C-0001`

1. **Register & Enroll**
   - Contact `C-0001` is stored in `contacts` with an active `granted` record in `consent_events`.
   - The campaign (*Mortgage Refinancing*, `09:00–17:00 Asia/Jakarta`, 100 contacts/day limit) queues attempt `#1`.

2. **Check Guardrails & Dispatch**
   - The worker confirms it is inside calling hours, daily unique contacts are below `100`, active calls are below `5`, and consent is still active.
   - It reserves a slot in SQLite (`queued` → `submitting`) and sends `POST /v2/create-phone-call` to Retell AI (or runs `MockVoiceProvider` in simulation mode).

3. **AI Voice Conversation (Retell Agent *Ardi*)**
   - Agent *Ardi* calls `C-0001` in Bahasa Indonesia, asks about active KPR and refinancing interest, and respects interruptions or opt-outs.
   - When the call ends, Retell extracts 9 structured fields (e.g., `has_active_kpr="yes"`, `refinancing_interest="interested"`, `follow_up_consent="granted"`, `opt_out_requested=false`).

4. **Webhook Ingestion & Deterministic Routing**
   - Retell sends signed events (`call_started`, `call_ended`, `call_analyzed`) to `POST /webhooks/retell`.
   - The app verifies the signature, updates call telemetry in `call_attempts`, validates the 9 fields, and runs `decide_route()` to save the outcome in `call_analyses`.

5. **Operator Review on Dashboard**
   - An operator opens `/reviews` in the dashboard, sees `C-0001` under **Lead Review** (phone number masked as `C-0001`), and inspects the extracted details without logging into Retell.

## Example Outcomes

- **Interested + follow-up granted** → routed to **`lead_review`** for a human mortgage consultant.
- **Busy + asks for a later call** → routed to **`callback_review`** (with an optional `HH:MM` unconfirmed hint).
- **Asks not to be contacted again** → routed to **`suppressed`**, immediately appends `opt_out` to `consent_events`, and cancels any queued attempts across all campaigns.
- **No KPR / not interested / follow-up denied** → routed to **`none`** (closed, no follow-up).
- **Unclear or conflicting fields** → routed to **`review`** for manual inspection.

---
[README](../README.md) · [User Stories](USER_STORIES.md) · [System Architecture](ARCHITECTURE.md) · [Data Flow & Diagrams](DATA_FLOW.md) · [Setup Guide](SETUP_GUIDE.md)

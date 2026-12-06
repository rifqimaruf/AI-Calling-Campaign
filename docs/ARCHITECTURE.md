# Architecture

## Implemented in Phases 1–2

```mermaid
flowchart LR
    CLI["Read-only diagnostic CLI"] --> Adapter["Retell adapter"]
    CLI --> Analysis["Mortgage extraction validation"]
    Adapter -->|"Bearer-authenticated GET"| Retell["Retell API"]
    CLI -->|"Optional agent configuration export"| Local["Ignored private directory"]
    Analysis --> Report["Allowlisted console report"]
```

The CLI owns configuration and rendering. The provider adapter owns authentication, transport, and provider-specific response mapping. The shared historical call interface exposes the agent association, ended status, channel, and analysis payload. Agent and response-engine retrieval stay adapter-specific until another provider needs equivalent configuration reads.

Retell documents `GET /get-agent/{agent_id}`, `GET /v2/get-call/{call_id}`, and `GET /get-retell-llm/{llm_id}`. The CLI reads `call_analysis.custom_analysis_data` only for an ended call associated with the requested agent. An ended status is a provider state and does not establish a successful conversation. Missing and malformed extraction fields are reported individually. Strict validation preserves the distinction between boolean false and an omitted value. The duration sentinel is `-1`. The callback preference is represented by presence because free text can contain sensitive information. [Get Voice Agent](https://docs.retellai.com/api-references/get-agent) · [Get Call](https://docs.retellai.com/api-references/get-call) · [Get Retell LLM](https://docs.retellai.com/api-references/get-retell-llm)

The diagnostic is synchronous because it makes a small bounded number of HTTP reads. It uses a timeout and refuses redirects. HTTP errors surface only the operation and status code. The optional export uses the response engine version specified by the agent when available. Keep the snapshot private until reviewed.

## Phase 3 persistence

SQLite stores normalized phone numbers, campaigns, outbound consent events, and call attempts. Foreign keys are enforced on every SQLite connection created by the application. Alembic owns schema changes. A campaign records its provider, agent reference, timezone, and separate contact and attempt limits.

Consent events record their source and UTC Unix seconds. An expired grant leaves the contact ineligible. A denial takes precedence when it shares a timestamp with a grant. Any recorded opt-out suppresses the contact, including after a later grant. A future resubscription flow would need an explicit policy and a dedicated change to this rule. Consent history is for permission to initiate outbound calls. Conversation consent and permission for human follow-up are separate from this lookup and will be modeled with lead routing.

Call attempts have a unique sequence number per campaign and contact, plus a unique provider call ID when one is known. These constraints protect attempt identity.

## Phase 4 mock execution

The worker uses finite ticks via a CLI. A dedicated process can invoke these ticks periodically when background execution is needed. APScheduler can supply a trigger, but the database already owns due work, retry timing and quotas. The finite CLI keeps the first simulation reproducible and avoids a second scheduling store.

Each tick opens a SQLite immediate transaction. It checks campaign pause, local calling window, the daily attempt limit and the daily unique-contact limit. Immediately before invoking the in-process mock, it checks the contact is synthetic and re-evaluates consent. The queue result, daily accounting, and any retry are committed together. Concurrent ticks serialize at the database write boundary. This gives the mock an effective dispatch concurrency of one. A live provider would need a separate claim and reconciliation protocol because network side effects cannot share a database transaction.

Every simulated dispatch records its campaign-local date. A retry for the same contact on the same date uses another attempt slot and shares the contact slot. Only simulated transient failure enqueues a retry, after 60 seconds and within the configured per-contact limit. Ambiguous outcomes remain recorded without automatic retry. Calling windows currently use one same-day interval with an inclusive start and exclusive end. A campaign-local date is recorded at dispatch time. Keep the timezone stable during a campaign.

The default mock finishes deterministically and does not supply conversation analysis. Tests inject transient and ambiguous outcomes. A finished mock attempt measures queue execution. It provides no evidence of conversation success or a connected telephone call.

## Phase 5 post-call processing

FastAPI verifies the Retell request signature against the unchanged body and enforces a five-minute timestamp window. The webhook associates events by the existing Retell call ID and configured agent ID. It acknowledges unrelated events without saving their data. Started events cannot reopen terminal calls. Post-call analysis and its review route use a unique record per attempt, with repeated events processed inside a SQLite write transaction. A later explicit opt-out can override an earlier result.

The processor stores an allowlisted extraction report and omits transcripts, recordings, summaries, and free-text callback details. An opt-out records a suppression event, cancels queued attempts, and marks contact-level pending routes suppressed in the same transaction. Callback candidates require recorded outbound consent and a clear request. Mortgage lead candidates require active mortgage, refinancing interest, granted conversation consent, and explicit follow-up permission. Candidates require review because the source is provider-generated extraction. Free-text availability is never converted directly into an executable callback time.

## Phase 6 operator dashboard

FastAPI renders the English operator pages with Jinja2 and local CSS. The reporting service reads the same tables as the worker and webhook receiver in a SQLite read transaction. Dashboard contact IDs use internal aliases and contact queries select IDs and synthetic flags without reading phone numbers. The reporting service uses the shared consent rules and checks current opt-out before showing actionable review candidates. Only a recognized clock time can be displayed from callback preferences, and it remains unconfirmed.

| Metric | Definition |
| --- | --- |
| Active campaigns | Unpaused campaigns. A campaign can be active outside its calling window. |
| Daily quota | Distinct dispatched contacts per campaign on its current local date, summed across campaigns, divided by the sum of their configured contact limits, including paused campaigns. The separate cross-campaign count deduplicates contact IDs. |
| Daily attempts and activity chart | Attempts with a saved dispatch date. A retry increments attempts and occupies the same contact slot when it is dispatched in the same campaign day. Chart offsets are relative to each campaign’s current local day. |
| Total attempts | All-time attempts with a recorded dispatch day, or a provider call ID or provider status on live records. Queued work with no evidence of dispatch contributes only to the queue distribution. |
| Connected and completed | Provider records with an authenticated call-start observation and provider records in the finished state, respectively. Mock completions are counted separately. |
| Qualified leads and reviews | Distinct contacts in the actionable lead-review category. Callback and follow-up review totals count items. Contacts suppressed after extraction are excluded from both categories. |
| Opt-out outcomes | Call analyses with an explicit opt-out. Contact-level do-not-call uses the consent ledger. |
| Conversation success rate | True provider call-success flags divided by finished provider calls with a recorded true or false flag. Sales conversions are outside this measure. |
| Average duration and latency | Arithmetic means across finished provider calls with the corresponding measurement. Each latency observation is the per-call mean of Retell end-to-end samples. Missing values are excluded and zeros are included. |
| Recorded cost | Sum of recorded provider combined cost in provider units. The total covers received telemetry and may exclude later transfer charges. |

Telemetry is nullable and stores only allowlisted values for matched signed events. Phase 5 records have no retroactive telemetry or callback-time hints unless a later matching event supplies telemetry. Full historical scans and horizontally scrollable tables target the local MVP. Dashboard routes provide read-only visibility. [Retell Get Call](https://docs.retellai.com/api-references/get-call) · [Retell event types and transfer billing](https://docs.retellai.com/features/webhook-overview)

## Proposed MVP

```mermaid
flowchart TD
    UI["Dashboard"] --> API["FastAPI"]
    API --> Services["Campaign, contacts, consent, analytics"]
    Worker["Campaign worker"] --> Services
    Services --> Storage["SQLAlchemy and SQLite"]
    Worker --> Storage
    Worker --> Provider["Voice provider interface"]
    Provider --> Mock["Mock adapter"]
    Provider --> Retell["Retell adapter"]
    Retell --> Hook["Authenticated webhook handler"]
    Hook --> Storage
```

SQLite keeps local setup small and serializes writes, which matters for consent checks and queue claims.

Before enabling dispatch, persist separate daily caps for unique eligible contacts and total attempts. Enforce calling windows, timezones, concurrency and pause state. Recheck recorded consent and suppression immediately before sending. Retain ambiguous create outcomes for reconciliation. Retry bounded transient failures only when duplicate dispatch can be prevented. Validate webhook authenticity and process events idempotently.

Campaign-specific rules interpret extraction separately from transport status. Opt-out supersedes prior consent, interest, callbacks and follow-up. Human follow-up requires explicit permission. Track attempted, connected and completed calls, successful conversations, and qualified leads independently. Mortgage interactions must avoid guarantees and requests for credentials or unnecessary financial data.

# End-to-end workflow

## Execution modes

| Mode | Provider effect |
| --- | --- |
| Mock | The worker executes local fixtures. The outbound benchmark exercises the outbound adapter through HTTPX mock transport and delivers synthetic lifecycle events. |
| Retell read-only | The diagnostic fetches an existing agent and ended historical call. Optional prompt export is local and private. |
| Retell outbound | The worker can send a call creation request only with explicit authorization, valid configuration, and an allowlisted consented destination. This path was executed with mocked HTTP during validation. A separately authorized telephone pilot remains pending. |

## Campaign execution

1. **Enroll contacts.** Select the campaign and its provider. Mock enrollment uses synthetic contacts. Outbound enrollment uses explicitly allowlisted contacts. Both require recorded consent and exclude contacts with an existing attempt for that campaign; the retry path creates its own follow-up attempt.
2. **Reserve quota and a slot.** The worker checks campaign pause, timezone, the calling window, due queue items, daily unique-contact and attempt limits, and the provider slot limit. A retry in the same campaign day shares the existing contact quota position and uses another attempt position.
3. **Revalidate before authorizing dispatch.** The worker rechecks the claim, campaign state, outbound consent, opt-out, and allowlist. If permission changes before authorization, the attempted send is cancelled and its reservation is released. Only an authorized send receives a send timestamp.
4. **Send outside the write transaction.** The outbound adapter sends `POST /v2/create-phone-call` with the approved agent, sender, destination, persisted idempotency key, and attempt metadata. A validated response records the provider call ID. The slot remains occupied after creation until a terminal provider outcome is known. The mock adapter supplies its outcome locally.
5. **Process lifecycle events.** A verified webhook can link an event by call ID or validated metadata if it arrives before the create response. `call_started` records a connection; `call_ended` can complete a call or mark it failed even when no start event arrived; `call_analyzed` can add structured post-call analysis. Duplicate or late events do not create duplicate reviews or reopen terminal calls. [Retell webhook events](https://docs.retellai.com/features/webhook-overview)

## Outcomes and reporting

The extraction schema validates mortgage status, duration, concerns, refinancing interest, consent, callback, and opt-out. The application uses deterministic rules to choose an outcome.

- **Lead review** requires an active mortgage, interest, granted conversation consent, and explicit human follow-up permission. Interest alone grants no permission.
- **Callback review** requires a clear automated callback request and valid outbound consent. Recognizable time text is an unconfirmed hint.
- **Manual review** covers conflicting or incomplete signals. An offer decline or no active mortgage can finish without action.
- **Opt-out** supersedes other outcomes. It updates the consent ledger, suppresses pending reviews, and cancels queued or unsent attempts.

The dashboard displays campaign-day quota, attempts, connected and finished calls, and review items. Quota counts reserved positions, while dispatched totals use evidence of send authorization. Simulated completions remain separate from phone connectivity. Conversation success is calculated from scored calls and remains separate from sales conversion. Provider latency and cost appear only when telemetry exists. [Reporting implementation](../app/reporting.py)

## Failures and recovery

| Situation | Worker behavior |
| --- | --- |
| Definite provider rejection | Ends the attempt and releases the slot. A rate limit can schedule a bounded retry using the provider's delay or the configured fallback. |
| Timeout, uncertain response, or worker crash after the send marker | Retains the slot and blocks another dispatch to that contact. The worker does not automatically resend the create request. |
| Stale claim without a send marker | Releases and replaces the unsent claim. The original worker can no longer authorize that claim. |
| Missing webhook | Reconciliation looks up an existing call by provider ID or searches by dispatch metadata. An empty or non-unique result remains unresolved. |
| Consent withdrawn after authorization | Prevents future attempts and suppresses review. A request that has already crossed the authorization boundary may already have reached the provider. |

The current worker runs finite ticks. The command-driven reconciliation path is separate from new dispatch. [Architecture](ARCHITECTURE.md) · [Setup and reproduction](SETUP_GUIDE.md)

# Engineering review and acceptance criteria

## Assessment scope

The original requirement is an automated outbound workflow that contacts 100 eligible people per day to identify active mortgages and interest in refinancing. The application implements the queue, policy checks, provider integration, post-call routing, and reporting. The 100-contact capacity target is validated against mocked HTTP. Retell API verification covered authenticated reading of existing records. A real telephone execution of the assessment volume remains unverified.

Functional requirements cover enrollment, scheduling, dispatch, extraction, suppression, and operator review. Non-functional requirements cover duplicate prevention, recoverability, bounded concurrency, reproducibility, and protection of contact and provider data.

## Requirement traceability and acceptance

| Requirement | Implemented | Automated evidence | Provider or simulation status |
| --- | --- | --- | --- |
| Outbound creation and durable call ID | [Retell adapter](../app/providers/retell_outbound.py), [worker](../app/worker.py) | Request, response, ID persistence, and error tests pass | Mocked HTTP validated; real telephone creation unverified |
| 100 unique eligible contacts per day | [Queue and quota reservations](../app/dispatch_queue.py) | Concurrent claim and quota-boundary regressions pass | 100 of 150 eligible synthetic contacts dispatched, 50 deferred |
| Five overlapping dispatches | [Worker](../app/worker.py) releases the SQLite write transaction before provider HTTP | Overlap and concurrent-worker tests pass | Five overlapping HTTP mocks measured |
| Active and reserved capacity limit | [Provider slot accounting](../app/dispatch_queue.py) | Competing claims respect the configured cap | Five simulated ongoing calls and five occupied slots measured |
| Duplicate prevention and ambiguous-send recovery | [Reservation identity](../app/dispatch_queue.py), [provider recovery](../app/reconciliation.py) | Lost-response, stale-claim, and restart regressions pass | Zero duplicate benchmark requests; one create request in timeout/reconciliation test |
| Consent and opt-out protection | [Consent ledger](../app/repositories.py), [pre-send check](../app/dispatch_queue.py), [post-call suppression](../app/post_call.py) | Revocation and opt-out between claim and send cancel before HTTP | Zero ineligible benchmark dispatches |
| Signed lifecycle events and review routing | [Webhook endpoint](../app/main.py), [state transitions](../app/webhooks.py), [mortgage rules](../campaigns/mortgage_refinancing/) | Signature, duplicate, out-of-order, and missing-event regressions pass | Synthetic delivery validated; production webhook delivery unverified |
| Regression and reproducibility | [Tests](../tests/) and [synthetic benchmark](../scripts/validate_outbound.py) | 56 tests pass in an isolated candidate without credentials | Fresh migrations and six seeded dashboard pages verified |
| Outbound disabled by default | [Configuration template](../.env.example), [operator CLI](../scripts/run_retell_campaign.py) | Default denial and explicit authorization tests pass | Zero real calls during validation |
| Structured mortgage extraction and diagnostics | [Extraction schema](../campaigns/mortgage_refinancing/extraction.py), [Retell reader](../app/providers/retell.py) | Type validation, routing, and read-path tests pass | Actual agent and ended browser record retrieved, 9/9 fields schema-valid; semantic accuracy remains unverified |

**Acceptance status:** all nine Phase 9 acceptance criteria passed within the mocked or automated scope above. The additional diagnostic row records the separate authenticated read-only result. See [test results](TEST_RESULTS.md) for the measured run and historical evidence.

## Trade-offs and residual risks

| Decision | Benefit and risk | Mitigation or boundary |
| --- | --- | --- |
| Keep SQLite and use short write transactions | Reproducible local setup and atomic claims. Writes are serialized even when requests overlap. | Measure contention and keep external HTTP outside write transactions. |
| Hold ambiguous sends | Prevents a second logical dispatch while the provider might have accepted the first. A slot can remain occupied indefinitely. | Reconcile by provider ID or exact dispatch metadata. Leave unresolved matches pending operator investigation. |
| Recheck consent immediately before send authorization | Prevents dispatch when consent is withdrawn before authorization. A subsequent withdrawal cannot retract bytes already sent. | Suppress future attempts and reviews and enable the provider's internal do-not-call check. |
| Separate provider extraction from application policy | An AI field can be schema-valid and semantically wrong. | Deterministic rules protect quotas and consent. Route callbacks and follow-up through review. |
| Keep the dashboard local and dispatch opt-in | Reduces accidental exposure during assessment and simulation. | Bind to loopback, mask identifiers, and require authorization before any allowlisted phone pilot. |

## Release and privacy review

The release review covered the staged implementation, reachable Git history, prompt export, synthetic screenshot, and machine-readable evidence. Public-facing files use synthetic reserved-range telephone fixtures and aggregate evidence. Local credentials, provider identifiers, databases, raw exports, recordings, and test logs remain outside the submission. The configured GitHub remote returned HTTP 404 to an anonymous access check. Public evaluator access remains unconfirmed.

[Component architecture](ARCHITECTURE.md) · [Detailed operational limitations](LIMITATIONS.md) · [Phase 9 engineering reference](PHASE_9_ENGINEERING_REVIEW.md) · [Phase 8 engineering archive](archive/PHASE_8_ENGINEERING_REVIEW.md)

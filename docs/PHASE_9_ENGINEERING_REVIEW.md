# Phase 9 engineering review

## Dispatch and transaction boundaries

Phase 8 measured one active mock dispatch because the worker held a SQLite write transaction while running the provider. Phase 9 keeps SQLite and splits the path into three short transactions around provider I/O.

1. **Claim.** A SQLite immediate transaction checks the calling window, local quota day, attempt cap, contact cap, same-contact occupancy, and provider slot cap. It writes a unique dispatch identifier, a reservation timestamp, and a quota day before returning the claim.
2. **Authorize send.** A second transaction confirms the claim still owns the attempt and checks the current campaign configuration, calling window, test-number allowlist, consent, and opt-out ledger. Only then does it persist the send timestamp. The network call follows outside the transaction.
3. **Apply result.** The last transaction binds the provider call ID and updates the attempt, or preserves an unresolved reservation when the response is ambiguous. Signed lifecycle events can bind the same attempt by its metadata even if they arrive before the create response.

| State | Occupies a slot | Recovery |
| --- | --- | --- |
| Reserved, with no send timestamp | Yes | After 90 seconds the stale claim can be released and replaced. The former holder cannot send using the old identifier. |
| Send authorized, result pending | Yes | If stale, becomes ambiguous without a resend. A crash after the send marker but before the first network byte is treated conservatively because the database cannot distinguish it from an accepted request. |
| Provider accepted or ongoing | Yes | Signed lifecycle events or a provider lookup release the slot when a terminal status is confirmed. HTTP completion alone leaves it reserved. |
| Ambiguous | Yes | Reconcile by provider call ID or the persisted dispatch metadata. An empty or non-unique lookup leaves it unresolved. |
| Terminal provider result or definite HTTP rejection | No | A definite 429 can schedule a bounded retry with a new attempt and key. The original authorized attempt remains charged to its quota day. |

The database cap is shared by workers for the same provider in one SQLite database. All processes should use the same configured limit of one to five. Other campaigns cannot claim the same contact while a reservation is unresolved. After the send marker commits, a later consent withdrawal blocks future attempts. It cannot retract a request that may already have reached Retell. The local ledger remains the eligibility authority and the request also enables Retell's internal do-not-call check. An ambiguous attempt can block that contact and one slot indefinitely if provider evidence remains unavailable. This trades availability for duplicate prevention.

## Retell contract and reconciliation

The writer sends an authenticated `POST /v2/create-phone-call` with the provisioned sender, allowlisted recipient, matching agent, latest published agent selection, an opaque attempt identifier, and provider metadata. The identifier is also passed as Retell's documented `idempotency_key`, whose replay guarantee is time-limited. The worker does not replay ambiguous creates automatically. It polls `GET /v2/get-call/{id}` for known calls and searches `POST /v3/list-calls` for a uniquely matched metadata record when the ID is unknown. The latter endpoint queries existing records even though it uses POST. [Create Phone Call](https://docs.retellai.com/api-references/create-phone-call) · [Get Call](https://docs.retellai.com/api-references/get-call) · [List Calls](https://docs.retellai.com/api-references/list-calls)

Webhook ingestion still verifies the raw-body signature with the configured webhook key. Managed attempts require a trusted call association and identity checks. Duplicate deliveries preserve one analysis record. Late starts and stale create responses cannot reopen terminal attempts. Failed calls can exit the slot pool through `call_ended` without a prior start. Reconciliation fills missing end events and persists available post-call analysis. Outbound command output reports aggregate states, and errors omit provider bodies, phone numbers, and credentials. Use standard application logging without HTTP wire tracing. [Retell webhook lifecycle](https://docs.retellai.com/features/webhook-overview)

## Requirement traceability

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Valid outbound request, persisted provider ID, existing read-only support | [Outbound adapter](../app/providers/retell_outbound.py), [read-only adapter](../app/providers/retell.py), and [worker](../app/worker.py) | Mock HTTP route, body, metadata, identity, provider ID, and old GET regressions |
| Default disabled, explicit authorization, test-number allowlist | [Outbound configuration](../app/providers/retell_outbound.py) and [operator CLI](../scripts/run_retell_campaign.py) | Invalid settings and default-deny tests; no live CLI invocation |
| Five simultaneous HTTP requests and active calls | [Reservation service](../app/dispatch_queue.py) | Five overlapping HTTP mock requests. Separately, five synthetic started calls were observed in SQLite at the same time. [Benchmark JSON](../output/validation/phase9_outbound_benchmark.json) |
| Active-slot cap and atomic quota | [Reservation service](../app/dispatch_queue.py) | Eight competing workers tested against two slots and one remaining contact slot. The benchmark dispatched 100 of 150 eligible contacts. |
| Fresh consent and opt-out checks | [Pre-send recheck](../app/dispatch_queue.py) and [post-call suppression](../app/post_call.py) | Consent denial and opt-out injected after claim and before send produced zero HTTP requests. |
| Duplicate prevention, timeout and crash recovery | [Reservation service](../app/dispatch_queue.py) and [reconciliation](../app/reconciliation.py) | Lost-response timeout was never resent. Empty search retained the slot. Reopening the database preserved started claims and allowed stale unsent claims to be replaced safely. |
| Signature and call lifecycle | [Webhook ingestion](../app/main.py) and [Retell state handling](../app/webhooks.py) | Invalid signature rejected. Terminal and analysis events before the create response were applied once. A late start could not reopen the call. |
| Regression and historical evidence | [Full test suite](../tests) | Phase 7 and 8 reports and JSON artifacts remain intact. The Phase 8 serialization regression now asserts the intended five-way local overlap. |

## Remaining operational work

Real dialing requires an approved sender and destination region, any required KYC, a separately authorized published voice agent, a signed webhook endpoint that Retell can reach, and an operator with permission to launch the allowlisted test. The audited proof-of-concept candidate was unpublished. The current process is a finite dispatch tick plus an operator-invoked reconciliation command. A repeatable deployment can schedule those commands and monitor stalled reservations, provider errors, and missing analysis. No real telephony, provisioning, agent changes, or production webhook changes were exercised in Phase 9.

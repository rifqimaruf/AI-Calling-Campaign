# Phase 8 engineering review (historical)

## Assessment coverage

The original requirement is an automated system that calls 100 users per day to identify active mortgages and refinancing interest. The current worker can demonstrate that volume against a mock provider. **The real outbound requirement is incomplete.** The worker rejects non-mock campaigns, its dispatch invokes an in-process simulator, and the Retell adapter only issues authenticated GET requests. The application cannot initiate a real outbound phone call.

| Requirement | Implementation | Strongest evidence | Remaining gap |
| --- | --- | --- | --- |
| Run a campaign with 100 unique eligible contacts per day | Persistent queue with timezone, calling window, and separate contact and attempt quotas | 100 of 150 eligible synthetic contacts dispatched in both reference and isolated simulations | No real phone calls or production-throughput measurement |
| Determine active mortgage and refinancing interest | Indonesian voice-agent candidate, structured fields, validation and review rules | Manual browser observations, deterministic fixtures, and 9/9 schema-valid fields from one historical browser call | Larger human-labeled semantic evaluation |
| Enforce permission and suppression | Prior consent, immediate worker recheck, opt-out precedence, distinct follow-up and callback permissions | Automated regressions and zero violations in the two simulations | Authorization and last-moment consent handling on a real dispatch path |
| Recover queue, quotas and outcomes | SQLite state, retry limits, provider association and idempotent review | Restart and rollover tests, simulated transient and rate-limit failures, signed synthetic webhooks | Live event delivery, reconciliation of provider timeouts and real restart behavior |
| Expose operator review and reporting | Masked dashboard and review queues | Six populated routes returned HTTP 200 in isolation; SQLite totals matched | Authentication and audited reviewer actions for multi-operator use |
| Handle parallel dispatch | Five simulation threads contend for the same SQLite writer transaction | Delayed-provider test with a five-thread barrier and a 75 ms delay per dispatch completed all five, with peak active mock dispatch of one | Five simultaneous phone calls and provider capacity remain unverified |

[Worker](../../app/worker.py) · [Retell reader](../../app/providers/retell.py) · [Concurrency regression](../../tests/test_concurrency.py) · [Validation results](../VALIDATION_REPORT.md)

## Smallest proposed live dispatch increment

1. Implement a disabled-by-default Retell writer behind a dedicated interface. Use Bearer authentication and `POST /v2/create-phone-call` with provisioned E.164 sender and consented E.164 recipient. Specify an approved agent selection, use an opaque persisted idempotency key per attempt, and record the returned call ID after validating the 201 response. Retell documents a one-hour deduplication window for the key. Confirm sender, destination, KYC, and agent eligibility for Indonesia before activation. The retrieved candidate is unpublished, and its prompt explicitly describes a simulation. [Retell Create Phone Call](https://docs.retellai.com/api-references/create-phone-call)
2. Split dispatch into a transactional claim and a provider send outside the SQLite write lock. Reserve quota and an in-flight slot before committing the claim. Recheck consent, calling window, and live authorization immediately before sending. Persist correlation and the original request identity so a restart can reconcile an ambiguous outcome. Treat a deadline or uncertain response as unresolved, reuse a key only within the documented deduplication guarantees and with the same payload, and avoid blind redispatch after that window. Match signed events to trusted call records and account for events arriving before a response is persisted. [Retell webhooks](https://docs.retellai.com/features/webhook-overview)
3. Use HTTPX mock transport before considering a phone pilot. Assert endpoint, method, expected JSON, key reuse and a single logical dispatch on retry. Cover disabled live mode, revoked consent, missing provisioning, accepted 201, rejection, rate limit, timeout or malformed success, request/event reordering, and restart with an unresolved attempt. Use a delayed fake to verify the in-flight cap and quota reservations under competing workers without network calls.

## Priorities after the assessment

| Priority | Improvement | Why |
| --- | --- | --- |
| 1 | Review and authorize a minimal Retell writer, verify KYC and number provisioning, then run a controlled phone and signed-webhook pilot | Closes the original live requirement and confirms actual integration with consented test contacts |
| 2 | Add durable background execution, restart reconciliation, and a provider-aware in-flight limit | Scheduled work must continue independently of an operator command. Real throttling and uncertain call creation need explicit handling. |
| 3 | Decide whether to move to PostgreSQL after measuring workload and contention | SQLite makes local reproduction simple. A deployment needing multiple concurrent writers may benefit from row-level claims and a shared database. |
| 4 | Add operator roles, audit records, and a retention policy | Review views need authentication before exposure. Restrict any later transcript access and retain only necessary material with a defined deletion window. |
| 5 | Build a human-labeled Indonesian test set and align the provider selector | Schema-valid output can still misread customer intent. The retrieved `conversation_consent` selector omits `deferred`, which its description and the application support. |
| 6 | Monitor quota, queue age, callback backlog, provider errors and recorded cost | Production operators need measurable demand, failure, and spend signals. Missing telemetry should remain explicit. |

## Public-review audit

The audit covered three reachable Git commits and 66 candidate files. It found no high-signal credential patterns or exact matches to the four locally configured credential and provider-ID values. Phone-like matches were reserved synthetic fixtures. The aggregate simulation reports contain no contact or provider identifiers. Visual review of the dashboard image found only synthetic data. Raw snapshots, the environment file, local databases, and raw test logs remain ignored. This was a targeted repository check.

The Git remote is configured, but an unauthenticated request for its GitHub metadata returned HTTP 404 at audit time. Public access for an evaluator remains unconfirmed. Confirm the repository is publicly readable and that the review commit is present before providing its link. No remote update or visibility change was made in Phase 8.

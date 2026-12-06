# Known limitations and future improvements

## Current limitations

| Area | Current boundary |
| --- | --- |
| Live telephony | Real outbound telephone connectivity, production webhook delivery, and five simultaneous real calls remain unverified. The HTTP benchmark measures synthetic application execution. |
| Account and sender | KYC, number provisioning and destination eligibility need operator verification. The inspected voice-agent candidate was unpublished. |
| Extraction | One historical call passed schema validation. A broader labeled dataset is needed for semantic evaluation. The provider selector omits `deferred` even though the instructions describe it. |
| Operation | The application runs finite dispatch ticks and exposes a separate reconciliation command. Unresolved sends retain their reservations. There is no operator authentication or authorization layer for the local dashboard. |
| Scaling and observability | SQLite serializes writes. The run establishes local concurrency behavior under fixtures. Production load, event latency, operator alerts, and provider cost behavior are unverified. |
| Privacy | Public examples use synthetic or aggregate data. A deployment still needs a retention, access, and deletion policy for provider data and any protected records it retains. |

## Prioritized next work

1. **Authorized telephone pilot.** Confirm approved account, sender, destination region, published agent, and consented test numbers. Verify observed calls and signed events independently before claiming real delivery.
2. **Semantic evaluation.** Align the missing selector and score a human-labeled Indonesian conversation set covering callback, follow-up, withdrawal, and unclear responses.
3. **Operator and data controls.** Add authenticated review roles, audit events, retention limits, and documented handling for any transcripts or recordings before deploying beyond loopback.
4. **Operational reliability.** Schedule dispatch and reconciliation, alert on stale reservations and provider errors, and monitor spend and queue age. Exercise production-like load before deciding whether contention justifies PostgreSQL or a more distributed worker design.

[Engineering traceability](ENGINEERING_REVIEW.md) · [Validation evidence](TEST_RESULTS.md)

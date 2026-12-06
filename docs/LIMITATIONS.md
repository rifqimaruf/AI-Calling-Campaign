# Known Limitations and Future Improvements

## Current boundaries

| Area | Current limitation |
| --- | --- |
| **Live telephony** | Real PSTN outbound calling, production webhook delivery, and five simultaneous real phone calls remain unverified. Validation relies on HTTPX `MockTransport` and local fixtures. |
| **Provider readiness** | Account KYC, provisioned outbound sender (`RETELL_FROM_NUMBER`), destination region eligibility, and publishing the Retell voice agent (`is_published` was `false`) require operator completion. |
| **Extraction accuracy** | Schema conformance (9/9 fields) was confirmed on one historical ended browser call, not semantic accuracy across diverse calls. Retell's `conversation_consent` selector still omits `deferred`. |
| **Operations & scheduling** | The worker executes finite CLI ticks and exposes `--reconcile-only` separately; no built-in daemon scheduler, alerting, or automated stale-slot escalation exists yet. |
| **Dashboard access control** | The Tabler dashboard is strictly read-only and loopback-bound locally, with no operator authentication, RBAC, or review-action audit trail. |
| **Database & scale** | SQLite serializes short write transactions. Local concurrency is validated up to 5 workers; production throughput, webhook latency spikes, and cost telemetry under live load are untested. |
| **Data governance** | Public demos use synthetic data and masked aliases, while sample recordings live in `samples/voice_recordings/`. Production deployments still require retention, access, and deletion policies for provider transcripts/recordings. |

## Prioritized roadmap

1. **Authorized PSTN pilot:** Complete Retell account/sender provisioning, align the `deferred` selector, publish the agent, configure HTTPS webhook delivery, and run a small allowlisted, consented telephone pilot with independent verification.
2. **Labeled semantic evaluation:** Build a human-annotated Indonesian conversation benchmark covering happy-path KPR, busy/deferred callbacks, follow-up consent, mid-call opt-out, and ambiguous replies.
3. **Operator auth & review workflow:** Add authenticated review roles, operator sign-off actions (approve callback/follow-up, mark resolved), audit logging, and PII retention/deletion controls before exposing the dashboard beyond loopback.
4. **Production operations:** Add scheduled dispatch and reconciliation loops, alerts for `ambiguous` slots / elevated 429–5xx rates / spend thresholds, and evaluate PostgreSQL migration only if measured write contention warrants it.

---
[Engineering Review](ENGINEERING_REVIEW.md) · [Testing Results](TEST_RESULTS.md) · [Setup Guide](SETUP_GUIDE.md)

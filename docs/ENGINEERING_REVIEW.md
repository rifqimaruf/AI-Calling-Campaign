# Engineering Review and Acceptance Criteria

## Assessment scope

Goal: build an automated outbound workflow capable of contacting **100 eligible people per day** to identify active Indonesian mortgages (KPR) and refinancing interest.

- **Verified:** Queueing, consent/opt-out ledger, two-phase SQLite reservations, bounded concurrency (1–5 slots), signed webhook handling, API-based reconciliation, strict 9-field post-call validation, deterministic routing, read-only Tabler dashboard, mocked-HTTP 100-contact benchmark, and authenticated read-only Retell retrieval.
- **Unverified:** Live PSTN outbound calls, production webhook delivery, and five simultaneous real telephone calls.

## Requirement traceability and acceptance matrix

| Requirement | Implementation | Automated evidence | Simulation / provider status |
| --- | --- | --- | --- |
| **Outbound creation & durable call ID** | [`retell_outbound.py`](../app/providers/retell_outbound.py), [`worker.py`](../app/worker.py) | Request shape, idempotency key, metadata, response validation, and error tests pass | Mocked HTTP validated; live PSTN unverified |
| **100 unique eligible contacts/day** | [`dispatch_queue.py`](../app/dispatch_queue.py) | Quota-boundary and concurrent-claim regressions pass | **100/150** eligible synthetic contacts dispatched; **50** deferred |
| **5 overlapping dispatches** | [`worker.py`](../app/worker.py) runs HTTP outside SQLite write lock | Overlap and concurrent-worker tests pass | **5** overlapping mock HTTP requests measured |
| **Active & reserved slot cap** | [`dispatch_queue.py`](../app/dispatch_queue.py) (`SLOT_STATES`) | Competing-worker slot-cap tests pass | **5** simulated ongoing calls, **5** peak slots, **20** blocked ticks |
| **Duplicate prevention & ambiguous recovery** | [`dispatch_queue.py`](../app/dispatch_queue.py), [`reconciliation.py`](../app/reconciliation.py) | Lost-response, stale-claim, and restart tests pass | **0** duplicate requests; **1** create call across timeout + reconciliation |
| **Consent & opt-out enforcement** | [`repositories.py`](../app/repositories.py), [`dispatch_queue.py`](../app/dispatch_queue.py), [`post_call.py`](../app/post_call.py) | Pre-send revocation cancels before HTTP; opt-out suppresses queued work & reviews | **0** ineligible benchmark dispatches |
| **Signed lifecycle & review routing** | [`main.py`](../app/main.py), [`webhooks.py`](../app/webhooks.py), [`mortgage_refinancing/`](../campaigns/mortgage_refinancing/) | HMAC-SHA256, replay window, duplicate, out-of-order, and routing tests pass | Synthetic delivery validated; production webhook delivery unverified |
| **Operator dashboard & static assets** | [`dashboard.py`](../app/dashboard.py), [`reporting.py`](../app/reporting.py), [`templates/`](../app/templates/), Tabler v1.4 | All 6 routes, filters, privacy masking, and local Tabler CSS/JS return HTTP 200 | Seeded synthetic demo and Cloud Run container verified |
| **Outbound disabled by default** | [`.env.example`](../.env.example), [`run_retell_campaign.py`](../scripts/run_retell_campaign.py) | Default denial and explicit authorization tests pass | **0** real calls during validation |
| **Regression & reproducibility** | [`tests/`](../tests/), [`validate_outbound.py`](../scripts/validate_outbound.py) | **58 tests pass** with zero Retell credentials | Fresh Alembic migrations and isolated runs verified |
| **Retell read-only & extraction schema** | [`retell.py`](../app/providers/retell.py), [`extraction.py`](../campaigns/mortgage_refinancing/extraction.py) | Type validation, sentinel normalization, and read-path tests pass | Agent v1 + ended browser call retrieved (**9/9** schema-valid; semantic accuracy unverified) |

**Status:** All 9 Phase 9 acceptance criteria plus post-release Tabler UI and asset checks pass within automated/mocked boundaries.

## Key trade-offs and residual risks

| Decision | Trade-off | Mitigation / boundary |
| --- | --- | --- |
| **SQLite + short `BEGIN IMMEDIATE` locks** | Zero-setup atomic claims, but DB writes serialize even when HTTP overlaps. | Keep all external HTTP outside write transactions; re-evaluate PostgreSQL only under measured production write contention. |
| **Hold `ambiguous` slots without auto-retry** | Eliminates blind double-dialing when create responses are lost, but can hold a slot until reconciled. | Run `--reconcile-only` against Retell metadata; keep unresolved matches visible in *Review Queue*. |
| **Pre-send consent recheck** | Cancels dispatches if consent changes between claim and send; cannot retract bytes already sent over the wire. | Suppress future attempts/reviews immediately and pass `honor_internal_dnc: true` to Retell. |
| **Deterministic routing over AI output** | Prevents probabilistic LLM errors from bypassing consent or quota rules. | Route callbacks and leads through human review; treat clock times as unconfirmed hints. |
| **Local vendored Tabler UI & loopback bind** | Eliminates CDN dependencies and reduces exposure during evaluation; lacks operator auth. | Bind local server to `127.0.0.1`, mask contact IDs (`C-xxxx`), and require auth before non-loopback deployment. |

## Privacy & release hygiene

Public files and benchmarks use reserved synthetic phone ranges (`+120255501xx`, `+141555501xx`), masked contact aliases (`C-0001`), and sanitized aggregate outputs. Credentials (`.env`), SQLite databases, raw Retell exports (`private/`), and test logs are excluded via `.gitignore`, `.dockerignore`, and `.gcloudignore`. Qualitative browser recordings are isolated in [`samples/voice_recordings/`](../samples/voice_recordings/).

---
[System Architecture](ARCHITECTURE.md) · [Testing Results](TEST_RESULTS.md) · [Known Limitations](LIMITATIONS.md) · [Phase 9 Reference](PHASE_9_ENGINEERING_REVIEW.md)

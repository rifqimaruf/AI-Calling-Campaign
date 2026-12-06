# Testing and Validation Results

Canonical verification summary for the current repository state, combining the **58-test automated regression suite** (including local Tabler v1.4 dashboard assets) with the recorded **100-contact outbound HTTP benchmark** (`2026-12-06T08:12:40Z`).

## Current verification snapshot

| Check | Result | Scope / notes |
| --- | --- | --- |
| **Automated regression suite** | **58 passed** (`pytest -q`, 27.84 s) | 9 test modules; zero Retell credentials; includes Tabler CSS/JS asset checks and Cloud Run demo tests. |
| **Seeded dashboard routes** | **6/6 HTTP 200** + **404** on missing call | Overview, Campaigns, Contacts, Call History, Call Detail, Review Queue; visually verified via headless Chrome. |
| **Outbound daily capacity** | **100/150 eligible dispatched**; **50 deferred** | Daily limits: 100 contacts, 120 attempts; 2 allowlisted ineligible controls blocked. |
| **Concurrency & slot cap** | **5 overlapping HTTP requests**, **5 ongoing calls** | Measured independently; peak persisted slots = 5; **20** extra ticks blocked (`concurrency_limit`). |
| **Safety invariants** | **0** duplicates, **0** unconsented, **0** opt-outs, **0** real calls | Ambiguous-timeout regression issued **1** create call across restart and reconciliation. |
| **Benchmark runtime** | **7.262 s** | Fresh SQLite migration + 100 mocked HTTP dispatches + synthetic webhook lifecycle. |
| **Retell read-only check** | **Agent v1 + 1 ended browser call** | **9/9** custom extraction fields passed strict local schema validation. |

Machine-readable evidence: [`output/validation/final_release_benchmark.json`](../output/validation/final_release_benchmark.json) (7/7 checks passing).

## Test suite coverage (`tests/`)

| Module | What it verifies |
| --- | --- |
| [`test_persistence.py`](../tests/test_persistence.py) | Alembic upgrade/downgrade parity, E.164 validation, foreign keys, consent precedence/expiry, durable attempt uniqueness. |
| [`test_worker.py`](../tests/test_worker.py) | Enrollment filters, calling windows, daily contact/attempt caps, retries, stale-claim reclamation. |
| [`test_concurrency.py`](../tests/test_concurrency.py) | Multi-threaded atomic claims, slot limits, no duplicate dispatch per contact. |
| [`test_retell_read.py`](../tests/test_retell_read.py) | Read-only Retell agent/LLM/call parsing and error handling. |
| [`test_retell_outbound.py`](../tests/test_retell_outbound.py) | Opt-in gating, request payload, `idempotency_key`, 429 `Retry-After`, 4xx/5xx/timeout handling, metadata reconciliation. |
| [`test_webhooks.py`](../tests/test_webhooks.py) | HMAC-SHA256 verification, 300 s timestamp window, duplicate/out-of-order events, terminal immutability, opt-out suppression. |
| [`test_reliability.py`](../tests/test_reliability.py) | End-to-end 200-contact mock campaign simulation invariants. |
| [`test_dashboard.py`](../tests/test_dashboard.py) | Empty & seeded rendering, filter queries, phone/secret redaction, zero/false telemetry fidelity, opt-out suppression, Tabler static assets. |
| [`test_hosted_demo.py`](../tests/test_hosted_demo.py) | Ephemeral Cloud Run demo isolation (no webhook/OpenAPI routes) and static GitHub Pages builder validation. |

## Browser voice evaluation boundary

Manual Indonesian browser sessions reported a subjective voice rating of **4/5**, **7/8** initial happy-path fields, and **9/9** fields on an explicit opt-out test, alongside qualitative recordings archived in [`samples/voice_recordings/`](../samples/voice_recordings/). The authenticated Retell API check confirmed **schema conformance** (9/9 fields) on one historical ended browser call, which does **not** establish broad semantic accuracy or live PSTN reliability.

## Historical benchmark progression

| Phase | Purpose | Measured highlights | Artifact |
| --- | --- | --- | --- |
| **Phase 7** | Mock provider reliability baseline | 32 tests passed; 200 synthetic contacts (150 eligible), 100 completions, 110 attempts (10 retries), peak dispatch 1; 2.349 s. | [Report](VALIDATION_REPORT.md) · [JSON](../output/validation/campaign_simulation.json) |
| **Phase 8** | Isolated reproduction & lock diagnosis | 33 tests passed; delayed mock proved SQLite write lock serialized dispatches; 2.278 s. | [Report](VALIDATION_REPORT.md) · [JSON](../output/validation/phase8_reproduction.json) |
| **Phase 9** | Two-phase outbound concurrency | 56 tests passed; HTTP decoupled from DB lock; peak 5 overlapping HTTP requests & 5 ongoing calls; 6.662 s. | [Report](PHASE_9_VALIDATION.md) · [JSON](../output/validation/phase9_outbound_benchmark.json) |
| **Current** | Tabler v1.4 dashboard + asset tests | **58 tests passed** (27.84 s); all 6 routes + vendored Tabler CSS/JS verified. | [Latest JSON](../output/validation/final_release_benchmark.json) |

## Quick reproduction

```powershell
uv sync --locked
uv run --locked pytest -q
uv run --locked python -m scripts.validate_outbound --output private/reproduced-outbound.json
```

---
[Engineering Review](ENGINEERING_REVIEW.md) · [Experiment Log](EXPERIMENT_LOG.md) · [Setup Guide](SETUP_GUIDE.md)

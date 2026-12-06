# Testing and validation results

This is the canonical summary for the current assessment package. The latest outbound benchmark ran on **2026-12-06 at 08:12:40 UTC** in an isolated archive of the release candidate, using HTTPX mock transport and a disposable SQLite database.

## Latest execution evidence

| Check | Actual result |
| --- | --- |
| Locked environment and schema | Python 3.12.11, locked dependencies installed, Alembic upgrade and schema parity check passed. Retell credentials were excluded. |
| Regression suite | **56 passed in 30.46 s**, with one existing Starlette test-client deprecation warning. |
| Seeded dashboard smoke test | **6 of 6 routes returned HTTP 200**, covering Overview, Campaigns, Contacts, Call History, Call Detail, and Review Queue. |
| Outbound campaign benchmark | **150 eligible synthetic contacts and two ineligible controls**. 100 unique dispatches and 100 simulated completions. 50 eligible contacts remained queued. The daily attempt limit was 120. |
| Concurrency | **5 overlapping HTTP requests** and **5 simulated ongoing calls** were measured independently. Peak persisted slots were five. Twenty additional ticks were blocked by the slot cap. |
| Safety | **0 duplicate requests, 0 missing-consent dispatches, 0 opt-out dispatches, and 0 real telephone calls**. |
| Benchmark runtime | **7.262 s** for local setup, HTTP mock execution, and synthetic lifecycle processing. |
| Authenticated Retell read | Agent version 1 and one associated historical browser call in the ended state. All **9 of 9** extraction fields passed local schema validation. |

All nine Phase 9 acceptance criteria remained satisfied across the regression suite and benchmark. The machine-readable benchmark contains seven independently recorded checks, all passing. [Latest benchmark JSON](../output/validation/final_release_benchmark.json) · [Acceptance matrix](ENGINEERING_REVIEW.md#requirement-traceability-and-acceptance)

## How the reliability checks were exercised

- **Mocked outbound HTTP.** Request tests checked the create endpoint, credentials header shape, E.164 fields, agent selection, idempotency key, metadata, response validation, and persisted call ID. Failure cases included unauthorized requests, rate limiting, server errors, and a lost response.
- **Consent and duplicate prevention.** Tests revoked consent or added opt-out after a reservation and before send authorization; neither contact generated an HTTP request. More contenders than slots tested atomic limits. The benchmark's ineligible controls were allowlisted but lacked current permission.
- **Retries and ambiguous sends.** A definite rate-limit result followed the bounded retry path. A simulated timeout kept the slot, survived a restart, and produced one create request. An empty lookup left it unresolved; matching provider evidence resolved it.
- **Webhook and post-call handling.** Signature rejection, duplicate and out-of-order deliveries, terminal failure without a start event, and missing-event reconciliation all passed. The review count stays unique per attempt.
- **Dashboard reconciliation.** Regression checks compared quota, attempt counts, mock completions, outcomes, and nullable telemetry with persisted data. The reservation test distinguishes quota consumption from an authorized send.

[Outbound and recovery tests](../tests/test_retell_outbound.py) · [Concurrency test](../tests/test_concurrency.py) · [Webhook tests](../tests/test_webhooks.py) · [Dashboard tests](../tests/test_dashboard.py)

## Browser testing and extraction evidence

The initial browser tests were owner-run manual experiments. Reported results included a subjective Indonesian voice rating of **4/5**, **7/8** fields in one initial happy-path extraction, and **9/9** fields in one explicit opt-out test. The experiments exposed callback false positives and premature call termination when a customer was busy. These are individual observations. The underlying audio and transcripts are unavailable for an independent semantic review.

The authenticated Retell check retrieved a historical browser call and validated the structure of its nine extracted fields. This does not measure whether those values correctly represent the customer's intent. The benchmark supplies synthetic extraction fixtures and does not establish voice quality, actual call completion, real concurrency, or production throughput. [Experiment log](EXPERIMENT_LOG.md) · [Exact prompts](AGENT_PROMPTS.md)

## Historical evidence

| Run | Distinct purpose | Preserved evidence |
| --- | --- | --- |
| Phase 7 | 200 synthetic contacts, 150 eligible, 100 mock completions, 50 deferred, and 110 total attempts including 10 retries. Peak mock dispatch was one. 32 tests passed; simulation took 2.349 s. | [Report](VALIDATION_REPORT.md) · [JSON](../output/validation/campaign_simulation.json) |
| Phase 8 | Isolated reproduction of the Phase 7 scenario and delayed-provider serialization test. 33 tests passed; simulation took 2.278 s. | [Report](VALIDATION_REPORT.md) · [JSON](../output/validation/phase8_reproduction.json) |
| Phase 9 | Initial evaluation of outbound reservations through HTTP mocks. Peak HTTP and simulated ongoing calls were five. 56 tests passed; benchmark took 6.662 s. | [Report](PHASE_9_VALIDATION.md) · [JSON](../output/validation/phase9_outbound_benchmark.json) |

The historical reports describe the system at the time of each run. The latest release evidence is the run at the top of this document.

## Reproduce

```powershell
uv sync --locked
uv run --locked pytest -q
uv run --locked python -m scripts.validate_outbound --output private/reproduced-outbound.json
```

The benchmark uses a temporary database and never requires Retell credentials. Use the explicit output path to preserve the recorded JSON. [Full setup guide](SETUP_GUIDE.md)

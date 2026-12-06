# Phase 7 validation report

The 200-contact mock campaign ran on 2026-12-06 at 07:43:31 UTC. The simulation used December 6, 2026 in Asia/Jakarta, with a 09:00–17:00 calling window. It used a disposable SQLite file and five worker threads. The daily limits were 100 unique contacts and 120 total dispatch attempts, with a maximum of two attempts per contact. Scenarios were assigned by first-attempt ID modulo ten. The validation run took 2.349 seconds, including migration and seed time.

[Machine-readable evidence](../output/validation/campaign_simulation.json)

## A. Manual browser-based voice tests

The owner previously tested the Indonesian voice agent in Retell's browser interface. The initial subjective voice rating was 4/5 and one initial happy-path extraction matched 7/8 fields. One explicit opt-out test matched 9/9. The manual work also identified premature termination for busy customers and confusion between AI callback and human follow-up permission. Earlier recordings, transcripts, and a labeled regression set are unavailable. [Experiment log](EXPERIMENT_LOG.md)

## B. Automated application tests

The Phase 7 baseline passed 26 tests. Its final suite passed 32 tests in 13.00 seconds. The separate Phase 8 suite passed 33 tests in 13.23 seconds in a fresh Python 3.12.11 environment without Retell credentials. Both suites emitted the existing Starlette test-client deprecation warning.

The additional Phase 8 test places five threads at a shared start barrier and applies a deliberate 75 ms delay inside each mock dispatch. All five dispatches completed. The maximum number active at once was one, consistent with the worker holding a SQLite write transaction across the dispatch. [Delayed-provider test](../tests/test_concurrency.py)

## C. Mock-provider campaign simulation

Of 200 synthetic contacts, 150 had valid recorded consent, 30 had no recorded consent, and 20 had opted out before enqueue. The worker dispatched exactly 100 unique contacts and deferred the other 50 eligible contacts. There were 110 attempts, including 10 retries, and 100 completed mock calls. Five initial attempts simulated transient failure and five simulated provider rate limits. All ten retries completed after the database connections were reopened. Peak in-flight dispatch was one because SQLite serialized the mock operations across the five worker threads.

The simulation recorded zero consent violations, zero opt-out violations, zero duplicate dispatches, and zero provider connections. It produced 10 lead reviews, 10 callback reviews, 10 incomplete or ambiguous extraction reviews, 20 suppressed outcomes, and 50 results that did not require review. Twenty of those 50 explicitly reported no refinancing interest. Each of the ten synthetic conversation scenarios occurred ten times on the first attempt.

## Acceptance results

| Scenario | Result | Observed evidence |
| --- | --- | --- |
| Daily capacity and quota overflow | Pass | 100 unique contacts dispatched and completed in simulation. 50 eligible contacts remained queued. |
| Attempt quota and retries | Pass | 110 attempts were recorded against the 120 limit. A separate test verified that a due rate-limit retry could not exceed a consumed attempt cap. |
| Concurrency and duplicate dispatch | Pass for mock | Five workers used the same persisted queue. Peak in-flight mock dispatch was one and duplicate dispatches were zero. |
| Consent and opt-out | Pass | None of the 30 contacts without consent or 20 contacts already opted out was dispatched. A separate test withdrew consent after enqueue and confirmed that the worker cancelled the attempt before calling the provider. |
| Webhook duplication and authenticity | Pass for synthetic events | Signed, unsigned, stale, unmatched, malformed, and duplicate deliveries were tested. Duplicate lead and callback events created one review record per attempt. |
| Out-of-order events | Pass | A late start or provider error could not reopen or downgrade a finished attempt. Replays after opt-out did not restore eligibility. |
| Restart and timezone rollover | Pass | Retries and quota survived engine recreation. Separate operating-system worker processes confirmed that a restart preserved the cap until midnight in Asia/Jakarta. |
| Callback and human consent | Pass for review-only behavior | Missing permission and conflicting signals did not create actionable follow-up. Ambiguous times did not produce a confirmed time. The simulator scheduled no callback or human outreach. |
| Reporting reconciliation | Pass | The reporting service matched SQLite for dispatches, quota, completions, review routes, and opt-outs. Dashboard tests checked rendered data and the distinction between missing, zero, and false telemetry. |
| Read-only Retell connectivity | Pass | On 2026-12-06, an authenticated GET retrieved voice agent version 1 and a historical web call with status `ended` associated with that agent. All nine extraction fields passed local validation. No fields were missing or invalid. |

No Phase 7 simulation acceptance criteria failed. In a separate isolated Phase 8 run at 07:48:20 UTC on 2026-12-06, dependency synchronization, migrations and schema parity checks succeeded. The fresh simulation reproduced 100 unique contacts out of 150 eligible, 110 attempts including 10 retries, 50 deferred, zero duplicate dispatches, zero consent and opt-out violations, and zero provider connections. It took **2.278 seconds**, including setup and seed. The dashboard smoke check returned HTTP 200 for Overview, Campaigns, Contacts, Call History, Call Detail, and Review Queue. Automated tests also exercised empty dashboard states. [Phase 8 machine evidence](../output/validation/phase8_reproduction.json)

### Reproduce locally

```powershell
uv sync --locked
New-Item -ItemType Directory -Force private | Out-Null
uv run --locked pytest -q --junitxml=private/assessment-tests.xml
uv run --locked python -m scripts.validate_campaign --pytest-junit private/assessment-tests.xml --output private/new-simulation.json
$env:DATABASE_URL = 'sqlite:///assessment-dashboard.sqlite3'
uv run --locked alembic upgrade head
uv run --locked alembic check
uv run --locked python -m scripts.seed_dashboard
uv run --locked uvicorn app.main:app --host 127.0.0.1 --no-access-log
```

Use a fresh dashboard database. The reproducibility command writes a new report under `private/` to preserve the two measured artifacts.

## Findings and fixes

| Observed gap | Expected behavior and fix | Retest |
| --- | --- | --- |
| Mock completions stopped at worker execution state, because post-call persistence existed only in the Retell webhook handler. | Completed mock conversations should traverse the same extraction validation, routing, suppression, and reporting rules. Extracted the shared post-call service and called it from both provider paths. | The full simulation persisted and reconciled 100 analysis records. Existing webhook tests still passed. |
| A potentially qualifying conversation with missing permission or conflicting consent could fall through to a silent no-action result. | Route incomplete permission or contradictory signals to human review, while explicit denial of follow-up blocks lead routing. | The conflict and missing-consent regression passed, and the scenario without follow-up permission produced no lead review. |
| The Retell duration sentinel could persist as a numeric duration in post-call extraction. | Normalize minus one to unknown at the persistence boundary while preserving the read-only Retell API contract and compatibility with older dashboard records. | The full simulation test confirmed that no-active-mortgage fixtures persisted a null duration. Extraction tests rejected negative values below minus one. |
| The mock retry policy had no rate-limit outcome. | Model rate limiting with a 120-second backoff and transient failure with a 60-second backoff. Apply the existing per-contact and total-attempt caps. Ambiguous dispatch remains ineligible for automatic retry. | The cap regression and ambiguous dispatch test passed. The full simulation recorded five rate limits and five transient failures. |

## D. Actual read-only Retell API verification

With local credentials, the diagnostic retrieved agent version 1 and one ended historical browser call belonging to the agent. All nine fields passed schema validation. Semantic agreement with the conversation was outside the check. Phase 8 also read the agent and associated response-engine configuration. The retrieved agent candidate was unpublished. Its system prompt, welcome text, extraction instructions, and preset evaluation are documented separately. The raw configuration snapshot stayed in the ignored private directory. [Agent prompts](AGENT_PROMPTS.md)

```powershell
uv run --locked python -m scripts.check_retell_connection
```

## E. Live outbound telephone and webhook validation status

The worker supports mock campaigns, and the Retell adapter exposes only read operations. Actual phone creation, telephone connections, live webhook delivery, real provider throttling, production throughput, and five simultaneous calls remain unverified. The webhook tests used signed synthetic events delivered to the local application. Callback and lead routes remain review items. No real calls or new browser voice sessions were initiated during engineering verification. [Engineering review](ENGINEERING_REVIEW.md)

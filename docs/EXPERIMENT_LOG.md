# Experiment log

## Project-owner observations from manual browser voice tests

- The initial subjective voice rating was 4/5.
- The initial happy-path extraction matched 7/8 fields. Follow-up consent was initially mistaken for an automated callback request. Extraction instructions were updated to distinguish the two.
- Busy customers experienced premature call termination in early tests. Conditional callback handling improved that behavior.
- Unknown mortgage duration is represented by `-1`. The call-success evaluation was updated to reflect conversation handling independently of sales conversion.
- An explicit opt-out test matched 9/9 fields. A consent withdrawal test detected opt-out and withdrawal of human follow-up permission.
- Audio artifacts improved after voice model changes. Their root cause remains unknown.

The owner identified the tested agent as KPR Refinancing — PoC, with persona Ardi, Indonesian language, Tell 1 and a custom Indonesian male voice. The exact agent and extraction prompts are pending an authenticated export or owner-provided copy. These preliminary observations require regression testing.

## Phase 1–2 execution

On 2026-12-06, uv run --locked pytest -q passed all 12 tests on Python 3.12.11. The suite uses mocked HTTP and synthetic credentials. An authenticated read, outbound telephone connectivity, KYC eligibility, and a production-capacity run are pending. No real outbound calls were initiated during implementation.

## Phase 3 execution

The local suite passed 16 tests on Python 3.12.11. The four persistence tests use temporary SQLite files and verify migration parity, downgrade and re-upgrade, persisted consent decisions, foreign keys, and unique call-attempt identifiers.

## Phase 4 execution

The local suite passed 19 tests. Three worker tests cover quota accounting and retry bounds, pause and calling windows, consent changes after enqueue, and concurrent execution with an ambiguous result.

A fresh SQLite database was migrated to head and seeded with five synthetic contacts. The CLI enqueued five attempts and the local mock finished all five. The next CLI process enqueued zero attempts and reported idle. Alembic found no schema changes to generate. No browser voice sessions or telephone calls were initiated.

## Phase 5 execution

The local suite passed 22 tests, including signed synthetic webhook requests, invalid signatures and replay age, duplicated and out-of-order events, opt-out supersession, and callback review routing. The receiver was exercised in process. Live Retell delivery and human follow-up remain unverified.

## Phase 6 execution

The test suite passed 26 tests, including four dashboard tests covering empty routes, seeded data, masked identifiers, retry accounting, local date boundaries, nullable telemetry, and consent changes after extraction. Edge rendered the synthetic overview at 1440 and 390 pixels wide. The seed recorded seven mock dispatches and two queued attempts, with zero provider call starts. All dashboard verification used local data.

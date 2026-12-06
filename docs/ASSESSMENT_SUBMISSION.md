# 99 Group AI Aptitude Assessment draft

Adapt these answers to the form's actual fields before submitting.

## Selected option

Automated outbound qualification for mortgage refinancing. The requested workflow calls 100 users per day to identify active mortgages and refinancing interest.

## Project description and business problem

I built and reviewed a consent-aware campaign prototype with Codex as an AI-assisted implementation tool. The problem was to collect consistent answers about active mortgages and refinancing interest without treating interest, automated callback permission, and consent to human follow-up as the same signal. The project pairs an Indonesian voice-agent candidate in Retell with a Python campaign worker, structured post-call rules, and a local operator dashboard.

## How it works

The worker reserves the daily contact quota and capacity slot in SQLite. It rechecks consent and opt-out status before authorizing dispatch and then performs provider HTTP requests outside the write transaction. An ambiguous result retains its reservation and is reconciled without an automatic resend. The same post-call service validates extraction and creates callback or consultant follow-up review items. The dashboard shows queue state, quota usage, masked contacts, and review outcomes. Retell outbound is opt-in, and the assessment demo uses mocked HTTP without credentials.

## Tools and architecture

- Retell AI for the Indonesian voice-agent candidate and post-call analysis.
- Python 3.12, FastAPI, SQLAlchemy, SQLite, and Alembic for local orchestration, reporting and persistence.
- HTTPX, Pydantic and pytest for provider reads, extraction validation and automated testing.
- Jinja2 for the read-only dashboard and Codex for AI-assisted implementation, test development, and documentation.

[Architecture](ARCHITECTURE.md)

## Actual prompts

The public-safe prompt document contains the exact system prompt, welcome message, callback instructions, nine extraction descriptions and provider selectors, and Call Successful evaluation retrieved from the existing agent. The retrieved version is an unpublished proof-of-concept candidate. Earlier prompt versions are represented by experiment notes. [Agent prompts](AGENT_PROMPTS.md)

## Evidence and validation

The release suite passed 56 tests in a fresh environment without Retell credentials. The outbound benchmark processed 100 of 150 eligible synthetic contacts, deferred 50, and recorded zero duplicates, missing-consent sends, or opted-out sends. It separately measured five overlapping HTTP requests and five simulated ongoing calls. A timeout regression verified reconciliation without issuing a second create request. The authenticated read-only check retrieved agent version 1 and one ended browser call with nine schema-valid extraction fields. The Phase 7 and 8 runs remain historical evidence. [Test results](TEST_RESULTS.md) · [Benchmark](../output/validation/final_release_benchmark.json)

## Challenges and reflection

The manual experiment exposed a case where agreement to speak with a human consultant was classified as a request for the AI to call again. We made that distinction explicit in the prompts and routing rules. The delayed mock test initially measured one active dispatch across five workers because the write transaction covered provider execution. Separating the durable claim from HTTP made the difference measurable. I would report that measured mock concurrency separately from the evidence needed for a phone pilot.

## What I would improve next

I would verify number provisioning, outbound connectivity, signed webhook delivery, and provider-side concurrency in a separately authorized pilot. I would also build a larger human-labeled Indonesian conversation set to evaluate extraction accuracy in busy-customer, withdrawal, and unclear-answer cases. The current prompt's `deferred` selector mismatch is a concrete regression case for that work.

**Public repository:** `<public repository URL after confirming anonymous access>`. The configured Git remote is known, but unauthenticated access was not confirmed during the audit.

**Suggested short answer:** “I built a consent-aware mortgage qualification campaign prototype with an opt-in Retell adapter. The release benchmark dispatched 100 of 150 eligible synthetic contacts and separately measured five overlapping mock requests and five simulated ongoing calls. I verified read-only access to one ended Retell browser call whose nine extraction fields passed schema validation. Real phone connectivity and production webhook delivery still require a separately authorized pilot.”

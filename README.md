# AI Calling Campaign Manager

A consent-aware outbound campaign prototype for the **99 Group AI Aptitude Assessment**. It addresses the task of contacting up to 100 eligible people per day to identify active mortgages and interest in refinancing.

Mortgage qualification needs consistent answers and a record of whom the team can contact again. The system combines an Indonesian Retell voice agent with a quota-aware worker, structured post-call analysis, and an operator dashboard. It treats refinancing interest, automated callback permission, and human follow-up permission as separate signals.

## Capabilities

- Check consent and opt-outs, enforce campaign-local daily quotas, and reserve a dispatch slot before contacting the provider.
- Run campaigns locally with simulated outcomes. A separate Retell outbound adapter requires explicit authorization and an allowlisted destination.
- Verify signed events, reconcile uncertain sends without automatic resend, and route callback and follow-up candidates for review.
- Inspect attempts, quota usage, and masked contacts in a read-only dashboard.

```mermaid
flowchart LR
    C["Campaign and consent ledger"] --> W["Worker and SQLite reservations"]
    W --> P["Mock or opt-in Retell adapter"]
    P --> A["Validated post-call analysis"]
    H["Signed Retell webhooks"] --> A
    A --> D["Reporting and review dashboard"]
```

## Application preview

![Dashboard overview seeded with synthetic contacts and mock activity](docs/images/dashboard-simulation.png)

The screenshot uses the small synthetic dashboard seed. The outbound benchmark is a separate run.

## Latest validation

| Check | Result |
| --- | --- |
| Isolated regression | **56 tests passed** without Retell credentials. All six seeded dashboard routes returned HTTP 200. |
| Daily capacity | **100 of 150 eligible synthetic contacts** dispatched and completed; 50 deferred. |
| Concurrency | **5 overlapping mock HTTP requests** and **5 simulated ongoing calls**, measured separately. The slot cap blocked 20 extra ticks. |
| Safety | Zero duplicate requests, missing-consent dispatches, opt-out dispatches, or real calls. The ambiguous-timeout test issued one create request across restart and reconciliation. |
| Retell read-only | Agent version 1 and one associated ended browser call retrieved. All nine extraction fields passed local schema validation. |

[Detailed test results](docs/TEST_RESULTS.md) · [Latest benchmark JSON](output/validation/final_release_benchmark.json)

## Quick start

Run from the repository root with Python 3.12 and uv. Choose a new SQLite filename if the example database already exists.

```powershell
uv sync --locked
$env:DATABASE_URL = 'sqlite:///dashboard-demo.sqlite3'
uv run --locked alembic upgrade head
uv run --locked python -m scripts.seed_dashboard
uv run --locked uvicorn app.main:app --host 127.0.0.1 --no-access-log
```

Open [the local dashboard](http://127.0.0.1:8000/). This demo runs without Retell credentials or telephone calls.

## Supporting documentation

| Document | What it covers |
| --- | --- |
| [System Architecture](docs/ARCHITECTURE.md) | Components, data relationships, transaction boundaries, and privacy controls. |
| [End-to-End Workflow](docs/WORKFLOW.md) | Enrollment through dispatch, reconciliation, post-call analysis, and review. |
| [AI Usage and Implementation Decisions](docs/AI_USAGE.md) | Retell models, prompt design, Codex assistance, and human review. |
| [Voice Agent and Extraction Prompts](docs/AGENT_PROMPTS.md) | Exact retrieved prompt text, evaluation criteria, and selectors. |
| [Engineering Review and Acceptance Criteria](docs/ENGINEERING_REVIEW.md) | Requirement coverage, implementation references, trade-offs, and risks. |
| [Testing and Validation Results](docs/TEST_RESULTS.md) | Latest results, historical evidence, and reproducibility checks. |
| [Experimentation and Development Log](docs/EXPERIMENT_LOG.md) | Browser experiments and engineering changes supported by evidence. |
| [Known Limitations and Future Improvements](docs/LIMITATIONS.md) | Deployment gaps and prioritized follow-up work. |
| [Setup and Reproduction Guide](docs/SETUP_GUIDE.md) | Installation, database setup, benchmarks, and optional read-only Retell verification. |

[Assessment submission draft](docs/ASSESSMENT_SUBMISSION.md)

[Hosted demo setup](docs/DEPLOY_DEMO.md) covers GitHub Pages and the synthetic-only Cloud Run dashboard.

## Current limitations

Real phone connectivity, production webhook delivery, and five simultaneous real calls remain unverified. The benchmark measures simulated execution, and the checked browser call establishes schema conformance for one record. Semantic extraction accuracy still needs a broader labeled evaluation. [Known limitations](docs/LIMITATIONS.md)

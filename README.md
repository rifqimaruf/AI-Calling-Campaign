# AI Calling Campaign Manager

A consent-aware outbound calling campaign prototype that contacts up to 100 eligible people per day to identify active Indonesian mortgages (KPR) and refinancing interest, while keeping refinancing interest, automated callback permission, human follow-up permission, and opt-out suppression separate.

## Key capabilities

- Consent and quota enforcement with local calling windows, daily contact and attempt limits, and a 1–5 active slot cap.
- Two-phase dispatch that separates SQLite reservations from external provider calls to prevent duplicates and hold ambiguous outcomes for reconciliation.
- Deterministic local simulation by default, with read-only Retell diagnostics and opt-in outbound calling behind an allowlist.
- Signed Retell webhook verification, structured 9-field KPR extraction validation, and deterministic review routing.

## Validation summary

- 58 automated tests passed without Retell credentials.
- 100 of 150 eligible synthetic contacts dispatched (50 deferred), 5 overlapping mock HTTP requests, 5 simulated ongoing calls, zero duplicates, zero consent violations, and zero real phone calls ([benchmark JSON](output/validation/final_release_benchmark.json)).
- Authenticated read-only Retell check retrieved agent v1 and one ended browser call with 9/9 fields passing local schema validation.

## Quick start

Requires Python 3.12 and uv (no Retell credentials or real calls required):

```powershell
uv sync --locked
uv run --locked pytest -q
uv run --locked python -m scripts.run_cloud_demo
```

## Documentation

- [System Architecture](docs/ARCHITECTURE.md)
- [End-to-End Workflow](docs/WORKFLOW.md)
- [AI Usage and Implementation Decisions](docs/AI_USAGE.md)
- [Voice Agent Prompts](docs/AGENT_PROMPTS.md) · [Retell Workflow JSON](docs/workflows/retell-kpr-refinancing-poc-v1.json)
- [Engineering Review and Acceptance Criteria](docs/ENGINEERING_REVIEW.md)
- [Testing and Validation Results](docs/TEST_RESULTS.md)
- [Experiment Log](docs/EXPERIMENT_LOG.md) · [Voice Samples](samples/voice_recordings/README.md)
- [Known Limitations and Future Improvements](docs/LIMITATIONS.md)
- [Setup and Reproduction Guide](docs/SETUP_GUIDE.md)

## Limitations

Live telephone connectivity, production webhook delivery, and five simultaneous real calls remain unverified; validation uses mocked HTTP, synthetic fixtures, and one historical browser call. See [Known Limitations](docs/LIMITATIONS.md).

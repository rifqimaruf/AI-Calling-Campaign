# Phase 9 validation

Phase 9 used HTTPX mock transport for all outbound work. The benchmark created a disposable SQLite database, used 150 eligible synthetic contacts and two ineligible allowlisted controls, and applied a 100-contact daily quota, a 120-attempt daily cap, and five provider slots. The fake provider kept each batch of HTTP requests open until all five had entered, then returned five create responses. A second step delivered five synthetic starts before any terminal event so HTTP overlap and active-call overlap were measured independently.

The final suite passed **56 tests in 22.87 seconds**, with the existing Starlette test-client deprecation warning. The fresh SQLite migration and Alembic schema check passed. The separate benchmark executed at **2026-12-06 08:05:47 UTC** and took **6.662 seconds**, including schema setup, seed, HTTP mock latency, and synthetic lifecycle processing. The two allowlisted ineligible controls generated zero requests, with one control lacking recorded consent and one already opted out.

[Phase 9 machine evidence](../output/validation/phase9_outbound_benchmark.json) · [Phase 7 and 8 reference evidence](VALIDATION_REPORT.md)

| Acceptance criterion | Result |
| --- | --- |
| Retell outbound adapter | Mock 201 response and persisted provider call ID verified; authenticated method, route, sender, recipient, agent, metadata and idempotency field covered. |
| Five concurrent dispatch requests | Peak five overlapping HTTP mock requests. |
| Maximum five active or reserved calls | Peak five reserved/accepted slots and five simulated ongoing calls. Twenty extra dispatch ticks were blocked at the slot limit. |
| 100 daily unique contacts | 100 dispatched and simulated complete; 50 eligible contacts remained queued. |
| Zero duplicate dispatches | Zero duplicate requests in the benchmark. The timeout test issued a single create POST across restart and reconciliation. |
| Zero consent and opt-out violations | Benchmark controls generated no HTTP traffic. Denial and opt-out between reservation and send each cancelled the attempt before HTTP. |
| Webhook lifecycle | Signature checks, duplicates, out-of-order terminal/start events, missing-start failure, and missing-event reconciliation passed. |
| Regression tests | 56 passed. The former serialization test now asserts five overlapping mock dispatches; the Phase 8 reference result is preserved. |
| Outbound disabled by default | Default configuration and explicit-authorization tests passed. No real phone calls were issued. |

## Reproduce with synthetic data

```powershell
uv sync --locked
uv run --locked pytest -q
uv run --locked python -m scripts.validate_outbound
```

No Retell credentials are required for these commands. The benchmark uses a disposable database even when the workspace has a configured `.env`. Real connectivity, production throughput, and live Retell webhook delivery require separately authorized verification.

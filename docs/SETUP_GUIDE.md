# Setup and Reproduction Guide

All default commands run locally in **simulation mode** with zero Retell credentials and zero real phone calls. Examples use PowerShell from the repository root.

## 1. Prerequisites & installation

Requires **Python 3.12** and **`uv`**:

```powershell
uv sync --locked
uv run --locked python --version
```

## 2. Run the local Tabler dashboard

Option A — **Persistent local SQLite demo** (choose a new filename if the file already exists):

```powershell
$env:DATABASE_URL = 'sqlite:///dashboard-demo.sqlite3'
uv run --locked alembic upgrade head
uv run --locked alembic check
uv run --locked python -m scripts.seed_dashboard
uv run --locked uvicorn app.main:app --host 127.0.0.1 --no-access-log
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/) (`Overview`, `Campaigns`, `Contacts`, `Call History`, `Call Detail`, `Review Queue`). Keep bound to `127.0.0.1` since operator authentication is out of scope.

Option B — **One-command ephemeral demo** (creates, migrates, and seeds a temporary SQLite DB automatically on port `8080`, matching the Cloud Run demo):

```powershell
uv run --locked python -m scripts.run_cloud_demo
```

## 3. Run automated tests & benchmarks

```powershell
New-Item -ItemType Directory -Force private | Out-Null
uv run --locked pytest -q --junitxml=private/reproduction-tests.xml
uv run --locked python -m scripts.validate_campaign --pytest-junit private/reproduction-tests.xml --output private/reproduced-campaign.json
uv run --locked python -m scripts.validate_outbound --output private/reproduced-outbound.json
```

- `pytest -q` runs all **58 tests** without credentials.
- `validate_campaign` exercises the 200-contact (150 eligible) local mock simulation.
- `validate_outbound` exercises `RetellOutboundProvider` via HTTPX `MockTransport` (150 eligible contacts, 100/day cap, 5 concurrent slots). Writing outputs under `private/` preserves committed evidence in `output/validation/`.

## 4. Environment variables & optional Retell commands

Copy [`.env.example`](../.env.example) to `.env` only when running optional provider commands:

| Variable(s) | Required for | Notes |
| --- | --- | --- |
| `DATABASE_URL` | Optional override | Defaults to `sqlite:///campaigns.sqlite3`. |
| `CALL_PROVIDER`, `LIVE_CALLS_ENABLED` | Safety defaults | Keep `mock` and `false` for all local simulations. |
| `RETELL_API_KEY`, `RETELL_AGENT_ID`, `RETELL_TEST_CALL_ID` | Read-only diagnostic | Inspects existing agent + one ended call. |
| `RETELL_WEBHOOK_API_KEY` | Webhook endpoint | Enables HMAC-SHA256 verification on `POST /webhooks/retell`. |
| `RETELL_FROM_NUMBER`, `RETELL_TEST_NUMBER_ALLOWLIST`, `RETELL_MAX_ACTIVE` | Opt-in outbound pilot | E.164 sender, comma-separated consented allowlist, slot cap `1–5`. |

**Read-only Retell diagnostic** (never places calls; optional `--export-agent` saves raw JSON only under ignored `private/`):

```powershell
uv run --locked python -m scripts.check_retell_connection
```

**Authorized outbound test or reconciliation** (requires explicit CLI flag):

```powershell
uv run --locked python -m scripts.run_retell_campaign --campaign-id 1 --reconcile-only
uv run --locked python -m scripts.run_retell_campaign --campaign-id 1 --authorize-test-dispatch
```

## 5. Troubleshooting

| Symptom | Fix |
| --- | --- |
| `uv` cannot find Python 3.12 | Install Python 3.12 and re-run `uv sync --locked`. |
| Missing tables / schema mismatch | Ensure Alembic and the app share `DATABASE_URL`, then run `alembic upgrade head`. |
| Dashboard shows empty state | Verify `scripts.seed_dashboard` ran against the same `DATABASE_URL` used by `uvicorn`. |
| Seeder refuses to run | Use a fresh SQLite filename; the seed guard prevents overwriting existing rows. |
| `check_retell_connection` fails | Check `.env` keys, confirm the test call belongs to `RETELL_AGENT_ID`, and verify `call_status == "ended"`. |
| Benchmark overwrites baseline | Pass `--output private/<name>.json`. |

---
[README](../README.md) · [System Architecture](ARCHITECTURE.md) · [End-to-End Workflow](WORKFLOW.md) · [Hosted Demo Setup](DEPLOY_DEMO.md)

# Setup and reproduction guide

## Prerequisites

Install Python 3.12 and uv. Run the examples in PowerShell from the repository root. Simulation is the default. It requires no Retell credentials and can use a dedicated SQLite file or the benchmark's disposable database.

```powershell
uv sync --locked
uv run --locked python --version
```

## Start the local dashboard

Use a new filename if the demo database already exists. Each demo seed expects an empty migrated database.

```powershell
$env:DATABASE_URL = 'sqlite:///dashboard-demo.sqlite3'
uv run --locked alembic upgrade head
uv run --locked alembic check
uv run --locked python -m scripts.seed_dashboard
uv run --locked uvicorn app.main:app --host 127.0.0.1 --no-access-log
```

Open [127.0.0.1:8000](http://127.0.0.1:8000/) for Overview, Campaigns, Contacts, Call History, Call Detail, and Review Queue. The seed creates a small synthetic dashboard sample. Keep the application on loopback for this demo.

## Run tests and simulations

```powershell
New-Item -ItemType Directory -Force private | Out-Null
uv run --locked pytest -q --junitxml=private/reproduction-tests.xml
uv run --locked python -m scripts.validate_campaign --pytest-junit private/reproduction-tests.xml --output private/reproduced-campaign.json
uv run --locked python -m scripts.validate_outbound --output private/reproduced-outbound.json
```

The campaign simulation uses the local mock provider and exercises a 200-contact population with 150 eligible contacts. The outbound benchmark exercises the real adapter code through an HTTP mock, including synthetic starts and completions. The scripts migrate temporary databases automatically. For campaign simulation inspection, pass `--database private/validation.sqlite3` with a new filename. The explicit output paths above preserve [recorded evidence](TEST_RESULTS.md).

## Environment and optional read-only verification

| Setting | When needed |
| --- | --- |
| `DATABASE_URL` | Optional database override. Defaults to `campaigns.sqlite3` in the project root. |
| `CALL_PROVIDER`, `LIVE_CALLS_ENABLED` | Keep `mock` and `false` for public reproduction. |
| `RETELL_API_KEY`, `RETELL_AGENT_ID`, `RETELL_TEST_CALL_ID` | Optional diagnostic for one existing agent and an ended browser call belonging to it. |
| `RETELL_WEBHOOK_API_KEY` | Signature verification on an authorized Retell webhook endpoint. |
| `RETELL_FROM_NUMBER`, `RETELL_TEST_NUMBER_ALLOWLIST`, `RETELL_MAX_ACTIVE` | Only for a separately authorized outbound test. The destination list is comma-separated and must have recorded consent. The slot cap is one to five. |

For the optional diagnostic, copy [the environment template](../.env.example) to `.env` if one does not exist, set the three read-only variables, and run:

```powershell
uv run --locked python -m scripts.check_retell_connection
```

The diagnostic reads existing records. The optional `--export-agent` writes a raw snapshot under the ignored `private/` directory and refuses to overwrite an existing export. Outbound operation additionally requires explicit authorization, a provisioned sender, a published approved agent, and signed webhook setup. The [workflow guide](WORKFLOW.md) explains those boundaries. The public reproduction commands do not enable them.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| uv cannot resolve the locked runtime | Verify Python 3.12 and uv are available, then run `uv sync --locked`. |
| Missing methods or database tables | Synchronize dependencies, verify that the application and Alembic use the same `DATABASE_URL`, and apply `alembic upgrade head`. |
| The dashboard has no data | Confirm the seed ran against the same file the server uses. |
| The demo refuses to seed | Choose a fresh migrated database filename. Existing rows are preserved by the seed guard. |
| Retell diagnostic rejects the result | Check local credentials, the agent association, and that the historical call has ended. Keep credentials and raw output private. |
| A benchmark would overwrite retained evidence | Provide a fresh path under `private/` with `--output`. |

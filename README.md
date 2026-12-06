# AI Calling Campaign Manager

This project is a modular monolith for consent-based outbound calling. Mortgage refinancing is the first campaign for the 99 Group Graduate Program AI Aptitude Assessment. The project supports read-only Retell diagnostics and local simulated campaign execution with SQLite.

## Local setup

Install Python 3.12 and uv. From the repository root, run:

```powershell
uv sync --locked
uv run --locked pytest -q
```

Tests use synthetic data, temporary SQLite databases, and HTTPX mock responses. They require no Retell account, credentials, or network calls.

## Local database

Run `uv run --locked alembic upgrade head` from the project root. By default this creates the ignored `campaigns.sqlite3` file. Set `DATABASE_URL` to use a separate database. Keep local databases private because they can contain phone numbers and consent history.

Run `uv run --locked alembic check` after applying migrations to check for supported schema differences between SQLAlchemy models and the database.

## Operator dashboard

Start the local dashboard after applying migrations:

```powershell
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked uvicorn app.main:app --host 127.0.0.1 --no-access-log
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/). The read-only pages are Overview (`/`), Campaigns (`/campaigns`), Contacts (`/contacts`), Call History (`/calls`), Call Detail (`/calls/{id}`), and Review Queue (`/reviews`). Keep the dashboard on loopback. It has no operator authentication.

For the demo, use an empty database and run these commands before starting the server from the same shell:

```powershell
$env:DATABASE_URL = 'sqlite:///dashboard-demo.sqlite3'
uv run --locked alembic upgrade head
uv run --locked python -m scripts.seed_dashboard
```

The seed creates two campaigns, ten synthetic contacts, seven completed mock attempts and two queued attempts. It includes synthetic review cases. Mock records have no provider connection, duration, latency, or cost telemetry. [Reporting definitions](docs/ARCHITECTURE.md#phase-6-operator-dashboard)

## Mock campaign

Use a fresh local SQLite database for the demo. After migration, seed five synthetic contacts and process their queued work:

```powershell
$env:DATABASE_URL = 'sqlite:///campaign-demo.sqlite3'
uv run --locked alembic upgrade head
uv run --locked python -m scripts.run_mock_campaign --seed-demo
uv run --locked python -m scripts.run_mock_campaign --campaign-id 1
```

Create the demo once per database. Later invocations use the campaign ID printed by the CLI. `--steps` controls the maximum number of worker ticks per invocation. The demo uses an all-day window for reproducibility. The default campaign window is 09:00–17:00 in the campaign timezone.

The enrollment command selects synthetic contacts in the local database with recorded outbound consent and no prior attempt for the selected mock campaign. Use an isolated database for each demo dataset. The CLI runs simulations only.

For an authenticated read, create a local `.env` from `.env.example` and set `RETELL_API_KEY`, `RETELL_AGENT_ID`, and `RETELL_TEST_CALL_ID`. Use an ended call from the configured agent. Process environment variables override the file.

```powershell
Copy-Item .env.example .env
uv run --locked python -m scripts.check_retell_connection
uv run --locked python -m scripts.check_retell_connection --export-agent
```

The first CLI command prints a filtered report. The second also writes a private, unmodified snapshot of the current agent and its referenced Retell LLM configuration. It uses `private/retell-agent.json` and refuses to overwrite a previous snapshot. The current configuration may differ from the version used for the historical call. Review the raw export for secrets, identifiers and private text before sharing any excerpts. Call data is excluded from the export.

Keep `CALL_PROVIDER=mock` and `LIVE_CALLS_ENABLED=false`. These settings reserve safe defaults for future campaign execution. The CLI explicitly uses Retell for its read-only diagnostic and accepts no dispatch instructions.

## Retell event receiver

Apply migrations and set `RETELL_WEBHOOK_API_KEY` to the Retell API key marked for webhook verification. Start the local receiver with:

```powershell
uv run --locked alembic upgrade head
uv run --locked uvicorn app.main:app --host 127.0.0.1
```

The endpoint is `POST /webhooks/retell`. It verifies Retell's signature against the raw request body. Events affect only existing Retell call attempts whose provider call ID and campaign agent match. The test suite supplies synthetic signed events and pre-linked attempts. Registering or exposing the receiver and linking live attempts require separate setup. [Retell signature verification](https://docs.retellai.com/features/secure-webhook)

Callback and lead results are persisted as review items. A callback requires a human-confirmed time before scheduling. A qualified lead still requires human review of the extracted follow-up permission before any outreach.

## Project layout

- `app/core` loads local configuration.
- `app/providers` defines the historical call interface and Retell adapter.
- `app/models.py` and `app/repositories.py` define persistence and outbound consent lookup.
- `migrations` versions the database schema.
- `campaigns/mortgage_refinancing` validates the campaign's extraction contract.
- `scripts` contains the Retell connectivity CLI.
- `tests` exercises configuration and provider reads with synthetic records.
- `docs` contains the architecture, experiment log, and roadmap.

[Architecture](docs/ARCHITECTURE.md) · [Experiment log](docs/EXPERIMENT_LOG.md) · [Roadmap](docs/ROADMAP.md)

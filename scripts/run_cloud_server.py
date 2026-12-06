"""Serve the full FastAPI app (dashboard + signed Retell webhooks) on Cloud Run with Neon/Postgres or SQLite."""

import os

import uvicorn
from alembic import command
from alembic.config import Config

from app.db.database import ROOT
from app.main import app


def maybe_run_migrations() -> None:
    if os.environ.get("AUTO_MIGRATE", "false").strip().lower() == "true":
        config = Config(str(ROOT / "alembic.ini"))
        command.upgrade(config, "head")


def main() -> None:
    maybe_run_migrations()
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8080")),
        access_log=False,
    )


if __name__ == "__main__":
    main()

import os
from contextlib import contextmanager
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy.orm import Session


ROOT = Path(__file__).resolve().parents[2]


def database_url() -> str | URL:
    configured = os.environ.get("DATABASE_URL", dotenv_values(ROOT / ".env").get("DATABASE_URL"))
    if configured:
        return configured
    return URL.create("sqlite", database=str(ROOT / "campaigns.sqlite3"))


def make_engine(url: str | URL | None = None, *, echo: bool = False) -> Engine:
    engine = create_engine(url if url is not None else database_url(), hide_parameters=True, echo=echo)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, record):
            cursor = connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
            finally:
                cursor.close()

    return engine


@contextmanager
def write_transaction(engine: Engine):
    if engine.dialect.name != "sqlite":
        raise ValueError("This transaction requires SQLite.")
    with Session(engine) as session, session.begin():
        session.execute(text("BEGIN IMMEDIATE"))
        yield session

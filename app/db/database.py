import os
from contextlib import contextmanager
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy.orm import Session


ROOT = Path(__file__).resolve().parents[2]
PG_DISPATCH_LOCK_ID = 7301001


def normalize_database_url(raw: str) -> str:
    url = raw.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def database_url() -> str | URL:
    configured = os.environ.get("DATABASE_URL", dotenv_values(ROOT / ".env").get("DATABASE_URL"))
    if configured and configured.strip():
        return normalize_database_url(configured)
    return URL.create("sqlite", database=str(ROOT / "campaigns.sqlite3"))


def make_engine(url: str | URL | None = None, *, echo: bool = False) -> Engine:
    target = normalize_database_url(url) if isinstance(url, str) else (url if url is not None else database_url())
    is_postgres = (
        isinstance(target, str) and target.startswith("postgresql")
        or isinstance(target, URL) and target.drivername.startswith("postgresql")
    )
    kwargs: dict = {"hide_parameters": True, "echo": echo}
    if is_postgres:
        kwargs.update(pool_pre_ping=True, pool_recycle=300)
    engine = create_engine(target, **kwargs)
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
    dialect = engine.dialect.name
    if dialect not in ("sqlite", "postgresql"):
        raise ValueError(f"Unsupported database dialect for write transactions: {dialect}")
    with Session(engine) as session, session.begin():
        if dialect == "sqlite":
            session.execute(text("BEGIN IMMEDIATE"))
        else:
            session.execute(
                text("SELECT pg_advisory_xact_lock(:lock_id)"),
                {"lock_id": PG_DISPATCH_LOCK_ID},
            )
        yield session

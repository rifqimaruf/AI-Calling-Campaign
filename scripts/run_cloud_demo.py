"""Serve a public-safe dashboard backed by a fresh synthetic database per process."""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import URL

from app.db.database import ROOT, make_engine
from app.web.dashboard import router
from scripts.seed_dashboard import seed


@asynccontextmanager
async def lifespan(application: FastAPI):
    with TemporaryDirectory(prefix="calling-dashboard-") as directory:
        url = URL.create("sqlite", database=str(Path(directory) / "demo.sqlite3"))
        config = Config(str(ROOT / "alembic.ini"))
        config.attributes["database_url"] = url
        command.upgrade(config, "head")
        engine = make_engine(url)
        try:
            seed(engine)
            application.state.engine = engine
            yield
        finally:
            engine.dispose()


# Mount only the existing read-only dashboard routes and styles.
app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "app" / "web" / "static"), name="static")
app.include_router(router)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")), access_log=False)

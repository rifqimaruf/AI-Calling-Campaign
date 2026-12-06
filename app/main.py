import json
import os
from contextlib import asynccontextmanager
from time import time_ns

from dotenv import dotenv_values
from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy.engine import Engine
from starlette.concurrency import run_in_threadpool

from app.db.database import ROOT, make_engine
from app.web.dashboard import router as dashboard_router
from app.providers.retell_webhook import valid_signature
from app.orchestration.webhooks import process_retell_event


def create_app(engine: Engine | None = None, webhook_key: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.engine = engine if engine is not None else make_engine()
        application.state.webhook_key = webhook_key if webhook_key is not None else os.environ.get(
            "RETELL_WEBHOOK_API_KEY", dotenv_values(ROOT / ".env").get("RETELL_WEBHOOK_API_KEY")
        )
        try:
            yield
        finally:
            if engine is None:
                application.state.engine.dispose()

    application = FastAPI(lifespan=lifespan)
    application.mount("/static", StaticFiles(directory=ROOT / "app" / "web" / "static"), name="static")
    application.include_router(dashboard_router)

    @application.post("/webhooks/retell", status_code=204)
    async def retell_webhook(request: Request) -> Response:
        key = request.app.state.webhook_key
        if not key:
            return Response(status_code=503)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 2 * 1024 * 1024:
                return Response(status_code=413)
            body.extend(chunk)
        now_ms = time_ns() // 1_000_000
        signature = request.headers.get("x-retell-signature", "")
        if not valid_signature(bytes(body), signature, key, now_ms):
            return Response(status_code=401)
        try:
            payload = json.loads(body)
        except (ValueError, RecursionError):
            return Response(status_code=400)
        if not isinstance(payload, dict) or not isinstance(payload.get("event"), str):
            return Response(status_code=400)
        event = payload["event"]
        if event not in {"call_started", "call_ended", "call_analyzed"}:
            return Response(status_code=204)
        call = payload.get("call")
        if not isinstance(call, dict) or not isinstance(call.get("call_id"), str) or not call["call_id"]:
            return Response(status_code=400)
        await run_in_threadpool(
            process_retell_event, request.app.state.engine, event, call, at=now_ms // 1000,
        )
        return Response(status_code=204)

    return application


app = create_app()

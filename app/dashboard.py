import re
from time import time

from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import ROOT
from app.reporting import display_label, load_report


router = APIRouter()
templates = Jinja2Templates(directory=ROOT / "app" / "templates")
templates.env.filters["label"] = display_label


def render(request: Request, page: str, *, call_id: int | None = None):
    try:
        with Session(request.app.state.engine) as session:
            if session.bind.dialect.name == "sqlite":
                session.execute(text("BEGIN"))
            report = load_report(session, at=int(time()))
    except SQLAlchemyError:
        return templates.TemplateResponse(request, "message.html", {
            "page": page, "title": "Reporting unavailable",
            "message": "Check the database connection and apply the latest migrations.",
        }, status_code=503)

    context = {"page": page, **report}
    if page == "contacts":
        query = request.query_params.get("q", "").strip().upper()
        context["query"] = query if re.fullmatch(r"(?:C-?)?[0-9]{1,8}", query) else ""
        context["invalid_query"] = bool(query and not context["query"])
        status = request.query_params.get("status", "")
        context["status"] = status if status in {"eligible", "ineligible", "opted-out", "callback"} else ""
        rows = report["contacts"]
        if query:
            digits = context["query"].removeprefix("C").removeprefix("-")
            rows = [
                item for item in rows
                if digits and (digits in item["label"] or digits == str(item["id"]))
            ]
        predicates = {
            "eligible": lambda item: item["eligible"],
            "ineligible": lambda item: not item["eligible"],
            "opted-out": lambda item: item["suppressed"],
            "callback": lambda item: item["callback"],
        }
        if context["status"]:
            rows = [item for item in rows if predicates[context["status"]](item)]
        context["contacts"] = rows
    if page == "history":
        mode = request.query_params.get("mode", "")
        context["mode"] = mode if mode in {"simulation", "provider"} else ""
        if context["mode"]:
            context["calls"] = [
                row for row in report["calls"] if row["simulated"] == (mode == "simulation")
            ]
    if call_id is not None:
        call = next((item for item in report["calls"] if item["id"] == call_id), None)
        if call is None:
            return templates.TemplateResponse(request, "message.html", {
                "page": "history", "title": "Call not found", "message": "Return to call history.",
            }, status_code=404)
        context.update(call=call, page="history")
    return templates.TemplateResponse(
        request, f"{page}.html", context, headers={"Cache-Control": "no-store"},
    )


@router.get("/", include_in_schema=False)
def overview(request: Request):
    return render(request, "overview")


@router.get("/campaigns", include_in_schema=False)
def campaigns(request: Request):
    return render(request, "campaigns")


@router.get("/contacts", include_in_schema=False)
def contacts(request: Request):
    return render(request, "contacts")


@router.get("/calls", include_in_schema=False)
def history(request: Request):
    return render(request, "history")


@router.get("/calls/{call_id}", include_in_schema=False)
def call_detail(request: Request, call_id: int):
    return render(request, "detail", call_id=call_id)


@router.get("/reviews", include_in_schema=False)
def reviews(request: Request):
    return render(request, "reviews")

import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError


class MortgageExtraction(BaseModel):
    conversation_consent: Literal["granted", "denied", "deferred", "unknown"]
    has_active_kpr: Literal["yes", "no", "unknown"]
    mortgage_duration_months: Annotated[int, Field(ge=-1)]
    primary_concern: Literal[
        "high_interest_rate", "high_monthly_installment", "financial_difficulty",
        "loan_tenure", "service_dissatisfaction", "none", "other", "unknown",
    ]
    refinancing_interest: Literal[
        "interested", "undecided", "not_interested", "not_applicable", "unknown",
    ]
    follow_up_consent: Literal["granted", "denied", "unknown"]
    callback_requested: bool
    opt_out_requested: bool
    callback_preferred_time: str


def callback_time_hint(analysis: object) -> str | None:
    custom = analysis.get("custom_analysis_data") if isinstance(analysis, dict) else None
    value = custom.get("callback_preferred_time") if isinstance(custom, dict) else None
    if not isinstance(value, str) or len(value) > 120:
        return None
    times = list(re.finditer(r"(?<![\w:])(?:[01][0-9]|2[0-3]):[0-5][0-9](?![\w:])", value))
    if len(times) != 1 or re.match(r"\s*[ap]\.?m\b", value[times[0].end():], re.IGNORECASE):
        return None
    return times[0].group()


def summarize_analysis(analysis: object) -> dict[str, object]:
    analysis = analysis if isinstance(analysis, dict) else {}
    custom = analysis.get("custom_analysis_data")
    custom = custom if isinstance(custom, dict) else {}
    extraction = {}
    missing = []
    invalid = []

    for name, field in MortgageExtraction.model_fields.items():
        if name not in custom:
            missing.append(name)
            continue
        try:
            value = TypeAdapter(field.rebuild_annotation()).validate_python(custom[name], strict=True)
        except ValidationError:
            invalid.append(name)
            continue
        if name == "callback_preferred_time":
            value = "provided" if value.strip().lower() not in ("", "unknown") else "unknown"
        extraction[name] = value

    successful = analysis.get("call_successful")
    sentiment = analysis.get("user_sentiment")
    return {
        "call_successful": successful if type(successful) is bool else None,
        "user_sentiment": sentiment if sentiment in ("Positive", "Negative", "Neutral", "Unknown") else None,
        "extraction": extraction,
        "missing_fields": missing,
        "invalid_fields": invalid,
    }

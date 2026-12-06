from math import isfinite

from app.db.models import CallAttempt


def nonnegative(value: object) -> int | float | None:
    if type(value) in (int, float) and 0 <= value <= 10**15 and isfinite(value):
        return value
    return None


def record_telemetry(attempt: CallAttempt, event: str, call: dict, at: int) -> None:
    status = call.get("call_status")
    terminal = ("ended", "error", "not_connected")
    if status in ("registered", "ongoing", *terminal):
        if attempt.provider_status not in terminal and (
            attempt.provider_status != "ongoing" or status != "registered"
        ):
            attempt.provider_status = status

    if event == "call_started":
        if attempt.connected_at is None:
            start = call.get("start_timestamp")
            attempt.connected_at = (
                start // 1000 if type(start) is int and 0 < start <= (at + 300) * 1000 else at
            )
        return
    if attempt.provider_status == "ended" and status != "ended":
        return
    duration = call.get("duration_ms")
    if type(duration) is int and nonnegative(duration) is not None:
        attempt.duration_ms = duration
    latency = call.get("latency")
    e2e = latency.get("e2e") if isinstance(latency, dict) else None
    samples = e2e.get("values") if isinstance(e2e, dict) else None
    if isinstance(samples, list) and samples:
        values = [nonnegative(value) for value in samples]
        if all(value is not None for value in values):
            attempt.latency_ms = sum(values) / len(values)
    cost = call.get("call_cost")
    combined = nonnegative(cost.get("combined_cost")) if isinstance(cost, dict) else None
    if combined is not None:
        attempt.provider_cost = combined

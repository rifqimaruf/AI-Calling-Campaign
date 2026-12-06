from enum import StrEnum


class MockOutcome(StrEnum):
    FINISHED = "finished"
    TRANSIENT_FAILURE = "transient_failure"
    RATE_LIMITED = "rate_limited"
    PERMANENT_FAILURE = "permanent_failure"
    AMBIGUOUS = "ambiguous"


class MockVoiceProvider:
    """Local, repeatable simulation with no network or external side effects."""

    def simulate(self, attempt_id: int) -> tuple[MockOutcome, str | None]:
        return MockOutcome.FINISHED, f"mock-{attempt_id}"

    def analysis_for(self, attempt_id: int) -> dict | None:
        return None

from dataclasses import dataclass, field
from typing import Protocol


class ProviderReadError(Exception):
    """A provider read failure with a message safe for CLI output."""


@dataclass(frozen=True)
class CallRecord:
    agent_id: str = field(repr=False)
    ended: bool
    analysis: object = field(repr=False)
    channel: str | None


class VoiceProviderReader(Protocol):
    def get_call(self, call_id: str) -> CallRecord: ...

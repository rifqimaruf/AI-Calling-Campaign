import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx
from dotenv import dotenv_values

from app.providers.base import ProviderReadError
from app.providers.retell import RetellReader


PHONE = re.compile(r"\+[1-9][0-9]{1,14}")
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,120}")
RETELL_STATES = ("registered", "ongoing", "ended", "error", "not_connected")
API_ROOT = "https://api.retellai.com"


@dataclass(frozen=True)
class OutboundSettings:
    api_key: str = field(repr=False)
    webhook_key: str = field(repr=False)
    sender: str = field(repr=False)
    agent_id: str
    test_numbers: frozenset[str] = field(repr=False)
    enabled: bool = False
    max_active: int = 5

    def __post_init__(self) -> None:
        if self.enabled is not True:
            raise ValueError("Retell outbound dispatch is disabled.")
        for key in (self.api_key, self.webhook_key):
            if not key or not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
                raise ValueError("A valid Retell API key and webhook key are required.")
        if not PHONE.fullmatch(self.sender) or not IDENTIFIER.fullmatch(self.agent_id):
            raise ValueError("Configure a valid outbound sender and Retell agent ID.")
        if not self.test_numbers or any(not PHONE.fullmatch(number) for number in self.test_numbers):
            raise ValueError("Configure a non-empty E.164 test-number allowlist.")
        if self.sender in self.test_numbers:
            raise ValueError("The sender must be separate from allowlisted destinations.")
        if type(self.max_active) is not int or not 1 <= self.max_active <= 5:
            raise ValueError("Retell maximum active calls must be between 1 and 5.")

    @classmethod
    def load(cls, path: Path, *, authorized: bool = False) -> "OutboundSettings":
        local = dotenv_values(path, interpolate=False)

        def setting(name: str) -> str:
            return (os.environ.get(name, local.get(name)) or "").strip()

        enabled = (
            authorized is True and setting("CALL_PROVIDER") == "retell"
            and setting("LIVE_CALLS_ENABLED").lower() == "true"
        )
        if not enabled:
            raise ValueError("Retell outbound dispatch is disabled or lacks explicit authorization.")
        try:
            max_active = int(setting("RETELL_MAX_ACTIVE") or "5")
        except ValueError:
            raise ValueError("Retell maximum active calls must be an integer.") from None
        return cls(
            api_key=setting("RETELL_API_KEY"), webhook_key=setting("RETELL_WEBHOOK_API_KEY"),
            sender=setting("RETELL_FROM_NUMBER"), agent_id=setting("RETELL_AGENT_ID"),
            test_numbers=frozenset(number.strip() for number in setting("RETELL_TEST_NUMBER_ALLOWLIST").split(",")),
            enabled=enabled, max_active=max_active,
        )


@dataclass(frozen=True)
class CreateResult:
    call: dict | None = field(default=None, repr=False)
    state: str = "ambiguous"
    retry_delay: int | None = None


def _retry_delay(header: str | None) -> int | None:
    if not header:
        return 120
    if re.fullmatch(r"[0-9]{1,8}", header):
        seconds = int(header)
    else:
        try:
            retry_at = parsedate_to_datetime(header)
            seconds = int((retry_at - datetime.now(timezone.utc)).total_seconds()) + 1
        except (TypeError, ValueError, OverflowError):
            return None
    return max(120, seconds) if seconds <= 86400 else None


def matches_outbound_call(call: object, agent_id: str | None) -> bool:
    return (
        isinstance(agent_id, str) and bool(IDENTIFIER.fullmatch(agent_id))
        and isinstance(call, dict) and call.get("agent_id") == agent_id
        and call.get("call_type") == "phone_call" and call.get("direction") == "outbound"
        and call.get("call_status") in RETELL_STATES and isinstance(call.get("call_id"), str)
        and IDENTIFIER.fullmatch(call["call_id"]) is not None
    )


class RetellOutboundProvider:
    def __init__(self, settings: OutboundSettings, client: httpx.Client) -> None:
        self.settings = settings
        self._client = client

    def create_call(self, to_number: str, *, dispatch_id: str, attempt_id: int) -> CreateResult:
        settings = self.settings
        if (
            not settings.enabled or to_number not in settings.test_numbers
            or not re.fullmatch(r"[a-f0-9]{32}", dispatch_id)
            or type(attempt_id) is not int or attempt_id < 1
        ):
            return CreateResult(state="failed")
        try:
            response = self._client.post(
                f"{API_ROOT}/v2/create-phone-call",
                headers={"Authorization": f"Bearer {settings.api_key}"},
                json={
                    "from_number": settings.sender, "to_number": to_number,
                    "override_agent_id": settings.agent_id, "override_agent_version": "latest_published",
                    "idempotency_key": dispatch_id,
                    "metadata": {"dispatch_id": dispatch_id, "attempt_id": str(attempt_id)},
                    "honor_internal_dnc": True,
                },
                timeout=15.0, follow_redirects=False,
            )
        except httpx.RequestError:
            return CreateResult()

        if response.status_code == 429:
            return CreateResult(state="failed", retry_delay=_retry_delay(response.headers.get("Retry-After")))
        if response.status_code in (400, 401, 403, 404, 422):
            return CreateResult(state="failed")
        if response.status_code != 201:
            return CreateResult()
        try:
            call = response.json()
        except ValueError:
            return CreateResult()
        if (
            not matches_outbound_call(call, settings.agent_id)
            or call.get("to_number") != to_number or call.get("from_number") != settings.sender
        ):
            return CreateResult()
        metadata = call.get("metadata")
        if metadata is not None and (
            not isinstance(metadata, dict)
            or metadata.get("dispatch_id", dispatch_id) != dispatch_id
            or metadata.get("attempt_id", str(attempt_id)) != str(attempt_id)
        ):
            return CreateResult()
        return CreateResult(call=call, state="accepted")


class RetellRecovery(RetellReader):
    """Read existing call state or locate an accepted dispatch by its metadata."""

    def lookup_dispatch(self, agent_id: str, dispatch_id: str, call_id: str | None) -> dict | None:
        if call_id:
            return self._get("call", "v2/get-call", call_id)
        try:
            response = self._client.post(
                f"{API_ROOT}/v3/list-calls",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={"filter_criteria": {
                    "agent": [{"agent_id": agent_id}],
                    "metadata": [{"key": "dispatch_id", "type": "string", "value": dispatch_id}],
                }, "limit": 2},
                timeout=15.0, follow_redirects=False,
            )
            payload = response.json() if response.status_code == 200 else None
        except (httpx.RequestError, ValueError):
            raise ProviderReadError("Retell dispatch lookup failed.") from None
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise ProviderReadError("Retell dispatch lookup returned an unexpected response.")
        items = payload["items"]
        return items[0] if len(items) == 1 and payload.get("has_more") is False else None

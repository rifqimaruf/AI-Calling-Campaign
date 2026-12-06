import re
from typing import Any

import httpx

from app.providers.base import CallRecord, ProviderReadError


class RetellReader:
    def __init__(self, api_key: str, client: httpx.Client) -> None:
        if not api_key.isascii() or not api_key.isprintable() or any(c.isspace() for c in api_key):
            raise ProviderReadError("Invalid Retell API key format.")
        self._api_key = api_key
        self._client = client

    def _get(
        self, resource: str, endpoint: str, identifier: str, version: int | None = None
    ) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", identifier):
            raise ProviderReadError(f"Invalid {resource} identifier format.")
        try:
            response = self._client.get(
                f"https://api.retellai.com/{endpoint}/{identifier}",
                headers={"Authorization": f"Bearer {self._api_key}", "Accept": "application/json"},
                params={"version": version} if version is not None else None,
                follow_redirects=False,
            )
        except httpx.RequestError:
            raise ProviderReadError(f"Retell {resource} request failed at the network layer.") from None
        if response.status_code != 200:
            raise ProviderReadError(f"Retell {resource} request returned HTTP {response.status_code}.")
        try:
            payload = response.json()
        except ValueError:
            raise ProviderReadError(f"Retell {resource} response contained invalid JSON.") from None
        return payload if isinstance(payload, dict) else self._invalid_response(resource)

    @staticmethod
    def _invalid_response(resource: str) -> Any:
        raise ProviderReadError(f"Unexpected Retell {resource} response shape or identity.")

    def get_agent(self, agent_id: str) -> dict[str, Any]:
        agent = self._get("agent", "get-agent", agent_id)
        if agent.get("agent_id") != agent_id:
            self._invalid_response("agent")
        return agent

    def get_single_prompt_engine(self, agent: dict[str, Any]) -> dict[str, Any]:
        engine = agent.get("response_engine")
        if not isinstance(engine, dict) or engine.get("type") != "retell-llm":
            raise ProviderReadError("Agent does not reference a Retell LLM response engine.")
        llm_id, version = engine.get("llm_id"), engine.get("version")
        if not isinstance(llm_id, str) or type(version) not in (int, type(None)):
            self._invalid_response("response engine reference")
        payload = self._get("response engine", "get-retell-llm", llm_id, version)
        if payload.get("llm_id") != llm_id or (
            version is not None and payload.get("version") != version
        ):
            self._invalid_response("response engine")
        return payload

    def get_call(self, call_id: str) -> CallRecord:
        call = self._get("call", "v2/get-call", call_id)
        agent_id = call.get("agent_id")
        if call.get("call_id") != call_id or not isinstance(agent_id, str):
            self._invalid_response("call")
        channel = {"web_call": "web", "phone_call": "telephone"}.get(str(call.get("call_type")))
        return CallRecord(agent_id, call.get("call_status") == "ended", call.get("call_analysis"), channel)

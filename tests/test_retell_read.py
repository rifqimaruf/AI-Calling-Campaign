import httpx
import pytest

from app.config import RetellReadSettings
from app.providers.base import ProviderReadError
from app.providers.retell import RetellReader
from scripts import check_retell_connection as cli


SETTINGS = RetellReadSettings("synthetic-key", "agent_test", "call_test")
EXTRACTION = {
    "conversation_consent": "granted",
    "has_active_kpr": "yes",
    "mortgage_duration_months": -1,
    "primary_concern": "loan_tenure",
    "refinancing_interest": "interested",
    "follow_up_consent": "granted",
    "callback_requested": False,
    "opt_out_requested": False,
    "callback_preferred_time": "private free text",
}


def test_cli_reads_existing_records_and_exports_only_configuration(tmp_path, monkeypatch, capsys):
    requests = []
    agent = {
        "agent_id": "agent_test", "version": 5,
        "response_engine": {"type": "retell-llm", "llm_id": "llm_test", "version": 0},
    }

    def handler(request):
        assert request.method == "GET"
        assert request.url.host == "api.retellai.com"
        assert request.headers["Authorization"] == "Bearer synthetic-key"
        requests.append(str(request.url.raw_path.decode()))
        if request.url.path == "/get-agent/agent_test":
            return httpx.Response(200, json=agent)
        if request.url.path == "/get-retell-llm/llm_test":
            return httpx.Response(200, json={"llm_id": "llm_test", "version": 0, "general_prompt": "synthetic prompt"})
        assert request.url.path == "/v2/get-call/call_test"
        return httpx.Response(200, json={
            "call_id": "call_test", "agent_id": "agent_test", "call_status": "ended",
            "call_type": "web_call", "transcript": "private transcript", "access_token": "private token",
            "call_analysis": {"call_summary": "private summary", "call_successful": True,
                              "custom_analysis_data": {**EXTRACTION, "name": "private name"}},
        })

    import json
    import sys

    client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(cli.httpx, "Client", lambda **kwargs: client)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["check_retell_connection", "--export-agent"])
    for name, value in zip(("RETELL_API_KEY", "RETELL_AGENT_ID", "RETELL_TEST_CALL_ID"),
                           (SETTINGS.api_key, SETTINGS.agent_id, SETTINGS.call_id)):
        monkeypatch.setenv(name, value)
    assert cli.main() == 0
    assert requests == ["/get-agent/agent_test", "/v2/get-call/call_test", "/get-retell-llm/llm_test?version=0"]
    output = capsys.readouterr().out
    assert all(value not in output for value in ("private", "synthetic-key", "agent_test", "call_test"))
    report = json.loads(output)["historical_call"]
    assert report["channel"] == "web"
    assert report["extraction"] == {**EXTRACTION, "callback_preferred_time": "provided"}
    assert report["missing_fields"] == report["invalid_fields"] == []
    export = json.loads((tmp_path / "private" / "retell-agent.json").read_text(encoding="utf-8"))
    assert export["agent"] == agent
    assert export["response_engine"]["general_prompt"] == "synthetic prompt"
    assert set(export) == {"agent", "response_engine"}


@pytest.mark.parametrize(("agent_id", "status", "analysis", "error"), [
    ("agent_other", "ended", None, "different agent"),
    ("agent_test", "ongoing", None, "status ended"),
    ("agent_test", "ended", None, None),
    ("agent_test", "ended", {"custom_analysis_data": {
        "callback_requested": "false", "mortgage_duration_months": True, "opt_out_requested": True
    }}, None),
])
def test_call_eligibility_and_partial_analysis(agent_id, status, analysis, error):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
        "call_id": "call_test", "agent_id": agent_id, "call_status": status, "call_analysis": analysis,
    }))
    with httpx.Client(transport=transport) as client:
        provider = RetellReader(SETTINGS.api_key, client)
        if error:
            with pytest.raises(ProviderReadError, match=error):
                cli.inspect_call(provider, SETTINGS)
        else:
            report = cli.inspect_call(provider, SETTINGS)
            if analysis is None:
                assert set(report["missing_fields"]) == set(EXTRACTION)
                assert report["extraction"] == {}
            else:
                assert set(report["invalid_fields"]) == {"callback_requested", "mortgage_duration_months"}
                assert report["extraction"] == {"opt_out_requested": True}


@pytest.mark.parametrize(("status", "body", "expected"), [
    (401, "secret response text", "HTTP 401"),
    (429, "secret response text", "HTTP 429"),
    (302, "secret response text", "HTTP 302"),
    (200, "secret response text", "invalid JSON"),
    (200, "[]", "unexpected"),
])
def test_errors_omit_provider_bodies(status, body, expected):
    transport = httpx.MockTransport(lambda request: httpx.Response(
        status, text=body, headers={"Location": "https://example.invalid/"},
    ))
    with httpx.Client(transport=transport, follow_redirects=True) as client:
        with pytest.raises(ProviderReadError) as failure:
            RetellReader(SETTINGS.api_key, client).get_agent("agent_test")
    assert expected in str(failure.value).lower() or expected in str(failure.value)
    assert body not in str(failure.value)


def test_invalid_id_cannot_change_endpoint():
    def unexpected_request(request):
        pytest.fail("Invalid identifiers must fail before sending HTTP")
    with httpx.Client(transport=httpx.MockTransport(unexpected_request)) as client:
        with pytest.raises(ProviderReadError, match="identifier"):
            RetellReader(SETTINGS.api_key, client).get_agent("../create-phone-call")


def test_settings_prefer_environment_and_list_missing_names(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("RETELL_API_KEY=file-key\nRETELL_AGENT_ID=agent_test\n", encoding="utf-8")
    monkeypatch.setenv("RETELL_API_KEY", "override-key")
    monkeypatch.delenv("RETELL_AGENT_ID", raising=False)
    monkeypatch.delenv("RETELL_TEST_CALL_ID", raising=False)
    with pytest.raises(ValueError, match="RETELL_TEST_CALL_ID"):
        RetellReadSettings.load(env_file)
    monkeypatch.setenv("RETELL_TEST_CALL_ID", "call_test")
    settings = RetellReadSettings.load(env_file)
    assert settings.api_key == "override-key"
    assert settings.agent_id == "agent_test"
    assert "override-key" not in repr(settings)

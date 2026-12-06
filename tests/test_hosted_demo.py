import json

import pytest
from fastapi.testclient import TestClient

from scripts.build_assessment_site import build_site
from scripts.run_cloud_demo import app


REPOSITORY = "https://github.com/example/calling-demo"
DEMO = "https://calling-demo-fixture-123.asia-southeast2.run.app"


def test_cloud_demo_uses_fresh_synthetic_data_and_only_dashboard_routes(tmp_path, monkeypatch):
    unrelated_database = tmp_path / "local.sqlite3"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{unrelated_database.as_posix()}")
    monkeypatch.setenv("RETELL_WEBHOOK_API_KEY", "synthetic-key")
    monkeypatch.setenv("CALL_PROVIDER", "retell")
    monkeypatch.setenv("LIVE_CALLS_ENABLED", "true")

    with TestClient(app) as client:
        for route in ("/", "/campaigns", "/contacts", "/calls", "/calls/1", "/reviews"):
            response = client.get(route)
            assert response.status_code == 200
            assert "Simulation mode" in response.text
        assert client.get("/static/dashboard.css").status_code == 200
        assert client.post("/webhooks/retell", json={"event": "call_started"}).status_code == 404
        assert client.get("/openapi.json").status_code == 404
    assert not unrelated_database.exists()


def test_pages_build_publishes_only_synthetic_assets_and_optional_demo_link(tmp_path):
    destination = tmp_path / "pages"
    build_site(destination, REPOSITORY)
    html = (destination / "index.html").read_text(encoding="utf-8")
    assert "See dashboard preview" in html
    assert "Open dashboard demo" not in html
    assert {path.name for path in destination.iterdir()} == {
        "index.html", "styles.css", "dashboard.png", "benchmark.json",
    }

    build_site(destination, REPOSITORY, DEMO)
    html = (destination / "index.html").read_text(encoding="utf-8")
    assert f'href="{DEMO}"' in html and "Open dashboard demo" in html
    assert f"{REPOSITORY}/blob/HEAD/docs/TEST_RESULTS.md" in html
    benchmark = json.loads((destination / "benchmark.json").read_text(encoding="utf-8"))
    assert benchmark["real_phone_calls"] == 0

    with pytest.raises(ValueError, match="HTTPS URL"):
        build_site(destination, REPOSITORY, "https://demo.run.app.example.invalid/")

    (destination / "unrelated.txt").touch()
    with pytest.raises(ValueError, match="dedicated"):
        build_site(destination, REPOSITORY)

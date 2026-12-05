import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aiplatform.api import app, get_platform
from aiplatform.runner import Platform
from aiplatform.store import JobStore
from tests.fakes import fake_tools

APP_FILE = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"


@pytest.fixture
def client():
    tools, _ = fake_tools(fail={"email"})
    platform = Platform(tools=tools, store=JobStore())
    app.dependency_overrides[get_platform] = lambda: platform
    yield TestClient(app)
    app.dependency_overrides.clear()
    platform.shutdown()


def test_health_and_tools(client):
    assert client.get("/health").json()["status"] == "ok"
    tools = {t["key"]: t for t in client.get("/tools").json()}
    assert list(tools) == ["blog", "linkedin", "email", "app", "launch-kit", "app-launch"]
    assert tools["launch-kit"]["kind"] == "workflow"
    assert "topic" in tools["blog"]["request_schema"]["properties"]


def test_run_waits_for_the_result(client):
    job = client.post("/tools/blog/run", json={"topic": "Python virtual environments"}).json()
    assert job["state"] == "done" and job["summary"]["text_format"] == "markdown"
    assert client.get(f"/jobs/{job['id']}").json()["result"]["slug"]


def test_queued_job_can_be_polled_until_done(client):
    response = client.post("/jobs/launch-kit", json={"topic": "Python virtual environments"})
    assert response.status_code == 202
    job_id = response.json()["id"]
    for _ in range(50):
        job = client.get(f"/jobs/{job_id}").json()
        if job["state"] in {"done", "failed"}:
            break
        time.sleep(0.1)
    assert job["state"] == "done"
    assert job["summary"]["stats"]["Steps finished"] == "2/3"  # the email step failed
    history = client.get("/jobs").json()
    assert history[0]["id"] == job_id and history[0]["ready"] is False


def test_failed_tool_is_a_failed_job_not_a_crash(client):
    job = client.post("/tools/email/run", json={"purpose": "Ask for a meeting"}).json()
    assert job["state"] == "failed" and "all providers failed" in job["error"]
    assert client.get("/stats").json() == {"failed": 1}


def test_bad_requests(client):
    assert client.post("/jobs/video", json={}).status_code == 404
    response = client.post("/jobs/blog", json={"topic": "x"})
    assert response.status_code == 422 and response.json()["detail"][0]["loc"] == ["topic"]
    assert client.get("/jobs/nope").status_code == 404
    assert client.delete("/jobs/nope").status_code == 404


def test_delete_and_filter(client):
    first = client.post("/tools/blog/run", json={"topic": "First topic here"}).json()
    client.post("/tools/linkedin/run", json={"idea": "Something I learned"})
    assert [j["tool"] for j in client.get("/jobs?tool=blog").json()] == ["blog"]
    assert client.delete(f"/jobs/{first['id']}").status_code == 204
    assert [j["tool"] for j in client.get("/jobs").json()] == ["linkedin"]


def _ui(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("OLLAMA_MODEL", "fake")
    monkeypatch.setenv("LLM_PROVIDERS", "ollama")
    monkeypatch.setenv("AIPLATFORM_DB", str(tmp_path / "ui.db"))
    return AppTest.from_file(str(APP_FILE), default_timeout=60)


def test_ui_pages_render_without_errors(monkeypatch, tmp_path):
    at = _ui(monkeypatch, tmp_path).run()
    assert not at.exception
    assert [m.label for m in at.metric] == ["Jobs finished", "Ready to use", "Average score",
                                            "Running or queued"]
    for page in ("blog", "linkedin", "email", "app", "launch-kit", "app-launch", "history"):
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, page


def test_ui_open_button_goes_to_the_tool(monkeypatch, tmp_path):
    at = _ui(monkeypatch, tmp_path).run()
    next(b for b in at.button if b.key == "open-email").click().run()
    assert not at.exception and at.sidebar.radio[0].value == "email"
    assert at.title[0].value.endswith("AI Email Generator")


def test_ui_history_shows_finished_jobs_of_every_kind(monkeypatch, tmp_path):
    tools, _ = fake_tools()
    filled = Platform(tools=tools, store=JobStore(tmp_path / "ui.db"))
    filled.run_now("app", {"idea": "A habit tracker"})
    filled.run_now("launch-kit", {"topic": "Python virtual environments"})
    filled.run_now("blog", {"topic": "Python virtual environments"})
    job_ids = [j.id for j in filled.history()]
    filled.shutdown()

    at = _ui(monkeypatch, tmp_path).run()
    assert at.metric[0].value == "3"
    at.sidebar.radio[0].set_value("history").run()
    for job_id in job_ids:  # newest first: blog, launch kit, app
        at.radio[0].set_value(job_id).run()
        assert not at.exception, job_id
    assert any("App" in m.value or "Habit" in m.value for m in at.markdown)
    assert any(c.language == "python" for c in at.code)

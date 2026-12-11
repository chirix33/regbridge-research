"""Live analysis with a chosen model (``/api/v2/rg/live/*``) and the deployment entrypoint.

Network-free: the live model is replaced by the scripted test double; only the profile wiring is
checked against the evaluation settings.
"""

from __future__ import annotations

import importlib
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from app.rg import api as core_api
from app.rg_eval import llm as eval_llm
from app.rg_live import api as live_api
from app.rg_live import models
from fastapi.testclient import TestClient

from .conftest import PAIR, ScriptedModel

TEXT = "Methods\nParticipants were randomised by computer. Envelopes concealed allocation."


@pytest.fixture(autouse=True)
def live_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # Never read the developer's .env (it may hold a real key); start each test with no budget used.
    monkeypatch.setattr(eval_llm, "_DOTENV_LOADED", True)
    for key in ("RG_LIVE_MODELS", "RG_LIVE_DEFAULT_MODEL", "RG_LIVE_MAX_QUEUED"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(core_api, "_per_ip", {})
    monkeypatch.setattr(core_api, "_global", core_api.deque())


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client


def _enable(monkeypatch: pytest.MonkeyPatch, model: Any = None) -> None:
    monkeypatch.setenv("RG_API_LIVE_ENABLED", "true")
    monkeypatch.setenv("OLLAMA_API_KEY", "test-key")
    monkeypatch.setenv("RG_API_LIVE_RATE_PER_HOUR", "100")
    monkeypatch.setattr(live_api, "build_model", lambda profile: model or ScriptedModel())


def _wait(client: TestClient, job_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        job = client.get(f"/api/v2/rg/live/jobs/{job_id}").json()
        if job["status"] in ("completed", "failed"):
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_models_listed_but_unavailable_by_default(client: TestClient) -> None:
    body = client.get("/api/v2/rg/live/models").json()
    assert body["live_enabled"] is False
    assert body["default_model"] == "gpt-oss-120b"
    assert [m["id"] for m in body["models"]] == ["gpt-oss-120b", "beam", "deepseek-v4.1-flash"]
    assert not any(m["available"] for m in body["models"])
    assert body["limits"]["per_hour"] == 10


def test_models_available_with_key_and_can_be_restricted(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RG_API_LIVE_ENABLED", "true")
    monkeypatch.setenv("OLLAMA_API_KEY", "test-key")
    body = client.get("/api/v2/rg/live/models").json()
    assert all(m["available"] for m in body["models"])
    assert "test-key" not in str(body)
    monkeypatch.setenv("RG_LIVE_MODELS", "beam,deepseek-v4.1-flash")
    monkeypatch.setenv("RG_LIVE_DEFAULT_MODEL", "deepseek-v4.1-flash")
    body = client.get("/api/v2/rg/live/models").json()
    assert [m["id"] for m in body["models"]] == ["beam", "deepseek-v4.1-flash"]
    assert body["default_model"] == "deepseek-v4.1-flash"


def test_live_profiles_match_the_evaluation_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OLLAMA_API_KEY", "test-key")
    expected = {
        "gpt-oss-120b": "gpt-oss:120b-cloud",
        "beam": "beam:cloud",
        "deepseek-v4.1-flash": "deepseek-v4.1-flash:1017-cloud",
    }
    for model_id, provider_model in expected.items():
        settings = live_api.build_model(models.profile_for(model_id)).settings  # type: ignore[attr-defined]
        assert settings.mode == "live" and settings.profile == model_id
        assert settings.model == provider_model and settings.base_url == "https://ollama.com/v1"
        assert settings.temperature == 0.0 and settings.max_output_tokens == 16_000
        assert settings.json_mode == "prompt" and settings.reasoning_effort == "medium"


def test_live_off_unknown_model_and_missing_key(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = "/api/v2/rg/live/analyze"
    assert client.post(url, json={"pair_id": PAIR, "text": TEXT}).status_code == 503
    monkeypatch.setenv("RG_API_LIVE_ENABLED", "true")
    no_key = client.post(url, json={"pair_id": PAIR, "text": TEXT, "model": "beam"})
    assert no_key.status_code == 503
    monkeypatch.setenv("OLLAMA_API_KEY", "test-key")
    bad = client.post(url, json={"pair_id": PAIR, "text": TEXT, "model": "gpt-5.5"})
    assert bad.status_code == 422
    monkeypatch.setenv("RG_LIVE_MODELS", "beam")
    hidden = client.post(url, json={"pair_id": PAIR, "text": TEXT, "model": "gpt-oss-120b"})
    assert hidden.status_code == 422


def test_input_errors_come_back_before_queueing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable(monkeypatch)
    url = "/api/v2/rg/live/analyze"
    assert client.post(url, json={"pair_id": "nope", "text": TEXT}).status_code == 404
    assert client.post(url, json={"pair_id": PAIR, "doc_id": "missing-doc"}).status_code == 404
    both = client.post(url, json={"pair_id": PAIR, "text": TEXT, "doc_id": "toy-prot-0001"})
    assert both.status_code == 422
    huge = client.post(url, json={"pair_id": PAIR, "text": "x" * (core_api.MAX_TEXT_CHARS + 1)})
    assert huge.status_code == 413


def test_uploaded_text_runs_as_a_job(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _enable(monkeypatch)
    started = client.post(
        "/api/v2/rg/live/analyze", json={"pair_id": PAIR, "text": TEXT, "model": "beam"}
    )
    assert started.status_code == 202, started.text
    job = started.json()
    assert job["status"] in ("queued", "running", "completed") and job["model"] == "beam"
    assert "result" not in job
    done = _wait(client, job["job_id"])
    assert done["status"] == "completed", done
    result = done["result"]
    assert result["decisions"] and result["document"] is not None
    stored = client.get(f"/api/v2/rg/analyses/{done['analysis_id']}")
    assert stored.status_code == 200 and stored.json()["decisions"] == result["decisions"]


def test_corpus_document_runs_live_with_default_model(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable(monkeypatch)
    body = {"pair_id": PAIR, "doc_id": "toy-prot-0001"}
    started = client.post("/api/v2/rg/live/analyze", json=body)
    done = _wait(client, started.json()["job_id"])
    assert done["status"] == "completed" and done["model"] == "gpt-oss-120b"
    assert done["result"]["document"] is None  # corpus documents are served by /documents


class _Broken(ScriptedModel):
    async def complete(self, request: Any, output_type: type[Any]) -> Any:
        raise RuntimeError("provider said: <document text>")


def test_failed_run_is_a_failed_job_never_a_decision(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable(monkeypatch, _Broken())
    started = client.post("/api/v2/rg/live/analyze", json={"pair_id": PAIR, "text": TEXT})
    done = _wait(client, started.json()["job_id"])
    assert done["status"] == "failed" and done["result"] is None
    assert "document text" not in (done["error"] or "")
    assert client.get("/api/v2/rg/live/jobs/rgjob-unknown").status_code == 404


def test_rate_limit_is_shared_with_the_core_route(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable(monkeypatch)
    monkeypatch.setenv("RG_API_LIVE_RATE_PER_HOUR", "1")
    url = "/api/v2/rg/live/analyze"
    assert client.post(url, json={"pair_id": PAIR, "text": TEXT}).status_code == 202
    assert client.post(url, json={"pair_id": PAIR, "text": TEXT}).status_code == 429


def test_deploy_serves_web_app_and_api(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>shell</title>", encoding="utf-8")
    (dist / "assets" / "app-1234.js").write_text("console.log(1)", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("no", encoding="utf-8")
    monkeypatch.setenv("RG_FRONTEND_DIST", str(dist))
    import app.deploy as deploy

    deploy = importlib.reload(deploy)
    with TestClient(deploy.app) as web:
        assert web.get("/healthz").json() == {"status": "ok"}
        assert web.get("/api/v2/rg/pairs").status_code == 200
        assert web.get("/api/v2/rg/live/models").status_code == 200
        assert web.get("/api/v2/nope").status_code == 404
        assert "shell" in web.get("/").text
        assert "shell" in web.get("/analyze/some-route").text
        assert web.get("/assets/app-1234.js").text == "console.log(1)"
        assert web.get("/favicon.svg").text == "<svg/>"
        assert "shell" in web.get("/..%2Fsecret.txt").text


class _Slow(ScriptedModel):
    async def complete(self, request: Any, output_type: type[Any]) -> Any:
        import asyncio

        await asyncio.sleep(30)
        return await super().complete(request, output_type)


def test_running_job_can_be_cancelled(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _enable(monkeypatch, _Slow())
    started = client.post("/api/v2/rg/live/analyze", json={"pair_id": PAIR, "text": TEXT}).json()
    cancelled = client.post(f"/api/v2/rg/live/jobs/{started['job_id']}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    job = client.get(f"/api/v2/rg/live/jobs/{started['job_id']}").json()
    assert job["status"] == "cancelled" and job["result"] is None and job["error"]
    assert client.post("/api/v2/rg/live/jobs/rgjob-unknown/cancel").status_code == 404


def test_cancelling_a_finished_job_changes_nothing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable(monkeypatch)
    started = client.post("/api/v2/rg/live/analyze", json={"pair_id": PAIR, "text": TEXT}).json()
    assert _wait(client, started["job_id"])["status"] == "completed"
    again = client.post(f"/api/v2/rg/live/jobs/{started['job_id']}/cancel").json()
    assert again["status"] == "completed"

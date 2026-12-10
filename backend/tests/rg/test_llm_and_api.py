from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from app.rg.config import llm_settings
from app.rg.llm import (
    LiveChatModel,
    ModelCallError,
    ModelRequest,
    OfflineModel,
    TaggingOutput,
    load_prompt,
    model_from_env,
    prompt_digests,
)
from fastapi.testclient import TestClient

from .conftest import PAIR


def _request() -> ModelRequest:
    prompt = load_prompt("tagging.v1.md")
    return ModelRequest(
        stage="tagging", prompt=prompt, system="sys", payload={"sentences": [], "items": []}
    )


def _live(monkeypatch: pytest.MonkeyPatch, handler) -> LiveChatModel:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("RG_MODEL_PROFILE", "custom")
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.invalid/v1")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_RETRIES", "1")
    model = model_from_env(transport=httpx.MockTransport(handler))
    assert isinstance(model, LiveChatModel)
    return model


def _ok(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": "test-model-2026",
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 7},
        },
    )


def test_prompts_are_versioned_with_digests() -> None:
    prompt = load_prompt("semantic.v1.md")
    assert prompt.id == "rg-semantic" and prompt.version == "1.0.0" and len(prompt.digest) == 64
    assert set(prompt_digests()) == {
        "semantic.v1.md",
        "semantic.v2.md",
        "tagging.v1.md",
        "tagging.v2.md",
    }


def test_fixture_mode_is_default_and_needs_no_key() -> None:
    assert llm_settings().mode == "fixture"
    assert isinstance(model_from_env(), OfflineModel)


async def test_live_model_parses_structured_output_and_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        assert request.headers["Authorization"] == "Bearer test-key"
        return _ok('```json\n{"tags": [], "abstained": false, "abstain_reason": null}\n```')

    completion = await _live(monkeypatch, handler).complete(_request(), TaggingOutput)
    assert completion.output.tags == [] and completion.input_tokens == 120
    assert completion.model_name == "test-model-2026"
    # Default: the schema travels in the prompt (parity with Ollama Cloud), no response_format.
    assert "response_format" not in seen[0]
    system = seen[0]["messages"][0]["content"]  # type: ignore[index]
    assert '"additionalProperties":false' in system and "abstain_reason" in system


async def test_json_schema_mode_still_available(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return _ok('{"tags": [], "abstained": false, "abstain_reason": null}')

    monkeypatch.setenv("LLM_JSON_MODE", "json_schema")
    await _live(monkeypatch, handler).complete(_request(), TaggingOutput)
    schema = seen[0]["response_format"]["json_schema"]["schema"]  # type: ignore[index]
    assert schema["additionalProperties"] is False


async def test_live_model_retries_transient_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, json={"error": "busy"})
        return _ok('{"tags": [], "abstained": false, "abstain_reason": null}')

    monkeypatch.setattr("app.rg.llm.asyncio.sleep", _no_sleep)
    await _live(monkeypatch, handler).complete(_request(), TaggingOutput)
    assert calls["n"] == 2


async def _no_sleep(_: float) -> None:
    return None


@pytest.mark.parametrize(
    "response",
    [
        _ok("not json"),
        _ok('{"tags": [], "abstained": "maybe"}'),
        httpx.Response(400, json={"error": {"message": "secret detail test-key"}}),
    ],
)
async def test_live_model_failures_are_redacted_errors(
    monkeypatch: pytest.MonkeyPatch, response: httpx.Response
) -> None:
    model = _live(monkeypatch, lambda request: response)
    with pytest.raises(ModelCallError) as error:
        await model.complete(_request(), TaggingOutput)
    assert "test-key" not in str(error.value)


def test_live_mode_without_configuration_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODE", "live")
    with pytest.raises(ModelCallError):
        model_from_env()


@pytest.fixture
def client() -> TestClient:
    from app.main import create_app

    return TestClient(create_app())


def test_api_pairs_and_documents(client: TestClient) -> None:
    pairs = client.get("/api/v2/rg/pairs").json()
    spirit = next(p for p in pairs["pairs"] if p["pair_id"] == PAIR)
    assert spirit["available"] and spirit["n_items_new"] == 9
    assert "research prototype" in pairs["disclaimer"]
    detail = client.get(f"/api/v2/rg/pairs/{PAIR}").json()
    assert {e["effective_mode"] for e in detail["crosswalk"]} == {"advisory"}
    assert client.get("/api/v2/rg/pairs/nope").status_code == 404
    docs = client.get("/api/v2/rg/documents", params={"pair_id": PAIR}).json()["documents"]
    assert [d["doc_id"] for d in docs] == ["toy-prot-0001"]
    assert client.get("/api/v2/rg/documents/toy-prot-0001").json()["doc_type"] == "protocol"
    assert client.get("/api/v2/rg/documents/..%2F..%2Fsecret").status_code == 404


def test_api_analyze_store_and_fetch(client: TestClient) -> None:
    response = client.post("/api/v2/rg/analyze", json={"pair_id": PAIR, "doc_id": "toy-prot-0001"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["execution_status"] == "completed" and result["model_mode"] == "fixture"
    stored = client.get(f"/api/v2/rg/analyses/{result['analysis_id']}")
    assert stored.status_code == 200 and stored.json()["decisions"] == result["decisions"]
    assert client.get("/api/v2/rg/analyses/rga-../../x").status_code == 404


def test_api_analyze_text_and_validation(client: TestClient) -> None:
    text = "Methods\nParticipants were randomised by computer. Envelopes concealed allocation."
    ok = client.post("/api/v2/rg/analyze", json={"pair_id": PAIR, "text": text})
    assert ok.status_code == 200 and ok.json()["doc_id"].startswith("upload-")
    both = client.post(
        "/api/v2/rg/analyze", json={"pair_id": PAIR, "text": text, "doc_id": "toy-prot-0001"}
    )
    assert both.status_code == 422
    hostile = client.post(
        "/api/v2/rg/analyze",
        json={"pair_id": PAIR, "jats_xml": '<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>'},
    )
    assert hostile.status_code == 422


def test_api_live_mode_is_disabled_by_default(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("RG_MODEL_PROFILE", "custom")
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.invalid/v1")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "m")
    response = client.post("/api/v2/rg/analyze", json={"pair_id": PAIR, "doc_id": "toy-prot-0001"})
    assert response.status_code == 503


def test_api_comparison_reads_precomputed_runs(client: TestClient, tmp_path: Path) -> None:
    run = tmp_path / "results" / "run-001"
    run.mkdir(parents=True)
    (run / "manifest.json").write_text(json.dumps({"model": {"name": "m"}}), encoding="utf-8")
    lines = [
        {"doc_id": "toy-prot-0001", "system_id": "b-lc"},
        {"doc_id": "other", "system_id": "b-lc"},
    ]
    (run / "predictions.jsonl").write_text(
        "\n".join(json.dumps(x) for x in lines), encoding="utf-8"
    )
    payload = client.get("/api/v2/rg/comparison/toy-prot-0001").json()
    assert [s["system_id"] for s in payload["systems"]] == ["b-lc"]


def test_api_comparison_404_when_no_runs(client: TestClient) -> None:
    assert client.get("/api/v2/rg/comparison/toy-prot-0001").status_code == 404


@pytest.mark.parametrize(
    ("profile", "model", "host", "effort", "token_param"),
    [
        ("gpt-oss-120b", "gpt-oss:120b-cloud", "ollama.com", "medium", "max_tokens"),
        ("beam", "beam:cloud", "ollama.com", None, "max_tokens"),
    ],
)
async def test_model_profiles(
    monkeypatch: pytest.MonkeyPatch,
    profile: str,
    model: str,
    host: str,
    effort: str | None,
    token_param: str,
) -> None:
    seen: list[tuple[str, dict[str, object]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] in {"Bearer openai-key", "Bearer ollama-key"}
        seen.append((request.url.host, json.loads(request.content)))
        return _ok('{"tags": [], "abstained": false, "abstain_reason": null}')

    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("RG_MODEL_PROFILE", profile)
    monkeypatch.setenv("LLM_API_KEY", "openai-key")
    monkeypatch.setenv("OLLAMA_API_KEY", "ollama-key")
    live = model_from_env(transport=httpx.MockTransport(handler))
    await live.complete(_request(), TaggingOutput)
    url_host, body = seen[0]
    assert url_host == host and body["model"] == model and token_param in body
    assert body.get("reasoning_effort") == effort
    assert "temperature" not in body and "response_format" not in body
    public = live.config()
    assert public["profile"] == profile and public["json_mode"] == "prompt"
    assert "key" not in json.dumps(public).lower().replace("token", "")


def test_profile_without_key_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("RG_MODEL_PROFILE", "beam")
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    with pytest.raises(ModelCallError) as error:
        model_from_env()
    assert error.value.kind == "config"


def test_unknown_profile_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RG_MODEL_PROFILE", "gpt-4")
    with pytest.raises(ValueError):
        llm_settings()


async def test_prose_wrapped_json_is_extracted(monkeypatch: pytest.MonkeyPatch) -> None:
    reply = 'Here you go: {"tags": [], "abstained": false, "abstain_reason": null} Done.'
    completion = await _live(monkeypatch, lambda request: _ok(reply)).complete(
        _request(), TaggingOutput
    )
    assert completion.output.abstained is False


async def test_invalid_output_kind_and_optional_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    replies = iter(["{not json", '{"tags": [], "abstained": false, "abstain_reason": null}'])
    monkeypatch.setattr("app.rg.llm.asyncio.sleep", _no_sleep)
    with pytest.raises(ModelCallError) as error:
        await _live(monkeypatch, lambda request: _ok("no json at all")).complete(
            _request(), TaggingOutput
        )
    assert error.value.kind == "invalid_output"  # default: one re-ask, then failure
    assert error.value.invalid_output_retries == 1 and error.value.input_tokens == 240
    monkeypatch.setenv("LLM_INVALID_OUTPUT_RETRIES", "0")
    with pytest.raises(ModelCallError) as no_retry:
        await _live(monkeypatch, lambda request: _ok("no json at all")).complete(
            _request(), TaggingOutput
        )
    assert no_retry.value.invalid_output_retries == 0 and no_retry.value.input_tokens == 120
    monkeypatch.setenv("LLM_INVALID_OUTPUT_RETRIES", "1")
    completion = await _live(monkeypatch, lambda request: _ok(next(replies))).complete(
        _request(), TaggingOutput
    )
    assert completion.output.tags == [] and completion.input_tokens == 240  # both attempts
    assert completion.invalid_output_retries == 1


async def test_invalid_output_is_recorded_never_decided(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.rg.corpus import load_document
    from app.rg.pipeline import analyze

    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("RG_MODEL_PROFILE", "gpt-oss-120b")
    monkeypatch.setenv("OLLAMA_API_KEY", "ollama-key")
    live = model_from_env(transport=httpx.MockTransport(lambda request: _ok("I think item 5.")))
    result = await analyze(load_document("toy-prot-0001"), PAIR, live)
    assert result.execution_status.value == "failed" and result.decisions == []
    assert {c.failure_kind for c in result.model_calls} == {"invalid_output"}
    assert result.model_settings["profile"] == "gpt-oss-120b"
    # billed tokens of failed calls are kept, and the discarded re-ask is counted
    assert all(c.input_tokens > 0 and c.invalid_output_retries == 1 for c in result.model_calls)
    assert result.usage.input_tokens == sum(c.input_tokens for c in result.model_calls)


async def test_config_digest_depends_on_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.rg.pipeline import config_digest
    from app.rg.rules_engine import load_rules
    from app.rg.schemas import AnalyzeOptions
    from app.rg.standards import get_pair

    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("OLLAMA_API_KEY", "k")
    digests = set()
    for profile in ("gpt-oss-120b", "beam"):
        monkeypatch.setenv("RG_MODEL_PROFILE", profile)
        digests.add(config_digest(get_pair(PAIR), load_rules(), AnalyzeOptions(), model_from_env()))
    assert len(digests) == 2


def test_default_live_profile_is_gpt_oss_and_never_gpt55(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("OLLAMA_API_KEY", "ollama-key")
    monkeypatch.setenv("LLM_API_KEY", "openai-key")
    monkeypatch.setenv("LLM_MODEL", "gpt-5.5")  # stray custom settings must not take effect
    settings = llm_settings()
    assert settings.profile == "gpt-oss-120b" and settings.model == "gpt-oss:120b-cloud"
    assert settings.base_url == "https://ollama.com/v1" and settings.api_key == "ollama-key"


def test_archived_gpt55_profile_needs_an_explicit_override(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.rg.config import DEFAULT_PROFILE, MODEL_PROFILES

    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("LLM_API_KEY", "openai-key")
    assert DEFAULT_PROFILE != "gpt-5.5" and "gpt-5.5" not in MODEL_PROFILES  # not in CLI choices
    monkeypatch.setenv("RG_MODEL_PROFILE", "gpt-5.5")
    with pytest.raises(ValueError, match="archived"):
        llm_settings()
    monkeypatch.setenv("RG_ALLOW_ARCHIVED_PROFILE", "true")
    assert llm_settings().model == "gpt-5.5"

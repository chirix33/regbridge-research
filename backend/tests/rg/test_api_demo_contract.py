"""API behaviour the demo UI relies on (W5): showcase rows, stored results, 503/429/413."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from app.rg import api
from app.rg.corpus import is_showcase_eligible
from fastapi.testclient import TestClient

from .conftest import PAIR


@pytest.fixture
def client() -> TestClient:
    from app.main import create_app

    api._per_ip.clear()
    api._global.clear()
    return TestClient(create_app())


def _live(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("RG_MODEL_PROFILE", "custom")
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.invalid/v1")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "m")


@pytest.mark.parametrize(
    ("source", "split", "expected"),
    [
        (
            {"license": "CC-BY-4.0", "article_license": "cc by", "redistributable_text": True},
            "dev",
            True,
        ),
        ({"license": "CC-BY-4.0", "redistributable_text": True}, "heldout", False),
        ({"license": "CC-BY-4.0", "redistributable_text": False}, "dev", False),
        (
            {"license": "cc-by-nc-nd", "epmc_license": "cc by", "redistributable_text": True},
            "dev",
            False,
        ),
        ({"redistributable_text": True}, "dev", False),
    ],
)
def test_showcase_rule(source: dict[str, object], split: str, expected: bool) -> None:
    assert is_showcase_eligible(source, split) is expected


def test_documents_and_pairs_rows(client: TestClient) -> None:
    row = client.get("/api/v2/rg/documents", params={"pair_id": PAIR}).json()["documents"][0]
    assert {
        "doc_id",
        "pair_id",
        "doc_type",
        "title",
        "source",
        "showcase",
        "split",
        "n_sentences",
    } <= set(row)
    pair = next(p for p in client.get("/api/v2/rg/pairs").json()["pairs"] if p["pair_id"] == PAIR)
    assert pair["doc_type"] == "protocol" and pair["label"] and pair["old_version"]


def test_fixture_analysis_is_refused_unless_enabled(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RG_API_FIXTURE_ENABLED", "false")
    response = client.post(
        "/api/v2/rg/analyze", json={"pair_id": PAIR, "text": "Methods\nWe randomised."}
    )
    assert response.status_code == 503 and "unavailable" in response.json()["detail"]


def test_doc_id_serves_the_stored_result_without_a_model(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    stored = client.post(
        "/api/v2/rg/analyze", json={"pair_id": PAIR, "doc_id": "toy-prot-0001"}
    ).json()
    run = tmp_path / "results" / "live-run"
    run.mkdir(parents=True)
    # a live gpt-oss-120b result (the fixture one is relabelled for the test)
    stored.update(
        model_mode="live",
        model_name="gpt-oss:120b-cloud",
        model_settings={"profile": "gpt-oss-120b"},
    )
    (run / "manifest.json").write_text(json.dumps({"reportable": True}), encoding="utf-8")
    (run / "predictions.jsonl").write_text(json.dumps(stored) + "\n", encoding="utf-8")
    monkeypatch.setenv("RG_API_FIXTURE_ENABLED", "false")
    _live(monkeypatch)  # live but disabled: the stored result is still served
    response = client.post("/api/v2/rg/analyze", json={"pair_id": PAIR, "doc_id": "toy-prot-0001"})
    assert response.status_code == 200 and response.json()["analysis_id"] == stored["analysis_id"]
    systems = client.get("/api/v2/rg/comparison/toy-prot-0001").json()["systems"]
    assert systems[0]["system_id"] == "regbridge" and systems[0]["reportable"] is True


def test_oversized_input_gets_413(client: TestClient) -> None:
    big = "Methods\n" + "x" * (api.MAX_TEXT_CHARS + 1)
    assert client.post("/api/v2/rg/analyze", json={"pair_id": PAIR, "text": big}).status_code == 413


def test_live_analysis_is_rate_limited_per_client(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _live(monkeypatch)
    monkeypatch.setenv("RG_API_LIVE_ENABLED", "true")
    monkeypatch.setenv("RG_API_LIVE_RATE_PER_HOUR", "1")

    async def fake_analyze(*_: object, **__: object) -> object:
        raise AssertionError("rate limit must apply before the model runs")

    assert api._rate_limited("203.0.113.9") is False  # one call allowed
    monkeypatch.setattr(api, "analyze", fake_analyze)
    headers = {"x-forwarded-for": "203.0.113.9, 10.0.0.1"}
    response = client.post(
        "/api/v2/rg/analyze",
        json={"pair_id": PAIR, "text": "Methods\nWe randomised."},
        headers=headers,
    )
    assert response.status_code == 429


def test_upload_results_carry_the_parsed_document(client: TestClient) -> None:
    text = "Methods\nParticipants were randomised by computer. Envelopes concealed allocation."
    result = client.post("/api/v2/rg/analyze", json={"pair_id": PAIR, "text": text}).json()
    document = result["document"]
    assert document["doc_id"] == result["doc_id"] and document["sentences"]
    fetched = client.get(f"/api/v2/rg/analyses/{result['analysis_id']}").json()
    assert fetched["document"]["sentences"] == document["sentences"]
    corpus_result = client.post(
        "/api/v2/rg/analyze", json={"pair_id": PAIR, "doc_id": "toy-prot-0001"}
    ).json()
    assert corpus_result["document"] is None


def test_stored_fixture_results_are_not_served_when_fixture_mode_is_off(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    stored = client.post(
        "/api/v2/rg/analyze", json={"pair_id": PAIR, "doc_id": "toy-prot-0001"}
    ).json()
    run = tmp_path / "results" / "fixture-run"
    run.mkdir(parents=True)
    (run / "predictions.jsonl").write_text(json.dumps(stored) + "\n", encoding="utf-8")
    monkeypatch.setenv("RG_API_FIXTURE_ENABLED", "false")
    response = client.post("/api/v2/rg/analyze", json={"pair_id": PAIR, "doc_id": "toy-prot-0001"})
    assert response.status_code == 503


def test_stored_gpt55_results_are_never_served(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    stored = client.post(
        "/api/v2/rg/analyze", json={"pair_id": PAIR, "doc_id": "toy-prot-0001"}
    ).json()
    stored.update(model_mode="live", model_name="gpt-5.5", model_settings={"profile": "gpt-5.5"})
    run = tmp_path / "results" / "gpt55-run"
    run.mkdir(parents=True)
    (run / "manifest.json").write_text(json.dumps({"reportable": True}), encoding="utf-8")
    (run / "predictions.jsonl").write_text(json.dumps(stored) + "\n", encoding="utf-8")
    monkeypatch.setenv("RG_API_FIXTURE_ENABLED", "false")
    response = client.post("/api/v2/rg/analyze", json={"pair_id": PAIR, "doc_id": "toy-prot-0001"})
    assert response.status_code == 503

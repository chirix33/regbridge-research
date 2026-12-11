"""The stored-analyses route lists only documents a reportable, servable RegBridge run covers."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from app.main import create_app
from fastapi.testclient import TestClient


def _run(base: Path, name: str, manifest: dict[str, object], rows: list[dict[str, str]]) -> None:
    run = base / name
    run.mkdir(parents=True)
    (run / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (run / "predictions.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    own = {"system_id": "regbridge", "reportable": True}
    _run(
        tmp_path,
        "heldout-regbridge-beam",
        {**own, "model_profile": "beam"},
        [
            {"doc_id": "d1", "pair_id": "spirit-2013-2025"},
            {"doc_id": "d2", "pair_id": "prisma-2009-2020"},
        ],
    )
    _run(
        tmp_path,
        "heldout-regbridge-gpt-oss-120b",
        {**own, "model_profile": "gpt-oss-120b"},
        [{"doc_id": "d1", "pair_id": "spirit-2013-2025"}],
    )
    # Not offered: a model the core does not serve, a baseline, and a non-reportable run.
    _run(
        tmp_path,
        "heldout-regbridge-deepseek",
        {**own, "model_profile": "deepseek-v4.1-flash"},
        [{"doc_id": "d3", "pair_id": "spirit-2013-2025"}],
    )
    _run(
        tmp_path,
        "heldout-b-lc-beam",
        {"system_id": "b-lc", "reportable": True, "model_profile": "beam"},
        [{"doc_id": "d4", "pair_id": "spirit-2013-2025"}],
    )
    _run(
        tmp_path,
        "smoke-regbridge-beam",
        {"system_id": "regbridge", "reportable": False, "model_profile": "beam"},
        [{"doc_id": "d5", "pair_id": "spirit-2013-2025"}],
    )
    monkeypatch.setenv("RG_RESULTS_DIR", str(tmp_path))
    return TestClient(create_app())


def test_lists_servable_regbridge_documents_per_pair(client: TestClient) -> None:
    body = client.get("/api/v2/rg/stored-analyses", params={"pair_id": "spirit-2013-2025"}).json()
    assert body == {
        "documents": [
            {"doc_id": "d1", "pair_id": "spirit-2013-2025", "models": ["gpt-oss-120b", "beam"]}
        ]
    }


def test_lists_every_pair_without_a_filter(client: TestClient) -> None:
    body = client.get("/api/v2/rg/stored-analyses").json()
    assert [doc["doc_id"] for doc in body["documents"]] == ["d1", "d2"]

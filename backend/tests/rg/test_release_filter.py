"""The image build filter keeps only redistributable documents and their predictions."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

FILTER = Path(__file__).resolve().parents[3] / "deploy" / "release_filter.py"


def _load() -> Any:
    spec = importlib.util.spec_from_file_location("release_filter", FILTER)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _doc(root: Path, doc_id: str, redistributable: bool) -> None:
    path = root / "data" / "rg-corpus" / "documents" / f"{doc_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"doc_id": doc_id, "source": {"redistributable_text": redistributable}}
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_filter_removes_restricted_text(tmp_path: Path) -> None:
    _doc(tmp_path, "open-1", True)
    _doc(tmp_path, "closed-1", False)
    (tmp_path / "data" / "rg-corpus" / "_cache").mkdir()
    (tmp_path / "data" / "rg-corpus" / "annotation").mkdir()
    run = tmp_path / "results" / "rg" / "run-a"
    run.mkdir(parents=True)
    (run / "predictions.jsonl").write_text(
        '{"doc_id": "open-1"}\n{"doc_id": "closed-1"}\nnot json\n', encoding="utf-8"
    )
    (run / "run_log.jsonl").write_text("{}\n", encoding="utf-8")
    (run / "manifest.json").write_text("{}", encoding="utf-8")

    _load().main(tmp_path)

    documents = sorted(p.stem for p in (tmp_path / "data/rg-corpus/documents").glob("*.json"))
    assert documents == ["open-1"]
    assert not (tmp_path / "data/rg-corpus/_cache").exists()
    assert not (tmp_path / "data/rg-corpus/annotation").exists()
    assert (run / "predictions.jsonl").read_text(encoding="utf-8") == '{"doc_id": "open-1"}\n'
    assert not (run / "run_log.jsonl").exists() and (run / "manifest.json").exists()


def test_filter_refuses_an_empty_corpus(tmp_path: Path) -> None:
    _doc(tmp_path, "closed-1", False)
    with pytest.raises(SystemExit):
        _load().main(tmp_path)

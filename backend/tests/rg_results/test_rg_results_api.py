"""Read-only evaluation API over the frozen held-out tables (network-free)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from app.main import create_app
from app.rg_results import loader
from app.rg_results.loader import parse_cell
from fastapi.testclient import TestClient

REAL_TABLES = loader.REPO_ROOT / "results" / "rg" / "heldout-tables"
needs_real = pytest.mark.skipif(
    not REAL_TABLES.is_dir(), reason="frozen held-out tables not present"
)


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("54.1 [45.8, 62.2]", {"value": 54.1, "ci": [45.8, 62.2]}),
        ("+0.460 [+0.427, +0.497]", {"value": 0.46, "ci": [0.427, 0.497]}),
        ("-53.8 [-61.6, -45.4]", {"value": -53.8, "ci": [-61.6, -45.4]}),
        ("0 (0.0)", {"value": 0.0, "n": 0}),
        ("223 (9.0)", {"value": 9.0, "n": 223}),
        ("11.9 [1336]", {"value": 11.9, "n": 1336}),
        ("921/2519", {"n": 921, "d": 2519}),
        ("<0.0002", {"value": 0.0002, "bound": "<"}),
        ("0.741", {"value": 0.741}),
        ("—", {"value": None}),
        ("N/A", {"value": None}),
    ],
)
def test_parse_cell_keeps_text_and_parses_value(text: str, expected: dict) -> None:
    cell = parse_cell(text)
    assert cell["text"] == text
    for key, value in expected.items():
        assert cell[key] == pytest.approx(value) if isinstance(value, float) else cell[key] == value


@needs_real
def test_index_lists_open_weight_profiles_and_pending_tier_h(client: TestClient) -> None:
    body = client.get("/api/v2/rg/evaluation").json()
    profiles = {p["profile"]: p for p in body["profiles"]}
    assert set(profiles) <= {"gpt-oss-120b", "beam", "deepseek-v4.1-flash"}
    assert "gpt-oss-120b" in profiles
    assert all(p["open_weight"] for p in profiles.values())
    assert body["read_only"] is True
    assert body["freeze"]["frozen_at"].startswith("2026-12-07")


@needs_real
def test_bundle_matches_the_frozen_csv_text(client: TestClient) -> None:
    body = client.get("/api/v2/rg/evaluation/gpt-oss-120b").json()
    main = body["tiers"]["P"]["main"]
    regbridge = next(r for r in main["rows"] if r["system_id"] == "regbridge")
    # The cell text is copied from the frozen CSV, never recomputed.
    csv_text = (REAL_TABLES / "gpt-oss-120b" / "heldout_gpt-oss-120b_main_tierP.csv").read_text(
        encoding="utf-8"
    )
    assert regbridge["cells"]["Macro-F1"]["text"] in csv_text
    assert regbridge["cells"]["Unsafe FNR % [95% CI]"]["ci"] is not None
    # ItemWise is left out of the full-set main table and appears in the subset table.
    assert all(r["system_id"] != "b-itemwise" for r in main["rows"])
    subset = body["tiers"]["P"]["itemwise_subset"]
    assert any(r["system_id"] == "b-itemwise" for r in subset["rows"])
    assert "regbridge" in body["tiers"]["P"]["confusion"]
    assert body["tiers"]["M"]["mechanical"]["rows"][-1]["system_id"] == "crosswalk-only"
    paired = body["tiers"]["P"]["paired"]["rows"]
    assert paired and all("p (Holm)" in r["cells"] for r in paired)
    assert all(run["reportable"] for run in body["runs"])
    # No absolute machine paths leak into the response.
    assert "Users" not in json.dumps(body)


@needs_real
def test_unknown_or_closed_profiles_are_refused(client: TestClient) -> None:
    for profile in ("gpt-5.5", "..", "fixture", "beam%2F..%2F.."):
        assert client.get(f"/api/v2/rg/evaluation/{profile}").status_code == 404


@needs_real
def test_reading_writes_nothing(client: TestClient) -> None:
    base = loader.REPO_ROOT / "results" / "rg"
    before = {p: p.stat().st_mtime_ns for p in (base / "heldout-tables").rglob("*") if p.is_file()}
    client.get("/api/v2/rg/evaluation")
    client.get("/api/v2/rg/evaluation/gpt-oss-120b")
    after = {p: p.stat().st_mtime_ns for p in (base / "heldout-tables").rglob("*") if p.is_file()}
    assert before == after


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fake_results(root: Path, *, tier_h: bool) -> None:
    tdir = root / "heldout-tables" / "beam"
    header = "System,Unsafe FNR % [95% CI],Macro-F1\n"
    _write(tdir / "heldout_beam_main_tierP.csv", header + 'RegBridge,"0.3 [0.1, 0.9]",0.741\n')
    if tier_h:
        _write(tdir / "heldout_beam_main_tierH.csv", header + 'RegBridge,"1.0 [0.2, 3.0]",0.600\n')
    _write(
        root / "FREEZE.json", json.dumps({"frozen_at": "2026-12-07T06:20:13Z", "components": {}})
    )


@pytest.mark.parametrize("tier_h", [False, True])
def test_tier_h_is_pending_until_its_table_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client: TestClient, tier_h: bool
) -> None:
    _fake_results(tmp_path, tier_h=tier_h)
    monkeypatch.setenv("RG_RESULTS_DIR", str(tmp_path))
    body = client.get("/api/v2/rg/evaluation/beam").json()
    assert body["tiers"]["P"]["status"] == "scored"
    assert body["tiers"]["H"]["status"] == ("scored" if tier_h else "pending")
    assert body["tiers"]["M"]["status"] == "pending"
    index = client.get("/api/v2/rg/evaluation").json()
    assert index["profiles"][0]["tiers_scored"] == (["P", "H"] if tier_h else ["P"])
    assert index["layout_change"] is None


def test_tier_h_prefers_the_human_judgement_tables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    _fake_results(tmp_path, tier_h=True)
    header = "System,Unsafe FNR % [95% CI],Macro-F1\n"
    human = tmp_path / "heldout-tables-human" / "beam" / "all24"
    _write(
        human / "heldout_beam_human_all24_main_tierH.csv",
        header + 'ItemWise,"10.8 [7.7, 14.9]",0.514\nRegBridge,"0.0 [0.0, 1.3]",0.497\n',
    )
    monkeypatch.setenv("RG_RESULTS_DIR", str(tmp_path))
    rows = client.get("/api/v2/rg/evaluation/beam").json()["tiers"]["H"]["main"]["rows"]
    assert [r["system"] for r in rows] == ["ItemWise", "RegBridge"]
    assert rows[1]["cells"]["Macro-F1"]["value"] == 0.497


def test_closed_model_directory_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    _fake_results(tmp_path, tier_h=False)
    shutil.copytree(tmp_path / "heldout-tables" / "beam", tmp_path / "heldout-tables" / "gpt-5.5")
    monkeypatch.setenv("RG_RESULTS_DIR", str(tmp_path))
    index = client.get("/api/v2/rg/evaluation").json()
    assert [p["profile"] for p in index["profiles"]] == ["beam"]
    assert client.get("/api/v2/rg/evaluation/gpt-5.5").status_code == 404

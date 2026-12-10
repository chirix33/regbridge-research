"""Simple JSON-file store for analyses (``backend/app/rg/_store/``, gitignored)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from app.rg.config import results_dir, store_dir
from app.rg.schemas import AnalysisResult

ANALYSIS_ID = re.compile(r"^rga-[0-9a-f]{20}$")
# Models whose stored results POST /analyze {doc_id} may serve. Archived models (GPT-5.5) never are.
SERVABLE_PROFILES = frozenset({"gpt-oss-120b", "beam"})
SERVABLE_MODEL_NAMES = frozenset({"gpt-oss:120b-cloud", "beam:cloud"})
RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
MAX_STORED = 2000


def _dir() -> Path:
    path = store_dir() / "analyses"
    path.mkdir(parents=True, exist_ok=True)
    return path


def save(result: AnalysisResult) -> None:
    directory = _dir()
    existing = sorted(directory.glob("rga-*.json"), key=lambda p: p.stat().st_mtime)
    for old in existing[: max(0, len(existing) - MAX_STORED + 1)]:
        old.unlink(missing_ok=True)
    target = directory / f"{result.analysis_id}.json"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(result.model_dump_json(), encoding="utf-8")
    os.replace(temporary, target)


def load(analysis_id: str) -> AnalysisResult | None:
    if not ANALYSIS_ID.match(analysis_id):
        return None
    path = _dir() / f"{analysis_id}.json"
    if not path.is_file():
        return None
    return AnalysisResult.model_validate_json(path.read_bytes())


def comparison(doc_id: str, root: Path | None = None) -> list[dict[str, object]]:
    """Precomputed results for every system and run (W4 writes ``results/rg/<run_id>/``)."""
    base = root or results_dir()
    found: list[dict[str, object]] = []
    if not base.is_dir():
        return found
    needle = f'"doc_id":"{doc_id}"'
    needle_spaced = f'"doc_id": "{doc_id}"'
    for run in sorted(p for p in base.iterdir() if p.is_dir() and RUN_ID.match(p.name)):
        predictions = run / "predictions.jsonl"
        if not predictions.is_file():
            continue
        manifest_path = run / "manifest.json"
        manifest = {}
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except ValueError:
                manifest = {}
        with predictions.open(encoding="utf-8") as handle:
            for line in handle:
                if needle not in line and needle_spaced not in line:
                    continue
                try:
                    payload = json.loads(line)
                except ValueError:
                    continue
                if payload.get("doc_id") != doc_id:
                    continue
                meta = manifest if isinstance(manifest, dict) else {}
                found.append(
                    {
                        "run_id": run.name,
                        "system_id": payload.get("system_id") or meta.get("system_id"),
                        "label": meta.get("label") or payload.get("system_id"),
                        "model": meta.get("model"),
                        "model_mode": payload.get("model_mode"),
                        "reportable": bool(meta.get("reportable", False)),
                        "result": payload,
                    }
                )
    # Reportable (live, frozen) runs first, then the newest run first.
    found.sort(key=lambda entry: (not entry["reportable"], str(entry["run_id"])))
    return found


def _servable(result: dict[str, object], allow_fixture: bool) -> bool:
    """Allowlist: live results of the project's models; fixture results only when allowed."""
    mode = result.get("model_mode")
    if mode == "fixture":
        return allow_fixture
    if mode != "live":
        return False
    settings = result.get("model_settings")
    profile = settings.get("profile") if isinstance(settings, dict) else None
    return profile in SERVABLE_PROFILES and result.get("model_name") in SERVABLE_MODEL_NAMES


def precomputed(
    doc_id: str, pair_id: str, root: Path | None = None, *, allow_fixture: bool = False
) -> AnalysisResult | None:
    """The preferred stored RegBridge result for a document, if any run holds a valid one.

    Only allowlisted live models are served (``SERVABLE_PROFILES``); fixture results (harness
    validation only) are served only when ``allow_fixture`` is set.
    """
    for entry in comparison(doc_id, root):
        result = entry["result"]
        if entry["system_id"] != "regbridge" or not isinstance(result, dict):
            continue
        if result.get("pair_id") != pair_id:
            continue
        if not _servable(result, allow_fixture):
            continue
        try:
            return AnalysisResult.model_validate(result)
        except ValueError:
            continue
    return None

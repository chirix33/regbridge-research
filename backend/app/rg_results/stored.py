"""Which corpus documents have a stored RegBridge analysis from the frozen held-out runs.

The pick page offers these documents as benchmark cards, because each one opens instantly with no
model call. A document counts when a reportable run of the full RegBridge system (``system_id``
``regbridge``) has a prediction for it, from a model the core serves (``SERVABLE_PROFILES``); the
models are the runs' profiles, in paper order.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.rg.store import SERVABLE_PROFILES
from app.rg_results.loader import PROFILE_ORDER, results_dir

_CACHE: dict[str, tuple[tuple[tuple[str, float], ...], dict[str, dict[str, Any]]]] = {}


def _runs(base: Path) -> list[tuple[Path, dict[str, Any]]]:
    runs: list[tuple[Path, dict[str, Any]]] = []
    if not base.is_dir():
        return runs
    for run in sorted(p for p in base.iterdir() if p.is_dir()):
        manifest_path, predictions = run / "manifest.json", run / "predictions.jsonl"
        if not (manifest_path.is_file() and predictions.is_file()):
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if (
            isinstance(manifest, dict)
            and manifest.get("system_id") == "regbridge"
            and manifest.get("reportable") is True
            and manifest.get("model_profile") in SERVABLE_PROFILES
        ):
            runs.append((predictions, manifest))
    return runs


def stored_documents() -> dict[str, dict[str, Any]]:
    """``doc_id`` → ``{"pair_id", "models"}``, cached until a predictions file changes."""
    base = results_dir()
    runs = _runs(base)
    key = tuple((str(path), path.stat().st_mtime) for path, _ in runs)
    cached = _CACHE.get(str(base))
    if cached and cached[0] == key:
        return cached[1]
    found: dict[str, dict[str, Any]] = {}
    for predictions, manifest in runs:
        profile = manifest["model_profile"]
        with predictions.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                doc_id, pair_id = row.get("doc_id"), row.get("pair_id")
                if not isinstance(doc_id, str) or not isinstance(pair_id, str):
                    continue
                entry = found.setdefault(doc_id, {"pair_id": pair_id, "models": []})
                if profile not in entry["models"]:
                    entry["models"].append(profile)
    order = {name: index for index, name in enumerate(PROFILE_ORDER)}
    for entry in found.values():
        entry["models"].sort(key=lambda name: (order.get(name, len(order)), name))
    _CACHE[str(base)] = (key, found)
    return found


def stored_for_pair(pair_id: str | None) -> list[dict[str, Any]]:
    return [
        {"doc_id": doc_id, **entry}
        for doc_id, entry in sorted(stored_documents().items())
        if pair_id is None or entry["pair_id"] == pair_id
    ]

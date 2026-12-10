"""Prompt/rule freeze record and the held-out guard.

``results/rg/FREEZE.json`` is written only by the user's explicit freeze step
(``python -m app.rg_eval freeze --confirm``). Held-out runs are refused unless it exists and
every frozen component digest still matches the working tree.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.rg_eval import data as D
from app.rg_eval.data import PAIR_IDS, REPO_ROOT, RESULTS_DIR, digest_path
from app.rg_eval.prompts import prompt_digests

FREEZE_PATH = RESULTS_DIR / "FREEZE.json"
RG_EVAL_DIR = REPO_ROOT / "backend" / "app" / "rg_eval"
RG_PIPELINE_DIR = REPO_ROOT / "backend" / "app" / "rg"
INFERENCE_FILES = ("prompts.py", "llm.py", "retrieval.py", "fixtures.py", "contract.py")
# Scoring and selection code: frozen too, so held-out numbers cannot move with a scorer change.
SCORING_FILES = ("metrics.py", "reports.py", "runner.py", "data.py", "subsets.py")


class FreezeError(RuntimeError):
    """Held-out run refused: freeze record missing or stale."""


def _inference_code_digest() -> str | None:
    paths = [RG_EVAL_DIR / name for name in INFERENCE_FILES]
    paths += sorted((RG_EVAL_DIR / "systems").glob("*.py"))
    return _files_digest(paths)


def _scoring_code_digest() -> str | None:
    return _files_digest([RG_EVAL_DIR / name for name in SCORING_FILES])


def _files_digest(paths: list[Path]) -> str | None:
    digest = hashlib.sha256()
    for path in paths:
        if path.is_file():
            digest.update(path.relative_to(REPO_ROOT).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def _declared_subsets_digest() -> str | None:
    """Digest of every pre-declared held-out subset's document list (None before splits exist)."""

    from app.rg_eval.subsets import DECLARED_SUBSETS, declared_doc_ids, doc_ids_digest

    try:
        splits = D.load_splits()
        parts = [
            f"{name}:{doc_ids_digest(declared_doc_ids(name, splits))}"
            for name in sorted(DECLARED_SUBSETS)
        ]
    except (FileNotFoundError, KeyError, ValueError):
        return None
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def current_components() -> dict[str, str | None]:
    components: dict[str, str | None] = {
        "baseline_prompts": prompt_digests()["_all"],
        "baseline_inference_code": _inference_code_digest(),
        "scoring_code": _scoring_code_digest(),
        "regbridge_pipeline": digest_path(
            RG_PIPELINE_DIR, suffixes=(".py", ".yaml", ".yml", ".json", ".txt", ".md")
        ),
        "splits": digest_path(D.CORPUS_DIR / "splits.json"),
    }
    components["declared_subsets"] = _declared_subsets_digest()
    for pair_id in PAIR_IDS:
        components[f"guidelines:{pair_id}"] = digest_path(D.GUIDELINES_DIR / pair_id)
    return components


def write_freeze(note: str, path: Path | None = None) -> dict[str, Any]:
    path = path if path is not None else FREEZE_PATH
    record = {
        "frozen_at": datetime.now(UTC).isoformat(),
        "note": note,
        "components": current_components(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


LAYOUT_CHANGE_RELPATH = Path("heldout-tables") / "LAYOUT_CHANGE.json"
"""A post-run, layout-only change to reports.py, logged next to the freeze record."""


def _layout_amendment(
    freeze_path: Path, frozen: dict[str, Any], current: dict[str, Any]
) -> dict[str, Any] | None:
    """Accept a scoring_code-only mismatch logged in LAYOUT_CHANGE.json.

    Only ``scoring_code`` may differ, and only from the exact frozen digest to the exact logged
    new digest. Every inference component (prompts, baseline inference code, RegBridge pipeline,
    guidelines, splits, declared subsets) must still match the original freeze; the caller only
    calls this when ``scoring_code`` is the sole mismatch.
    """

    log_path = freeze_path.parent / LAYOUT_CHANGE_RELPATH
    if not log_path.is_file():
        return None
    log = json.loads(log_path.read_text(encoding="utf-8"))
    if log.get("scoring_code_digest_frozen") == frozen.get("scoring_code") and log.get(
        "scoring_code_digest_new"
    ) == current.get("scoring_code"):
        return {"path": str(log_path), "scoring_code": current.get("scoring_code")}
    return None


def check_freeze(path: Path | None = None) -> dict[str, Any]:
    path = path if path is not None else FREEZE_PATH
    if not path.is_file():
        raise FreezeError(
            f"held-out run refused: {path} does not exist. "
            "Freeze prompts and rules first (python -m app.rg_eval freeze --confirm)."
        )
    record = json.loads(path.read_text(encoding="utf-8"))
    frozen = record.get("components", {})
    current = current_components()
    mismatched = sorted(k for k in frozen if frozen.get(k) != current.get(k))
    amendment = _layout_amendment(path, frozen, current) if mismatched == ["scoring_code"] else None
    if amendment is not None:
        record = {**record, "layout_amendment": amendment}
        mismatched = []
    if mismatched:
        raise FreezeError(
            "held-out run refused: frozen components changed since the freeze: "
            + ", ".join(mismatched)
        )
    return dict(record)

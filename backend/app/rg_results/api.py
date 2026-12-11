"""Read-only HTTP routes for the frozen held-out evaluation.

- ``/api/v2/rg/evaluation``: the held-out tables per model profile;
- ``/api/v2/rg/stored-analyses``: the corpus documents with a stored RegBridge analysis.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.rg_results.loader import ResultsNotFound, evaluation_bundle, evaluation_index
from app.rg_results.stored import stored_for_pair

router = APIRouter(prefix="/api/v2/rg/evaluation", tags=["reporting-guidelines-evaluation"])
stored_router = APIRouter(prefix="/api/v2/rg", tags=["reporting-guidelines-evaluation"])


@stored_router.get("/stored-analyses")
def get_stored_analyses(pair_id: str | None = Query(default=None)) -> dict[str, Any]:
    """Corpus documents that open a stored RegBridge analysis (no model call), with its models."""
    return {"documents": stored_for_pair(pair_id)}


@router.get("")
def get_evaluation_index() -> dict[str, Any]:
    """Available model profiles, scored tiers and the freeze record."""
    return evaluation_index()


@router.get("/{profile}")
def get_evaluation_bundle(profile: str) -> dict[str, Any]:
    """Every frozen held-out table for one model profile, with run provenance."""
    try:
        return evaluation_bundle(profile)
    except ResultsNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

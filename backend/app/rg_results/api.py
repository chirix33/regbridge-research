"""Read-only HTTP routes for the frozen held-out evaluation (prefix ``/api/v2/rg/evaluation``)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.rg_results.loader import ResultsNotFound, evaluation_bundle, evaluation_index

router = APIRouter(prefix="/api/v2/rg/evaluation", tags=["reporting-guidelines-evaluation"])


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

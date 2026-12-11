"""HTTP routes ``/api/v2/rg/live/*``: live analysis with a chosen model.

- ``GET /models``: the selectable models, which are available, and the run limits.
- ``POST /analyze``: the body of ``POST /api/v2/rg/analyze`` plus ``model``. The input is checked
  and parsed at once (404, 413, 422 as in the core route), then the run is queued: the reply is
  ``202`` with a job. ``503`` when live runs are off or the model has no key; ``429`` when the
  per-visitor hourly limit, the daily cap or the queue limit is reached (the hourly limit and the
  daily cap are shared with the core route).
- ``GET /jobs/{job_id}``: the job's status, and the ``AnalysisResult`` once it is completed.
- ``POST /jobs/{job_id}/cancel``: stops a queued or running job (status ``cancelled``, no
  decision); a finished job is returned unchanged.

A corpus ``doc_id`` is always run live here; precomputed results stay on the core routes.
"""

from __future__ import annotations

import os
from dataclasses import replace
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import Field

from app.rg import corpus, store
from app.rg.api import MAX_BODY_BYTES, MAX_JATS_CHARS, MAX_TEXT_CHARS, _client_ip, _rate_limited
from app.rg.config import api_live_enabled
from app.rg.llm import LiveChatModel, StructuredModel
from app.rg.parse import ParseError, parse_jats, parse_text
from app.rg.pipeline import analyze
from app.rg.schemas import PAIR_IDS, AnalysisResult, AnalyzeRequest, RGDocument
from app.rg.standards import StandardsLoadError, get_pair
from app.rg_eval.llm import ModelConfigError, ModelProfile
from app.rg_eval.systems.regbridge import settings_for
from app.rg_live import models
from app.rg_live.jobs import QUEUE

router = APIRouter(prefix="/api/v2/rg/live", tags=["reporting-guidelines: live"])


class LiveAnalyzeRequest(AnalyzeRequest):
    model: str | None = Field(
        default=None, description="Model id from GET /live/models; default: the preselected one."
    )


def build_model(profile: ModelProfile) -> StructuredModel:
    """The evaluation's model settings for this profile (tests replace this function)."""
    return LiveChatModel(replace(settings_for(profile), profile=profile.name))


def _limits() -> dict[str, Any]:
    return {
        "per_hour": int(os.environ.get("RG_API_LIVE_RATE_PER_HOUR", "10")),
        "daily_cap": int(os.environ.get("RG_API_LIVE_DAILY_CAP", "200")),
        "max_text_chars": MAX_TEXT_CHARS,
        "max_jats_chars": MAX_JATS_CHARS,
        "max_queued": _max_queued(),
    }


def _max_queued() -> int:
    return max(1, int(os.environ.get("RG_LIVE_MAX_QUEUED", "8")))


@router.get("/models")
def list_models() -> dict[str, Any]:
    return {
        **models.catalogue(),
        "limits": _limits(),
        "note": (
            "Live runs use the same prompts, rules and model settings as the evaluation in the "
            "paper. Model output can vary between runs."
        ),
    }


def _document(body: LiveAnalyzeRequest) -> RGDocument:
    try:
        if body.doc_id:
            return corpus.load_document(body.doc_id)
        if body.jats_xml:
            return parse_jats(body.jats_xml, body.pair_id, body.doc_type or "uploaded")
        return parse_text(body.text or "", body.pair_id, body.doc_type or "uploaded")
    except corpus.CorpusError:
        raise HTTPException(404, "document not found") from None
    except ParseError as error:
        raise HTTPException(422, f"could not parse input: {error}") from None


@router.post("/analyze", status_code=202)
async def post_live_analyze(body: LiveAnalyzeRequest, request: Request) -> JSONResponse:
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
        raise HTTPException(413, "request too large")
    if len(body.text or "") > MAX_TEXT_CHARS or len(body.jats_xml or "") > MAX_JATS_CHARS:
        raise HTTPException(413, "input too large")
    if body.pair_id not in PAIR_IDS:
        raise HTTPException(404, "unknown pair")
    try:
        get_pair(body.pair_id)
    except StandardsLoadError as error:
        raise HTTPException(503, f"standards data unavailable: {error}") from None

    if not models.enabled_models() or not api_live_enabled():
        raise HTTPException(503, "live analysis is unavailable on this deployment")
    model_id = body.model or models.default_model()
    if models.find(model_id) is None:
        raise HTTPException(422, f"unknown model {model_id!r}; see GET /api/v2/rg/live/models")
    try:
        profile = models.profile_for(model_id)
    except ModelConfigError:
        raise HTTPException(
            503, f"model {model_id!r} is not configured on this deployment"
        ) from None

    document = _document(body)
    if document.pair_id != body.pair_id:
        raise HTTPException(422, "document belongs to a different pair")
    if QUEUE.active() >= _max_queued():
        raise HTTPException(429, "the live-analysis queue is full; try again in a few minutes")
    if _rate_limited(_client_ip(request)):
        raise HTTPException(429, "live analysis limit reached; try again later")

    structured = build_model(profile)
    options = body.options
    uploaded = not body.doc_id

    async def run() -> AnalysisResult:
        result = await analyze(document, body.pair_id, structured, options)
        if uploaded:
            result = result.model_copy(update={"document": document})
        store.save(result)
        return result

    job = QUEUE.submit(model_id, body.pair_id, run)
    return JSONResponse(job.public(include_result=False), status_code=202)


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    job = QUEUE.get(job_id)
    if job is None:
        raise HTTPException(404, "job not found (finished jobs expire, and a restart clears them)")
    return job.public()


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict[str, Any]:
    job = QUEUE.cancel(job_id)
    if job is None:
        raise HTTPException(404, "job not found (finished jobs expire, and a restart clears them)")
    return job.public(include_result=False)

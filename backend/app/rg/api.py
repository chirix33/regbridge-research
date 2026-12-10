"""HTTP routes ``/api/v2/rg/*`` (contract section 3)."""

from __future__ import annotations

import os
import time
from collections import deque
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.rg import corpus, store
from app.rg.config import api_fixture_enabled, api_live_enabled
from app.rg.llm import ModelCallError, model_from_env
from app.rg.parse import ParseError, parse_jats, parse_text
from app.rg.pipeline import analyze
from app.rg.schemas import PAIR_IDS, AnalysisResult, AnalyzeOptions, AnalyzeRequest, RGDocument
from app.rg.standards import StandardsLoadError, available_pairs, get_pair

router = APIRouter(prefix="/api/v2/rg", tags=["reporting-guidelines"])

DISCLAIMER = (
    "RegBridge is a research prototype and risk analyzer for reusing legacy text under updated "
    "reporting guidelines. It is decision support only: it does not certify reporting adequacy, "
    "predict journal acceptance or endorse methods. Crosswalks and labels are author-encoded and "
    "not expert-validated."
)
MAX_BODY_BYTES = 5_000_000
MAX_TEXT_CHARS = 400_000
MAX_JATS_CHARS = 4_000_000
_HOUR_S = 3600.0
_DAY_S = 86400.0
_per_ip: dict[str, deque[float]] = {}
_global: deque[float] = deque()


def _pair_or_404(pair_id: str) -> Any:
    if pair_id not in PAIR_IDS:
        raise HTTPException(404, "unknown pair")
    try:
        return get_pair(pair_id)
    except StandardsLoadError as error:
        raise HTTPException(503, f"standards data unavailable: {error}") from None


@router.get("/pairs")
def list_pairs() -> dict[str, Any]:
    pairs = []
    ready = set(available_pairs())
    doc_types = corpus.pair_doc_types()
    for pair_id in PAIR_IDS:
        entry: dict[str, Any] = {
            "pair_id": pair_id,
            "available": pair_id in ready,
            "doc_type": doc_types.get(pair_id),
        }
        if pair_id in ready:
            try:
                pair = get_pair(pair_id)
                entry.update(
                    label=f"{pair.old_version} → {pair.new_version}",
                    license=sorted({src.license for src in pair.sources if src.license}),
                    old_version=pair.old_version,
                    new_version=pair.new_version,
                    n_items_old=len(pair.items_old),
                    n_items_new=len(pair.items_new),
                    n_edges=len(pair.edges),
                    digest=pair.digest,
                )
            except StandardsLoadError as error:
                entry.update(available=False, error=str(error)[:300])
        pairs.append(entry)
    return {"pairs": pairs, "disclaimer": DISCLAIMER}


@router.get("/pairs/{pair_id}")
def pair_detail(pair_id: str) -> dict[str, Any]:
    pair = _pair_or_404(pair_id)
    return {
        "pair_id": pair.pair_id,
        "old_version": pair.old_version,
        "new_version": pair.new_version,
        "sources": [source.model_dump(mode="json") for source in pair.sources],
        "items_old": [item.model_dump(mode="json") for item in pair.items_old],
        "items_new": [item.model_dump(mode="json") for item in pair.items_new],
        "crosswalk": [
            {
                **edge.model_dump(mode="json"),
                "effective_mode": pair.edge_effective(edge).mode.value,
                "effective_note": pair.edge_effective(edge).note,
            }
            for edge in pair.edges
        ],
        "stale_patterns": [
            {
                **pattern.model_dump(mode="json"),
                "effective_mode": pair.pattern_effective(pattern).mode.value,
            }
            for pattern in pair.stale_patterns
        ],
        "governance_notes": pair.governance_summary(),
        "digest": pair.digest,
        "disclaimer": DISCLAIMER,
    }


@router.get("/documents")
def list_documents(pair_id: str | None = Query(default=None)) -> dict[str, Any]:
    if pair_id is not None and pair_id not in PAIR_IDS:
        raise HTTPException(404, "unknown pair")
    return {"documents": corpus.list_documents(pair_id)}


@router.get("/documents/{doc_id}", response_model=RGDocument)
def get_document(doc_id: str) -> RGDocument:
    try:
        return corpus.load_document(doc_id)
    except corpus.CorpusError:
        raise HTTPException(404, "document not found") from None


def _client_ip(request: Request) -> str:
    """Best-effort client address behind a proxy (Vercel sets x-real-ip / x-forwarded-for)."""
    real = request.headers.get("x-real-ip")
    if real:
        return real.strip()[:64]
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host if request.client else "unknown"


def _rate_limited(client_ip: str) -> bool:
    """Live-model budget guard: per-IP hourly limit plus a global daily cap (in-process)."""
    per_hour = int(os.environ.get("RG_API_LIVE_RATE_PER_HOUR", "10"))
    daily_cap = int(os.environ.get("RG_API_LIVE_DAILY_CAP", "200"))
    now = time.monotonic()
    recent = _per_ip.setdefault(client_ip, deque())
    while recent and now - recent[0] > _HOUR_S:
        recent.popleft()
    while _global and now - _global[0] > _DAY_S:
        _global.popleft()
    if len(recent) >= per_hour or len(_global) >= daily_cap:
        return True
    recent.append(now)
    _global.append(now)
    return False


@router.post("/analyze", response_model=AnalysisResult)
async def post_analyze(body: AnalyzeRequest, request: Request) -> AnalysisResult:
    """Analyse a corpus document, pasted text or JATS XML.

    - ``doc_id`` with default options: the stored precomputed RegBridge result when one exists
      (live runs only, unless fixture analysis is enabled).
    - Otherwise the configured model runs. A live model needs ``RG_API_LIVE_ENABLED=true`` (503
      otherwise) and is rate limited (429). The offline fixture model needs
      ``RG_API_FIXTURE_ENABLED=true`` (503 otherwise), so a public deployment never presents lexical
      fixture output as an analysis.
    - Bodies over the size limit get 413.
    """
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
        raise HTTPException(413, "request too large")
    if len(body.text or "") > MAX_TEXT_CHARS or len(body.jats_xml or "") > MAX_JATS_CHARS:
        raise HTTPException(413, "input too large")
    _pair_or_404(body.pair_id)
    try:
        if body.doc_id:
            document = corpus.load_document(body.doc_id)
        elif body.jats_xml:
            document = parse_jats(body.jats_xml, body.pair_id, body.doc_type or "uploaded")
        else:
            document = parse_text(body.text or "", body.pair_id, body.doc_type or "uploaded")
    except corpus.CorpusError:
        raise HTTPException(404, "document not found") from None
    except ParseError as error:
        raise HTTPException(422, f"could not parse input: {error}") from None
    if document.pair_id != body.pair_id:
        raise HTTPException(422, "document belongs to a different pair")
    if body.doc_id and body.options == AnalyzeOptions():
        stored = store.precomputed(body.doc_id, body.pair_id, allow_fixture=api_fixture_enabled())
        if stored is not None:
            return stored
    try:
        model = model_from_env()
    except (ModelCallError, ValueError) as error:
        raise HTTPException(503, f"model not configured: {error}") from None
    if model.mode == "live":
        if not api_live_enabled():
            raise HTTPException(
                503, "live analysis is unavailable on this deployment (RG_API_LIVE_ENABLED)"
            )
        if _rate_limited(_client_ip(request)):
            raise HTTPException(429, "live analysis limit reached; try again later")
    elif not api_fixture_enabled():
        raise HTTPException(
            503, "live analysis is unavailable on this deployment (no live model configured)"
        )
    result = await analyze(document, body.pair_id, model, body.options)
    if not body.doc_id:
        result = result.model_copy(update={"document": document})
    store.save(result)
    return result


@router.get("/analyses/{analysis_id}", response_model=AnalysisResult)
def get_analysis(analysis_id: str) -> AnalysisResult:
    result = store.load(analysis_id)
    if result is None:
        raise HTTPException(404, "analysis not found")
    return result


@router.get("/comparison/{doc_id}")
def get_comparison(doc_id: str) -> dict[str, Any]:
    if not corpus.DOC_ID.match(doc_id):
        raise HTTPException(404, "document not found")
    systems = store.comparison(doc_id)
    if not systems:
        raise HTTPException(404, "no precomputed results for this document")
    return {"doc_id": doc_id, "systems": systems}

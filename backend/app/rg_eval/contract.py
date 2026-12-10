"""Contract §3 output types used by every evaluated system.

W3 owns the authoritative Pydantic models in ``app.rg.schemas``. When that module is importable
this file re-exports W3's classes, so every baseline emits exactly the pipeline's types. Until W3
publishes, a local mirror of contract §3 (docs/pivot/06-interface-contracts.md) is used. The
mirror is intentionally strict and field-for-field; ``CONTRACT_SOURCE`` records which one is
active, and every run manifest stores it.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DECISIONS: tuple[str, ...] = (
    "REUSE_AS_IS",
    "REUSE_WITH_NEW_CONTEXT",
    "REUSE_AFTER_METADATA_REPAIR",
    "BREAK_LINEAGE_AND_REAUTHOR",
    "ADD_REQUIRED_CONTENT",
    "DO_NOT_REUSE",
    "HUMAN_EXPERT_REVIEW",
)
SEVERITIES: tuple[str, ...] = ("informational", "low", "medium", "high", "blocking", "unresolved")
EXECUTION_STATUSES: tuple[str, ...] = ("completed", "abstained", "failed", "not_applicable")


class _MirrorModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MirrorDecision(StrEnum):
    REUSE_AS_IS = "REUSE_AS_IS"
    REUSE_WITH_NEW_CONTEXT = "REUSE_WITH_NEW_CONTEXT"
    REUSE_AFTER_METADATA_REPAIR = "REUSE_AFTER_METADATA_REPAIR"
    BREAK_LINEAGE_AND_REAUTHOR = "BREAK_LINEAGE_AND_REAUTHOR"
    ADD_REQUIRED_CONTENT = "ADD_REQUIRED_CONTENT"
    DO_NOT_REUSE = "DO_NOT_REUSE"
    HUMAN_EXPERT_REVIEW = "HUMAN_EXPERT_REVIEW"


class MirrorSeverity(StrEnum):
    INFORMATIONAL = "informational"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    BLOCKING = "blocking"
    UNRESOLVED = "unresolved"


class MirrorStandardEvidence(_MirrorModel):
    source_id: str
    locator: str
    quote: str | None = None


class MirrorRepair(_MirrorModel):
    action_code: str
    description: str


class MirrorTraceStep(_MirrorModel):
    step: str
    kind: Literal["deterministic", "model"]
    detail: str
    data: dict[str, Any] = Field(default_factory=dict)


class MirrorItemDecision(_MirrorModel):
    pair_id: str
    doc_id: str
    target_item: str | None
    legacy_item: str | None
    change_type: str | None
    decision: MirrorDecision
    severity: MirrorSeverity
    evidence_sids: list[str] = Field(default_factory=list)
    standard_evidence: list[MirrorStandardEvidence] = Field(default_factory=list)
    rule_ids: list[str] = Field(default_factory=list)
    rationale: str = ""
    repair: MirrorRepair
    confidence: float = Field(ge=0.0, le=1.0)
    abstained: bool = False
    abstain_reason: str | None = None
    human_review_required: bool = False
    trace: list[MirrorTraceStep] = Field(default_factory=list)


class MirrorTag(_MirrorModel):
    sid: str
    old_item: str
    confidence: float = Field(ge=0.0, le=1.0)


class MirrorUsage(_MirrorModel):
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0


class MirrorGraph(_MirrorModel):
    nodes: list[Any] = Field(default_factory=list)
    edges: list[Any] = Field(default_factory=list)


class MirrorAnalysisResult(_MirrorModel):
    analysis_id: str
    system_id: str
    doc_id: str
    pair_id: str
    decisions: list[MirrorItemDecision] = Field(default_factory=list)
    tagging: list[MirrorTag] = Field(default_factory=list)
    graph: MirrorGraph = Field(default_factory=MirrorGraph)
    usage: MirrorUsage = Field(default_factory=MirrorUsage)
    config_digest: str
    execution_status: Literal["completed", "abstained", "failed", "not_applicable"]


try:  # pragma: no cover - exercised once W3 publishes app.rg.schemas
    from app.rg import schemas as _w3

    AnalysisResult: Any = _w3.AnalysisResult
    ItemDecision: Any = _w3.ItemDecision
    CONTRACT_SOURCE = "app.rg.schemas"
except Exception:
    AnalysisResult = MirrorAnalysisResult
    ItemDecision = MirrorItemDecision
    CONTRACT_SOURCE = "rg_eval.contract mirror of docs/pivot/06 §3"


def build_item_decision(**fields: Any) -> Any:
    """Construct an ItemDecision through whichever contract class is active."""

    return ItemDecision.model_validate(fields)


def build_analysis_result(**fields: Any) -> Any:
    return AnalysisResult.model_validate(fields)


def parse_analysis_result(payload: dict[str, Any] | str) -> Any:
    if isinstance(payload, str):
        return AnalysisResult.model_validate_json(payload)
    return AnalysisResult.model_validate(payload)


def as_plain(result: Any) -> dict[str, Any]:
    """JSON-ready dict for any contract object (W3 or mirror)."""

    dumped: dict[str, Any] = result.model_dump(mode="json")
    return dumped


def decision_value(item: Any) -> str:
    value = item.decision
    return str(getattr(value, "value", value))

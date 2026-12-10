"""Public contracts of the reporting-guideline (RG) pipeline.

Binding specification: ``docs/pivot/06-interface-contracts.md`` section 3.
W4 (evaluation) and W5 (UI)
code against these models. Fields beyond the contract are additive and always have defaults, so a
consumer that only knows the contract fields keeps working. Do not rename or remove a contract field
without a dated change note in the contract file.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

PAIR_IDS: tuple[str, ...] = ("spirit-2013-2025", "consort-2010-2025", "prisma-2009-2020")


class RGModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# --------------------------------------------------------------------------------------------
# Enums
# --------------------------------------------------------------------------------------------


class Decision(StrEnum):
    REUSE_AS_IS = "REUSE_AS_IS"
    REUSE_WITH_NEW_CONTEXT = "REUSE_WITH_NEW_CONTEXT"
    REUSE_AFTER_METADATA_REPAIR = "REUSE_AFTER_METADATA_REPAIR"
    BREAK_LINEAGE_AND_REAUTHOR = "BREAK_LINEAGE_AND_REAUTHOR"
    ADD_REQUIRED_CONTENT = "ADD_REQUIRED_CONTENT"
    DO_NOT_REUSE = "DO_NOT_REUSE"
    HUMAN_EXPERT_REVIEW = "HUMAN_EXPERT_REVIEW"


class Severity(StrEnum):
    INFORMATIONAL = "informational"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    BLOCKING = "blocking"
    UNRESOLVED = "unresolved"


class ChangeType(StrEnum):
    UNCHANGED = "UNCHANGED"
    RENUMBERED = "RENUMBERED"
    REVISED = "REVISED"
    MERGED_INTO = "MERGED_INTO"
    SPLIT_INTO = "SPLIT_INTO"
    REMOVED = "REMOVED"
    ADDED = "ADDED"


class ExecutionStatus(StrEnum):
    COMPLETED = "completed"
    ABSTAINED = "abstained"
    FAILED = "failed"
    NOT_APPLICABLE = "not_applicable"


class EnforcementMode(StrEnum):
    HARD = "hard"
    ADVISORY = "advisory"
    SEMANTIC_SIGNAL = "semantic_signal"
    DISABLED = "disabled"


class ReviewStatus(StrEnum):
    CANDIDATE = "candidate"
    SOURCE_VERIFIED = "source_verified"
    AUTHOR_ADJUDICATED_FOR_DEMO = "author_adjudicated_for_demo"
    REJECTED = "rejected"


TraceKind = Literal["deterministic", "model"]

# Decisions that mean "the legacy text cannot simply be reused unchanged" (used for unsafe-FNR).
ACTION_DECISIONS: frozenset[Decision] = frozenset(Decision) - {Decision.REUSE_AS_IS}


# --------------------------------------------------------------------------------------------
# Input document (contract section 2, read by W3 from W2 files)
# --------------------------------------------------------------------------------------------


class RGSentence(RGModel):
    model_config = ConfigDict(extra="ignore")

    sid: str = Field(min_length=1, max_length=64)
    section: str | None = None
    text: str
    section_path: tuple[str, ...] = ()  # additive: full heading path when the parser knows it
    is_header: bool = False  # additive: the sentence is a heading line


class RGDocumentSource(BaseModel):
    model_config = ConfigDict(extra="allow")

    dataset: str | None = None
    pmcid: str | None = None
    license: str | None = None


class RGDocument(BaseModel):
    # extra="ignore": W2 may add descriptive fields; they never reach inference.
    model_config = ConfigDict(extra="ignore")

    doc_id: str = Field(min_length=1, max_length=128)
    pair_id: str
    doc_type: str = Field(description="protocol | results | review | uploaded")
    title: str | None = None
    source: RGDocumentSource = Field(default_factory=RGDocumentSource)
    sentences: list[RGSentence]

    @model_validator(mode="after")
    def _unique_sids(self) -> RGDocument:
        sids = [sentence.sid for sentence in self.sentences]
        if len(sids) != len(set(sids)):
            raise ValueError("sentence ids must be unique within a document")
        return self


# --------------------------------------------------------------------------------------------
# Output (contract section 3)
# --------------------------------------------------------------------------------------------


class StandardEvidence(RGModel):
    source_id: str
    locator: str
    quote: str | None = None


class Repair(RGModel):
    action_code: str
    description: str


class TraceStep(RGModel):
    step: str
    kind: TraceKind
    detail: str
    # Additive: structured payload (rule ids, edge ids, statuses). Never full document text.
    data: dict[str, JsonValue] = Field(default_factory=dict)


class ItemDecision(RGModel):
    pair_id: str
    doc_id: str
    target_item: str | None
    legacy_item: str | None
    change_type: str | None
    decision: Decision
    severity: Severity
    evidence_sids: list[str] = Field(default_factory=list)
    standard_evidence: list[StandardEvidence] = Field(default_factory=list)
    rule_ids: list[str] = Field(default_factory=list)
    rationale: str
    repair: Repair
    confidence: float = Field(ge=0.0, le=1.0)
    abstained: bool = False
    abstain_reason: str | None = None
    # Additive: where an abstention came from. model_* = the model itself abstained;
    # confidence_threshold = a model confidence below the configured threshold;
    # tagging_failure = tagging batches failed (not an abstention by the model).
    abstention_source: (
        Literal["model_tagging", "model_semantic", "confidence_threshold", "tagging_failure"] | None
    ) = None
    human_review_required: bool = False
    trace: list[TraceStep] = Field(default_factory=list)

    # Additive fields.
    legacy_items: list[str] = Field(
        default_factory=list, description="All legacy items (several for MERGED_INTO)."
    )
    crosswalk_edge_ids: list[str] = Field(default_factory=list)
    basis: EnforcementMode | Literal["default"] = Field(
        default="default",
        description="Strongest enforcement mode that actually drove the decision.",
    )
    uncertainty: str | None = None

    @model_validator(mode="after")
    def _abstention_consistent(self) -> ItemDecision:
        if self.abstained and not self.abstain_reason:
            raise ValueError("abstained decision requires abstain_reason")
        if not self.abstained and self.abstain_reason:
            raise ValueError("abstain_reason is only allowed when abstained")
        if self.target_item is None and self.legacy_item is None:
            raise ValueError("a decision needs a target_item or a legacy_item")
        return self


class TagAssignment(RGModel):
    sid: str
    old_item: str
    confidence: float = Field(ge=0.0, le=1.0)


class GraphNodeView(RGModel):
    id: str
    kind: str  # item_old | item_new | evidence | sentence | stale_pattern | source
    label: str
    data: dict[str, JsonValue] = Field(default_factory=dict)


class GraphEdgeView(RGModel):
    id: str
    source: str
    target: str
    kind: str  # change edge type, TAGGED_AS, EVIDENCED_BY, MATCHES_PATTERN, ...
    data: dict[str, JsonValue] = Field(default_factory=dict)


class GraphView(RGModel):
    nodes: list[GraphNodeView] = Field(default_factory=list)
    edges: list[GraphEdgeView] = Field(default_factory=list)


class Usage(RGModel):
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0
    # Additive: estimate from LLM_PRICE_*_PER_MTOK when configured; None otherwise.
    estimated_cost_usd: float | None = None


class ModelCallRecord(RGModel):
    """One model interaction. Failures are recorded here and never become decisions."""

    stage: Literal["tagging", "semantic", "baseline", "other"]
    status: ExecutionStatus
    prompt_id: str
    prompt_digest: str
    request_digest: str
    model_name: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0
    error: str | None = None
    # Why a failed call failed. invalid_output = reply did not parse or validate against the schema.
    failure_kind: (
        Literal["invalid_output", "unsupported_citation", "provider", "transport", "config"] | None
    ) = None
    # Invalid replies discarded and re-asked within this call (LLM_INVALID_OUTPUT_RETRIES).
    invalid_output_retries: int = 0


class StaleReference(RGModel):
    """A deterministic stale-version reference found anywhere in the document."""

    sid: str
    pattern_id: str
    match: str
    effective_mode: str
    pending_adjudication: bool = False
    repair: str | None = None
    linked_items: list[str] = Field(
        default_factory=list, description="Target items whose decision repairs this reference."
    )


class AnalysisResult(RGModel):
    analysis_id: str
    system_id: str = "regbridge"
    doc_id: str
    pair_id: str
    decisions: list[ItemDecision] = Field(default_factory=list)
    tagging: list[TagAssignment] = Field(default_factory=list)
    graph: GraphView = Field(default_factory=GraphView)
    usage: Usage = Field(default_factory=Usage)
    config_digest: str
    execution_status: ExecutionStatus

    # Additive fields.
    created_at: str | None = None  # UTC ISO-8601
    model_mode: Literal["fixture", "live", "none"] = "none"
    model_name: str | None = None
    model_settings: dict[str, JsonValue] = Field(
        default_factory=dict, description="Model profile settings (no secrets)."
    )
    options: dict[str, JsonValue] = Field(default_factory=dict)
    model_calls: list[ModelCallRecord] = Field(default_factory=list)
    governance_notes: list[str] = Field(default_factory=list)
    failed_items: list[str] = Field(
        default_factory=list,
        description="Units whose required model step failed; they have no decision.",
    )
    stale_references: list[StaleReference] = Field(default_factory=list)
    # Additive: the parsed document, set only for pasted-text and JATS uploads (corpus documents
    # are served by GET /documents/{id}), so the UI can show and highlight their sentences.
    document: RGDocument | None = None
    warnings: list[str] = Field(default_factory=list)
    trace: list[TraceStep] = Field(default_factory=list)


class AnalyzeOptions(RGModel):
    """Ablation switches (contract) plus bounded run settings (additive)."""

    use_graph: bool = True
    use_rules: bool = True
    use_semantic: bool = True
    use_abstention: bool = True

    tagging_batch_size: int = Field(default=25, ge=1, le=200)  # same for every profile
    tagging_prompt: Literal["tagging.v1.md", "tagging.v2.md"] = "tagging.v2.md"
    semantic_prompt: Literal["semantic.v1.md", "semantic.v2.md"] = "semantic.v2.md"
    max_sentences: int = Field(default=1500, ge=1, le=10000)
    tag_confidence_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    semantic_confidence_threshold: float = Field(default=0.6, ge=0.0, le=1.0)
    system_id: str = "regbridge"


# --------------------------------------------------------------------------------------------
# HTTP request bodies
# --------------------------------------------------------------------------------------------


class AnalyzeRequest(RGModel):
    pair_id: str
    doc_id: str | None = None
    text: str | None = None  # size limits are enforced by the route (413), not here
    jats_xml: str | None = None
    doc_type: str | None = None
    options: AnalyzeOptions = Field(default_factory=AnalyzeOptions)

    @model_validator(mode="after")
    def _one_input(self) -> AnalyzeRequest:
        given = [value for value in (self.doc_id, self.text, self.jats_xml) if value]
        if len(given) != 1:
            raise ValueError("provide exactly one of doc_id, text or jats_xml")
        return self


__all__ = [
    "ACTION_DECISIONS",
    "PAIR_IDS",
    "AnalysisResult",
    "AnalyzeOptions",
    "AnalyzeRequest",
    "ChangeType",
    "Decision",
    "EnforcementMode",
    "ExecutionStatus",
    "GraphEdgeView",
    "GraphNodeView",
    "GraphView",
    "ItemDecision",
    "ModelCallRecord",
    "RGDocument",
    "RGDocumentSource",
    "RGSentence",
    "Repair",
    "ReviewStatus",
    "Severity",
    "StaleReference",
    "StandardEvidence",
    "TagAssignment",
    "TraceStep",
    "Usage",
]

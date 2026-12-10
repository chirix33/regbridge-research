"""Shared system interface, output validation and contract conversion for all systems."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, StrictStr, ValidationError

from app.rg_eval.contract import build_analysis_result, build_item_decision
from app.rg_eval.data import Document, GuidelinePair, sha256_json
from app.rg_eval.llm import ChatModel, ModelTransportError, Usage, extract_json

# Deterministic severity/repair for baselines whose models output only a decision. Documented in
# the paper as a baseline convention; RegBridge takes severity and repair from its own rules.
SEVERITY_BY_DECISION = {
    "REUSE_AS_IS": "informational",
    "REUSE_WITH_NEW_CONTEXT": "low",
    "REUSE_AFTER_METADATA_REPAIR": "low",
    "BREAK_LINEAGE_AND_REAUTHOR": "high",
    "ADD_REQUIRED_CONTENT": "high",
    "DO_NOT_REUSE": "high",
    "HUMAN_EXPERT_REVIEW": "unresolved",
}
ACTION_BY_DECISION = {
    "REUSE_AS_IS": "NO_MATERIAL_REPAIR",
    "REUSE_WITH_NEW_CONTEXT": "UPDATE_CHECKLIST_LOCATION",
    "REUSE_AFTER_METADATA_REPAIR": "REPAIR_STALE_REFERENCES",
    "BREAK_LINEAGE_AND_REAUTHOR": "RESTRUCTURE_FOR_NEW_ITEMS",
    "ADD_REQUIRED_CONTENT": "AUTHOR_NEW_CONTENT",
    "DO_NOT_REUSE": "REMOVE_FROM_TARGET",
    "HUMAN_EXPERT_REVIEW": "ESCALATE_TO_HUMAN_REVIEW",
}


@dataclass
class SystemConfig:
    system_id: str
    model_profile: str | None
    alignment_mode: str = "mapping"
    max_input_tokens: int | None = None
    max_output_tokens: int | None = None
    seed: int = 20261206
    extra: dict[str, Any] = field(default_factory=dict)

    def public(self) -> dict[str, Any]:
        return {
            "system_id": self.system_id,
            "model_profile": self.model_profile,
            "alignment_mode": self.alignment_mode,
            "max_input_tokens": self.max_input_tokens,
            "max_output_tokens": self.max_output_tokens,
            "seed": self.seed,
            "extra": self.extra,
        }

    def digest(self) -> str:
        return sha256_json(self.public())


@dataclass
class ItemIssue:
    item_id: str | None
    kind: str  # invalid_decision | unsupported_citation | unknown_item | duplicate | missing | ...
    detail: str = ""


@dataclass
class RunLog:
    """Per-document execution record kept beside predictions (contract stays clean)."""

    doc_id: str
    system_id: str
    issues: list[ItemIssue] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    attempts: int = 0
    invalid_responses: int = 0
    trace: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "doc_id": self.doc_id,
            "system_id": self.system_id,
            "issues": [issue.__dict__ for issue in self.issues],
            "failures": self.failures,
            "attempts": self.attempts,
            "invalid_responses": self.invalid_responses,
            "trace": self.trace,
        }


@dataclass
class SystemOutput:
    result: Any  # contract AnalysisResult
    log: RunLog


class System(Protocol):
    config: SystemConfig

    async def run(self, doc: Document, pair: GuidelinePair) -> SystemOutput: ...


DecisionLiteral = Literal[
    "REUSE_AS_IS",
    "REUSE_WITH_NEW_CONTEXT",
    "REUSE_AFTER_METADATA_REPAIR",
    "BREAK_LINEAGE_AND_REAUTHOR",
    "ADD_REQUIRED_CONTENT",
    "DO_NOT_REUSE",
    "HUMAN_EXPERT_REVIEW",
]


class DecisionRow(BaseModel):
    """Pydantic validation of one model decision row (schema-in-prompt replies)."""

    model_config = ConfigDict(extra="ignore")

    item_id: str
    decision: DecisionLiteral
    evidence_sids: list[StrictStr] = Field(default_factory=list)
    rationale: str = ""
    repair: str = ""
    confidence: float = Field(ge=0.0, le=1.0)
    abstain: bool = False
    abstain_reason: str | None = None


FREE_TEXT_FIELDS = ("rationale", "repair")


def normalize_free_text(raw: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Tolerate non-string values in unscored free-text fields (same rule for every system).

    ``rationale`` and ``repair`` are explanations, not decisions: null becomes "", an object
    becomes its ``description``/``text`` (else compact JSON), a list is joined. Each coercion is
    logged as a ``coerced_free_text`` issue (not invalid output). Decision, item, evidence and
    confidence fields stay strict.
    """

    out = dict(raw)
    coerced: list[str] = []
    for name in FREE_TEXT_FIELDS:
        value = out.get(name)
        if value is None and name in out:
            out[name] = ""
        elif isinstance(value, dict):
            text = value.get("description") or value.get("text")
            out[name] = str(text) if text else json.dumps(value, separators=(",", ":"))
        elif isinstance(value, list):
            out[name] = "; ".join(str(v) for v in value)
        else:
            continue
        coerced.append(f"{name}:{type(value).__name__}")
    return out, coerced


# Issue kinds counted as invalid_output (everything except a simply missing answer).
INVALID_OUTPUT_KINDS = frozenset(
    {"invalid_output", "unsupported_citation", "unknown_item", "malformed", "duplicate_conflict"}
)


@dataclass
class ParsedItems:
    decisions: list[Any]
    issues: list[ItemIssue]


def convert_model_items(
    raw_items: Any,
    *,
    doc: Document,
    pair: GuidelinePair,
    expected_ids: list[str],
    supplied_sids: set[str],
    trace_step: str,
) -> ParsedItems:
    """Validate model decision rows and convert them to contract ItemDecisions.

    Invalid rows (unknown item, outside-vocabulary decision, unsupported citation, bad
    confidence, duplicates) are recorded as issues and never converted into a decision.
    Expected items with no valid row are recorded as ``missing``.
    """

    issues: list[ItemIssue] = []
    by_id: dict[str, Any] = {}
    conflicted: set[str] = set()
    new_ids = {item.id for item in pair.items_new}
    expected = set(expected_ids)
    if not isinstance(raw_items, list):
        return ParsedItems([], [ItemIssue(None, "malformed", "decisions is not a list")])
    for raw in raw_items:
        if not isinstance(raw, dict):
            issues.append(ItemIssue(None, "malformed", "row is not an object"))
            continue
        item_id = str(raw.get("item_id", "")).strip()
        if item_id not in expected:
            issues.append(ItemIssue(item_id or None, "unknown_item"))
            continue
        raw, coerced = normalize_free_text(raw)
        if coerced:
            issues.append(ItemIssue(item_id, "coerced_free_text", ",".join(coerced)))
        try:
            parsed = DecisionRow.model_validate(raw)
        except ValidationError as error:
            first = error.errors()[0]
            where = ".".join(str(x) for x in first.get("loc", ()))
            issues.append(ItemIssue(item_id, "invalid_output", f"{where}: {first.get('type')}"))
            continue
        decision = parsed.decision
        sids = list(parsed.evidence_sids)
        unsupported = [s for s in sids if s not in supplied_sids]
        if unsupported:
            issues.append(ItemIssue(item_id, "unsupported_citation", ",".join(unsupported[:5])))
            continue
        confidence = parsed.confidence
        abstained = parsed.abstain
        reason = parsed.abstain_reason
        is_target = item_id in new_ids
        target = item_id if is_target else None
        legacy: str | None
        if is_target:
            linked = [e.old_item for e in pair.edges_into(item_id) if e.old_item]
            legacy = linked[0] if len(linked) == 1 else None
        else:
            legacy = item_id
        row = {
            "pair_id": pair.pair_id,
            "doc_id": doc.doc_id,
            "target_item": target,
            "legacy_item": legacy,
            "change_type": pair.change_type_for_target(target, legacy),
            "decision": decision,
            "severity": SEVERITY_BY_DECISION[decision],
            "evidence_sids": sids,
            "standard_evidence": [],
            "rule_ids": [],
            "rationale": parsed.rationale[:2000],
            "repair": {
                "action_code": ACTION_BY_DECISION[decision],
                "description": parsed.repair[:1000],
            },
            "confidence": confidence,
            "abstained": abstained,
            "abstain_reason": (str(reason) if reason else "model abstained") if abstained else None,
            "human_review_required": abstained or decision == "HUMAN_EXPERT_REVIEW",
            "trace": [{"step": trace_step, "kind": "model", "detail": "model decision row"}],
        }
        if item_id in by_id or item_id in conflicted:
            previous = by_id.pop(item_id, None)
            if previous is not None and previous["decision"] == decision:
                by_id[item_id] = previous
                continue
            conflicted.add(item_id)
            issues.append(ItemIssue(item_id, "duplicate_conflict"))
            continue
        by_id[item_id] = row
    for item_id in expected_ids:
        if item_id not in by_id and item_id not in conflicted:
            if not any(issue.item_id == item_id for issue in issues):
                issues.append(ItemIssue(item_id, "missing"))
    decisions = [build_item_decision(**by_id[i]) for i in expected_ids if i in by_id]
    return ParsedItems(decisions, issues)


INVALID_OUTPUT_RETRIES = 1
"""Re-asks after an invalid (unparseable or schema-invalid) model reply, for every model-based
system: the prompted baselines through ``call_json`` and every RegBridge variant through W3's
``LLMSettings.invalid_output_retries`` (``systems.regbridge.settings_for``)."""


async def call_json(
    model: ChatModel,
    messages: list[dict[str, Any]],
    *,
    json_schema: dict[str, Any] | None,
    usage: Usage,
    log: RunLog,
    max_output_tokens: int | None,
    invalid_retries: int = INVALID_OUTPUT_RETRIES,
) -> Any | None:
    """Call the model for JSON; one retry on unparseable output. Returns None on failure.

    Transport failures and unparseable output are recorded in ``log``; they never become
    decisions.
    """

    for _attempt in range(invalid_retries + 1):
        log.attempts += 1
        try:
            response = await model.chat(
                messages, json_schema=json_schema, max_output_tokens=max_output_tokens
            )
        except ModelTransportError as error:
            log.failures.append(f"transport: {error}")
            return None
        usage.add(response.usage)
        try:
            return extract_json(response.content)
        except (ValueError, json.JSONDecodeError):
            log.invalid_responses += 1
            if response.finish_reason == "length":
                log.failures.append("output truncated at max_output_tokens")
                return None
    log.failures.append("unparseable model output after retry")
    return None


def make_result(
    *,
    system_id: str,
    doc: Document,
    pair: GuidelinePair,
    decisions: list[Any],
    usage: Usage,
    config_digest: str,
    status: str,
    tagging: list[dict[str, Any]] | None = None,
    graph: dict[str, Any] | None = None,
) -> Any:
    return build_analysis_result(
        analysis_id=f"{system_id}-{doc.doc_id}-{uuid.uuid4().hex[:8]}",
        system_id=system_id,
        doc_id=doc.doc_id,
        pair_id=pair.pair_id,
        decisions=decisions,
        tagging=tagging or [],
        graph=graph or {"nodes": [], "edges": []},
        usage=usage.as_dict(),
        config_digest=config_digest,
        execution_status=status,
    )

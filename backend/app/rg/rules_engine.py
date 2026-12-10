"""Generic evaluator for the declarative rules in ``app/rg/rules/*.yaml``.

The evaluator knows predicates, enforcement modes and precedence. It does not know any guideline,
item or fixture: every fact it matches is computed by querying the projected ``VersionGraph``.
"""

from __future__ import annotations

import hashlib
import string
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.rg.graph import ChangeEdge, PatternHit, SentenceTag, VersionGraph
from app.rg.schemas import Decision, Severity

RULES_DIR = Path(__file__).resolve().parent / "rules"
Op = Literal["eq", "ne", "in", "intersects", "not_intersects", "gte", "lte"]
Group = Literal["structural", "metadata", "semantic", "gate", "model_only", "default"]
Enforcement = Literal[
    "from_edges", "from_patterns", "advisory", "semantic_signal", "gate", "default"
]
SEMANTIC_FACT = "semantic"

MODE_RANK = {
    "hard": 4,
    "gate": 3,
    "advisory": 2,
    "semantic_signal": 1,
    "default": 0,
    "disabled": -1,
}
SEVERITY_RANK = {
    Severity.INFORMATIONAL: 0,
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.BLOCKING: 4,
    Severity.UNRESOLVED: 5,
}
NON_REUSE = {Decision.DO_NOT_REUSE, Decision.BREAK_LINEAGE_AND_REAUTHOR}
DECISIVE = ("adequate", "partial", "absent")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RepairSpec(_Strict):
    action_code: str
    description: str


class Effect(_Strict):
    decision: Decision
    severity: Severity
    confidence: float = Field(ge=0, le=1)
    repair: RepairSpec
    rationale: str
    human_review: bool = False
    abstain: str | None = None


class Rule(_Strict):
    id: str
    group: Group
    description: str
    when: tuple[tuple[str, Op, Any], ...]
    enforcement: Enforcement
    precedence: int
    effect: Effect
    abstention: bool = False
    # What an abstention by this rule rests on (data, not code): see pipeline._abstention_source.
    abstention_basis: Literal["tagging", "tag_confidence", "semantic"] | None = None

    @field_validator("when", mode="before")
    @classmethod
    def _triples(cls, value: Any) -> Any:
        return [tuple(item) for item in value or []]

    @property
    def uses_semantic(self) -> bool:
        return any(fact == SEMANTIC_FACT for fact, _, _ in self.when)

    @property
    def wants_semantic_verdict(self) -> bool:
        """True when the rule can fire on a substantive verdict (not only on an abstention)."""
        for fact, op, value in self.when:
            if fact != SEMANTIC_FACT:
                continue
            accepted = {v for v in DECISIVE if _holds(v, op, value)}
            if not accepted:
                return False
        return self.uses_semantic


class RuleSet(_Strict):
    ruleset: str
    version: str
    rules: tuple[Rule, ...]
    digest: str = ""


@lru_cache(maxsize=4)
def load_rules(directory: str = str(RULES_DIR)) -> RuleSet:
    rules: list[Rule] = []
    hasher = hashlib.sha256()
    names: list[str] = []
    version = "0"
    for path in sorted(Path(directory).glob("*.yaml")):
        raw = path.read_bytes()
        hasher.update(path.name.encode() + b"\0" + raw)
        payload = yaml.safe_load(raw.decode("utf-8"))
        names.append(str(payload["ruleset"]))
        version = str(payload["version"])
        rules.extend(Rule.model_validate(rule) for rule in payload["rules"])
    ids = [rule.id for rule in rules]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate rule ids")
    if not any(rule.group == "default" for rule in rules):
        raise ValueError("a default rule is required")
    return RuleSet(
        ruleset="+".join(names), version=version, rules=tuple(rules), digest=hasher.hexdigest()
    )


# --------------------------------------------------------------------------------------------
# Units and facts
# --------------------------------------------------------------------------------------------


@dataclass
class SemanticVerdict:
    status: Literal["adequate", "partial", "absent", "abstained", "failed", "not_run"]
    confidence: float = 0.0
    evidence_sids: list[str] = field(default_factory=list)
    missing: str | None = None
    rationale: str | None = None
    abstain_reason: str | None = None
    # For an abstained verdict: the model abstained itself, or its confidence fell below threshold.
    abstain_source: Literal["model", "confidence_threshold"] | None = None


@dataclass
class Unit:
    unit_id: str
    kind: Literal["target", "removed_legacy"]
    target_item: str | None
    legacy_items: list[str]
    changes: list[ChangeEdge]
    tags: list[SentenceTag]  # all tags on the unit's legacy items (or the target, no-graph)
    stale_hits: list[PatternHit]

    def text_tags(self, threshold: float) -> list[SentenceTag]:
        return [tag for tag in self.tags if tag.confidence >= threshold]


def build_units(graph: VersionGraph, *, include_removed: bool) -> list[Unit]:
    units: list[Unit] = []
    for item in sorted(graph.new_items()):
        if graph.structural:
            changes = graph.incoming_changes(item)
            legacy = sorted({change.old_item for change in changes if change.old_item})
            tags = [tag for old in legacy for tag in graph.tagged_sentences(old, old=True)]
        else:
            changes, legacy = [], []
            tags = graph.tagged_sentences(item, old=False)
        units.append(Unit(f"target:{item}", "target", item, legacy, changes, tags, []))
    if include_removed:
        for old in graph.removed_old_items():
            changes = [c for c in graph.outgoing_changes(old) if c.change_type == "REMOVED"]
            units.append(
                Unit(
                    f"removed:{old}",
                    "removed_legacy",
                    None,
                    [old],
                    changes,
                    graph.tagged_sentences(old, old=True),
                    [],
                )
            )
    return units


def _number(item_id: str) -> str:
    return item_id.split(":", 1)[-1]


def unit_facts(
    unit: Unit,
    graph: VersionGraph,
    *,
    mode: str,
    tag_threshold: float,
    tagging_complete: bool,
    semantic: SemanticVerdict,
) -> dict[str, Any]:
    text_tags = unit.text_tags(tag_threshold)
    low = [tag for tag in unit.tags if tag.confidence < tag_threshold]
    text_sids = sorted({tag.sid for tag in text_tags})
    unit.stale_hits = graph.pattern_hits_for(text_sids)
    if graph.structural:
        change_types = sorted({change.change_type for change in unit.changes})
        if unit.kind == "target" and not change_types:
            change_types = ["UNMAPPED"]
    else:
        change_types = ["UNKNOWN"]
    target_label = graph.item_label(unit.target_item, old=False) if unit.target_item else "-"
    legacy_labels = ", ".join(graph.item_label(item, old=True) for item in unit.legacy_items) or "-"
    semantic_clause = (
        f"; the model check judged existing text {semantic.status}"
        if semantic.status in {"partial", "absent"}
        else ""
    )
    return {
        "mode": mode,
        "unit_kind": unit.kind,
        "target_item": unit.target_item,
        "target_label": target_label,
        "target_number": _number(unit.target_item) if unit.target_item else None,
        "legacy_items": unit.legacy_items,
        "legacy_labels": legacy_labels,
        "change_types": change_types,
        "fan_in": len(unit.legacy_items),
        "number_changed": any(
            _number(item) != _number(unit.target_item or "") for item in unit.legacy_items
        ),
        "has_text": bool(text_tags),
        "has_low_conf_text": bool(low) and not text_tags,
        "low_conf_sids": ", ".join(sorted({tag.sid for tag in low})) or "-",
        "n_sids": len(text_sids),
        "text_sids": text_sids,
        "tagging_complete": tagging_complete,
        "substantive_revision": any(
            change.change_type == "REVISED" and change.listed_in_change_summary
            for change in unit.changes
        ),
        "has_conflict": any(change.conflict_group for change in unit.changes),
        "conflict_groups": sorted({c.conflict_group for c in unit.changes if c.conflict_group}),
        "has_stale": bool(unit.stale_hits),
        "stale_sids": ", ".join(sorted({hit.sid for hit in unit.stale_hits})) or "-",
        "stale_matches": ", ".join(sorted({f'"{hit.match}"' for hit in unit.stale_hits})) or "-",
        "stale_repair": " ".join(
            sorted({r for r in (graph.pattern_repair(h.pattern_id) for h in unit.stale_hits) if r})
        )
        or "Update the references to the current version.",
        "stale_patterns": ", ".join(sorted({hit.pattern_id for hit in unit.stale_hits})) or "-",
        "semantic": semantic.status,
        "semantic_sids": ", ".join(semantic.evidence_sids) or "-",
        "semantic_missing": semantic.missing or "see the new item wording",
        "semantic_abstain_reason": semantic.abstain_reason or "-",
        "semantic_clause": semantic_clause,
        "new_version": graph.pair.new_version,
        "old_version": graph.pair.old_version,
    }


# --------------------------------------------------------------------------------------------
# Evaluation and synthesis
# --------------------------------------------------------------------------------------------


def _holds(fact: Any, op: str, value: Any) -> bool:
    if op == "eq":
        return bool(fact == value)
    if op == "ne":
        return bool(fact != value)
    if op == "in":
        return fact in value
    if op == "intersects":
        return bool(set(fact or ()) & set(value))
    if op == "not_intersects":
        return not set(fact or ()) & set(value)
    if op == "gte":
        return fact is not None and fact >= value
    if op == "lte":
        return fact is not None and fact <= value
    raise ValueError(f"unknown op {op}")


def matches(rule: Rule, facts: Mapping[str, Any], *, skip_semantic: bool = False) -> bool:
    for fact, op, value in rule.when:
        if skip_semantic and fact == SEMANTIC_FACT:
            continue
        if fact not in facts:
            raise KeyError(f"rule {rule.id} uses unknown fact {fact!r}")
        if not _holds(facts[fact], op, value):
            return False
    return True


def enabled(rule: Rule, groups: set[str], use_abstention: bool) -> bool:
    return rule.group in groups and (use_abstention or not rule.abstention)


def needs_semantic(
    rules: RuleSet, facts: Mapping[str, Any], groups: set[str], use_abstention: bool
) -> bool:
    """True when some enabled rule could fire for this unit and depends on the semantic verdict."""
    return any(
        rule.wants_semantic_verdict
        and enabled(rule, groups, use_abstention)
        and matches(rule, facts, skip_semantic=True)
        for rule in rules.rules
    )


@dataclass(frozen=True)
class Fired:
    rule: Rule
    mode: str  # effective: hard | gate | advisory | semantic_signal | default | disabled
    pending_adjudication: bool


def _effective_mode(rule: Rule, unit: Unit) -> tuple[str, bool]:
    if rule.enforcement == "from_edges":
        modes = {change.effective_mode for change in unit.changes} or {"advisory"}
        pending = any(change.pending_adjudication for change in unit.changes)
        if modes == {"hard"}:
            return "hard", False
        if "disabled" in modes and len(modes) == 1:
            return "disabled", pending
        return "advisory", pending
    if rule.enforcement == "from_patterns":
        modes = {hit.effective_mode for hit in unit.stale_hits} or {"advisory"}
        pending = any(hit.pending_adjudication for hit in unit.stale_hits)
        return ("hard" if modes == {"hard"} else "advisory"), pending
    return rule.enforcement, False


def evaluate(
    rules: RuleSet, unit: Unit, facts: Mapping[str, Any], groups: set[str], use_abstention: bool
) -> list[Fired]:
    fired: list[Fired] = []
    for rule in rules.rules:
        if rule.group == "default" or not enabled(rule, groups, use_abstention):
            continue
        if matches(rule, facts):
            mode, pending = _effective_mode(rule, unit)
            if mode != "disabled":
                fired.append(Fired(rule, mode, pending))
    return fired


@dataclass
class Outcome:
    winner: Fired
    fired: list[Fired]
    decision: Decision
    severity: Severity
    basis: str
    escalated_from: Decision | None
    notes: list[str]


def synthesize(rules: RuleSet, fired: list[Fired]) -> Outcome:
    notes: list[str] = []
    if not fired:
        default = next(rule for rule in rules.rules if rule.group == "default")
        fired_default = Fired(default, "default", False)
        return Outcome(
            fired_default,
            [fired_default],
            default.effect.decision,
            default.effect.severity,
            "default",
            None,
            ["no rule matched"],
        )
    primary_candidates = [item for item in fired if item.mode != "semantic_signal"]
    semantic_candidates = [item for item in fired if item.mode == "semantic_signal"]
    primary = max(
        primary_candidates, key=lambda f: (MODE_RANK[f.mode], f.rule.precedence), default=None
    )
    semantic = max(
        semantic_candidates,
        key=lambda f: (SEVERITY_RANK[f.rule.effect.severity], f.rule.precedence),
        default=None,
    )
    if primary is None:
        winner = semantic
    elif (
        semantic is not None
        and primary.mode != "gate"
        and SEVERITY_RANK[semantic.rule.effect.severity]
        > SEVERITY_RANK[primary.rule.effect.severity]
    ):
        winner = semantic
        notes.append(
            f"semantic signal {semantic.rule.id} escalated severity over "
            f"{primary.rule.id} ({primary.mode})"
        )
    else:
        winner = primary
        if semantic is not None:
            notes.append(
                f"semantic signal {semantic.rule.id} did not override "
                f"{primary.rule.id} ({primary.mode})"
            )
    assert winner is not None
    decision = winner.rule.effect.decision
    severity = winner.rule.effect.severity
    escalated_from: Decision | None = None
    # Informational outcomes (e.g. a removed item with no legacy text) affect no content.
    if decision in NON_REUSE and winner.mode != "hard" and severity is not Severity.INFORMATIONAL:
        escalated_from = decision
        decision = Decision.HUMAN_EXPERT_REVIEW
        reason = (
            "supporting crosswalk edges await author adjudication"
            if winner.pending_adjudication
            else "the rule basis is not hard"
        )
        notes.append(
            f"{escalated_from.value} needs a hard basis; escalated to human review because {reason}"
        )
    return Outcome(winner, fired, decision, severity, winner.mode, escalated_from, notes)


class _SafeDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return "?"


def render(template: str, facts: Mapping[str, Any]) -> str:
    values = _SafeDict(
        {
            key: (", ".join(map(str, value)) if isinstance(value, list) else value)
            for key, value in facts.items()
        }
    )
    return string.Formatter().vformat(template, (), values)


def groups_for(use_rules: bool) -> set[str]:
    if use_rules:
        return {"structural", "metadata", "semantic", "gate", "model_only", "default"}
    return {"model_only", "default"}


def fired_ids(fired: Iterable[Fired]) -> list[str]:
    return [item.rule.id for item in fired]

from __future__ import annotations

import re
from pathlib import Path

import pytest
from app.rg.graph import SentenceTag, VersionGraph
from app.rg.rules_engine import (
    RULES_DIR,
    Fired,
    load_rules,
    needs_semantic,
    synthesize,
)
from app.rg.schemas import Decision, Severity
from app.rg.standards import load_pair

from .conftest import GUIDELINES, PAIR, copy_guidelines


def _graph() -> VersionGraph:
    return VersionGraph.build(load_pair(PAIR, GUIDELINES))


def test_graph_is_typed_and_deterministic() -> None:
    first, second = _graph(), _graph()
    assert sorted(first.g.nodes) == sorted(second.g.nodes)
    assert sorted(first.g.edges(keys=True)) == sorted(second.g.edges(keys=True))
    assert first.integrity_errors() == []
    kinds = {data["kind"] for _, data in first.g.nodes(data=True)}
    assert {"item_old", "item_new", "void", "evidence", "stale_pattern", "source"} <= kinds


def test_graph_queries_follow_crosswalk() -> None:
    graph = _graph()
    merged = graph.incoming_changes("SPIRIT-2025:6")
    assert {c.old_item for c in merged} == {"SPIRIT-2013:5a", "SPIRIT-2013:5b"}
    assert {c.change_type for c in merged} == {"MERGED_INTO"}
    assert {c.new_item for c in graph.outgoing_changes("SPIRIT-2013:4")} == {
        "SPIRIT-2025:5a",
        "SPIRIT-2025:5b",
    }
    assert graph.removed_old_items() == ["SPIRIT-2013:7"]
    added = graph.incoming_changes("SPIRIT-2025:2")
    assert [c.change_type for c in added] == ["ADDED"] and added[0].old_item is None
    assert graph.incoming_changes("SPIRIT-2025:8") == []


def test_projection_keeps_model_edges_candidate() -> None:
    from app.rg.corpus import load_document

    graph = _graph()
    document = load_document("toy-prot-0001")
    graph.project_document(document, [SentenceTag("s0003", "SPIRIT-2013:3", 0.8)])
    hits = graph.apply_stale_patterns(document)
    assert {hit.sid for hit in hits} == {"s0003", "s0008"}
    assert [t.sid for t in graph.tagged_sentences("SPIRIT-2013:3")] == ["s0003"]
    assert graph.integrity_errors() == []
    # Tampering with governance on a model edge is caught.
    _, _, data = next(e for e in graph.g.edges(data=True) if e[2]["kind"] == "TAGGED_AS")
    data["review_status"] = "author_adjudicated_for_demo"
    assert any("candidate" in error for error in graph.integrity_errors())


@pytest.mark.parametrize("status", ["author_adjudicated_for_demo", "source_verified"])
def test_effective_hard_requires_review_in_graph(tmp_path: Path, status: str) -> None:
    root = copy_guidelines(tmp_path, review_status=status)
    graph = VersionGraph.build(load_pair(PAIR, root))
    assert graph.integrity_errors() == []
    modes = {
        d["edge_id"]: d["effective_mode"] for _, _, d in graph.g.edges(data=True) if "edge_id" in d
    }
    assert modes["xw-t-01"] == "hard" and modes["xw-t-08"] == "advisory"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("review_status", "candidate"),
        ("review_status", "rejected"),
        ("verification_basis", "author_interpretation"),
    ],
)
def test_graph_flags_hard_without_reviewed_basis(tmp_path: Path, field: str, value: str) -> None:
    root = copy_guidelines(tmp_path, review_status="source_verified")
    graph = VersionGraph.build(load_pair(PAIR, root))
    data = next(d for _, _, d in graph.g.edges(data=True) if d.get("effective_mode") == "hard")
    data[field] = value
    assert any("without a reviewed hard basis" in error for error in graph.integrity_errors())


def test_rules_are_declarative_without_item_literals() -> None:
    rules = load_rules()
    assert len(rules.digest) == 64
    item_literal = re.compile(r"(SPIRIT|CONSORT|PRISMA)-\d{4}:|toy-|scctm-")
    for path in [*RULES_DIR.glob("*.yaml"), *Path(RULES_DIR).parent.glob("*.py")]:
        assert not item_literal.search(path.read_text(encoding="utf-8")), path.name


def _fired(rule_id: str, mode: str) -> Fired:
    rule = next(r for r in load_rules().rules if r.id == rule_id)
    return Fired(rule, mode, pending_adjudication=mode == "advisory")


def test_hard_rule_is_not_overridden_by_equal_severity_semantic() -> None:
    outcome = synthesize(
        load_rules(),
        [
            _fired("RG-META-STALE-REFERENCE", "hard"),
            _fired("RG-SEM-REVISED-ADEQUATE-NEW-NUMBER", "semantic_signal"),
        ],
    )
    assert outcome.decision is Decision.REUSE_AFTER_METADATA_REPAIR
    assert outcome.basis == "hard"


def test_semantic_can_escalate_but_not_lower() -> None:
    rules = load_rules()
    escalated = synthesize(
        rules,
        [
            _fired("RG-META-STALE-REFERENCE", "hard"),
            _fired("RG-SEM-REVISED-INADEQUATE", "semantic_signal"),
        ],
    )
    assert escalated.decision is Decision.ADD_REQUIRED_CONTENT
    kept = synthesize(
        rules,
        [_fired("RG-XW-REVISED-NO-TEXT", "hard"), _fired("RG-SEM-ADDED-FOUND", "semantic_signal")],
    )
    assert kept.decision is Decision.ADD_REQUIRED_CONTENT and kept.severity is Severity.HIGH


def test_gate_beats_advisory_and_semantic_never_beats_gate() -> None:
    rules = load_rules()
    outcome = synthesize(
        rules,
        [
            _fired("RG-XW-UNCHANGED-REUSE", "advisory"),
            _fired("RG-GATE-UNMAPPED-ITEM", "gate"),
            _fired("RG-SEM-REVISED-INADEQUATE", "semantic_signal"),
        ],
    )
    assert outcome.decision is Decision.HUMAN_EXPERT_REVIEW
    assert outcome.winner.rule.id == "RG-GATE-UNMAPPED-ITEM"


def test_non_hard_lineage_break_escalates_to_review() -> None:
    rules = load_rules()
    advisory = synthesize(rules, [_fired("RG-XW-SPLIT-RESTRUCTURE", "advisory")])
    assert advisory.decision is Decision.HUMAN_EXPERT_REVIEW
    assert advisory.escalated_from is Decision.BREAK_LINEAGE_AND_REAUTHOR
    hard = synthesize(rules, [_fired("RG-XW-SPLIT-RESTRUCTURE", "hard")])
    assert hard.decision is Decision.BREAK_LINEAGE_AND_REAUTHOR
    benign = synthesize(rules, [_fired("RG-XW-REMOVED-NO-TEXT", "advisory")])
    assert benign.decision is Decision.DO_NOT_REUSE  # informational: no content affected


def test_no_rule_falls_back_to_default_review() -> None:
    outcome = synthesize(load_rules(), [])
    assert outcome.decision is Decision.HUMAN_EXPERT_REVIEW and outcome.basis == "default"


def test_abstention_only_rules_do_not_request_semantic_checks() -> None:
    facts = {
        "unit_kind": "target",
        "change_types": ["UNCHANGED"],
        "has_text": True,
        "tagging_complete": True,
        "has_stale": False,
        "has_low_conf_text": False,
        "mode": "full",
        "semantic": "not_run",
        "number_changed": False,
        "substantive_revision": True,
        "has_conflict": False,
    }
    groups = {"structural", "metadata", "semantic", "gate", "model_only", "default"}
    assert not needs_semantic(load_rules(), facts, groups, True)
    assert needs_semantic(load_rules(), {**facts, "change_types": ["REVISED"]}, groups, True)
    assert needs_semantic(load_rules(), {**facts, "change_types": ["ADDED"]}, groups, True)

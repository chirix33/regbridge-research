from __future__ import annotations

from typing import Any

import pytest
from app.rg_eval import metrics as M
from app.rg_eval.data import GoldRow, load_pair


def gold(
    doc: str,
    target: str | None,
    legacy: str | None,
    decision: str,
    sids: tuple[str, ...] = (),
    tier: str = "M",
) -> GoldRow:
    return GoldRow(
        doc, "spirit-2013-2025", target, legacy, decision, sids, None, tier, "", "candidate"
    )


def pred(doc: str, decisions: list[dict[str, Any]], status: str = "completed") -> dict[str, Any]:
    return {
        "doc_id": doc,
        "pair_id": "spirit-2013-2025",
        "decisions": decisions,
        "execution_status": status,
        "usage": {},
        "tagging": [],
    }


def d(target: str | None, decision: str, legacy: str | None = None, **kw: Any) -> dict[str, Any]:
    return {
        "target_item": target,
        "legacy_item": legacy,
        "decision": decision,
        "evidence_sids": kw.get("sids", []),
        "abstained": kw.get("abstained", False),
        "human_review_required": kw.get("hr", False),
        "confidence": 0.7,
    }


def test_unsafe_fnr_and_no_output_never_become_decisions(world: dict[str, Any]) -> None:
    pairs = {"spirit-2013-2025": load_pair("spirit-2013-2025")}
    golds = [
        gold("a", "SPIRIT-2025:3", "SPIRIT-2013:2", "REUSE_WITH_NEW_CONTEXT"),
        gold("a", "SPIRIT-2025:6", None, "ADD_REQUIRED_CONTENT"),
        gold("a", "SPIRIT-2025:1", "SPIRIT-2013:1", "REUSE_AS_IS"),
        gold("b", "SPIRIT-2025:3", "SPIRIT-2013:2", "REUSE_WITH_NEW_CONTEXT"),
    ]
    preds = [
        pred(
            "a",
            [
                d("SPIRIT-2025:3", "REUSE_AS_IS"),  # unsafe
                d("SPIRIT-2025:6", "REUSE_AS_IS", abstained=True),  # abstained: not unsafe
                d("SPIRIT-2025:1", "REUSE_AS_IS"),
            ],
        ),
        pred("b", [], status="failed"),  # no output
    ]
    rows = M.join(golds, preds, pairs)
    report = M.score_rows(rows, seed=1, resamples=200)
    assert report["unsafe_fnr"]["numerator"] == 1
    assert report["unsafe_fnr"]["denominator"] == 3
    assert report["unsafe_fnr_worst_case"]["numerator"] == 2
    assert report["no_output"]["count"] == 1
    assert report["no_output"]["by_reason"] == {"failed": 1}
    failed_row = next(r for r in rows if r.doc_id == "b")
    assert failed_row.pred == M.NO_OUTPUT and not failed_row.unsafe
    assert report["abstention"]["abstentions"] == 1
    assert report["abstention"]["precision_warranted"] == 1.0


def test_conflicting_rows_are_not_resolved_into_a_decision(world: dict[str, Any]) -> None:
    pairs = {"spirit-2013-2025": load_pair("spirit-2013-2025")}
    golds = [gold("a", "SPIRIT-2025:5", None, "REUSE_WITH_NEW_CONTEXT")]
    preds = [
        pred(
            "a",
            [
                d("SPIRIT-2025:5", "REUSE_AS_IS", "SPIRIT-2013:4"),
                d("SPIRIT-2025:5", "ADD_REQUIRED_CONTENT", "SPIRIT-2013:9"),
            ],
        )
    ]
    rows = M.join(golds, preds, pairs)
    assert rows[0].pred == M.NO_OUTPUT
    assert rows[0].no_output_reason == "conflicting_rows"


def test_exact_legacy_match_preferred_for_merged_items(world: dict[str, Any]) -> None:
    pairs = {"spirit-2013-2025": load_pair("spirit-2013-2025")}
    golds = [gold("a", "SPIRIT-2025:5", "SPIRIT-2013:4", "BREAK_LINEAGE_AND_REAUTHOR")]
    preds = [
        pred(
            "a",
            [
                d("SPIRIT-2025:5", "BREAK_LINEAGE_AND_REAUTHOR", "SPIRIT-2013:4"),
                d("SPIRIT-2025:5", "REUSE_AS_IS", "SPIRIT-2013:9"),
            ],
        )
    ]
    rows = M.join(golds, preds, pairs)
    assert rows[0].pred == "BREAK_LINEAGE_AND_REAUTHOR"


def test_macro_f1_outside_class_and_evidence() -> None:
    rows = [
        M.RowEval(
            "a",
            "p",
            "M",
            "k1",
            "k1",
            None,
            "RENUMBERED",
            "REUSE_WITH_NEW_CONTEXT",
            "REUSE_WITH_NEW_CONTEXT",
            None,
            False,
            False,
            0.9,
            ("s1", "s2"),
            ("s1",),
        ),
        M.RowEval(
            "a",
            "p",
            "M",
            "k2",
            "k2",
            None,
            "UNCHANGED",
            "REUSE_AS_IS",
            "DO_NOT_REUSE",
            None,
            False,
            False,
            0.9,
            ("s3",),
            ("s3", "s4"),
        ),
        M.RowEval(
            "b",
            "p",
            "M",
            "k1",
            "k1",
            None,
            "UNCHANGED",
            "REUSE_AS_IS",
            "REUSE_AS_IS",
            None,
            False,
            False,
            0.9,
            (),
            (),
        ),
    ]
    c = M.classification(rows)
    assert c["classes"] == ["REUSE_AS_IS", "REUSE_WITH_NEW_CONTEXT"]
    # REUSE_AS_IS: P=1, R=0.5 -> F1=2/3; NEW_CONTEXT: F1=1
    assert c["macro_f1"] == pytest.approx((2 / 3 + 1) / 2)
    assert c["balanced_accuracy"] == pytest.approx(0.75)
    assert c["outside_class_predictions"] == {"DO_NOT_REUSE": 1}
    ev = M.evidence_scores(rows)
    assert ev["precision"] == pytest.approx(2 / 3)
    assert ev["recall"] == pytest.approx(2 / 3)


def test_clustered_wilson_is_at_least_as_wide_as_plain() -> None:
    clusters = {"a": (5, 5), "b": (0, 5), "c": (5, 5), "d": (0, 5)}
    rate = M.clustered_rate(clusters, seed=3, resamples=500)
    plain = rate["wilson_95"][1] - rate["wilson_95"][0]
    clustered = rate["wilson_clustered_95"][1] - rate["wilson_clustered_95"][0]
    assert rate["design_effect"] > 1
    assert clustered > plain
    assert rate["rate"] == 0.5


def test_paired_bootstrap_identical_systems_has_zero_difference() -> None:
    rows = [
        M.RowEval(doc, "p", "M", key, key, None, None, g, pr, None, False, False, None, (), ())
        for doc in ("a", "b", "c")
        for key, g, pr in [
            ("k1", "REUSE_AS_IS", "REUSE_AS_IS"),
            ("k2", "ADD_REQUIRED_CONTENT", "REUSE_AS_IS"),
        ]
    ]
    result = M.paired_bootstrap(rows, rows, resamples=200)
    assert result["macro_f1"]["diff"] == 0
    assert result["unsafe_fnr"]["ci95"] == [0, 0]
    assert result["unsafe_fnr"]["p_two_sided"] == 1.0


def test_paired_bootstrap_detects_better_system() -> None:
    def rows(correct: bool) -> list[M.RowEval]:
        return [
            M.RowEval(
                f"d{i}",
                "p",
                "M",
                "k",
                "k",
                None,
                None,
                "ADD_REQUIRED_CONTENT",
                "ADD_REQUIRED_CONTENT" if correct else "REUSE_AS_IS",
                None,
                False,
                False,
                None,
                (),
                (),
            )
            for i in range(20)
        ]

    result = M.paired_bootstrap(rows(True), rows(False), resamples=500)
    assert result["unsafe_fnr"]["diff"] == -1.0
    assert result["unsafe_fnr"]["p_two_sided"] < 0.01


def test_tagging_scores() -> None:
    preds = [
        {
            "doc_id": "a",
            "tagging": [
                {"sid": "s1", "old_item": "X:1", "confidence": 1},
                {"sid": "s2", "old_item": "X:2", "confidence": 1},
            ],
        }
    ]
    t = M.tagging_scores(preds, [("a", "s1", "X:1"), ("a", "s3", "X:3"), ("z", "s1", "X:1")], {"a"})
    assert t is not None and t["applicable"] is True
    # X:2 has no corpus labels, so it is outside the scored item set
    assert t["precision"] == 1.0 and t["recall"] == 0.5
    assert t["all_tags"]["precision"] == 0.5 and t["all_tags"]["recall"] == 0.5


def test_tagging_rule_scope_threshold_and_not_applicable() -> None:
    labels = [("spirit", "s1", "OLD:1"), ("spirit", "s2", "OLD:2"), ("spirit", "s5", "OLD:5")]
    coverage = {"OLD": {"OLD:1", "OLD:2", "OLD:5"}}
    opts = {"tag_confidence_threshold": 0.5, "use_abstention": True}
    preds = [
        {
            "doc_id": "spirit",
            "options": opts,
            "tagging": [
                {"sid": "s1", "old_item": "OLD:1", "confidence": 0.9},
                {"sid": "s2", "old_item": "OLD:2", "confidence": 0.4},  # below threshold
                {"sid": "s3", "old_item": "OLD:9", "confidence": 0.9},  # item has no labels
            ],
        },
        {  # a document without sentence gold (PRISMA): never scored
            "doc_id": "prisma",
            "options": opts,
            "tagging": [{"sid": "s1", "old_item": "P09:1", "confidence": 0.9}],
        },
    ]
    t = M.tagging_scores(preds, labels, {"spirit", "prisma"}, coverage=coverage)
    assert t is not None
    assert (t["precision"], t["documents_scored"]) == (1.0, 1)
    assert t["recall"] == pytest.approx(1 / 3)
    assert t["all_tags"]["predicted_labels"] == 4
    # with abstention off the pipeline uses every tag, so the scorer does too
    no_abst = [{**preds[0], "options": {**opts, "use_abstention": False}}]
    t2 = M.tagging_scores(no_abst, labels, {"spirit"}, coverage=coverage)
    assert t2 is not None and t2["recall"] == pytest.approx(2 / 3)
    assert M.evidence_tag_threshold({"options": {}}) == 0.0
    # RegBridge w/o graph tags new-version items: not applicable, never 0
    new_ids = [{"doc_id": "spirit", "tagging": [{"sid": "s1", "old_item": "NEW:1"}]}]
    t3 = M.tagging_scores(new_ids, labels, {"spirit"}, coverage=coverage)
    assert t3 is not None and t3["applicable"] is False and t3["f1"] is None


def test_evidence_is_none_when_tier_has_no_gold_evidence() -> None:
    from app.rg_eval import metrics as M

    row = M.RowEval(
        doc_id="d",
        pair_id="p",
        tier="P",
        key="k",
        target_item="k",
        legacy_item=None,
        change_type="REVISED",
        gold="HUMAN_EXPERT_REVIEW",
        pred="HUMAN_EXPERT_REVIEW",
        no_output_reason=None,
        abstained=False,
        human_review=True,
        confidence=None,
        gold_sids=(),
        pred_sids=("s0001",),
    )
    ev = M.evidence_scores([row])
    assert ev["precision"] is None and ev["recall"] is None and ev["evidence_annotated"] is False


def test_abstention_split_model_vs_review_escalation() -> None:
    from app.rg_eval import metrics as M

    def r(pred: str, abstained: bool) -> M.RowEval:
        return M.RowEval(
            doc_id="d",
            pair_id="p",
            tier="P",
            key=pred + str(abstained),
            target_item="k",
            legacy_item=None,
            change_type="SPLIT_INTO",
            gold="BREAK_LINEAGE_AND_REAUTHOR",
            pred=pred,
            no_output_reason=None,
            abstained=abstained,
            human_review=True,
            confidence=None,
            gold_sids=(),
            pred_sids=(),
        )

    a = M.abstention_scores(
        [r("HUMAN_EXPERT_REVIEW", True), r("HUMAN_EXPERT_REVIEW", False), r("DO_NOT_REUSE", False)]
    )
    assert a["abstentions"] == 2 and a["model_abstentions"] == 1 and a["review_escalations"] == 1

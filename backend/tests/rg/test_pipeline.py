from __future__ import annotations

import inspect
from pathlib import Path

import pytest
from app.rg import corpus, pipeline
from app.rg.corpus import load_document
from app.rg.llm import OfflineModel
from app.rg.pipeline import analyze
from app.rg.schemas import AnalysisResult, AnalyzeOptions, Decision, ExecutionStatus

from .conftest import PAIR, ScriptedModel, copy_guidelines


def _by_item(result: AnalysisResult) -> dict[str, object]:
    return {d.target_item or f"removed:{d.legacy_item}": d for d in result.decisions}


async def _run(
    model: ScriptedModel, options: AnalyzeOptions | None = None, root: Path | None = None
) -> AnalysisResult:
    return await analyze(load_document("toy-prot-0001"), PAIR, model, options, standards_root=root)


VERDICTS = {"4": ("partial", 0.9), "2": ("absent", 0.9)}


async def test_full_pipeline_before_adjudication() -> None:
    result = await _run(ScriptedModel(verdicts=VERDICTS))
    d = _by_item(result)
    assert result.execution_status is ExecutionStatus.COMPLETED
    assert d["SPIRIT-2025:1"].decision is Decision.REUSE_AS_IS
    assert d["SPIRIT-2025:1"].basis == "advisory"
    assert (
        "await review (source verification or author adjudication)"
        in d["SPIRIT-2025:1"].uncertainty
    )
    assert d["SPIRIT-2025:3"].decision is Decision.REUSE_WITH_NEW_CONTEXT
    assert d["SPIRIT-2025:4"].decision is Decision.ADD_REQUIRED_CONTENT
    assert "RG-META-STALE-REFERENCE" in d["SPIRIT-2025:4"].rule_ids
    assert d["SPIRIT-2025:2"].decision is Decision.ADD_REQUIRED_CONTENT
    assert d["SPIRIT-2025:7"].decision is Decision.ADD_REQUIRED_CONTENT  # no text
    assert d["SPIRIT-2025:8"].decision is Decision.HUMAN_EXPERT_REVIEW  # unmapped gate
    # Split / merge / removal need a hard basis: escalate while edges are pending.
    for key in ("SPIRIT-2025:5a", "SPIRIT-2025:6", "removed:SPIRIT-2013:7"):
        assert d[key].decision is Decision.HUMAN_EXPERT_REVIEW
        assert d[key].human_review_required
        assert "with a reviewed hard basis" in d[key].uncertainty
    assert d["SPIRIT-2025:6"].legacy_items == ["SPIRIT-2013:5a", "SPIRIT-2013:5b"]
    assert any("not yet reviewed" in note for note in result.governance_notes)
    assert "s0008" in " ".join(result.warnings)  # stale reference not linked to any item
    refs = {ref.sid: ref for ref in result.stale_references}
    assert refs["s0003"].linked_items == ["SPIRIT-2025:4"] and refs["s0008"].linked_items == []
    # Evidence and trace are present and cite only document sentences.
    sids = {s.sid for s in load_document("toy-prot-0001").sentences}
    for decision in result.decisions:
        assert set(decision.evidence_sids) <= sids
        assert {step.kind for step in decision.trace} <= {"deterministic", "model"}
        assert decision.repair.action_code
    assert result.usage.requests == len(result.model_calls) > 0
    assert len(result.config_digest) == 64


async def test_adjudicated_edges_drive_hard_structural_decisions(tmp_path: Path) -> None:
    root = copy_guidelines(tmp_path, review_status="author_adjudicated_for_demo")
    result = await _run(ScriptedModel(verdicts={**VERDICTS, "4": ("adequate", 0.9)}), root=root)
    d = _by_item(result)
    assert d["SPIRIT-2025:5a"].decision is Decision.BREAK_LINEAGE_AND_REAUTHOR
    assert d["SPIRIT-2025:6"].decision is Decision.BREAK_LINEAGE_AND_REAUTHOR
    assert d["removed:SPIRIT-2013:7"].decision is Decision.DO_NOT_REUSE
    assert d["SPIRIT-2025:1"].basis == "hard"
    # Semantic "adequate" cannot lower the hard metadata repair.
    assert d["SPIRIT-2025:4"].decision is Decision.REUSE_AFTER_METADATA_REPAIR
    assert d["SPIRIT-2025:4"].basis == "hard"
    # The refused edge (author_interpretation declared hard) stays advisory.
    assert d["SPIRIT-2025:7"].basis == "advisory"


async def test_semantic_abstention_routes_to_review() -> None:
    result = await _run(ScriptedModel(verdicts={"4": ("abstain", 0.5), "2": ("absent", 0.9)}))
    item = _by_item(result)["SPIRIT-2025:4"]
    assert item.decision is Decision.HUMAN_EXPERT_REVIEW
    assert item.abstained and "abstained" in item.abstain_reason
    semantic_calls = [c for c in result.model_calls if c.stage == "semantic"]
    assert semantic_calls and all(c.status is not ExecutionStatus.FAILED for c in semantic_calls)


async def test_low_confidence_semantic_becomes_abstention() -> None:
    result = await _run(ScriptedModel(verdicts={"4": ("adequate", 0.3), "2": ("absent", 0.9)}))
    assert _by_item(result)["SPIRIT-2025:4"].abstained


async def test_no_abstention_ablation_never_abstains() -> None:
    options = AnalyzeOptions(use_abstention=False)
    model = ScriptedModel(
        verdicts={"4": ("abstain", 0.5), "2": ("adequate", 0.3)}, tag_confidence=0.2
    )
    result = await _run(model, options)
    assert not any(d.abstained for d in result.decisions)
    assert _by_item(result)["SPIRIT-2025:4"].decision is Decision.ADD_REQUIRED_CONTENT
    assert "must not abstain" in model.requests[0].system


async def test_low_confidence_tags_abstain_when_enabled() -> None:
    result = await _run(ScriptedModel(verdicts=VERDICTS, tag_confidence=0.2))
    item = _by_item(result)["SPIRIT-2025:1"]
    assert item.decision is Decision.HUMAN_EXPERT_REVIEW and item.abstained


async def test_semantic_failure_is_not_a_decision() -> None:
    result = await _run(ScriptedModel(fail_stage="semantic"))
    assert set(result.failed_items) == {"SPIRIT-2025:2", "SPIRIT-2025:4"}
    assert "SPIRIT-2025:4" not in _by_item(result)
    assert any(c.status is ExecutionStatus.FAILED for c in result.model_calls)
    assert result.execution_status is ExecutionStatus.COMPLETED


async def test_tagging_failure_fails_the_analysis() -> None:
    result = await _run(ScriptedModel(fail_stage="tagging"))
    assert result.execution_status is ExecutionStatus.FAILED and result.decisions == []


async def test_tagging_abstention_is_distinct_from_failure() -> None:
    result = await _run(ScriptedModel(tag_abstain=True))
    assert result.execution_status is ExecutionStatus.ABSTAINED and result.decisions == []


async def test_unsupported_sentence_citation_fails_batch() -> None:
    result = await _run(ScriptedModel(verdicts=VERDICTS, bad_sid=True))
    assert result.execution_status is ExecutionStatus.FAILED


async def test_incomplete_tagging_gates_absence_claims() -> None:
    options = AnalyzeOptions(tagging_batch_size=4)
    model = ScriptedModel(verdicts=VERDICTS)
    original = model.complete
    calls = {"n": 0}

    async def flaky(request, output_type):  # type: ignore[no-untyped-def]
        if request.stage == "tagging":
            calls["n"] += 1
            if calls["n"] == 2:
                from app.rg.llm import ModelCallError

                raise ModelCallError("second batch down")
        return await original(request, output_type)

    model.complete = flaky  # type: ignore[method-assign]
    result = await _run(model, options)
    item = _by_item(result)["SPIRIT-2025:7"]  # no text; absence cannot be confirmed
    assert item.decision is Decision.HUMAN_EXPERT_REVIEW and item.abstained


async def test_no_graph_ablation_tags_new_items_directly() -> None:
    model = ScriptedModel(tags={"s0001": ["1"], "s0002": ["3"]}, verdicts={"1": ("adequate", 0.9)})
    result = await _run(model, AnalyzeOptions(use_graph=False))
    assert all(d.change_type is None and d.legacy_item is None for d in result.decisions)
    assert all(
        rule.startswith(("RG-MO-", "RG-META-", "RG-GATE-", "RG-DEFAULT"))
        for d in result.decisions
        for rule in d.rule_ids
    )
    assert {t.old_item for t in result.tagging} <= {"SPIRIT-2025:1", "SPIRIT-2025:3"}
    assert "SPIRIT-2025" in model.requests[0].system


async def test_no_rules_ablation_uses_model_only() -> None:
    result = await _run(
        ScriptedModel(verdicts={"1": ("adequate", 0.9)}), AnalyzeOptions(use_rules=False)
    )
    assert all(
        rule.startswith(("RG-MO-", "RG-DEFAULT")) for d in result.decisions for rule in d.rule_ids
    )
    assert not any(d.target_item is None for d in result.decisions)  # no removed units
    assert _by_item(result)["SPIRIT-2025:1"].decision is Decision.REUSE_AS_IS


async def test_no_semantic_ablation_makes_no_semantic_calls() -> None:
    result = await _run(ScriptedModel(), AnalyzeOptions(use_semantic=False))
    assert not [c for c in result.model_calls if c.stage == "semantic"]
    assert _by_item(result)["SPIRIT-2025:4"].decision is Decision.HUMAN_EXPERT_REVIEW
    assert _by_item(result)["SPIRIT-2025:2"].decision is Decision.ADD_REQUIRED_CONTENT


async def test_offline_model_runs_end_to_end_deterministically() -> None:
    first = await _run(OfflineModel())  # type: ignore[arg-type]
    second = await _run(OfflineModel())  # type: ignore[arg-type]
    strip = lambda r: [d.model_dump(exclude={"trace"}) for d in r.decisions]  # noqa: E731
    assert strip(first) == strip(second) and first.config_digest == second.config_digest
    assert first.model_mode == "fixture"


async def test_pair_mismatch_rejected() -> None:
    with pytest.raises(ValueError):
        await analyze(load_document("toy-prot-0001"), "prisma-2009-2020", ScriptedModel())


def test_inference_path_has_no_access_to_reference_labels() -> None:
    for module in (corpus, pipeline):
        source = inspect.getsource(module)
        assert "old_labels" not in source.replace("``old_labels.jsonl``", "")
        assert "gold/" not in source.replace("``gold/``", "")


async def test_unlisted_revision_is_wording_alignment_without_semantic_call(
    tmp_path: Path,
) -> None:
    def unlist(crosswalk: dict, _: dict) -> None:  # type: ignore[type-arg]
        for edge in crosswalk["edges"]:
            edge["listed_in_change_summary"] = False

    root = copy_guidelines(tmp_path, edit=unlist)
    model = ScriptedModel(verdicts=VERDICTS)
    result = await _run(model, root=root)
    item = _by_item(result)["SPIRIT-2025:4"]
    assert "RG-XW-REVISED-WORDING-NEW-NUMBER" in item.rule_ids
    assert item.decision is Decision.REUSE_AFTER_METADATA_REPAIR  # stale ref still repaired
    semantic_units = [
        unit["new_item"]
        for r in model.requests
        if r.stage == "semantic"
        for unit in r.payload["units"]
    ]
    assert semantic_units == ["SPIRIT-2025 2"]  # only the ADDED item


async def test_conflicting_alignment_goes_to_review(tmp_path: Path) -> None:
    def conflict(crosswalk: dict, _: dict) -> None:  # type: ignore[type-arg]
        crosswalk["edges"][1]["conflict_group"] = "toy-conflict"

    root = copy_guidelines(tmp_path, review_status="author_adjudicated_for_demo", edit=conflict)
    item = _by_item(await _run(ScriptedModel(verdicts=VERDICTS), root=root))["SPIRIT-2025:3"]
    assert item.decision is Decision.HUMAN_EXPERT_REVIEW
    assert "RG-GATE-CONFLICTING-ALIGNMENT" in item.rule_ids


class _PricedModel(ScriptedModel):
    def config(self) -> dict[str, object]:
        return {"profile": "priced", "price_input_per_mtok": 1.0, "price_output_per_mtok": 2.0}


class _BadPriceModel(ScriptedModel):
    def config(self) -> dict[str, object]:
        return {"profile": "bad-price", "price_input_per_mtok": "n/a", "price_output_per_mtok": 1}


async def test_usage_prices_from_the_calling_model_not_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MODE", "llm")  # invalid, as in a misconfigured .env
    monkeypatch.setenv("RG_MODEL_PROFILE", "gpt-5.5")  # a different profile than the model's
    result = await _run(_PricedModel(verdicts=VERDICTS))
    usage = result.usage
    assert (
        result.execution_status is ExecutionStatus.COMPLETED
        and result.model_settings["profile"] == "priced"
    )
    expected = round(usage.input_tokens / 1e6 * 1.0 + usage.output_tokens / 1e6 * 2.0, 4)
    assert usage.estimated_cost_usd == expected


async def test_usage_failure_never_loses_the_result(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODE", "llm")
    result = await _run(_BadPriceModel(verdicts=VERDICTS))
    assert result.decisions and result.usage.estimated_cost_usd is None
    assert any("cost estimate unavailable" in w for w in result.warnings)

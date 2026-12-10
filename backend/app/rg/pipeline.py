"""The RegBridge reporting-guideline pipeline.

parse -> tag -> project -> rules -> semantic -> synthesis.

Entry point (contract section 3)::

    async def analyze(doc, pair_id, model, options) -> AnalysisResult
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.rg.graph import SentenceTag, VersionGraph
from app.rg.llm import (
    Completion,
    ModelCallError,
    ModelRequest,
    SemanticOutput,
    StructuredModel,
    TaggingOutput,
    load_prompt,
    prompt_digests,
)
from app.rg.retrieval import BM25
from app.rg.rules_engine import (
    RuleSet,
    SemanticVerdict,
    Unit,
    build_units,
    evaluate,
    fired_ids,
    groups_for,
    load_rules,
    needs_semantic,
    render,
    synthesize,
    unit_facts,
)
from app.rg.schemas import (
    AnalysisResult,
    AnalyzeOptions,
    Decision,
    ExecutionStatus,
    ItemDecision,
    ModelCallRecord,
    Repair,
    RGDocument,
    RGSentence,
    StaleReference,
    StandardEvidence,
    TagAssignment,
    TraceStep,
    Usage,
)
from app.rg.standards import StandardsPair, get_pair

SEMANTIC_BATCH = 6
SEMANTIC_CANDIDATES = 10
SENTENCE_CHARS = 600


@dataclass
class RunState:
    calls: list[ModelCallRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    trace: list[TraceStep] = field(default_factory=list)
    # Invalid-reply re-asks allowed per call (schema failures and unsupported citations share it).
    invalid_output_budget: int = 0

    def record(
        self,
        stage: str,
        request: ModelRequest,
        completion: Completion[Any] | None,
        status: ExecutionStatus,
        model: StructuredModel,
        error: str | None = None,
        failure_kind: str | None = None,
        failure: ModelCallError | None = None,
    ) -> None:
        if completion:
            tokens = (completion.input_tokens, completion.output_tokens)
            retries = completion.invalid_output_retries
        elif failure:
            tokens = (failure.input_tokens, failure.output_tokens)
            retries = failure.invalid_output_retries
        else:
            tokens, retries = (0, 0), 0
        self.calls.append(
            ModelCallRecord(
                stage=stage,
                status=status,
                prompt_id=f"{request.prompt.id}@{request.prompt.version}",
                prompt_digest=request.prompt.digest,
                request_digest=request.digest,
                model_name=completion.model_name if completion else model.name,
                input_tokens=tokens[0],
                output_tokens=tokens[1],
                latency_ms=completion.latency_ms if completion else 0.0,
                error=error,
                failure_kind=failure_kind,
                invalid_output_retries=retries,
            )
        )


@lru_cache(maxsize=12)
def _base_graph(pair_id: str, digest: str, structural: bool, root: str) -> VersionGraph:
    return VersionGraph.build(
        get_pair(pair_id, Path(root) if root else None), structural=structural
    )


ABSTENTION_RULES: dict[tuple[str, bool], str] = {
    # Semantic v1 and tagging v1 keep their original wording (reproducibility).
    ("v1:unit", True): (
        "- If you cannot decide reliably for a unit, set `abstained`/`abstain` and give "
        "`abstain_reason` instead of guessing."
    ),
    ("v1:sentence", True): (
        "- If you cannot decide reliably for a sentence, set `abstained`/`abstain` and give "
        "`abstain_reason` instead of guessing."
    ),
    ("v2:unit", True): (
        "- `abstain`: you cannot tell from the sentences given. Use it (with `abstain_reason`)\n"
        "  when\n"
        "  - the sentences contradict each other about the required information;\n"
        "  - they say the information is reported elsewhere (another publication, a protocol, a\n"
        "    registry record, an appendix or supplement) that you cannot inspect;\n"
        "  - the item applies only in some circumstances (for example 'if applicable') and the\n"
        "    sentences do not let you tell whether it applies; or\n"
        "  - the text needed is truncated, garbled, or only a heading.\n"
        "  Do not abstain merely because the information is missing: that is `absent` or `partial`."
    ),
    ("v2:sentence", True): (
        "- A sentence that reports no item is simply omitted; that is not an abstention. Give an\n"
        "  uncertain assignment a low `confidence` instead of abstaining. Set `abstained` (with\n"
        "  `abstain_reason`) only when you cannot assess the batch as a whole, for example\n"
        "  because the text is garbled or truncated."
    ),
}


def _abstention_rule(enabled: bool, unit: str, version: str = "v1") -> str:
    if enabled:
        return ABSTENTION_RULES[(f"{version}:{unit}", True)]
    return f"- You must not abstain; give your best judgement for every {unit}."


# --------------------------------------------------------------------------------------------
# Tagging
# --------------------------------------------------------------------------------------------


def _subcategories(aliases: Sequence[str]) -> list[str]:
    """Readable corpus label names ('1e_Title_Population' -> 'Title Population')."""
    out: list[str] = []
    for alias in aliases:
        name = alias.split("_", 1)[1] if "_" in alias else alias
        name = name.replace("_", " ").strip()
        if name and not name.replace(".", "").isdigit() and name not in out:
            out.append(name)
    return out


def _heading(sentence: RGSentence) -> str | None:
    path = [part for part in sentence.section_path if part]
    return " > ".join(path) if path else sentence.section


def _sentence_row(sentence: RGSentence, v2: bool) -> dict[str, Any]:
    if not v2:
        return {
            "sid": sentence.sid,
            "section": sentence.section,
            "text": sentence.text[:SENTENCE_CHARS],
        }
    row: dict[str, Any] = {
        "sid": sentence.sid,
        "heading": _heading(sentence),
        "text": sentence.text[:SENTENCE_CHARS],
    }
    if sentence.is_header:
        row["is_header"] = True
    return row


def _section_batches(sentences: Sequence[RGSentence], size: int) -> list[list[RGSentence]]:
    """Contiguous batches that end at a top-level section boundary when one is near.

    A batch closes at the last top-level boundary once it holds at least half of `size`, so a
    passage and its heading usually travel together; no batch exceeds `size`.
    """

    def top(sentence: RGSentence) -> str | None:
        return sentence.section_path[0] if sentence.section_path else sentence.section

    batches: list[list[RGSentence]] = []
    current: list[RGSentence] = []
    for sentence in sentences:
        if current and len(current) >= size:
            cut = max(
                (
                    i
                    for i in range(len(current) // 2, len(current))
                    if top(current[i]) != top(current[i - 1])
                ),
                default=len(current),
            )
            batches.append(current[:cut])
            current = current[cut:]
        current.append(sentence)
    if current:
        batches.append(current)
    return batches


CITATION_NOTE_KEY = "citation_correction"
_NOTE_IDS = 10


def _citation_note(unsupported: list[str]) -> str:
    shown = ", ".join(sorted({str(i)[:24] for i in unsupported})[:_NOTE_IDS])
    return (
        "Your previous reply cited identifiers that are not in this input: "
        f"{shown}. Answer again, citing only the identifiers given in this input."
    )


async def _complete_cited[T: BaseModel](
    model: StructuredModel,
    request: ModelRequest,
    output_type: type[T],
    unsupported: Callable[[T], list[str]],
    budget: int,
) -> tuple[ModelRequest, Completion[T], list[str]]:
    """Call the model; re-ask once if the reply cites identifiers that are not in the input.

    The re-ask spends the same invalid-output budget as a schema failure. Returns the request
    actually answered, the completion (tokens include any discarded reply), and the identifiers
    the final reply still cites without support: the caller fails the batch on those and never
    keeps the supported part, which would invent evidence. Raises ModelCallError.
    """
    completion = await model.complete(request, output_type)
    bad = unsupported(completion.output)
    left = budget - completion.invalid_output_retries
    if not bad or left <= 0:
        return request, completion, bad
    retry = ModelRequest(
        stage=request.stage,
        prompt=request.prompt,
        system=request.system,
        payload={**request.payload, CITATION_NOTE_KEY: _citation_note(bad)},
        invalid_output_budget=left - 1,
    )
    used = completion.invalid_output_retries + 1
    try:
        second = await model.complete(retry, output_type)
    except ModelCallError as error:
        raise ModelCallError(
            str(error),
            error.kind,
            input_tokens=completion.input_tokens + error.input_tokens,
            output_tokens=completion.output_tokens + error.output_tokens,
            invalid_output_retries=used + error.invalid_output_retries,
        ) from None
    merged = Completion(
        output=second.output,
        model_name=second.model_name,
        request_digest=second.request_digest,
        input_tokens=completion.input_tokens + second.input_tokens,
        output_tokens=completion.output_tokens + second.output_tokens,
        latency_ms=completion.latency_ms + second.latency_ms,
        raw_text=second.raw_text,
        invalid_output_retries=used + second.invalid_output_retries,
    )
    return retry, merged, unsupported(second.output)


async def _tag(
    doc: RGDocument,
    pair: StandardsPair,
    model: StructuredModel,
    options: AnalyzeOptions,
    state: RunState,
) -> tuple[list[SentenceTag], bool, int]:
    """Returns (tags, complete, n_failed_batches)."""
    items = pair.items_old if options.use_graph else pair.items_new
    version = pair.old_version if options.use_graph else pair.new_version
    numbers = [item.number for item in items]
    alias_to_id = (
        {item.number: item.id for item in items}
        if len(set(numbers)) == len(numbers)
        else {item.id: item.id for item in items}
    )
    id_to_alias = {value: key for key, value in alias_to_id.items()}
    prompt = load_prompt(options.tagging_prompt)
    v2 = options.tagging_prompt != "tagging.v1.md"
    system = prompt.render(
        doc_type=doc.doc_type,
        old_version=version,
        abstention_rule=_abstention_rule(options.use_abstention, "sentence", "v2" if v2 else "v1"),
    )
    item_payload: list[dict[str, Any]] = [
        {"item": id_to_alias[item.id], "section": item.section, "text": item.text} for item in items
    ]
    if v2:
        for row, item in zip(item_payload, items, strict=True):
            row["topic"] = item.topic
            subcategories = _subcategories(item.aliases)
            if subcategories:
                row["subcategories"] = subcategories
    sentences = doc.sentences[: options.max_sentences]
    complete = len(sentences) == len(doc.sentences)
    if not complete:
        state.warnings.append(
            f"only the first {options.max_sentences} of {len(doc.sentences)} sentences were tagged"
        )
    batches = (
        _section_batches(sentences, options.tagging_batch_size)
        if v2
        else [
            sentences[i : i + options.tagging_batch_size]
            for i in range(0, len(sentences), options.tagging_batch_size)
        ]
    )

    async def run(batch: Sequence[Any]) -> list[SentenceTag] | None:
        request = ModelRequest(
            stage="tagging",
            prompt=prompt,
            system=system,
            payload={
                "version": version,
                "items": item_payload,
                "abstention_allowed": options.use_abstention,
                "sentences": [_sentence_row(s, v2) for s in batch],
            },
        )
        batch_sids = {s.sid for s in batch}

        def unsupported(output: TaggingOutput) -> list[str]:
            return [tag.sid for tag in output.tags if tag.sid not in batch_sids] + [
                item for tag in output.tags for item in tag.items if item not in alias_to_id
            ]

        try:
            request, completion, bad_ids = await _complete_cited(
                model, request, TaggingOutput, unsupported, state.invalid_output_budget
            )
        except ModelCallError as error:
            state.record(
                "tagging",
                request,
                None,
                ExecutionStatus.FAILED,
                model,
                str(error),
                error.kind,
                failure=error,
            )
            return None
        output = completion.output
        if bad_ids:
            bad = [
                tag
                for tag in output.tags
                if tag.sid not in batch_sids or any(i not in alias_to_id for i in tag.items)
            ]
            state.record(
                "tagging",
                request,
                completion,
                ExecutionStatus.FAILED,
                model,
                f"unsupported identifiers in {len(bad)} tag(s)",
                "unsupported_citation",
            )
            return None
        if output.abstained and options.use_abstention:
            state.record(
                "tagging",
                request,
                completion,
                ExecutionStatus.ABSTAINED,
                model,
                output.abstain_reason,
            )
            return None
        state.record("tagging", request, completion, ExecutionStatus.COMPLETED, model)
        return [
            SentenceTag(tag.sid, alias_to_id[item], tag.confidence)
            for tag in output.tags
            for item in dict.fromkeys(tag.items)
        ]

    results = await asyncio.gather(*(run(batch) for batch in batches))
    failed = sum(result is None for result in results)
    tags = [tag for result in results if result for tag in result]
    if failed:
        state.warnings.append(f"{failed} of {len(batches)} tagging batches failed or abstained")
    return tags, complete and failed == 0, failed


# --------------------------------------------------------------------------------------------
# Semantic check
# --------------------------------------------------------------------------------------------


def _candidates(
    unit: Unit, facts: dict[str, Any], doc: RGDocument, index: BM25, graph: VersionGraph
) -> list[str]:
    sids = list(facts["text_sids"])[:SEMANTIC_CANDIDATES]
    query = graph.item_text(unit.target_item or "", old=False)
    for position, _ in index.top(query, SEMANTIC_CANDIDATES):
        sid = doc.sentences[position].sid
        if sid not in sids and len(sids) < SEMANTIC_CANDIDATES:
            sids.append(sid)
    order = {s.sid: n for n, s in enumerate(doc.sentences)}
    return sorted(sids, key=lambda sid: order[sid])


async def _semantic(
    units: list[tuple[Unit, dict[str, Any]]],
    doc: RGDocument,
    graph: VersionGraph,
    model: StructuredModel,
    options: AnalyzeOptions,
    state: RunState,
) -> dict[str, SemanticVerdict]:
    verdicts: dict[str, SemanticVerdict] = {}
    if not units:
        return verdicts
    prompt = load_prompt(options.semantic_prompt)
    semantic_v2 = options.semantic_prompt != "semantic.v1.md"
    pair = graph.pair
    system = prompt.render(
        doc_type=doc.doc_type,
        old_version=pair.old_version,
        new_version=pair.new_version,
        abstention_rule=_abstention_rule(
            options.use_abstention, "unit", "v2" if semantic_v2 else "v1"
        ),
    )
    texts = {s.sid: s for s in doc.sentences}
    index = BM25([s.text for s in doc.sentences])
    batches = [units[i : i + SEMANTIC_BATCH] for i in range(0, len(units), SEMANTIC_BATCH)]

    async def run(batch: list[tuple[Unit, dict[str, Any]]]) -> None:
        packet, allowed, alias = [], {}, {}
        for number, (unit, facts) in enumerate(batch, start=1):
            key = f"U{number}"
            alias[key] = unit.unit_id
            sids = _candidates(unit, facts, doc, index, graph)
            allowed[key] = set(sids)
            entry: dict[str, Any] = {
                "unit": key,
                "new_item": graph.item_label(unit.target_item or "", old=False),
                "new_item_text": graph.item_text(unit.target_item or "", old=False),
                "sentences": [
                    {
                        "sid": sid,
                        **(
                            {"heading": _heading(texts[sid])}
                            if semantic_v2
                            else {"section": texts[sid].section}
                        ),
                        "text": texts[sid].text[:SENTENCE_CHARS],
                    }
                    for sid in sids
                ],
            }
            if unit.legacy_items:
                entry["old_item_text"] = " | ".join(
                    graph.item_text(item, old=True) for item in unit.legacy_items
                )
            packet.append(entry)
        request = ModelRequest(
            stage="semantic",
            prompt=prompt,
            system=system,
            payload={"units": packet, "abstention_allowed": options.use_abstention},
        )

        def unsupported(output: SemanticOutput) -> list[str]:
            return [
                bad
                for result in output.results
                for bad in (
                    [result.unit]
                    if result.unit not in alias
                    else [sid for sid in result.evidence_sids if sid not in allowed[result.unit]]
                )
            ]

        try:
            request, completion, bad_ids = await _complete_cited(
                model, request, SemanticOutput, unsupported, state.invalid_output_budget
            )
        except ModelCallError as error:
            state.record(
                "semantic",
                request,
                None,
                ExecutionStatus.FAILED,
                model,
                str(error),
                error.kind,
                failure=error,
            )
            for unit_id in alias.values():
                verdicts[unit_id] = SemanticVerdict("failed")
            return
        results = {result.unit: result for result in completion.output.results}
        if bad_ids:
            invalid = [
                key
                for key, result in results.items()
                if key not in alias or not set(result.evidence_sids) <= allowed[key]
            ]
            state.record(
                "semantic",
                request,
                completion,
                ExecutionStatus.FAILED,
                model,
                f"unsupported unit or sentence ids for {len(invalid)} unit(s)",
                "unsupported_citation",
            )
            for unit_id in alias.values():
                verdicts[unit_id] = SemanticVerdict("failed")
            return
        abstained_any = False
        for key, unit_id in alias.items():
            result = results.get(key)
            if result is None:
                verdicts[unit_id] = SemanticVerdict("failed")
                state.warnings.append(f"semantic check returned no result for {unit_id}")
                continue
            status = result.verdict
            reason = result.abstain_reason
            if (
                status != "abstain"
                and options.use_abstention
                and (result.confidence < options.semantic_confidence_threshold)
            ):
                status, reason = (
                    "abstain",
                    (
                        f"confidence {result.confidence:.2f} below threshold "
                        f"{options.semantic_confidence_threshold:.2f}"
                    ),
                )
            if status == "abstain":
                if options.use_abstention:
                    abstained_any = True
                    verdicts[unit_id] = SemanticVerdict(
                        "abstained",
                        result.confidence,
                        [],
                        None,
                        result.rationale,
                        reason or "model abstained",
                        abstain_source=(
                            "model" if result.verdict == "abstain" else "confidence_threshold"
                        ),
                    )
                    continue
                status = "absent"
            verdicts[unit_id] = SemanticVerdict(
                status,
                result.confidence,
                list(result.evidence_sids),
                result.missing,
                result.rationale,
            )
            for sid in result.evidence_sids:
                graph.add_support(sid, unit_id.split(":", 1)[1], status)
        state.record(
            "semantic",
            request,
            completion,
            ExecutionStatus.ABSTAINED
            if abstained_any and len(results) == 1
            else ExecutionStatus.COMPLETED,
            model,
        )

    await asyncio.gather(*(run(batch) for batch in batches))
    return verdicts


# --------------------------------------------------------------------------------------------
# Synthesis into ItemDecision
# --------------------------------------------------------------------------------------------


def _abstention_source(
    basis: str | None, verdict: SemanticVerdict, batches: dict[str, Any]
) -> str | None:
    """Where an abstention came from, so the trace can label model abstentions honestly."""
    if basis == "semantic":
        return (
            "confidence_threshold"
            if verdict.abstain_source == "confidence_threshold"
            else "model_semantic"
        )
    if basis == "tag_confidence":
        return "confidence_threshold"
    if basis == "tagging":
        return "model_tagging" if batches["model_abstained"] else "tagging_failure"
    return None


def _decision(
    unit: Unit,
    facts: dict[str, Any],
    verdict: SemanticVerdict,
    rules: RuleSet,
    groups: set[str],
    options: AnalyzeOptions,
    doc: RGDocument,
    graph: VersionGraph,
    tag_threshold: float,
    tagging_batches: dict[str, Any] | None = None,
) -> ItemDecision:
    fired = evaluate(rules, unit, facts, groups, options.use_abstention)
    outcome = synthesize(rules, fired)
    batches = tagging_batches or {"model_abstained": 0, "failed": 0, "abstain_reasons": []}
    effect = outcome.winner.rule.effect
    winner_is_semantic = (
        outcome.winner.mode == "semantic_signal" or outcome.winner.rule.uses_semantic
    )

    text_tags = unit.text_tags(tag_threshold)
    evidence = set(facts["text_sids"])
    if winner_is_semantic or verdict.status in {"adequate", "partial"}:
        evidence |= set(verdict.evidence_sids)
    order = {s.sid: n for n, s in enumerate(doc.sentences)}
    evidence_sids = sorted(evidence, key=lambda sid: order.get(sid, 0))

    confidence = effect.confidence
    if facts["has_text"] and text_tags:
        confidence *= sum(tag.confidence for tag in text_tags) / len(text_tags)
    if winner_is_semantic and verdict.confidence:
        confidence *= verdict.confidence
    confidence = round(max(0.0, min(1.0, confidence)), 3)

    abstained = bool(effect.abstain)
    abstain_reason = render(effect.abstain, facts) if effect.abstain else None
    uncertainty: list[str] = []
    source = (
        _abstention_source(outcome.winner.rule.abstention_basis, verdict, batches)
        if abstained
        else None
    )
    if verdict.status == "abstained" and not abstained:
        if outcome.basis == "hard":
            abstained = True
            source = _abstention_source("semantic", verdict, batches)
            abstain_reason = (
                f"semantic check abstained ({verdict.abstain_reason}); "
                "the hard structural decision stands"
            )
        else:
            uncertainty.append(f"semantic check abstained: {verdict.abstain_reason}")
    pending = [c.edge_id for c in unit.changes if c.pending_adjudication]
    if pending:
        uncertainty.append(
            f"crosswalk edge(s) {', '.join(pending)} await review "
            "(source verification or author adjudication)"
        )
    if facts["has_low_conf_text"]:
        uncertainty.append("only low-confidence tags")
    if not facts["tagging_complete"]:
        uncertainty.append("tagging did not cover every sentence")
    if outcome.escalated_from:
        uncertainty.append(f"would be {outcome.escalated_from.value} with a reviewed hard basis")

    standard_evidence = [StandardEvidence(**change.evidence) for change in unit.changes]
    target = graph.pair.item(unit.target_item) if unit.target_item else None
    if target and target.evidence:
        standard_evidence.append(
            StandardEvidence(source_id=target.evidence.source_id, locator=target.evidence.locator)
        )

    trace: list[TraceStep] = []
    if unit.changes:
        trace.append(
            TraceStep(
                step="crosswalk",
                kind="deterministic",
                detail="; ".join(
                    f"{c.edge_id} {c.change_type} ({c.effective_mode}"
                    f"{', pending adjudication' if c.pending_adjudication else ''})"
                    for c in unit.changes
                ),
                data={"edges": [c.edge_id for c in unit.changes]},
            )
        )
    elif graph.structural and unit.kind == "target":
        trace.append(
            TraceStep(
                step="crosswalk", kind="deterministic", detail="no crosswalk edge reaches this item"
            )
        )
    trace.append(
        TraceStep(
            step="tagging",
            kind="model",
            detail=f"{len(facts['text_sids'])} sentence(s) tagged at or above {tag_threshold:.2f}"
            + (
                f"; the model abstained on {batches['model_abstained']} tagging batch(es)"
                if batches["model_abstained"]
                else ""
            )
            + (f"; {batches['failed']} tagging batch(es) failed" if batches["failed"] else ""),
            data={
                "sids": facts["text_sids"],
                "complete": facts["tagging_complete"],
                "batches_model_abstained": batches["model_abstained"],
                "batches_failed": batches["failed"],
                "model_abstain_reasons": batches["abstain_reasons"],
            },
        )
    )
    if unit.stale_hits:
        trace.append(
            TraceStep(
                step="stale_patterns",
                kind="deterministic",
                detail=f"{len(unit.stale_hits)} stale reference(s): {facts['stale_patterns']}",
                data={"patterns": sorted({h.pattern_id for h in unit.stale_hits})},
            )
        )
    trace.append(
        TraceStep(
            step="semantic_check",
            kind="model",
            detail=f"status {verdict.status}"
            + (f", confidence {verdict.confidence:.2f}" if verdict.confidence else "")
            + (f": {verdict.rationale}" if verdict.rationale else ""),
            data={"status": verdict.status},
        )
    )
    trace.append(
        TraceStep(
            step="rules",
            kind="deterministic",
            detail=", ".join(f"{f.rule.id} [{f.mode}]" for f in outcome.fired),
            data={"fired": fired_ids(outcome.fired), "winner": outcome.winner.rule.id},
        )
    )
    trace.append(
        TraceStep(
            step="synthesis",
            kind="deterministic",
            detail="; ".join(outcome.notes) or f"winner {outcome.winner.rule.id} ({outcome.basis})",
        )
    )

    rationale = render(effect.rationale, facts)
    if outcome.escalated_from:
        rationale += (
            f" The rule outcome {outcome.escalated_from.value} needs a reviewed hard "
            "basis, so the item is escalated to human review."
        )
    decision = outcome.decision
    change_type = "+".join(facts["change_types"]) if graph.structural else None
    return ItemDecision(
        abstention_source=source,
        pair_id=graph.pair.pair_id,
        doc_id=doc.doc_id,
        target_item=unit.target_item,
        legacy_item=unit.legacy_items[0] if unit.legacy_items else None,
        legacy_items=unit.legacy_items,
        change_type=change_type,
        decision=decision,
        severity=outcome.severity,
        evidence_sids=evidence_sids,
        standard_evidence=standard_evidence,
        rule_ids=fired_ids(outcome.fired),
        rationale=rationale,
        repair=Repair(
            action_code=effect.repair.action_code,
            description=render(effect.repair.description, facts),
        ),
        confidence=confidence,
        abstained=abstained,
        abstain_reason=abstain_reason,
        human_review_required=effect.human_review or decision is Decision.HUMAN_EXPERT_REVIEW,
        trace=trace,
        crosswalk_edge_ids=[c.edge_id for c in unit.changes],
        basis=outcome.basis if outcome.basis != "gate" else "advisory",
        uncertainty="; ".join(uncertainty) or None,
    )


# --------------------------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------------------------


def config_digest(
    pair: StandardsPair,
    rules: RuleSet,
    options: AnalyzeOptions,
    model: StructuredModel,
    settings: dict[str, Any] | None = None,
) -> str:
    payload = {
        "standards": pair.digest,
        "rules": rules.digest,
        "prompts": prompt_digests(),
        "options": options.model_dump(mode="json"),
        "abstention_rules": hashlib.sha256(
            json.dumps(sorted((f"{k[0]}|{k[1]}", v) for k, v in ABSTENTION_RULES.items())).encode()
        ).hexdigest(),
        # per-profile settings, never the key
        "model": settings if settings is not None else model.config(),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


async def analyze(
    doc: RGDocument,
    pair_id: str,
    model: StructuredModel,
    options: AnalyzeOptions | None = None,
    *,
    standards_root: Path | None = None,
) -> AnalysisResult:
    options = options or AnalyzeOptions()
    if doc.pair_id != pair_id:
        raise ValueError(f"document pair {doc.pair_id!r} does not match {pair_id!r}")
    pair = get_pair(pair_id, standards_root)
    rules = load_rules()
    state = RunState()
    groups = groups_for(options.use_rules)
    mode = (
        "full"
        if options.use_graph and options.use_rules
        else ("no_graph" if not options.use_graph else "no_rules")
    )
    tag_threshold = options.tag_confidence_threshold if options.use_abstention else 0.0
    created = datetime.now(UTC).isoformat()
    started = time.perf_counter()
    settings = model.config()  # read once, before any model call
    state.invalid_output_budget = int(settings.get("invalid_output_retries") or 0)
    base = dict(
        analysis_id=f"rga-{uuid.uuid4().hex[:20]}",
        system_id=options.system_id,
        doc_id=doc.doc_id,
        pair_id=pair_id,
        config_digest=config_digest(pair, rules, options, model, settings),
        created_at=created,
        model_mode=model.mode,
        model_name=model.name,
        model_settings=settings,
        options=options.model_dump(mode="json"),
        governance_notes=pair.governance_summary(),
    )

    graph = _base_graph(
        pair_id, pair.digest, options.use_graph, str(standards_root) if standards_root else ""
    ).copy()
    errors = graph.integrity_errors()
    if errors:
        raise RuntimeError(f"version graph integrity failed: {errors[:3]}")

    tags, tagging_complete, failed_batches = await _tag(doc, pair, model, options, state)
    n_batches = len([c for c in state.calls if c.stage == "tagging"])
    if n_batches and failed_batches == n_batches:
        status = (
            ExecutionStatus.ABSTAINED
            if all(c.status is ExecutionStatus.ABSTAINED for c in state.calls)
            else ExecutionStatus.FAILED
        )
        usage = _usage(state, started, settings)
        return AnalysisResult(
            **base,
            execution_status=status,
            model_calls=state.calls,
            usage=usage,
            warnings=state.warnings,
            trace=[
                TraceStep(
                    step="tagging", kind="model", detail=f"all tagging batches {status.value}"
                )
            ],
        )

    tagging_calls = [c for c in state.calls if c.stage == "tagging"]
    tagging_batches = {
        "model_abstained": sum(c.status is ExecutionStatus.ABSTAINED for c in tagging_calls),
        "failed": sum(c.status is ExecutionStatus.FAILED for c in tagging_calls),
        "abstain_reasons": [
            (c.error or "")[:300] for c in tagging_calls if c.status is ExecutionStatus.ABSTAINED
        ],
    }
    graph.project_document(doc, tags)
    hits = graph.apply_stale_patterns(doc) if options.use_rules else []
    units = build_units(graph, include_removed=options.use_graph and options.use_rules)
    not_run = SemanticVerdict("not_run")
    facts0 = {
        u.unit_id: unit_facts(
            u,
            graph,
            mode=mode,
            tag_threshold=tag_threshold,
            tagging_complete=tagging_complete,
            semantic=not_run,
        )
        for u in units
    }
    pending = [
        (u, facts0[u.unit_id])
        for u in units
        if options.use_semantic
        and needs_semantic(rules, facts0[u.unit_id], groups, options.use_abstention)
    ]
    verdicts = await _semantic(pending, doc, graph, model, options, state)

    decisions: list[ItemDecision] = []
    failed_items: list[str] = []
    focus_items: set[str] = set()
    focus_sids: set[str] = set()
    for unit in units:
        verdict = verdicts.get(unit.unit_id, not_run)
        if verdict.status == "failed":
            failed_items.append(unit.target_item or unit.legacy_items[0])
            continue
        facts = unit_facts(
            unit,
            graph,
            mode=mode,
            tag_threshold=tag_threshold,
            tagging_complete=tagging_complete,
            semantic=verdict,
        )
        decision = _decision(
            unit,
            facts,
            verdict,
            rules,
            groups,
            options,
            doc,
            graph,
            tag_threshold,
            tagging_batches,
        )
        decisions.append(decision)
        focus_items.update(i for i in [unit.target_item, *unit.legacy_items] if i)
        focus_sids.update(decision.evidence_sids)

    tagged_sids = {tag.sid for tag in tags}
    repaired: dict[str, list[str]] = {}
    for item in decisions:
        if "RG-META-STALE-REFERENCE" in item.rule_ids:
            for sid in item.evidence_sids:
                repaired.setdefault(sid, []).append(item.target_item or "")
    stale_references = [
        StaleReference(
            sid=hit.sid,
            pattern_id=hit.pattern_id,
            match=hit.match,
            effective_mode=hit.effective_mode,
            pending_adjudication=hit.pending_adjudication,
            repair=graph.pattern_repair(hit.pattern_id),
            linked_items=sorted(set(repaired.get(hit.sid, []))),
        )
        for hit in hits
    ]
    stray = sorted({ref.sid for ref in stale_references if not ref.linked_items})
    if stray:
        state.warnings.append(
            f"stale references in sentences not linked to any item decision: "
            f"{', '.join(stray[:20])}"
        )
        focus_sids.update(stray)
    if failed_items:
        state.warnings.append(
            f"no decision for {len(failed_items)} item(s) because a model step failed"
        )
    if not decisions:
        status = ExecutionStatus.FAILED
    elif all(d.abstained for d in decisions):
        status = ExecutionStatus.ABSTAINED
    else:
        status = ExecutionStatus.COMPLETED
    state.trace.append(
        TraceStep(
            step="pipeline",
            kind="deterministic",
            detail=f"{len(decisions)} decisions, {len(failed_items)} failed, "
            f"{len(tagged_sids)} tagged sentences, {len(hits)} stale hits, mode {mode}",
            data={
                "mode": mode,
                "tagging_complete": tagging_complete,
                "semantic_units": len(pending),
            },
        )
    )
    usage = _usage(state, started, settings)
    return AnalysisResult(
        **base,
        decisions=decisions,
        tagging=[
            TagAssignment(sid=t.sid, old_item=t.item_id, confidence=t.confidence) for t in tags
        ],
        graph=graph.view(focus_items, focus_sids),
        usage=usage,
        execution_status=status,
        model_calls=state.calls,
        failed_items=failed_items,
        stale_references=stale_references,
        warnings=state.warnings,
        trace=state.trace,
    )


def _usage(state: RunState, started: float, settings: dict[str, Any]) -> Usage:
    """Token totals over all model calls; latency is end-to-end wall-clock time.

    The cost comes from the calling model's own public settings (read once at the start of the
    analysis), never from the process environment. Nothing here may raise once model calls have
    been made: a pricing problem becomes a warning and ``estimated_cost_usd=None``.
    """
    input_tokens = sum(c.input_tokens for c in state.calls)
    output_tokens = sum(c.output_tokens for c in state.calls)
    cost = None
    try:
        price_in = settings.get("price_input_per_mtok")
        price_out = settings.get("price_output_per_mtok")
        if price_in is not None and price_out is not None:
            cost = round(
                input_tokens / 1e6 * float(price_in) + output_tokens / 1e6 * float(price_out), 4
            )
    except Exception as error:  # usage must never lose billed results
        state.warnings.append(f"cost estimate unavailable: {type(error).__name__}")
    return Usage(
        requests=len(state.calls),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=round((time.perf_counter() - started) * 1000, 1),
        estimated_cost_usd=cost,
    )

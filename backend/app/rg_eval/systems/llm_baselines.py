"""B-LC (long context) and B-ItemWise (one prompt per item) baselines."""

from __future__ import annotations

import asyncio
from typing import Any

from app.rg_eval import prompts as P
from app.rg_eval.data import Document, GuidelinePair
from app.rg_eval.llm import ChatModel, Usage, estimate_tokens
from app.rg_eval.systems.base import (
    ItemIssue,
    RunLog,
    SystemConfig,
    SystemOutput,
    call_json,
    convert_model_items,
    make_result,
)


def _status(decisions: list[Any], log: RunLog) -> str:
    if not decisions:
        return "failed"
    return "completed"


class LongContextBaseline:
    """Whole document + both checklists + official change context in one call. No retrieval,
    no constraints, no silent truncation: an over-budget prompt fails the document."""

    def __init__(self, config: SystemConfig, model: ChatModel) -> None:
        self.config = config
        self.model = model

    def build_messages(self, doc: Document, pair: GuidelinePair) -> list[dict[str, Any]]:
        item_ids = P.requested_item_ids(pair)
        user = P.LC_TASK.format(
            new_version=pair.new_version,
            old_version=pair.old_version,
            guideline_context=P.guideline_context(pair, self.config.alignment_mode),
            doc_type=doc.doc_type,
            document=P.render_document(doc),
            item_ids=", ".join(item_ids),
            decision_guide=P.DECISION_GUIDE,
            output_schema=P.OUTPUT_SCHEMA_TEXT,
        )
        return [
            {"role": "system", "content": P.SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ]

    async def run(self, doc: Document, pair: GuidelinePair) -> SystemOutput:
        log = RunLog(doc_id=doc.doc_id, system_id=self.config.system_id)
        usage = Usage()
        messages = self.build_messages(doc, pair)
        item_ids = P.requested_item_ids(pair)
        limit = self.config.max_input_tokens or self.model.profile.context_tokens
        estimated = estimate_tokens(messages[0]["content"] + messages[1]["content"])
        output_cap = self.config.max_output_tokens or self.model.profile.max_output_tokens
        if estimated + output_cap > limit:
            log.failures.append(
                f"context overflow: ~{estimated} input + {output_cap} output > {limit}"
            )
            log.issues.extend(ItemIssue(i, "missing", "context overflow") for i in item_ids)
            return SystemOutput(self._result(doc, pair, [], usage, "failed"), log)
        payload = await call_json(
            self.model,
            messages,
            json_schema=P.DECISION_OUTPUT_JSON_SCHEMA,
            usage=usage,
            log=log,
            max_output_tokens=output_cap,
        )
        decisions: list[Any] = []
        if payload is not None:
            parsed = convert_model_items(
                payload.get("decisions") if isinstance(payload, dict) else None,
                doc=doc,
                pair=pair,
                expected_ids=item_ids,
                supplied_sids=doc.sentence_ids(),
                trace_step="b-lc.single_call",
            )
            decisions = parsed.decisions
            log.issues.extend(parsed.issues)
        else:
            log.issues.extend(ItemIssue(i, "missing", "no valid response") for i in item_ids)
        return SystemOutput(self._result(doc, pair, decisions, usage, _status(decisions, log)), log)

    def _result(
        self, doc: Document, pair: GuidelinePair, decisions: list[Any], usage: Usage, status: str
    ) -> Any:
        return make_result(
            system_id=self.config.system_id,
            doc=doc,
            pair=pair,
            decisions=decisions,
            usage=usage,
            config_digest=self.config.digest(),
            status=status,
        )


class ItemWiseBaseline:
    """AutoReporter / Kataoka-style: one prompt per requested item with item text + full doc."""

    def __init__(self, config: SystemConfig, model: ChatModel, concurrency: int = 8) -> None:
        self.config = config
        self.model = model
        self.concurrency = concurrency

    def build_messages(
        self, doc: Document, pair: GuidelinePair, item_id: str
    ) -> list[dict[str, Any]]:
        user = P.ITEMWISE_TASK.format(
            new_version=pair.new_version,
            old_version=pair.old_version,
            item_block=P.item_block(pair, item_id),
            item_context=P.item_context(pair, item_id, self.config.alignment_mode),
            doc_type=doc.doc_type,
            document=P.render_document(doc),
            decision_guide=P.DECISION_GUIDE,
            output_schema=P.OUTPUT_SCHEMA_TEXT,
            item_id=item_id,
        )
        return [
            {"role": "system", "content": P.SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ]

    async def run(self, doc: Document, pair: GuidelinePair) -> SystemOutput:
        log = RunLog(doc_id=doc.doc_id, system_id=self.config.system_id)
        usage = Usage()
        item_ids = P.requested_item_ids(pair)
        semaphore = asyncio.Semaphore(self.concurrency)
        output_cap = self.config.max_output_tokens or min(
            2048, self.model.profile.max_output_tokens
        )

        async def one(item_id: str) -> tuple[str, Any]:
            async with semaphore:
                payload = await call_json(
                    self.model,
                    self.build_messages(doc, pair, item_id),
                    json_schema=P.DECISION_OUTPUT_JSON_SCHEMA,
                    usage=usage,
                    log=log,
                    max_output_tokens=output_cap,
                )
                return item_id, payload

        results = await asyncio.gather(*(one(i) for i in item_ids))
        decisions: list[Any] = []
        for item_id, payload in results:
            if payload is None:
                log.issues.append(ItemIssue(item_id, "missing", "no valid response"))
                continue
            rows = payload.get("decisions") if isinstance(payload, dict) else None
            parsed = convert_model_items(
                rows,
                doc=doc,
                pair=pair,
                expected_ids=[item_id],
                supplied_sids=doc.sentence_ids(),
                trace_step="b-itemwise.item_call",
            )
            decisions.extend(parsed.decisions)
            log.issues.extend(parsed.issues)
        return SystemOutput(
            make_result(
                system_id=self.config.system_id,
                doc=doc,
                pair=pair,
                decisions=decisions,
                usage=usage,
                config_digest=self.config.digest(),
                status=_status(decisions, log),
            ),
            log,
        )

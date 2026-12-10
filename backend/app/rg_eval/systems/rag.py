"""B-RAG: hybrid BM25 + dense retrieval, RRF, cross-encoder rerank, then one judgement per item."""

from __future__ import annotations

import asyncio
from typing import Any

from app.rg_eval import prompts as P
from app.rg_eval.data import Document, GuidelinePair
from app.rg_eval.llm import ChatModel, Usage
from app.rg_eval.retrieval import Embedder, HybridRetriever, Reranker
from app.rg_eval.systems.base import (
    ItemIssue,
    RunLog,
    SystemConfig,
    SystemOutput,
    call_json,
    convert_model_items,
    make_result,
)


def item_query(pair: GuidelinePair, item_id: str, alignment_mode: str) -> str:
    item = pair.item(item_id)
    parts = [item.text if item else item_id]
    if alignment_mode != "none":
        for edge in pair.edges_into(item_id):
            if edge.old_item:
                old = pair.item(edge.old_item)
                if old:
                    parts.append(old.text)
    return " ".join(parts)


class RAGBaseline:
    def __init__(
        self,
        config: SystemConfig,
        model: ChatModel,
        embedder: Embedder,
        reranker: Reranker | None,
        *,
        concurrency: int = 8,
    ) -> None:
        self.config = config
        self.model = model
        self.embedder = embedder
        self.reranker = reranker
        self.top_k = int(config.extra.get("top_k", 8))
        self.candidates = int(config.extra.get("candidates", 30))
        self.concurrency = concurrency

    async def run(self, doc: Document, pair: GuidelinePair) -> SystemOutput:
        log = RunLog(doc_id=doc.doc_id, system_id=self.config.system_id)
        usage = Usage()
        texts = [s.text for s in doc.sentences]
        retriever = await asyncio.to_thread(
            HybridRetriever, texts, self.embedder, self.reranker, candidates=self.candidates
        )
        item_ids = P.requested_item_ids(pair)
        semaphore = asyncio.Semaphore(self.concurrency)
        output_cap = self.config.max_output_tokens or min(
            2048, self.model.profile.max_output_tokens
        )

        async def one(item_id: str) -> tuple[str, set[str], Any]:
            query = item_query(pair, item_id, self.config.alignment_mode)
            hits = await asyncio.to_thread(retriever.search, query, self.top_k)
            sids = {doc.sentences[h.index].sid for h in hits}
            log.trace.append(
                {
                    "item_id": item_id,
                    "retrieved": [
                        {
                            "sid": doc.sentences[h.index].sid,
                            "score": round(h.score, 5),
                            "bm25_rank": h.bm25_rank,
                            "dense_rank": h.dense_rank,
                        }
                        for h in hits
                    ],
                }
            )
            user = P.RAG_TASK.format(
                new_version=pair.new_version,
                old_version=pair.old_version,
                item_block=P.item_block(pair, item_id),
                item_context=P.item_context(pair, item_id, self.config.alignment_mode),
                doc_type=doc.doc_type,
                passages=P.render_document(doc, sids) or "(no sentences retrieved)",
                decision_guide=P.DECISION_GUIDE,
                output_schema=P.OUTPUT_SCHEMA_TEXT,
                item_id=item_id,
            )
            messages = [
                {"role": "system", "content": P.SYSTEM_PROMPT},
                {"role": "user", "content": user},
            ]
            async with semaphore:
                payload = await call_json(
                    self.model,
                    messages,
                    json_schema=P.DECISION_OUTPUT_JSON_SCHEMA,
                    usage=usage,
                    log=log,
                    max_output_tokens=output_cap,
                )
            return item_id, sids, payload

        decisions: list[Any] = []
        for item_id, sids, payload in await asyncio.gather(*(one(i) for i in item_ids)):
            if payload is None:
                log.issues.append(ItemIssue(item_id, "missing", "no valid response"))
                continue
            parsed = convert_model_items(
                payload.get("decisions") if isinstance(payload, dict) else None,
                doc=doc,
                pair=pair,
                expected_ids=[item_id],
                supplied_sids=sids,
                trace_step="b-rag.item_call",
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
                status="completed" if decisions else "failed",
            ),
            log,
        )

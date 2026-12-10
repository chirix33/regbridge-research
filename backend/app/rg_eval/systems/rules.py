"""B-Rules: keyword tagger + version graph (W1 crosswalk) + deterministic rules. No model.

This baseline is self-contained over W1's published data so it runs before W3's pipeline exists.
Its rules are a transparent, minimal reading of the change types (sprint plan §1 decision table);
they are not RegBridge's adjudicated rule set. The keyword threshold is tuned on dev only.
"""

from __future__ import annotations

import re
from typing import Any

from app.rg_eval import prompts as P
from app.rg_eval.contract import build_item_decision
from app.rg_eval.data import CrosswalkEdge, Document, GuidelinePair
from app.rg_eval.llm import Usage
from app.rg_eval.retrieval import BM25
from app.rg_eval.systems.base import (
    ACTION_BY_DECISION,
    SEVERITY_BY_DECISION,
    RunLog,
    SystemConfig,
    SystemOutput,
    make_result,
)


class KeywordTagger:
    """Tag each sentence with the best-matching old item when the BM25 score clears a threshold."""

    def __init__(self, pair: GuidelinePair, threshold: float, margin: float) -> None:
        self.items = pair.items_old
        self.bm25 = BM25([f"{i.section} {i.text}" for i in self.items])
        self.threshold = threshold
        self.margin = margin

    def tag(self, doc: Document) -> list[dict[str, Any]]:
        tags: list[dict[str, Any]] = []
        for sentence in doc.sentences:
            scores = self.bm25.scores(sentence.text)
            if not scores:
                continue
            order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
            best = scores[order[0]]
            second = scores[order[1]] if len(order) > 1 else 0.0
            if best >= self.threshold and best - second >= self.margin:
                confidence = min(1.0, best / (self.threshold * 3))
                tags.append(
                    {
                        "sid": sentence.sid,
                        "old_item": self.items[order[0]].id,
                        "confidence": round(confidence, 4),
                    }
                )
        return tags


class RulesBaseline:
    def __init__(self, config: SystemConfig) -> None:
        self.config = config
        self.threshold = float(config.extra.get("tag_threshold", 4.0))
        self.margin = float(config.extra.get("tag_margin", 0.5))
        self.added_threshold = float(config.extra.get("added_match_threshold", 6.0))

    def _stale_hits(self, pair: GuidelinePair, doc: Document, sids: list[str]) -> list[str]:
        texts = {s.sid: s.text for s in doc.sentences}
        hits = []
        for pattern in pair.stale_patterns:
            if pattern.enforcement_mode == "disabled":
                continue
            regex = re.compile(pattern.regex, re.IGNORECASE)
            if any(regex.search(texts.get(sid, "")) for sid in sids):
                hits.append(pattern.id)
        return hits

    def _decide(
        self,
        pair: GuidelinePair,
        doc: Document,
        edges: list[CrosswalkEdge],
        sids: list[str],
        added_support: list[str],
    ) -> tuple[str, list[str], str]:
        types = {e.change_type for e in edges}
        rule_ids = [f"brules:{e.id}" for e in edges]
        if not edges:
            return "HUMAN_EXPERT_REVIEW", ["brules:no-crosswalk-edge"], "No alignment row found."
        if "ADDED" in types:
            if added_support:
                return (
                    "HUMAN_EXPERT_REVIEW",
                    [*rule_ids, "brules:added-possible-content"],
                    "New item; keyword match suggests partial legacy content.",
                )
            return "ADD_REQUIRED_CONTENT", rule_ids, "New item with no matching legacy text."
        if not sids:
            return (
                "ADD_REQUIRED_CONTENT",
                [*rule_ids, "brules:no-tagged-legacy-text"],
                "No legacy sentence was tagged with the corresponding old item.",
            )
        if types & {"MERGED_INTO", "SPLIT_INTO"}:
            return "BREAK_LINEAGE_AND_REAUTHOR", rule_ids, "Item split or merged."
        if "REVISED" in types:
            return (
                "HUMAN_EXPERT_REVIEW",
                [*rule_ids, "brules:revised-needs-judgement"],
                "Item revised; rules cannot judge adequacy under the new wording.",
            )
        stale = self._stale_hits(pair, doc, sids)
        if stale:
            return (
                "REUSE_AFTER_METADATA_REPAIR",
                [*rule_ids, *(f"stale:{s}" for s in stale)],
                "Stale reference pattern found in legacy text.",
            )
        if "RENUMBERED" in types:
            return "REUSE_WITH_NEW_CONTEXT", rule_ids, "Item renumbered or moved."
        return "REUSE_AS_IS", rule_ids, "Item unchanged and legacy text present."

    async def run(self, doc: Document, pair: GuidelinePair) -> SystemOutput:
        log = RunLog(doc_id=doc.doc_id, system_id=self.config.system_id)
        tagger = KeywordTagger(pair, self.threshold, self.margin)
        tags = tagger.tag(doc)
        by_old: dict[str, list[str]] = {}
        for tag in tags:
            by_old.setdefault(tag["old_item"], []).append(tag["sid"])
        sentence_bm25 = BM25([s.text for s in doc.sentences])
        decisions: list[Any] = []
        graph_nodes: dict[str, dict[str, Any]] = {}
        graph_edges: list[dict[str, Any]] = []
        for item_id in P.requested_item_ids(pair):
            is_target = item_id in {i.id for i in pair.items_new}
            edges = pair.edges_into(item_id) if is_target else pair.edges_from(item_id)
            old_ids = [e.old_item for e in edges if e.old_item]
            sids = sorted({sid for old in old_ids for sid in by_old.get(old, [])})
            added_support: list[str] = []
            if is_target and any(e.change_type == "ADDED" for e in edges):
                item = pair.item(item_id)
                scores = sentence_bm25.scores(item.text if item else "")
                added_support = [
                    doc.sentences[i].sid
                    for i in sorted(range(len(scores)), key=lambda i: -scores[i])[:3]
                    if scores[i] >= self.added_threshold
                ]
            if is_target:
                decision, rule_ids, rationale = self._decide(pair, doc, edges, sids, added_support)
            else:
                decision, rule_ids, rationale = (
                    "DO_NOT_REUSE",
                    [f"brules:{e.id}" for e in edges],
                    "Old item removed in the new version.",
                )
            advisory = any(e.enforcement_mode != "hard" for e in edges)
            evidence = sids or added_support
            for edge in edges:
                if edge.old_item:
                    graph_nodes[edge.old_item] = {
                        "id": edge.old_item,
                        "kind": "item_old",
                        "label": edge.old_item,
                    }
                if edge.new_item:
                    graph_nodes[edge.new_item] = {
                        "id": edge.new_item,
                        "kind": "item_new",
                        "label": edge.new_item,
                    }
                graph_edges.append(
                    {
                        "id": edge.id,
                        "source": edge.old_item or "ADDED",
                        "target": edge.new_item or "REMOVED",
                        "kind": edge.change_type,
                    }
                )
            legacy = old_ids[0] if len(old_ids) == 1 else None
            if not is_target:
                legacy = item_id
            decisions.append(
                build_item_decision(
                    pair_id=pair.pair_id,
                    doc_id=doc.doc_id,
                    target_item=item_id if is_target else None,
                    legacy_item=legacy,
                    change_type=pair.change_type_for_target(item_id if is_target else None, legacy),
                    decision=decision,
                    severity=SEVERITY_BY_DECISION[decision],
                    evidence_sids=evidence,
                    standard_evidence=[
                        {
                            "source_id": str(e.evidence.get("source_id", "")),
                            "locator": str(e.evidence.get("locator", "")),
                            "quote": str(e.evidence.get("quote", "")),
                        }
                        for e in edges
                        if e.evidence
                    ],
                    rule_ids=rule_ids,
                    rationale=rationale,
                    repair={"action_code": ACTION_BY_DECISION[decision], "description": rationale},
                    confidence=0.5 if advisory else 0.8,
                    abstained=False,
                    abstain_reason=None,
                    human_review_required=decision == "HUMAN_EXPERT_REVIEW" or advisory,
                    trace=[
                        {
                            "step": "keyword_tag",
                            "kind": "deterministic",
                            "detail": f"{len(sids)} tagged legacy sentences",
                            "data": {"sids": list(sids)},
                        },
                        {
                            "step": "crosswalk_projection",
                            "kind": "deterministic",
                            "detail": ", ".join(e.id for e in edges) or "no edge",
                            "data": {"edges": [e.id for e in edges]},
                        },
                        {
                            "step": "rules",
                            "kind": "deterministic",
                            "detail": rationale,
                            "data": {"rule_ids": list(rule_ids)},
                        },
                    ],
                )
            )
        result = make_result(
            system_id=self.config.system_id,
            doc=doc,
            pair=pair,
            decisions=decisions,
            usage=Usage(),
            config_digest=self.config.digest(),
            status="completed",
            tagging=tags,
            graph={"nodes": list(graph_nodes.values()), "edges": graph_edges},
        )
        return SystemOutput(result, log)

"""Typed version graph built deterministically from a standards pair, then projected per document.

Node kinds: ``item_old``, ``item_new``, ``void`` (the ADDED source / REMOVED sink), ``evidence``,
``source``, ``stale_pattern``, ``sentence``.

Edge kinds: one change edge per crosswalk row (``UNCHANGED | RENUMBERED | REVISED | MERGED_INTO |
SPLIT_INTO | REMOVED | ADDED``) from old item (or ``void``) to new item (or ``void``);
``EVIDENCED_BY`` (old/new item or change evidence -> source); ``TAGGED_AS`` (sentence -> item,
model-originated, always ``candidate``); ``MATCHES_PATTERN`` (sentence -> stale pattern);
``SUPPORTS`` (sentence -> new item, from the semantic check, ``candidate``).

Rules never read the YAML directly: every fact they use comes from a query in this module.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import networkx as nx  # type: ignore[import-untyped]

from app.rg.schemas import ChangeType, GraphEdgeView, GraphNodeView, GraphView, RGDocument
from app.rg.standards import HARD_BASES, HARD_REVIEW_STATUSES, StandardsPair

CHANGE_KINDS = frozenset(change.value for change in ChangeType)
VOID = "void"


def old_node(item_id: str) -> str:
    return f"old:{item_id}"


def new_node(item_id: str) -> str:
    return f"new:{item_id}"


def sentence_node(sid: str) -> str:
    return f"sent:{sid}"


@dataclass(frozen=True)
class ChangeEdge:
    edge_id: str
    change_type: str
    old_item: str | None
    new_item: str | None
    effective_mode: str
    declared_mode: str
    pending_adjudication: bool
    review_status: str
    verification_basis: str
    evidence: dict[str, Any]
    listed_in_change_summary: bool = False
    conflict_group: str | None = None


@dataclass(frozen=True)
class SentenceTag:
    sid: str
    item_id: str
    confidence: float


@dataclass(frozen=True)
class PatternHit:
    sid: str
    pattern_id: str
    effective_mode: str
    pending_adjudication: bool
    match: str


class VersionGraph:
    def __init__(self, graph: nx.MultiDiGraph, pair: StandardsPair, *, structural: bool) -> None:
        self.g = graph
        self.pair = pair
        self.structural = structural  # False for the no-graph ablation

    # ---------------------------------------------------------------- construction

    @classmethod
    def build(cls, pair: StandardsPair, *, structural: bool = True) -> VersionGraph:
        g = nx.MultiDiGraph(pair_id=pair.pair_id)
        for pinned in pair.sources:
            g.add_node(
                f"src:{pinned.id}",
                kind="source",
                label=pinned.title,
                license=pinned.license,
                review_status=pinned.review_status.value,
            )
        for item in pair.items_new:
            g.add_node(
                new_node(item.id),
                kind="item_new",
                item_id=item.id,
                number=item.number,
                section=item.section,
                text=item.text,
                version=pair.new_version,
                label=f"{pair.new_version} {item.number}",
            )
        if structural:
            g.add_node(VOID, kind="void", label="(none)")
            for item in pair.items_old:
                g.add_node(
                    old_node(item.id),
                    kind="item_old",
                    item_id=item.id,
                    number=item.number,
                    section=item.section,
                    text=item.text,
                    version=pair.old_version,
                    label=f"{pair.old_version} {item.number}",
                )
            for edge in pair.edges:
                effective = pair.edge_effective(edge)
                source = old_node(edge.old_item) if edge.old_item else VOID
                target = new_node(edge.new_item) if edge.new_item else VOID
                evidence_id = f"ev:{edge.id}"
                g.add_node(
                    evidence_id,
                    kind="evidence",
                    label=edge.evidence.locator,
                    source_id=edge.evidence.source_id,
                    locator=edge.evidence.locator,
                    quote=edge.evidence.quote,
                )
                if g.has_node(f"src:{edge.evidence.source_id}"):
                    g.add_edge(
                        evidence_id,
                        f"src:{edge.evidence.source_id}",
                        key="from-source",
                        kind="FROM_SOURCE",
                    )
                g.add_edge(
                    source,
                    target,
                    key=edge.id,
                    kind=edge.change_type.value,
                    change_type=edge.change_type.value,
                    edge_id=edge.id,
                    effective_mode=effective.mode.value,
                    declared_mode=effective.declared.value,
                    pending_adjudication=effective.pending_adjudication,
                    review_status=edge.review_status.value,
                    verification_basis=edge.verification_basis,
                    evidence_node=evidence_id,
                    listed_in_change_summary=edge.listed_in_change_summary,
                    conflict_group=edge.conflict_group,
                )
            for pattern in pair.stale_patterns:
                effective = pair.pattern_effective(pattern)
                g.add_node(
                    f"pat:{pattern.id}",
                    kind="stale_pattern",
                    label=pattern.description,
                    pattern_id=pattern.id,
                    effective_mode=effective.mode.value,
                    pending_adjudication=effective.pending_adjudication,
                    repair=pattern.repair,
                )
        else:
            # The no-graph ablation keeps only the stale-pattern lexicon (not a version relation).
            for pattern in pair.stale_patterns:
                effective = pair.pattern_effective(pattern)
                g.add_node(
                    f"pat:{pattern.id}",
                    kind="stale_pattern",
                    label=pattern.description,
                    pattern_id=pattern.id,
                    effective_mode=effective.mode.value,
                    pending_adjudication=effective.pending_adjudication,
                    repair=pattern.repair,
                )
        return cls(g, pair, structural=structural)

    def copy(self) -> VersionGraph:
        return VersionGraph(self.g.copy(), self.pair, structural=self.structural)

    # ---------------------------------------------------------------- projection

    def project_document(self, doc: RGDocument, tags: Iterable[SentenceTag]) -> None:
        for sentence in doc.sentences:
            self.g.add_node(
                sentence_node(sentence.sid),
                kind="sentence",
                sid=sentence.sid,
                section=sentence.section,
                label=sentence.sid,
            )
        prefix = "old:" if self.structural else "new:"
        for tag in tags:
            item = f"{prefix}{tag.item_id}"
            if not self.g.has_node(item):
                continue
            self.g.add_edge(
                sentence_node(tag.sid),
                item,
                key=f"tag:{tag.sid}:{tag.item_id}",
                kind="TAGGED_AS",
                confidence=tag.confidence,
                review_status="candidate",
                origin="model",
            )

    def apply_stale_patterns(self, doc: RGDocument) -> list[PatternHit]:
        hits: list[PatternHit] = []
        compiled = [
            (pattern, re.compile(pattern.regex, 0 if pattern.case_sensitive else re.IGNORECASE))
            for pattern in self.pair.stale_patterns
            if self.g.nodes.get(f"pat:{pattern.id}", {}).get("effective_mode") != "disabled"
        ]
        for sentence in doc.sentences:
            for pattern, regex in compiled:
                match = regex.search(sentence.text[:5000])
                if not match:
                    continue
                node = self.g.nodes[f"pat:{pattern.id}"]
                self.g.add_edge(
                    sentence_node(sentence.sid),
                    f"pat:{pattern.id}",
                    key=f"pat:{sentence.sid}:{pattern.id}",
                    kind="MATCHES_PATTERN",
                    match=match.group(0)[:120],
                )
                hits.append(
                    PatternHit(
                        sentence.sid,
                        pattern.id,
                        node["effective_mode"],
                        bool(node["pending_adjudication"]),
                        match.group(0)[:120],
                    )
                )
        return hits

    def add_support(self, sid: str, new_item_id: str, verdict: str) -> None:
        if self.g.has_node(sentence_node(sid)) and self.g.has_node(new_node(new_item_id)):
            self.g.add_edge(
                sentence_node(sid),
                new_node(new_item_id),
                key=f"sup:{sid}:{new_item_id}",
                kind="SUPPORTS",
                verdict=verdict,
                review_status="candidate",
                origin="model",
            )

    # ---------------------------------------------------------------- queries

    def new_items(self) -> list[str]:
        return [
            data["item_id"] for _, data in self.g.nodes(data=True) if data.get("kind") == "item_new"
        ]

    def removed_old_items(self) -> list[str]:
        if not self.structural:
            return []
        return sorted(
            {
                self.g.nodes[source]["item_id"]
                for source, _, data in self.g.in_edges(VOID, data=True)
                if data.get("kind") == ChangeType.REMOVED.value
            }
        )

    def _change(self, data: dict[str, Any], old: str | None, new: str | None) -> ChangeEdge:
        evidence = self.g.nodes[data["evidence_node"]]
        return ChangeEdge(
            edge_id=data["edge_id"],
            change_type=data["change_type"],
            old_item=old,
            new_item=new,
            effective_mode=data["effective_mode"],
            declared_mode=data["declared_mode"],
            pending_adjudication=bool(data["pending_adjudication"]),
            review_status=data["review_status"],
            verification_basis=data["verification_basis"],
            listed_in_change_summary=bool(data.get("listed_in_change_summary")),
            conflict_group=data.get("conflict_group"),
            evidence={
                "source_id": evidence["source_id"],
                "locator": evidence["locator"],
                "quote": evidence.get("quote"),
            },
        )

    def incoming_changes(self, new_item_id: str) -> list[ChangeEdge]:
        node = new_node(new_item_id)
        if not self.structural or not self.g.has_node(node):
            return []
        changes = []
        for source, _, data in self.g.in_edges(node, data=True):
            if data.get("kind") in CHANGE_KINDS:
                old = self.g.nodes[source].get("item_id") if source != VOID else None
                changes.append(self._change(data, old, new_item_id))
        return sorted(changes, key=lambda change: change.edge_id)

    def outgoing_changes(self, old_item_id: str) -> list[ChangeEdge]:
        node = old_node(old_item_id)
        if not self.structural or not self.g.has_node(node):
            return []
        changes = []
        for _, target, data in self.g.out_edges(node, data=True):
            if data.get("kind") in CHANGE_KINDS:
                new = self.g.nodes[target].get("item_id") if target != VOID else None
                changes.append(self._change(data, old_item_id, new))
        return sorted(changes, key=lambda change: change.edge_id)

    def tagged_sentences(self, item_id: str, *, old: bool = True) -> list[SentenceTag]:
        node = old_node(item_id) if old else new_node(item_id)
        if not self.g.has_node(node):
            return []
        tags = [
            SentenceTag(self.g.nodes[source]["sid"], item_id, float(data["confidence"]))
            for source, _, data in self.g.in_edges(node, data=True)
            if data.get("kind") == "TAGGED_AS"
        ]
        return sorted(tags, key=lambda tag: tag.sid)

    def pattern_hits_for(self, sids: Iterable[str]) -> list[PatternHit]:
        hits: list[PatternHit] = []
        for sid in sids:
            node = sentence_node(sid)
            if not self.g.has_node(node):
                continue
            for _, target, data in self.g.out_edges(node, data=True):
                if data.get("kind") == "MATCHES_PATTERN":
                    pattern = self.g.nodes[target]
                    hits.append(
                        PatternHit(
                            sid,
                            pattern["pattern_id"],
                            pattern["effective_mode"],
                            bool(pattern["pending_adjudication"]),
                            data["match"],
                        )
                    )
        return hits

    def pattern_repair(self, pattern_id: str) -> str | None:
        node = self.g.nodes.get(f"pat:{pattern_id}", {})
        repair = node.get("repair")
        return str(repair) if repair else None

    def item_text(self, item_id: str, *, old: bool) -> str:
        node = old_node(item_id) if old else new_node(item_id)
        return str(self.g.nodes[node]["text"]) if self.g.has_node(node) else ""

    def item_label(self, item_id: str, *, old: bool) -> str:
        node = old_node(item_id) if old else new_node(item_id)
        return str(self.g.nodes[node]["label"]) if self.g.has_node(node) else item_id

    # ---------------------------------------------------------------- integrity and view

    def integrity_errors(self) -> list[str]:
        errors: list[str] = []
        for source, target, data in self.g.edges(data=True):
            kind = data.get("kind")
            source_kind = self.g.nodes[source].get("kind")
            target_kind = self.g.nodes[target].get("kind")
            if kind in CHANGE_KINDS:
                if kind == "ADDED" and not (source_kind == "void" and target_kind == "item_new"):
                    errors.append(f"{data.get('edge_id')}: ADDED must run void -> item_new")
                elif kind == "REMOVED" and not (
                    source_kind == "item_old" and target_kind == "void"
                ):
                    errors.append(f"{data.get('edge_id')}: REMOVED must run item_old -> void")
                elif kind not in {"ADDED", "REMOVED"} and not (
                    source_kind == "item_old" and target_kind == "item_new"
                ):
                    errors.append(f"{data.get('edge_id')}: {kind} must run item_old -> item_new")
                if data.get("effective_mode") == "hard" and (
                    data.get("verification_basis") not in HARD_BASES
                    or data.get("review_status")
                    not in {status.value for status in HARD_REVIEW_STATUSES}
                ):
                    errors.append(
                        f"{data.get('edge_id')}: effective hard without a reviewed hard basis"
                    )
            if kind in {"TAGGED_AS", "SUPPORTS"} and data.get("review_status") != "candidate":
                errors.append(f"{source}->{target}: model-originated edge must stay candidate")
        return errors

    def view(self, focus_items: set[str], focus_sids: set[str]) -> GraphView:
        """The projected neighbourhood: focus items, their change edges, evidence and sentences."""
        keep: set[str] = set()
        for item in focus_items:
            for node in (new_node(item), old_node(item)):
                if self.g.has_node(node):
                    keep.add(node)
        for node in list(keep):
            for neighbour in (*self.g.predecessors(node), *self.g.successors(node)):
                kind = self.g.nodes[neighbour].get("kind")
                if kind in {"item_old", "item_new", "void"}:
                    keep.add(neighbour)
        for sid in focus_sids:
            if self.g.has_node(sentence_node(sid)):
                keep.add(sentence_node(sid))
        for source, target, data in list(self.g.edges(data=True)):
            if data.get("kind") in CHANGE_KINDS and source in keep and target in keep:
                keep.add(data["evidence_node"])
            if data.get("kind") == "MATCHES_PATTERN" and source in keep:
                keep.add(target)
        nodes = [
            GraphNodeView(
                id=node,
                kind=str(data.get("kind")),
                label=str(data.get("label", node)),
                data={
                    key: value
                    for key, value in data.items()
                    if key
                    in {
                        "item_id",
                        "number",
                        "section",
                        "version",
                        "source_id",
                        "locator",
                        "quote",
                        "effective_mode",
                        "pattern_id",
                        "sid",
                    }
                    and value is not None
                },
            )
            for node, data in self.g.nodes(data=True)
            if node in keep
        ]
        edges = [
            GraphEdgeView(
                id=str(key),
                source=source,
                target=target,
                kind=str(data.get("kind")),
                data=_edge_view_data(data),
            )
            for source, target, key, data in self.g.edges(keys=True, data=True)
            if source in keep and target in keep
        ]
        return GraphView(
            nodes=sorted(nodes, key=lambda n: n.id), edges=sorted(edges, key=lambda e: e.id)
        )


_EDGE_VIEW_KEYS = frozenset(
    {
        "confidence",
        "effective_mode",
        "declared_mode",
        "review_status",
        "pending_adjudication",
        "verification_basis",
        "match",
        "verdict",
        "edge_id",
        "conflict_group",
        "listed_in_change_summary",
    }
)


def _edge_view_data(data: dict[str, Any]) -> dict[str, Any]:
    view = {key: value for key, value in data.items() if key in _EDGE_VIEW_KEYS}
    if "effective_mode" in view:
        view["enforcement_mode"] = view["effective_mode"]  # name the UI reads
    return view

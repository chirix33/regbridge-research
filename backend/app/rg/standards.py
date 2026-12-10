"""Loader and validator for W1 standards data (contract section 1).

Governance enforced here, not in callers:
- A crosswalk edge or stale pattern declared ``hard`` is refused as hard unless its
  ``verification_basis`` is in ``HARD_BASES`` (``direct_standard_encoding`` or
  ``mechanical_derivation``, AGENTS.md section 5). It is downgraded to ``advisory`` and the
  refusal is recorded as an issue.
- A ``hard`` declaration only becomes *effective* once a human has reviewed it: ``review_status``
  in ``HARD_REVIEW_STATUSES`` (``source_verified``, the user's check of the pinned source, or
  ``author_adjudicated_for_demo``). ``candidate`` acts as advisory and says so. Advisory and other
  non-hard declarations keep their mode whatever their status.
- ``rejected`` entries are kept for audit but are ``disabled``.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.rg.config import guidelines_dir
from app.rg.schemas import PAIR_IDS, ChangeType, EnforcementMode, ReviewStatus

ITEM_ID = re.compile(r"^[A-Za-z][A-Za-z0-9-]*-\d{4}:[A-Za-z0-9.]+$")
VerificationBasis = Literal[
    "direct_standard_encoding",
    "mechanical_derivation",
    "author_interpretation",
    "semantic_inference",
]
# AGENTS.md section 5: the bases that may back a hard rule, and the human-reviewed statuses that
# make a hard declaration effective (changed 2026-12-07 to accept source_verified, which is the
# stronger review: the user checked the pinned source, locator and transcription).
HARD_BASES = frozenset({"direct_standard_encoding", "mechanical_derivation"})
HARD_REVIEW_STATUSES = frozenset(
    {ReviewStatus.SOURCE_VERIFIED, ReviewStatus.AUTHOR_ADJUDICATED_FOR_DEMO}
)


class StandardsLoadError(RuntimeError):
    """The pair's standards data is missing or structurally invalid."""


class _Loose(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class EvidenceRef(_Loose):
    source_id: str
    locator: str
    quote: str | None = None


class Source(_Loose):
    id: str
    title: str
    issuer: str | None = None
    version: str | None = None
    url: str | None = None
    retrieved_at: str | None = None
    local_path: str | None = None
    sha256: str | None = None
    license: str | None = None
    bindingness: str = "recommendation"
    review_status: ReviewStatus = ReviewStatus.CANDIDATE


class Item(_Loose):
    id: str
    number: str
    section: str | None = None
    topic: str | None = None
    text: str
    evidence: EvidenceRef | None = None
    aliases: tuple[str, ...] = ()  # corpus label names (data from W1), shown as subcategories

    @model_validator(mode="after")
    def _id_shape(self) -> Item:
        if not ITEM_ID.match(self.id):
            raise ValueError(f"item id {self.id!r} must look like GUIDELINE-YEAR:number")
        return self


class ItemsFile(_Loose):
    version: str
    items: tuple[Item, ...] = Field(min_length=1)


class CrosswalkEdge(_Loose):
    id: str
    old_item: str | None
    new_item: str | None
    change_type: ChangeType
    evidence: EvidenceRef
    verification_basis: VerificationBasis = "author_interpretation"
    enforcement_mode: EnforcementMode = EnforcementMode.ADVISORY
    review_status: ReviewStatus = ReviewStatus.CANDIDATE
    note: str | None = ""
    listed_in_change_summary: bool = False  # named in the statement's own change box
    conflict_group: str | None = None  # alternative edges where official sources disagree

    @model_validator(mode="after")
    def _endpoints(self) -> CrosswalkEdge:
        if self.change_type is ChangeType.ADDED and (self.old_item or not self.new_item):
            raise ValueError(f"{self.id}: ADDED edges need new_item and no old_item")
        if self.change_type is ChangeType.REMOVED and (self.new_item or not self.old_item):
            raise ValueError(f"{self.id}: REMOVED edges need old_item and no new_item")
        if self.change_type not in {ChangeType.ADDED, ChangeType.REMOVED} and not (
            self.old_item and self.new_item
        ):
            raise ValueError(f"{self.id}: {self.change_type} edges need both endpoints")
        return self


class CrosswalkFile(_Loose):
    pair_id: str
    edges: tuple[CrosswalkEdge, ...]


class StalePattern(_Loose):
    id: str
    regex: str = Field(min_length=1, max_length=400)
    description: str
    evidence: EvidenceRef | None = None
    verification_basis: VerificationBasis = "direct_standard_encoding"
    enforcement_mode: EnforcementMode = EnforcementMode.ADVISORY
    review_status: ReviewStatus = ReviewStatus.CANDIDATE
    flags: str | None = "IGNORECASE"
    repair: str | None = None

    @property
    def case_sensitive(self) -> bool:
        return "IGNORECASE" not in (self.flags or "").upper()


class StalePatternsFile(_Loose):
    patterns: tuple[StalePattern, ...] = ()


@dataclass(frozen=True)
class Effective:
    mode: EnforcementMode
    declared: EnforcementMode
    pending_adjudication: bool
    note: str


def effective_enforcement(
    declared: EnforcementMode, basis: str, review_status: ReviewStatus
) -> Effective:
    """Map a declared enforcement mode to the mode that may actually drive a decision."""
    if review_status is ReviewStatus.REJECTED or declared is EnforcementMode.DISABLED:
        return Effective(EnforcementMode.DISABLED, declared, False, "rejected or disabled")
    if declared is EnforcementMode.HARD:
        if basis not in HARD_BASES:
            return Effective(
                EnforcementMode.ADVISORY,
                declared,
                False,
                f"hard refused: verification_basis is {basis}, not "
                "direct_standard_encoding or mechanical_derivation",
            )
        if review_status in HARD_REVIEW_STATUSES:
            return Effective(EnforcementMode.HARD, declared, False, f"hard ({review_status.value})")
        return Effective(
            EnforcementMode.ADVISORY,
            declared,
            True,
            f"declared hard but review_status is {review_status.value}; acting as advisory "
            "until source verification or author adjudication",
        )
    return Effective(declared, declared, False, declared.value)


@dataclass(frozen=True)
class StandardsPair:
    pair_id: str
    root: Path
    sources: tuple[Source, ...]
    old_version: str
    new_version: str
    items_old: tuple[Item, ...]
    items_new: tuple[Item, ...]
    edges: tuple[CrosswalkEdge, ...]
    stale_patterns: tuple[StalePattern, ...]
    file_digests: dict[str, str]
    issues: tuple[str, ...] = field(default_factory=tuple)

    @property
    def digest(self) -> str:
        joined = "|".join(f"{name}:{value}" for name, value in sorted(self.file_digests.items()))
        return hashlib.sha256(joined.encode()).hexdigest()

    def item(self, item_id: str) -> Item | None:
        for item in (*self.items_old, *self.items_new):
            if item.id == item_id:
                return item
        return None

    def source(self, source_id: str) -> Source | None:
        return next((source for source in self.sources if source.id == source_id), None)

    def edge_effective(self, edge: CrosswalkEdge) -> Effective:
        effective = effective_enforcement(
            edge.enforcement_mode, edge.verification_basis, edge.review_status
        )
        if edge.conflict_group and effective.mode is EnforcementMode.HARD:
            return Effective(
                EnforcementMode.ADVISORY,
                effective.declared,
                False,
                f"hard refused: official sources conflict ({edge.conflict_group})",
            )
        return effective

    def pattern_effective(self, pattern: StalePattern) -> Effective:
        return effective_enforcement(
            pattern.enforcement_mode, pattern.verification_basis, pattern.review_status
        )

    def governance_summary(self) -> list[str]:
        notes: list[str] = []
        pending = [edge.id for edge in self.edges if self.edge_effective(edge).pending_adjudication]
        if pending:
            notes.append(
                f"{len(pending)} of {len(self.edges)} crosswalk edges are declared hard but "
                "not yet reviewed (source_verified or author_adjudicated_for_demo); they act as "
                "advisory, so DO_NOT_REUSE and "
                "BREAK_LINEAGE_AND_REAUTHOR outcomes they support escalate to HUMAN_EXPERT_REVIEW."
            )
        refused = [
            edge.id
            for edge in self.edges
            if self.edge_effective(edge).note.startswith("hard refused")
        ]
        if refused:
            notes.append(f"hard refused for non-direct encodings: {', '.join(refused[:10])}")
        hard = [edge.id for edge in self.edges if self.edge_effective(edge).mode == "hard"]
        notes.append(f"{len(hard)} crosswalk edges are effectively hard.")
        notes.extend(self.issues)
        return notes


def _read_yaml(path: Path) -> tuple[Any, str]:
    if not path.is_file():
        raise StandardsLoadError(f"missing standards file: {path.name}")
    raw = path.read_bytes()
    if len(raw) > 5_000_000:
        raise StandardsLoadError(f"standards file too large: {path.name}")
    return yaml.safe_load(raw.decode("utf-8")), hashlib.sha256(raw).hexdigest()


def _validate(model: type[BaseModel], payload: Any, name: str) -> Any:
    try:
        return model.model_validate(payload)
    except ValidationError as error:
        raise StandardsLoadError(f"{name} failed validation: {error}") from error


def load_pair(pair_id: str, root: Path | None = None) -> StandardsPair:
    if pair_id not in PAIR_IDS:
        raise StandardsLoadError(f"unknown pair_id {pair_id!r}")
    base = (root or guidelines_dir()) / pair_id
    digests: dict[str, str] = {}

    sources_payload, digests["sources.yaml"] = (
        _read_yaml(base / "sources.yaml") if (base / "sources.yaml").is_file() else ([], "")
    )
    if isinstance(sources_payload, dict):
        sources_payload = sources_payload.get("sources", [])
    sources = tuple(_validate(Source, entry, "sources.yaml") for entry in sources_payload or [])

    old_payload, digests["items_old.yaml"] = _read_yaml(base / "items_old.yaml")
    new_payload, digests["items_new.yaml"] = _read_yaml(base / "items_new.yaml")
    items_old: ItemsFile = _validate(ItemsFile, old_payload, "items_old.yaml")
    items_new: ItemsFile = _validate(ItemsFile, new_payload, "items_new.yaml")

    crosswalk_payload, digests["crosswalk.yaml"] = _read_yaml(base / "crosswalk.yaml")
    crosswalk: CrosswalkFile = _validate(CrosswalkFile, crosswalk_payload, "crosswalk.yaml")
    if crosswalk.pair_id != pair_id:
        raise StandardsLoadError(f"crosswalk pair_id {crosswalk.pair_id!r} != {pair_id!r}")

    patterns: tuple[StalePattern, ...] = ()
    if (base / "stale_patterns.yaml").is_file():
        pattern_payload, digests["stale_patterns.yaml"] = _read_yaml(base / "stale_patterns.yaml")
        if isinstance(pattern_payload, list):
            pattern_payload = {"patterns": pattern_payload}
        patterns = _validate(StalePatternsFile, pattern_payload, "stale_patterns.yaml").patterns

    issues: list[str] = []
    old_ids = {item.id for item in items_old.items}
    new_ids = {item.id for item in items_new.items}
    for ids, label in ((old_ids, "items_old"), (new_ids, "items_new")):
        if len(ids) != len(items_old.items if label == "items_old" else items_new.items):
            raise StandardsLoadError(f"duplicate item ids in {label}.yaml")
    edge_ids = [edge.id for edge in crosswalk.edges]
    if len(edge_ids) != len(set(edge_ids)):
        raise StandardsLoadError("duplicate crosswalk edge ids")
    for edge in crosswalk.edges:
        if edge.old_item and edge.old_item not in old_ids:
            raise StandardsLoadError(f"{edge.id}: old_item {edge.old_item} not in items_old")
        if edge.new_item and edge.new_item not in new_ids:
            raise StandardsLoadError(f"{edge.id}: new_item {edge.new_item} not in items_new")
    source_ids = {source.id for source in sources}
    if source_ids:
        for edge in crosswalk.edges:
            if edge.evidence.source_id not in source_ids:
                issues.append(f"{edge.id}: evidence source {edge.evidence.source_id} not pinned")
    mapped_new = {edge.new_item for edge in crosswalk.edges if edge.new_item}
    unmapped = sorted(new_ids - mapped_new)
    if unmapped:
        issues.append(f"new items with no crosswalk edge (treated as UNMAPPED): {unmapped[:12]}")
    mapped_old = {edge.old_item for edge in crosswalk.edges if edge.old_item}
    orphan_old = sorted(old_ids - mapped_old)
    if orphan_old:
        issues.append(f"old items with no crosswalk edge: {orphan_old[:12]}")
    for pattern in patterns:
        try:
            re.compile(pattern.regex)
        except re.error as error:
            raise StandardsLoadError(f"stale pattern {pattern.id} invalid: {error}") from error

    return StandardsPair(
        pair_id=pair_id,
        root=base,
        sources=sources,
        old_version=items_old.version,
        new_version=items_new.version,
        items_old=items_old.items,
        items_new=items_new.items,
        edges=crosswalk.edges,
        stale_patterns=patterns,
        file_digests={name: value for name, value in digests.items() if value},
        issues=tuple(issues),
    )


@lru_cache(maxsize=16)
def _cached(pair_id: str, root: str, stamp: tuple[float, ...]) -> StandardsPair:
    return load_pair(pair_id, Path(root))


def get_pair(pair_id: str, root: Path | None = None) -> StandardsPair:
    """Cached load, invalidated when any standards file changes on disk."""
    base_root = root or guidelines_dir()
    base = base_root / pair_id
    stamp = tuple(
        (base / name).stat().st_mtime if (base / name).exists() else 0.0
        for name in (
            "sources.yaml",
            "items_old.yaml",
            "items_new.yaml",
            "crosswalk.yaml",
            "stale_patterns.yaml",
        )
    )
    return _cached(pair_id, str(base_root), stamp)


def available_pairs(root: Path | None = None) -> list[str]:
    base = root or guidelines_dir()
    return [pair for pair in PAIR_IDS if (base / pair / "crosswalk.yaml").is_file()]

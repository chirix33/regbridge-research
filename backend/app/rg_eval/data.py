"""Loaders for W1 guideline data and W2 corpus/gold (contract §1-§2).

Inference-time inputs (documents, guideline items, crosswalk, change text) and scoring-only inputs
(gold tiers, ``old_labels.jsonl``) are loaded through separate functions. Systems receive a
``SystemInput`` built only from inference-time inputs; see ``systems/base.py``.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
GUIDELINES_DIR = REPO_ROOT / "data" / "guidelines"
CORPUS_DIR = REPO_ROOT / "data" / "rg-corpus"
RESULTS_DIR = REPO_ROOT / "results" / "rg"
PAPER_DIR = REPO_ROOT / "paper" / "naacl2027"

PAIR_IDS: tuple[str, ...] = ("spirit-2013-2025", "consort-2010-2025", "prisma-2009-2020")
CHANGE_TYPES: tuple[str, ...] = (
    "UNCHANGED",
    "RENUMBERED",
    "REVISED",
    "MERGED_INTO",
    "SPLIT_INTO",
    "REMOVED",
    "ADDED",
)
TIERS: tuple[str, ...] = ("M", "H", "P")


class DataMissingError(FileNotFoundError):
    """A required W1/W2 input has not been published yet."""


# --------------------------------------------------------------------------- digests


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_json(value: Any) -> str:
    return sha256_text(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str))


def digest_path(path: Path, *, suffixes: tuple[str, ...] | None = None) -> str | None:
    """SHA-256 of a file, or of a directory tree (sorted relative paths + contents)."""

    if not path.exists():
        return None
    if path.is_file():
        return sha256_bytes(path.read_bytes())
    digest = hashlib.sha256()
    for child in sorted(p for p in path.rglob("*") if p.is_file()):
        if "__pycache__" in child.parts:
            continue
        if suffixes and child.suffix not in suffixes:
            continue
        digest.update(child.relative_to(path).as_posix().encode())
        digest.update(b"\0")
        digest.update(hashlib.sha256(child.read_bytes()).digest())
    return digest.hexdigest()


# --------------------------------------------------------------------------- guidelines


@dataclass(frozen=True)
class GuidelineItem:
    id: str
    number: str
    section: str
    text: str
    version: str


@dataclass(frozen=True)
class CrosswalkEdge:
    id: str
    old_item: str | None
    new_item: str | None
    change_type: str
    evidence: dict[str, Any]
    verification_basis: str
    enforcement_mode: str
    review_status: str
    note: str = ""


@dataclass(frozen=True)
class StalePattern:
    id: str
    regex: str
    description: str
    enforcement_mode: str
    review_status: str
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class GuidelinePair:
    pair_id: str
    old_version: str
    new_version: str
    items_old: list[GuidelineItem]
    items_new: list[GuidelineItem]
    crosswalk: list[CrosswalkEdge]
    stale_patterns: list[StalePattern]
    change_text: str | None
    digest: str

    def item(self, item_id: str) -> GuidelineItem | None:
        for item in (*self.items_old, *self.items_new):
            if item.id == item_id:
                return item
        return None

    def edges_into(self, new_item: str) -> list[CrosswalkEdge]:
        return [edge for edge in self.crosswalk if edge.new_item == new_item]

    def edges_from(self, old_item: str) -> list[CrosswalkEdge]:
        return [edge for edge in self.crosswalk if edge.old_item == old_item]

    def removed_old_items(self) -> list[str]:
        return sorted(
            {
                edge.old_item
                for edge in self.crosswalk
                if edge.change_type == "REMOVED" and edge.old_item
            }
        )

    def change_type_for_target(self, new_item: str | None, legacy_item: str | None) -> str | None:
        if new_item is None:
            return "REMOVED" if legacy_item else None
        edges = self.edges_into(new_item)
        if not edges:
            return None
        if legacy_item:
            for edge in edges:
                if edge.old_item == legacy_item:
                    return edge.change_type
        types = {edge.change_type for edge in edges}
        for preferred in ("ADDED", "REVISED", "SPLIT_INTO", "MERGED_INTO", "RENUMBERED"):
            if preferred in types:
                return preferred
        return sorted(types)[0]


def _read_yaml(path: Path) -> Any:
    if not path.is_file():
        raise DataMissingError(f"missing guideline input: {path.relative_to(REPO_ROOT)}")
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _items(payload: Any) -> list[GuidelineItem]:
    version = str(payload.get("version", ""))
    return [
        GuidelineItem(
            id=str(raw["id"]),
            number=str(raw.get("number", "")),
            section=str(raw.get("section", "")),
            text=str(raw.get("text", "")),
            version=version,
        )
        for raw in payload.get("items", [])
    ]


def load_pair(pair_id: str, root: Path | None = None) -> GuidelinePair:
    root = root if root is not None else GUIDELINES_DIR
    pair_dir = root / pair_id
    old = _read_yaml(pair_dir / "items_old.yaml")
    new = _read_yaml(pair_dir / "items_new.yaml")
    crosswalk = _read_yaml(pair_dir / "crosswalk.yaml")
    stale_path = pair_dir / "stale_patterns.yaml"
    stale_raw = _read_yaml(stale_path) if stale_path.is_file() else []
    if isinstance(stale_raw, dict):
        stale_raw = stale_raw.get("patterns", [])
    change_text = None
    for name in ("change_text.md", "change_text.txt"):
        candidate = pair_dir / name
        if candidate.is_file():
            change_text = candidate.read_text(encoding="utf-8")
            break
    edges = [
        CrosswalkEdge(
            id=str(raw["id"]),
            old_item=raw.get("old_item"),
            new_item=raw.get("new_item"),
            change_type=str(raw["change_type"]),
            evidence=dict(raw.get("evidence") or {}),
            verification_basis=str(raw.get("verification_basis", "author_interpretation")),
            enforcement_mode=str(raw.get("enforcement_mode", "advisory")),
            review_status=str(raw.get("review_status", "candidate")),
            note=str(raw.get("note") or ""),
        )
        for raw in crosswalk.get("edges", [])
    ]
    patterns = [
        StalePattern(
            id=str(raw["id"]),
            regex=str(raw["regex"]),
            description=str(raw.get("description", "")),
            enforcement_mode=str(raw.get("enforcement_mode", "advisory")),
            review_status=str(raw.get("review_status", "candidate")),
            evidence=dict(raw.get("evidence") or {}),
        )
        for raw in stale_raw or []
    ]
    return GuidelinePair(
        pair_id=pair_id,
        old_version=str(old.get("version", "")),
        new_version=str(new.get("version", "")),
        items_old=_items(old),
        items_new=_items(new),
        crosswalk=edges,
        stale_patterns=patterns,
        change_text=change_text,
        digest=digest_path(pair_dir) or "",
    )


# --------------------------------------------------------------------------- corpus


@dataclass(frozen=True)
class Sentence:
    sid: str
    section: str
    text: str


@dataclass
class Document:
    doc_id: str
    pair_id: str
    doc_type: str
    sentences: list[Sentence]
    source: dict[str, Any]
    raw: dict[str, Any]

    def sentence_ids(self) -> set[str]:
        return {sentence.sid for sentence in self.sentences}

    def sections(self) -> list[str]:
        seen: list[str] = []
        for sentence in self.sentences:
            if sentence.section not in seen:
                seen.append(sentence.section)
        return seen


def load_document(doc_id: str, root: Path | None = None) -> Document:
    root = root if root is not None else CORPUS_DIR
    path = root / "documents" / f"{doc_id}.json"
    if not path.is_file():
        raise DataMissingError(f"missing corpus document: {path.relative_to(REPO_ROOT)}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    return Document(
        doc_id=str(raw["doc_id"]),
        pair_id=str(raw["pair_id"]),
        doc_type=str(raw.get("doc_type", "")),
        sentences=[
            Sentence(sid=str(s["sid"]), section=str(s.get("section", "")), text=str(s["text"]))
            for s in raw.get("sentences", [])
        ],
        source=dict(raw.get("source") or {}),
        raw=raw,
    )


def load_splits(root: Path | None = None) -> dict[str, list[str]]:
    root = root if root is not None else CORPUS_DIR
    path = root / "splits.json"
    if not path.is_file():
        raise DataMissingError(f"missing splits: {path.relative_to(REPO_ROOT)}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    # Non-list entries (e.g. "meta" with the content digest) are not splits.
    return {
        key: [str(item) for item in value]
        for key, value in payload.items()
        if isinstance(value, list)
    }


def split_doc_ids(split: str, root: Path | None = None) -> list[str]:
    root = root if root is not None else CORPUS_DIR
    splits = load_splits(root)
    if split not in splits:
        raise KeyError(f"unknown split {split!r}; available: {sorted(splits)}")
    return list(splits[split])


SHOWCASE_SPLIT = "showcase"
_CC_BY = re.compile(r"^cc[ -]by(?:[ -]\d(?:\.\d)?)?$")


def _licence_terms(field_value: str) -> list[str]:
    """``"cc-by (PRISMA-AI) / cc by (Europe PMC)"`` -> ``["cc-by", "cc by"]``."""

    terms = []
    for part in field_value.split("/"):
        terms.append(re.sub(r"\(.*?\)", "", part).strip().lower())
    return [t for t in terms if t]


def load_showcase_doc_ids(root: Path | None = None) -> list[str]:
    """Public-demo showcase documents (data/rg-corpus/README.md licence rules).

    A document qualifies when ``licences.csv`` puts it in the dev split, its full text is in the
    repository, and every licence source says plain CC BY (no NC, ND, SA, CC0 or unknown).
    Held-out documents are never showcased.
    """

    root = root if root is not None else CORPUS_DIR
    path = root / "licences.csv"
    if not path.is_file():
        raise DataMissingError(f"missing licences: {path}")
    out: list[str] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            terms = _licence_terms(row.get("article_licence", ""))
            if (
                row.get("split") == "dev"
                and row.get("full_text_in_repo", "").strip().lower().startswith("yes")
                and terms
                and all(_CC_BY.match(t) for t in terms)
            ):
                out.append(row["doc_id"])
    return out


# --------------------------------------------------------------------------- scoring-only inputs


@dataclass(frozen=True)
class GoldRow:
    doc_id: str
    pair_id: str
    target_item: str | None
    legacy_item: str | None
    decision: str
    evidence_sids: tuple[str, ...]
    adequacy: str | None
    tier: str
    provenance: str
    review_status: str

    @property
    def key(self) -> str:
        return item_key(self.target_item, self.legacy_item)


def item_key(target_item: str | None, legacy_item: str | None) -> str:
    """Scoring key: the target item, or ``removed:<legacy>`` for removed legacy items."""

    if target_item:
        return str(target_item)
    return f"removed:{legacy_item}"


def load_gold(tiers: tuple[str, ...] = TIERS, root: Path | None = None) -> list[GoldRow]:
    root = root if root is not None else CORPUS_DIR
    """Load gold rows. Scoring only: never pass these to a system."""

    rows: list[GoldRow] = []
    for tier in tiers:
        path = root / "gold" / f"tier_{tier.lower()}.jsonl"
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            raw = json.loads(line)
            rows.append(
                GoldRow(
                    doc_id=str(raw["doc_id"]),
                    pair_id=str(raw["pair_id"]),
                    target_item=raw.get("target_item"),
                    legacy_item=raw.get("legacy_item"),
                    decision=str(raw["decision"]),
                    evidence_sids=tuple(str(s) for s in raw.get("evidence_sids") or ()),
                    adequacy=raw.get("adequacy"),
                    tier=str(raw.get("tier", tier)),
                    provenance=str(raw.get("provenance", "")),
                    review_status=str(raw.get("review_status", "candidate")),
                )
            )
    return rows


def load_old_labels_for_scoring(root: Path | None = None) -> list[tuple[str, str, str]]:
    root = root if root is not None else CORPUS_DIR
    """Expert old-version sentence labels as (doc_id, sid, old_item). Scoring only."""

    path = root / "old_labels.jsonl"
    if not path.is_file():
        return []
    triples: list[tuple[str, str, str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            raw = json.loads(line)
            triples.append((str(raw["doc_id"]), str(raw["sid"]), str(raw["old_item"])))
    return triples


def load_old_item_coverage(root: Path | None = None) -> dict[str, frozenset[str]]:
    """Old-version items with sentence-level corpus labels, per old version. Scoring only.

    Reads ``old_item_coverage.json`` (``{version: {"sentence_level_covered": {item: [...]}}}``).
    Returns an empty mapping when the file is absent.
    """

    root = root if root is not None else CORPUS_DIR
    path = root / "old_item_coverage.json"
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    coverage: dict[str, frozenset[str]] = {}
    for version, entry in raw.items():
        if isinstance(entry, dict) and isinstance(entry.get("sentence_level_covered"), dict):
            coverage[str(version)] = frozenset(str(k) for k in entry["sentence_level_covered"])
    return coverage


def corpus_digests(root: Path | None = None) -> dict[str, str | None]:
    root = root if root is not None else CORPUS_DIR
    return {
        "splits": digest_path(root / "splits.json"),
        "gold": digest_path(root / "gold"),
        "documents": digest_path(root / "documents"),
        "old_labels": digest_path(root / "old_labels.jsonl"),
    }

"""Read-only access to W2 corpus documents (contract section 2).

This module deliberately exposes **no** access to ``old_labels.jsonl`` or ``gold/``: reference
labels must never reach inference. Evaluation code (W4) reads them itself.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import ValidationError

from app.rg.config import corpus_dir
from app.rg.schemas import RGDocument

DOC_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
MAX_DOCUMENT_BYTES = 20_000_000


class CorpusError(RuntimeError):
    pass


def _documents_dir(root: Path | None) -> Path:
    return (root or corpus_dir()) / "documents"


def load_document(doc_id: str, root: Path | None = None) -> RGDocument:
    if not DOC_ID.match(doc_id):
        raise CorpusError("invalid doc_id")
    directory = _documents_dir(root).resolve()
    path = (directory / f"{doc_id}.json").resolve()
    if path.parent != directory or not path.is_file():
        raise CorpusError(f"document not found: {doc_id}")
    if path.stat().st_size > MAX_DOCUMENT_BYTES:
        raise CorpusError("document too large")
    try:
        document = RGDocument.model_validate_json(path.read_bytes())
    except ValidationError as error:
        raise CorpusError(f"document {doc_id} failed validation: {error}") from error
    if document.doc_id != doc_id:
        raise CorpusError("doc_id inside the file does not match its name")
    return document


OPEN_LICENCES = {"cc by", "cc by 2.0", "cc by 3.0", "cc by 4.0", "cc0", "cc0 1.0"}
LICENCE_FIELDS = ("license", "article_license", "epmc_license")


def _open_licence(value: object) -> bool:
    return re.sub(r"[\s_-]+", " ", str(value).lower()).strip() in OPEN_LICENCES


def is_showcase_eligible(source: dict[str, object], split: str | None) -> bool:
    """Dev-split documents whose text ships in the repository under CC BY (or CC0) only.

    Every licence field the document records must be open; held-out documents never qualify.
    """
    licences = [source[key] for key in LICENCE_FIELDS if source.get(key)]
    return (
        split == "dev"
        and source.get("redistributable_text") is True
        and bool(licences)
        and all(_open_licence(value) for value in licences)
    )


_LIST_CACHE: dict[tuple[str, float, float], list[dict[str, object]]] = {}


def list_documents(pair_id: str | None = None, root: Path | None = None) -> list[dict[str, object]]:
    """Document rows, showcase rows first; ``splits.json["showcase"]`` overrides the rule."""
    directory = _documents_dir(root)
    if not directory.is_dir():
        return []
    splits_path = (root or corpus_dir()) / "splits.json"
    key = (
        str(directory.resolve()),
        directory.stat().st_mtime,
        splits_path.stat().st_mtime if splits_path.is_file() else 0.0,
    )
    if key not in _LIST_CACHE:
        _LIST_CACHE.clear()
        _LIST_CACHE[key] = _scan(directory, load_splits(root))
    rows = [row for row in _LIST_CACHE[key] if not pair_id or row["pair_id"] == pair_id]
    return sorted(rows, key=lambda row: (not row["showcase"], str(row["doc_id"])))


def _scan(directory: Path, splits: dict[str, list[str]]) -> list[dict[str, object]]:
    explicit = set(splits["showcase"]) if "showcase" in splits else None
    split_of = {
        doc: name for name, docs in splits.items() for doc in docs if name in {"dev", "heldout"}
    }
    entries: list[dict[str, object]] = []
    for path in sorted(directory.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        doc_id = payload.get("doc_id", path.stem)
        source = payload.get("source") or {}
        split = split_of.get(doc_id)
        entries.append(
            {
                "doc_id": doc_id,
                "pair_id": payload.get("pair_id"),
                "doc_type": payload.get("doc_type"),
                "title": payload.get("title"),
                "source": source,
                "n_sentences": len(payload.get("sentences", [])),
                "split": split,
                "showcase": (
                    doc_id in explicit
                    if explicit is not None
                    else is_showcase_eligible(source, split)
                ),
            }
        )
    return entries


def pair_doc_types(root: Path | None = None) -> dict[str, str]:
    """The document type of each pair, as the corpus records it."""
    types: dict[str, str] = {}
    for row in list_documents(None, root):
        if row["pair_id"] and row["doc_type"]:
            types.setdefault(str(row["pair_id"]), str(row["doc_type"]))
    return types


def load_splits(root: Path | None = None) -> dict[str, list[str]]:
    path = (root or corpus_dir()) / "splits.json"
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        str(key): [str(doc) for doc in value]
        for key, value in payload.items()
        if isinstance(value, list)
    }

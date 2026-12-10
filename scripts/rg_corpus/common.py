"""Shared helpers for the W2 corpus and gold scripts (stdlib + PyYAML + openpyxl only).

All scripts are runnable offline once `fetch_sources.py` has populated `data/rg-corpus/_cache/`.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
import urllib.request
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "data" / "rg-corpus"
CACHE = CORPUS / "_cache"
DOCS = CORPUS / "documents"
GOLD = CORPUS / "gold"
ANNOT = CORPUS / "annotation"
GUIDELINES = ROOT / "data" / "guidelines"

PAIR_SPIRIT = "spirit-2013-2025"
PAIR_CONSORT = "consort-2010-2025"
PAIR_PRISMA = "prisma-2009-2020"
PAIRS = (PAIR_SPIRIT, PAIR_CONSORT, PAIR_PRISMA)

SEED = 20261206
USER_AGENT = "regbridge-research-prototype/0.1 (corpus builder)"


def now_utc() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_tree(paths: Iterable[Path], base: Path) -> str:
    """Digest of a set of files: sha256 over sorted 'relpath\\0filedigest\\n' lines."""
    lines = sorted(f"{p.relative_to(base).as_posix()}\0{sha256_file(p)}\n" for p in paths)
    return sha256_bytes("".join(lines).encode())


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_jsonl(path: Path, rows: Iterable[dict]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=False) + "\n")
            n += 1
    return n


def read_jsonl(path: Path) -> Iterator[dict]:
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)


def http_get(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (fixed https hosts)
        return resp.read()


def rng(salt: str = "") -> random.Random:
    return random.Random(f"{SEED}:{salt}")


def load_yaml(path: Path) -> Any:
    import yaml  # PyYAML is already a pinned backend dependency

    return yaml.safe_load(path.read_text(encoding="utf-8"))

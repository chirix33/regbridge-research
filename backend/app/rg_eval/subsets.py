"""Pre-declared held-out document subsets.

These selections are fixed in code before the freeze, derived only from ``splits.json`` and a
recorded seed, and they never look at gold labels or system outputs. A held-out run over a
declared subset is reportable (given a freeze record); an ad-hoc ``--subset-size``,
``--doc`` or ``--max-docs`` selection is not.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.rg_eval.data import load_splits

DECLARED_SEED = 20261206
ITEMWISE_TIER_P_SIZE = 12


@dataclass(frozen=True)
class DeclaredSubset:
    name: str
    split: str
    definition: str
    seed: int | None
    build: Callable[[dict[str, list[str]]], list[str]]


def _heldout(splits: dict[str, list[str]], key: str) -> list[str]:
    held = set(splits["heldout"])
    return [d for d in splits.get(key, []) if d in held]


def _headline(splits: dict[str, list[str]]) -> list[str]:
    ids = _heldout(splits, "tier_h") + _heldout(splits, "tier_p")
    return list(dict.fromkeys(ids))


def _itemwise(splits: dict[str, list[str]]) -> list[str]:
    from app.rg_eval.runner import stratified_subset

    tier_p = stratified_subset(_heldout(splits, "tier_p"), ITEMWISE_TIER_P_SIZE, DECLARED_SEED)
    return list(dict.fromkeys(_heldout(splits, "tier_h") + tier_p))


def _tier_m_only(splits: dict[str, list[str]]) -> list[str]:
    headline = set(_headline(splits))
    return [d for d in splits["heldout"] if d not in headline]


DECLARED_SUBSETS: dict[str, DeclaredSubset] = {
    s.name: s
    for s in (
        DeclaredSubset(
            "headline",
            "heldout",
            "all held-out Tier H and Tier P documents",
            None,
            _headline,
        ),
        DeclaredSubset(
            "itemwise",
            "heldout",
            f"all held-out Tier H documents plus {ITEMWISE_TIER_P_SIZE} held-out Tier P documents "
            f"drawn by runner.stratified_subset with seed {DECLARED_SEED}",
            DECLARED_SEED,
            _itemwise,
        ),
        DeclaredSubset(
            "tier-m-only",
            "heldout",
            "held-out documents outside the headline subset (Tier M gold only)",
            None,
            _tier_m_only,
        ),
    )
}


def declared_subset(name: str) -> DeclaredSubset:
    if name not in DECLARED_SUBSETS:
        raise KeyError(f"unknown declared subset {name!r}; known: {', '.join(DECLARED_SUBSETS)}")
    return DECLARED_SUBSETS[name]


def declared_doc_ids(name: str, splits: dict[str, list[str]] | None = None) -> list[str]:
    spec = declared_subset(name)
    ids = spec.build(splits if splits is not None else load_splits())
    if not ids:
        raise ValueError(f"declared subset {name!r} is empty")
    return ids


def doc_ids_digest(doc_ids: list[str]) -> str:
    return hashlib.sha256("\n".join(sorted(doc_ids)).encode("utf-8")).hexdigest()


def declared_record(name: str, doc_ids: list[str]) -> dict[str, Any]:
    spec = declared_subset(name)
    return {
        "declared": spec.name,
        "definition": spec.definition,
        "parent_split": spec.split,
        "seed": spec.seed,
        "size": len(doc_ids),
        "doc_ids": list(doc_ids),
        "doc_ids_sha256": doc_ids_digest(doc_ids),
    }

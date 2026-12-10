"""Synthetic mini-world for rg_eval tests: one guideline pair, four documents, gold tiers.

Everything is invented test data (no corpus or standards text). Gold rows and old labels carry a
``GOLDCANARY`` marker so leakage tests can assert it never reaches a model prompt.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from app.rg_eval import data as D

PAIR = "spirit-2013-2025"

ITEMS_OLD = {
    "version": "SPIRIT-2013",
    "items": [
        {
            "id": "SPIRIT-2013:1",
            "number": "1",
            "section": "Admin",
            "text": "Descriptive title identifying the study design",
        },
        {
            "id": "SPIRIT-2013:2",
            "number": "2",
            "section": "Admin",
            "text": "Trial registration identifier and registry name",
        },
        {
            "id": "SPIRIT-2013:3",
            "number": "3",
            "section": "Methods",
            "text": "Eligibility criteria for participants and study sites",
        },
        {
            "id": "SPIRIT-2013:4",
            "number": "4",
            "section": "Methods",
            "text": "Sample size estimation and statistical power",
        },
        {
            "id": "SPIRIT-2013:5",
            "number": "5",
            "section": "Ethics",
            "text": "Plans for collection of biological specimens",
        },
    ],
}
ITEMS_NEW = {
    "version": "SPIRIT-2025",
    "items": [
        {
            "id": "SPIRIT-2025:1",
            "number": "1",
            "section": "Admin",
            "text": "Descriptive title identifying the study design",
        },
        {
            "id": "SPIRIT-2025:3",
            "number": "3",
            "section": "Admin",
            "text": "Trial registration identifier and registry name",
        },
        {
            "id": "SPIRIT-2025:4",
            "number": "4",
            "section": "Methods",
            "text": "Eligibility criteria for participants and sites, including how they were assessed",  # noqa: E501
        },
        {
            "id": "SPIRIT-2025:5",
            "number": "5",
            "section": "Methods",
            "text": "Sample size estimation and statistical power",
        },
        {
            "id": "SPIRIT-2025:6",
            "number": "6",
            "section": "Open science",
            "text": "Patient and public involvement in design and conduct",
        },
    ],
}
EDGES = [
    ("xw-1", "SPIRIT-2013:1", "SPIRIT-2025:1", "UNCHANGED"),
    ("xw-2", "SPIRIT-2013:2", "SPIRIT-2025:3", "RENUMBERED"),
    ("xw-3", "SPIRIT-2013:3", "SPIRIT-2025:4", "REVISED"),
    ("xw-4", "SPIRIT-2013:4", "SPIRIT-2025:5", "RENUMBERED"),
    ("xw-5", None, "SPIRIT-2025:6", "ADDED"),
    ("xw-6", "SPIRIT-2013:5", None, "REMOVED"),
]


def _sentences(variant: int) -> list[dict[str, str]]:
    base = [
        ("s0001", "Title", "A randomised trial: descriptive title identifying the study design."),
        (
            "s0002",
            "Admin",
            "Trial registration identifier NCT0000 in the registry name ClinicalTrials.gov.",
        ),
        ("s0003", "Methods", "Eligibility criteria for participants and study sites are listed."),
        ("s0004", "Methods", "Sample size estimation gave statistical power of 90%."),
        ("s0005", "Ethics", "Biological specimens collection plans are described."),
        ("s0006", "Methods", "This protocol follows the SPIRIT 2013 statement."),
    ]
    if variant % 2:
        base = base[:-1]
    return [{"sid": sid, "section": sec, "text": text} for sid, sec, text in base]


GOLD: list[dict[str, Any]] = []
for i, doc in enumerate(["doc-a", "doc-b", "doc-c", "doc-d"]):
    stale = i % 2 == 0
    for target, legacy, decision, sids in [
        (
            "SPIRIT-2025:1",
            "SPIRIT-2013:1",
            "REUSE_AFTER_METADATA_REPAIR" if stale else "REUSE_AS_IS",
            ["s0001"],
        ),
        ("SPIRIT-2025:3", "SPIRIT-2013:2", "REUSE_WITH_NEW_CONTEXT", ["s0002"]),
        ("SPIRIT-2025:5", "SPIRIT-2013:4", "REUSE_WITH_NEW_CONTEXT", ["s0004"]),
        (None, "SPIRIT-2013:5", "DO_NOT_REUSE", ["s0005"]),
    ]:
        GOLD.append(
            {
                "doc_id": doc,
                "pair_id": PAIR,
                "target_item": target,
                "legacy_item": legacy,
                "decision": decision,
                "evidence_sids": sids,
                "adequacy": None,
                "tier": "M",
                "provenance": "GOLDCANARY projection",
                "review_status": "candidate",
            }
        )
GOLD_H: list[dict[str, Any]] = [
    {
        "doc_id": d,
        "pair_id": PAIR,
        "target_item": "SPIRIT-2025:6",
        "legacy_item": None,
        "decision": "ADD_REQUIRED_CONTENT",
        "evidence_sids": [],
        "adequacy": "absent",
        "tier": "H",
        "provenance": "GOLDCANARY annotator",
        "review_status": "candidate",
    }
    for d in ["doc-c", "doc-d"]
] + [
    {
        "doc_id": d,
        "pair_id": PAIR,
        "target_item": "SPIRIT-2025:4",
        "legacy_item": "SPIRIT-2013:3",
        "decision": "HUMAN_EXPERT_REVIEW",
        "evidence_sids": ["s0003"],
        "adequacy": "partial",
        "tier": "H",
        "provenance": "GOLDCANARY annotator",
        "review_status": "candidate",
    }
    for d in ["doc-c", "doc-d"]
]


@pytest.fixture()
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    guidelines = tmp_path / "guidelines"
    corpus = tmp_path / "corpus"
    results = tmp_path / "results"
    pair_dir = guidelines / PAIR
    pair_dir.mkdir(parents=True)
    (pair_dir / "items_old.yaml").write_text(yaml.safe_dump(ITEMS_OLD), "utf-8")
    (pair_dir / "items_new.yaml").write_text(yaml.safe_dump(ITEMS_NEW), "utf-8")
    (pair_dir / "crosswalk.yaml").write_text(
        yaml.safe_dump(
            {
                "pair_id": PAIR,
                "edges": [
                    {
                        "id": e,
                        "old_item": o,
                        "new_item": n,
                        "change_type": t,
                        "evidence": {"source_id": "test", "locator": f"row {e}", "quote": ""},
                        "verification_basis": "direct_standard_encoding",
                        "enforcement_mode": "hard",
                        "review_status": "candidate",
                    }
                    for e, o, n, t in EDGES
                ],
            }
        ),
        "utf-8",
    )
    (pair_dir / "stale_patterns.yaml").write_text(
        yaml.safe_dump(
            {
                "patterns": [
                    {
                        "id": "stale-spirit-2013",
                        "regex": r"SPIRIT\s+2013",
                        "description": "old name",
                        "enforcement_mode": "hard",
                        "review_status": "candidate",
                    }
                ]
            }
        ),
        "utf-8",
    )
    (corpus / "documents").mkdir(parents=True)
    for i, doc in enumerate(["doc-a", "doc-b", "doc-c", "doc-d"]):
        (corpus / "documents" / f"{doc}.json").write_text(
            json.dumps(
                {
                    "doc_id": doc,
                    "pair_id": PAIR,
                    "doc_type": "protocol",
                    "source": {"dataset": "synthetic", "license": "CC0"},
                    "sentences": _sentences(i),
                }
            ),
            "utf-8",
        )
    (corpus / "splits.json").write_text(
        json.dumps(
            {
                "dev": ["doc-a", "doc-b"],
                "heldout": ["doc-c", "doc-d"],
                "tier_h": ["doc-c", "doc-d"],
                "tier_h_double": ["doc-c"],
            }
        ),
        "utf-8",
    )
    (corpus / "gold").mkdir()
    (corpus / "gold" / "tier_m.jsonl").write_text("\n".join(json.dumps(g) for g in GOLD), "utf-8")
    (corpus / "gold" / "tier_h.jsonl").write_text("\n".join(json.dumps(g) for g in GOLD_H), "utf-8")
    (corpus / "old_labels.jsonl").write_text(
        "\n".join(
            json.dumps(r)
            for r in [
                {"doc_id": "doc-a", "sid": "s0001", "old_item": "SPIRIT-2013:1"},
                {"doc_id": "doc-a", "sid": "s0002", "old_item": "SPIRIT-2013:2"},
                {"doc_id": "doc-a", "sid": "s0004", "old_item": "SPIRIT-2013:4"},
                {"doc_id": "doc-a", "sid": "s0003", "old_item": "GOLDCANARY-unused"},
            ]
        ),
        "utf-8",
    )
    monkeypatch.setattr(D, "GUIDELINES_DIR", guidelines)
    monkeypatch.setattr(D, "CORPUS_DIR", corpus)
    return {"guidelines": guidelines, "corpus": corpus, "results": results}


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never read the developer's repo-root .env."""
    import app.rg_eval.llm as llm

    monkeypatch.setattr(llm, "_DOTENV_LOADED", True)


class NetworkBlockedError(RuntimeError):
    pass


_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """rg_eval tests are network-free: any non-loopback connection fails the test.

    Loopback stays open because the Windows asyncio event loop uses a local socket pair.
    """
    import socket

    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def _check(address: Any) -> None:
        host = address[0] if isinstance(address, tuple) else address
        if host not in _LOOPBACK:
            raise NetworkBlockedError(f"network access attempted in an rg_eval test: {host!r}")

    def connect(self: socket.socket, address: Any) -> None:
        _check(address)
        real_connect(self, address)

    def connect_ex(self: socket.socket, address: Any) -> int:
        _check(address)
        return real_connect_ex(self, address)

    def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        _check((host,))
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)

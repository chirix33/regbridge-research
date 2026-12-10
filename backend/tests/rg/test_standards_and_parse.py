from __future__ import annotations

from pathlib import Path

import pytest
from app.rg.corpus import CorpusError, list_documents, load_document
from app.rg.parse import ParseError, parse_jats, parse_text, split_sentences
from app.rg.schemas import EnforcementMode, ReviewStatus
from app.rg.standards import StandardsLoadError, effective_enforcement, load_pair

from .conftest import GUIDELINES, PAIR, copy_guidelines


def test_fixture_pair_loads_with_governance_notes() -> None:
    pair = load_pair(PAIR, GUIDELINES)
    assert pair.old_version == "SPIRIT-2013" and pair.new_version == "SPIRIT-2025"
    assert len(pair.edges) == 10
    assert any("UNMAPPED" in issue for issue in pair.issues)
    notes = " ".join(pair.governance_summary())
    assert "not yet reviewed" in notes and "0 crosswalk edges are effectively hard" in notes


def test_hard_requires_direct_encoding_and_adjudication() -> None:
    pair = load_pair(PAIR, GUIDELINES)
    refused = next(edge for edge in pair.edges if edge.id == "xw-t-08")
    assert pair.edge_effective(refused).mode is EnforcementMode.ADVISORY
    assert pair.edge_effective(refused).note.startswith("hard refused")
    pending = next(edge for edge in pair.edges if edge.id == "xw-t-01")
    assert pair.edge_effective(pending).mode is EnforcementMode.ADVISORY
    assert pair.edge_effective(pending).pending_adjudication


@pytest.mark.parametrize(
    ("declared", "basis", "status", "expected"),
    [
        # Hard needs a hard basis AND a human-reviewed status (AGENTS.md section 5).
        ("hard", "direct_standard_encoding", "author_adjudicated_for_demo", "hard"),
        ("hard", "direct_standard_encoding", "source_verified", "hard"),
        ("hard", "direct_standard_encoding", "candidate", "advisory"),
        ("hard", "direct_standard_encoding", "rejected", "disabled"),
        ("hard", "mechanical_derivation", "source_verified", "hard"),
        ("hard", "mechanical_derivation", "author_adjudicated_for_demo", "hard"),
        ("hard", "mechanical_derivation", "candidate", "advisory"),
        ("hard", "author_interpretation", "author_adjudicated_for_demo", "advisory"),
        ("hard", "author_interpretation", "source_verified", "advisory"),
        ("hard", "semantic_inference", "source_verified", "advisory"),
        # Non-hard modes keep their mode whatever the status.
        ("advisory", "direct_standard_encoding", "source_verified", "advisory"),
        ("advisory", "author_interpretation", "author_adjudicated_for_demo", "advisory"),
        ("advisory", "author_interpretation", "candidate", "advisory"),
        ("semantic_signal", "semantic_inference", "source_verified", "semantic_signal"),
        ("disabled", "direct_standard_encoding", "source_verified", "disabled"),
        ("advisory", "author_interpretation", "rejected", "disabled"),
    ],
)
def test_effective_enforcement_table(declared: str, basis: str, status: str, expected: str) -> None:
    result = effective_enforcement(EnforcementMode(declared), basis, ReviewStatus(status))
    assert result.mode.value == expected


@pytest.mark.parametrize("status", ["author_adjudicated_for_demo", "source_verified"])
def test_reviewed_edges_become_hard(tmp_path: Path, status: str) -> None:
    root = copy_guidelines(tmp_path, review_status=status)
    pair = load_pair(PAIR, root)
    modes = {edge.id: pair.edge_effective(edge).mode.value for edge in pair.edges}
    assert modes["xw-t-01"] == "hard"
    assert modes["xw-t-08"] == "advisory"  # still refused: author_interpretation


@pytest.mark.parametrize(
    "mutation",
    [
        lambda xw, _: xw["edges"][0].update(new_item="SPIRIT-2025:99"),
        lambda xw, _: xw["edges"][9].update(old_item="SPIRIT-2013:1"),  # ADDED with an old item
        lambda xw, _: xw["edges"][8].update(new_item="SPIRIT-2025:1"),  # REMOVED with a new item
        lambda xw, _: xw["edges"][1].update(id="xw-t-01"),  # duplicate id
        lambda xw, _: xw.update(pair_id="consort-2010-2025"),
        lambda _, pat: pat["patterns"][0].update(regex="(unclosed"),
    ],
)
def test_invalid_standards_are_refused(tmp_path: Path, mutation: object) -> None:
    root = copy_guidelines(tmp_path, edit=mutation)
    with pytest.raises(StandardsLoadError):
        load_pair(PAIR, root)


def test_unknown_pair_refused() -> None:
    with pytest.raises(StandardsLoadError):
        load_pair("eCTD-3.2.2-4.0", GUIDELINES)


def test_corpus_loader_and_traversal_guard() -> None:
    document = load_document("toy-prot-0001")
    assert document.pair_id == PAIR and len(document.sentences) == 8
    assert list_documents(PAIR)[0]["split"] == "dev"
    for bad in ("../secrets", "..", "a/b", ""):
        with pytest.raises(CorpusError):
            load_document(bad)


def test_split_sentences_keeps_abbreviations() -> None:
    text = "Participants (e.g. adults) were enrolled. Smith et al. reported it. Fig. 1 shows flow."
    assert split_sentences(text) == [
        "Participants (e.g. adults) were enrolled.",
        "Smith et al. reported it.",
        "Fig. 1 shows flow.",
    ]


def test_parse_text_detects_sections() -> None:
    document = parse_text(
        "Methods\nWe randomised patients. We masked assessors.\n\n"
        "Results\nAll completed follow-up.",
        PAIR,
    )
    assert [(s.sid, s.section) for s in document.sentences] == [
        ("s0001", "Methods"),
        ("s0002", "Methods"),
        ("s0003", "Results"),
    ]


JATS = """<?xml version="1.0"?>
<!DOCTYPE article PUBLIC "-//NLM//DTD JATS//EN" "http://jats.nlm.nih.gov/x.dtd">
<article><front><article-meta><title-group><article-title>Trial X protocol</article-title>
</title-group><abstract><p>We test a new drug. It is safe.</p></abstract></article-meta></front>
<body><sec><title>Methods</title><p>Allocation used envelopes.</p>
<table-wrap><table><tr><td>ignored cell.</td></tr></table></table-wrap></sec></body>
<back><ref-list><ref>Ignored reference.</ref></ref-list></back></article>"""


def test_parse_jats_body_and_abstract_without_loading_dtd() -> None:
    document = parse_jats(JATS, PAIR)
    texts = [(s.section, s.text) for s in document.sentences]
    assert texts == [
        ("Title", "Trial X protocol"),
        ("Abstract", "We test a new drug."),
        ("Abstract", "It is safe."),
        ("Methods", "Allocation used envelopes."),
    ]
    assert document.title == "Trial X protocol"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_parse_jats_refuses_entity_declarations(encoding: str) -> None:
    hostile = (
        '<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "boom">]><article><body>'
        "<p>&x;</p></body></article>"
    )
    with pytest.raises(ParseError):
        parse_jats(hostile.encode(encoding), PAIR)


def test_parse_rejects_malformed_and_empty() -> None:
    with pytest.raises(ParseError):
        parse_jats("<article><body>", PAIR)
    with pytest.raises(ParseError):
        parse_text("   ", PAIR)

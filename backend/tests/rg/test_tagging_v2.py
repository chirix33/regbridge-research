"""Tagging prompt v2: heading paths, header flags, subcategories and section-aware batches."""

from __future__ import annotations

from app.rg.corpus import load_document
from app.rg.pipeline import _section_batches, _subcategories, analyze
from app.rg.schemas import AnalyzeOptions, RGSentence

from .conftest import PAIR, ScriptedModel


def _s(sid: str, top: str, header: bool = False) -> RGSentence:
    return RGSentence(sid=sid, section=top, section_path=(top, "x"), text="t", is_header=header)


def test_subcategories_are_readable_and_drop_bare_numbers() -> None:
    names = _subcategories(["1e_Title_Population", "1g_Title_Acronym", "12", "1e_Title_Population"])
    assert names == ["Title Population", "Title Acronym"]


def test_section_batches_cut_at_boundaries_and_respect_size() -> None:
    sentences = [_s(f"a{i}", "A") for i in range(7)] + [_s(f"b{i}", "B") for i in range(6)]
    batches = _section_batches(sentences, 10)
    assert [len(b) for b in batches] == [7, 6]
    assert all(len(b) <= 10 for b in _section_batches(sentences, 4))
    flat = [s.sid for b in _section_batches(sentences, 4) for s in b]
    assert flat == [s.sid for s in sentences]


async def test_v2_payload_carries_heading_header_flag_and_item_topics() -> None:
    model = ScriptedModel()
    await analyze(load_document("toy-prot-0001"), PAIR, model, AnalyzeOptions(use_semantic=False))
    request = next(r for r in model.requests if r.stage == "tagging")
    assert request.prompt.version.startswith("2.")
    row = request.payload["sentences"][0]
    assert {"sid", "heading", "text"} <= set(row) and "section" not in row
    assert all("topic" in item for item in request.payload["items"])


async def test_v1_prompt_remains_selectable() -> None:
    model = ScriptedModel()
    options = AnalyzeOptions(use_semantic=False, tagging_prompt="tagging.v1.md")
    await analyze(load_document("toy-prot-0001"), PAIR, model, options)
    request = next(r for r in model.requests if r.stage == "tagging")
    assert request.prompt.version == "1.0.0" and "section" in request.payload["sentences"][0]


async def test_batch_size_defaults_to_25_and_enters_the_config_digest() -> None:
    assert AnalyzeOptions().tagging_batch_size == 25
    doc = load_document("toy-prot-0001")
    small = await analyze(doc, PAIR, ScriptedModel(), AnalyzeOptions(use_semantic=False))
    large = await analyze(
        doc, PAIR, ScriptedModel(), AnalyzeOptions(use_semantic=False, tagging_batch_size=40)
    )
    assert small.config_digest != large.config_digest
    assert small.options["tagging_batch_size"] == 25


async def test_semantic_v2_offers_explicit_abstention_conditions() -> None:
    model = ScriptedModel(verdicts={"4": ("partial", 0.9), "2": ("absent", 0.9)})
    await analyze(load_document("toy-prot-0001"), PAIR, model)
    request = next(r for r in model.requests if r.stage == "semantic")
    assert request.prompt.version == "2.0.0"
    assert "reported elsewhere" in request.system and "contradict" in request.system
    assert "heading" in request.payload["units"][0]["sentences"][0]


async def test_semantic_v1_and_no_abstention_wording_remain() -> None:
    model = ScriptedModel(verdicts={"4": ("partial", 0.9), "2": ("absent", 0.9)})
    options = AnalyzeOptions(semantic_prompt="semantic.v1.md", use_abstention=False)
    await analyze(load_document("toy-prot-0001"), PAIR, model, options)
    request = next(r for r in model.requests if r.stage == "semantic")
    assert request.prompt.version == "1.0.0" and "must not abstain" in request.system
    tagging = next(r for r in model.requests if r.stage == "tagging")
    assert "must not abstain" in tagging.system

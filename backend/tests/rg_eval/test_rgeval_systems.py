from __future__ import annotations

import json
from typing import Any

from app.rg_eval import prompts as P
from app.rg_eval.contract import DECISIONS
from app.rg_eval.data import load_document, load_pair
from app.rg_eval.llm import ChatResponse, FixtureChat, ModelProfile, ToolCall, Usage
from app.rg_eval.retrieval import BM25, HashingEmbedder, HybridRetriever, OverlapReranker, rrf
from app.rg_eval.systems import build_system
from app.rg_eval.systems.base import SystemConfig

PAIR = "spirit-2013-2025"


def all_prompt_text(model: FixtureChat) -> str:
    return "\n".join(str(m.get("content") or "") for call in model.calls for m in call)


def row(
    item_id: str, decision: str = "REUSE_AS_IS", sids: list[str] | None = None, **kw: Any
) -> dict[str, Any]:
    return {
        "item_id": item_id,
        "decision": decision,
        "evidence_sids": sids or [],
        "rationale": "r",
        "repair": "x",
        "confidence": kw.get("confidence", 0.8),
        "abstain": kw.get("abstain", False),
        "abstain_reason": kw.get("reason"),
    }


async def test_long_context_valid_invalid_and_missing(world: dict[str, Any]) -> None:
    pair = load_pair(PAIR)
    doc = load_document("doc-a")

    def responder(messages: list[dict[str, Any]], schema: Any, tools: Any) -> dict[str, Any]:
        return {
            "decisions": [
                row("SPIRIT-2025:1", "REUSE_AFTER_METADATA_REPAIR", ["s0001", "s0006"]),
                row("SPIRIT-2025:3", "RENUMBER_IT"),  # outside vocabulary
                row("SPIRIT-2025:4", "HUMAN_EXPERT_REVIEW", ["s9999"]),  # unsupported citation
                row("SPIRIT-2025:5", "REUSE_WITH_NEW_CONTEXT", ["s0004"]),
                row("SPIRIT-2025:6", "HUMAN_EXPERT_REVIEW", abstain=True, reason="unclear"),
                row("NOT-AN-ITEM"),
            ]
        }

    model = FixtureChat(responder)
    system = build_system(SystemConfig("b-lc", "fixture"), model)
    out = await system.run(doc, pair)
    got = {
        d.target_item or d.legacy_item: str(getattr(d.decision, "value", d.decision))
        for d in out.result.decisions
    }
    assert got == {
        "SPIRIT-2025:1": "REUSE_AFTER_METADATA_REPAIR",
        "SPIRIT-2025:5": "REUSE_WITH_NEW_CONTEXT",
        "SPIRIT-2025:6": "HUMAN_EXPERT_REVIEW",
    }
    kinds = {(i.item_id, i.kind) for i in out.log.issues}
    assert ("SPIRIT-2025:3", "invalid_output") in kinds
    assert ("SPIRIT-2025:4", "unsupported_citation") in kinds
    assert ("NOT-AN-ITEM", "unknown_item") in kinds
    assert ("SPIRIT-2013:5", "missing") in kinds  # removed item never answered
    abst = next(d for d in out.result.decisions if d.target_item == "SPIRIT-2025:6")
    assert abst.abstained and abst.human_review_required
    assert out.result.system_id == "b-lc"
    assert out.result.execution_status == "completed"
    assert len(model.calls) == 1


async def test_long_context_overflow_fails_without_truncation(world: dict[str, Any]) -> None:
    profile = ModelProfile("tiny", "m", None, None, None, context_tokens=500, is_fixture=True)
    model = FixtureChat(lambda *a: {"decisions": []}, profile)
    system = build_system(SystemConfig("b-lc", "tiny"), model)
    out = await system.run(load_document("doc-a"), load_pair(PAIR))
    assert out.result.execution_status == "failed"
    assert out.result.decisions == []
    assert model.calls == []
    assert "context overflow" in out.log.failures[0]


async def test_unparseable_output_retried_once_then_failed(world: dict[str, Any]) -> None:
    model = FixtureChat(lambda *a: "not json at all")
    system = build_system(SystemConfig("b-lc", "fixture"), model)
    out = await system.run(load_document("doc-a"), load_pair(PAIR))
    assert len(model.calls) == 2
    assert out.result.execution_status == "failed"
    assert out.log.invalid_responses == 2


async def test_itemwise_one_call_per_item_and_no_gold_leak(world: dict[str, Any]) -> None:
    pair = load_pair(PAIR)

    def responder(messages: list[dict[str, Any]], schema: Any, tools: Any) -> dict[str, Any]:
        item_id = messages[-1]["content"].rsplit('with item_id "', 1)[1].split('"')[0]
        return {"decisions": [row(item_id, "HUMAN_EXPERT_REVIEW", ["s0001"])]}

    model = FixtureChat(responder)
    out = await build_system(SystemConfig("b-itemwise", "fixture"), model).run(
        load_document("doc-a"), pair
    )
    assert len(model.calls) == len(P.requested_item_ids(pair)) == 6
    assert len(out.result.decisions) == 6
    text = all_prompt_text(model)
    assert "GOLDCANARY" not in text
    assert "REUSE_AFTER_METADATA_REPAIR" in text  # vocabulary supplied
    assert out.result.usage.requests == 6


async def test_rag_cites_only_retrieved_sentences(world: dict[str, Any]) -> None:
    pair = load_pair(PAIR)
    doc = load_document("doc-a")

    def responder(messages: list[dict[str, Any]], schema: Any, tools: Any) -> dict[str, Any]:
        prompt = messages[-1]["content"]
        item_id = prompt.rsplit('with item_id "', 1)[1].split('"')[0]
        # cite a sentence that is always present in doc-a but retrieved only sometimes
        return {"decisions": [row(item_id, "REUSE_AS_IS", ["s0005"])]}

    model = FixtureChat(responder)
    cfg = SystemConfig("b-rag", "fixture", extra={"top_k": 2})
    out = await build_system(cfg, model, retrieval_backend="hashing").run(doc, pair)
    retrieved = {e["item_id"]: {h["sid"] for h in e["retrieved"]} for e in out.log.trace}
    for decision in out.result.decisions:
        key = decision.target_item or decision.legacy_item
        assert "s0005" in retrieved[key]
    unsupported = [i for i in out.log.issues if i.kind == "unsupported_citation"]
    assert unsupported, "items whose retrieval missed s0005 must be rejected, not accepted"
    assert cfg.extra["embedder"] == "hashing-embedder-v1"


async def test_agent_uses_tools_and_submits(world: dict[str, Any]) -> None:
    pair = load_pair(PAIR)
    ids = P.requested_item_ids(pair)
    script = iter(
        [
            ChatResponse(
                None,
                [ToolCall("c1", "search_document", json.dumps({"query": "sample size"}))],
                Usage(1, 100, 10, 1.0),
            ),
            ChatResponse(
                None,
                [ToolCall("c2", "get_item_text", json.dumps({"version": "new"}))],
                Usage(1, 100, 10, 1.0),
            ),
            ChatResponse(
                None,
                [
                    ToolCall(
                        "c3",
                        "submit_decisions",
                        json.dumps(
                            {
                                "decisions": [
                                    row(i, "REUSE_WITH_NEW_CONTEXT", ["s0004"])
                                    if i == "SPIRIT-2025:5"
                                    else row(
                                        i, "HUMAN_EXPERT_REVIEW", ["s0001"]
                                    )  # s0001 never seen -> rejected
                                    for i in ids
                                ]
                            }
                        ),
                    )
                ],
                Usage(1, 100, 10, 1.0),
            ),
        ]
    )
    model = FixtureChat(lambda *a: next(script))
    out = await build_system(SystemConfig("b-agent", "fixture"), model).run(
        load_document("doc-a"), pair
    )
    assert [d.target_item for d in out.result.decisions] == ["SPIRIT-2025:5"]
    assert sum(i.kind == "unsupported_citation" for i in out.log.issues) == len(ids) - 1
    assert out.result.usage.requests == 3
    assert [t.get("tool") for t in out.log.trace] == [
        "search_document",
        "get_item_text",
        "submit_decisions",
    ]


async def test_agent_step_cap(world: dict[str, Any]) -> None:
    def responder(messages: list[dict[str, Any]], schema: Any, tools: Any) -> ChatResponse:
        return ChatResponse(
            None,
            [ToolCall("c", "read_section", json.dumps({"section": "Methods"}))],
            Usage(1, 10, 1, 0.0),
        )

    model = FixtureChat(responder)
    cfg = SystemConfig("b-agent", "fixture", extra={"max_steps": 3})
    out = await build_system(cfg, model).run(load_document("doc-a"), load_pair(PAIR))
    assert len(model.calls) == 4  # 3 steps + forced final
    assert out.result.execution_status == "failed"
    assert "did not submit" in out.log.failures[0]


async def test_rules_baseline_is_deterministic_and_model_free(world: dict[str, Any]) -> None:
    pair = load_pair(PAIR)
    cfg = SystemConfig("b-rules", None, extra={"tag_threshold": 1.0, "tag_margin": 0.1})
    out = await build_system(cfg, None).run(load_document("doc-a"), pair)
    out2 = await build_system(cfg, None).run(load_document("doc-a"), pair)
    by = {
        d.target_item or f"removed:{d.legacy_item}": str(getattr(d.decision, "value", d.decision))
        for d in out.result.decisions
    }
    assert by["removed:SPIRIT-2013:5"] == "DO_NOT_REUSE"
    assert by["SPIRIT-2025:4"] == "HUMAN_EXPERT_REVIEW"  # REVISED needs judgement
    assert by["SPIRIT-2025:6"] in {"ADD_REQUIRED_CONTENT", "HUMAN_EXPERT_REVIEW"}
    assert by["SPIRIT-2025:3"] == "REUSE_WITH_NEW_CONTEXT"
    assert set(by.values()) <= set(DECISIONS)
    assert out.result.usage.requests == 0
    assert out.result.tagging
    assert [d.decision for d in out.result.decisions] == [d.decision for d in out2.result.decisions]
    assert all(t.kind == "deterministic" for d in out.result.decisions for t in d.trace)


def test_retrieval_components() -> None:
    texts = ["sample size and power", "eligibility of sites", "registration number"]
    bm = BM25(texts)
    scores = bm.scores("sample size")
    assert scores.index(max(scores)) == 0
    assert rrf([[0, 1], [1, 0]])[0] == rrf([[0, 1], [1, 0]])[1]
    retriever = HybridRetriever(texts, HashingEmbedder(), OverlapReranker(), candidates=3)
    assert retriever.search("registration number", 1)[0].index == 2


async def test_agent_over_responses_api_replays_reasoning_items(world: dict[str, Any]) -> None:
    """gpt-5.5-style profiles send tool calls to /responses and replay encrypted reasoning."""
    import httpx
    from app.rg_eval.llm import OpenAICompatibleChat

    pair = load_pair(PAIR)
    ids = P.requested_item_ids(pair)
    bodies: list[tuple[str, dict[str, Any]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append((request.url.path, body))
        reasoning = {"type": "reasoning", "id": "rs_1", "encrypted_content": "ENC", "summary": []}
        if len(bodies) == 1:
            call = {
                "type": "function_call",
                "call_id": "c1",
                "name": "search_document",
                "arguments": json.dumps({"query": "sample size"}),
            }
        else:
            decisions = [row(i, "HUMAN_EXPERT_REVIEW", []) for i in ids]
            call = {
                "type": "function_call",
                "call_id": "c2",
                "name": "submit_decisions",
                "arguments": json.dumps({"decisions": decisions}),
            }
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "output": [reasoning, call],
                "usage": {"input_tokens": 50, "output_tokens": 5},
            },
        )

    profile = ModelProfile(
        "gpt-5.5",
        "gpt-5.5",
        "https://api.example/v1",
        5.0,
        30.0,
        temperature=None,
        reasoning_effort="medium",
        tools_api="responses",
    )
    model = OpenAICompatibleChat(profile, api_key="k", transport=httpx.MockTransport(handler))
    out = await build_system(SystemConfig("b-agent", "gpt-5.5"), model).run(
        load_document("doc-a"), pair
    )
    assert len(out.result.decisions) == len(ids)
    assert all(path.endswith("/responses") for path, _ in bodies)
    first, second = bodies[0][1], bodies[1][1]
    assert first["reasoning"] == {"effort": "medium"} and "temperature" not in first
    assert first["tools"][0]["name"] == "search_document"
    assert first["input"][0]["role"] == "developer"
    replay = second["input"]
    assert {"type": "reasoning", "id": "rs_1", "encrypted_content": "ENC", "summary": []} in replay
    assert any(i.get("type") == "function_call_output" and i["call_id"] == "c1" for i in replay)
    assert not any("_provider_items" in i for i in replay)


def test_free_text_fields_are_coerced_but_decisions_stay_strict(world: dict[str, Any]) -> None:
    from app.rg_eval.systems.base import convert_model_items

    pair = load_pair(PAIR)
    doc = load_document("doc-a")
    ids = P.requested_item_ids(pair)
    rows = [
        {**row(ids[0], "HUMAN_EXPERT_REVIEW"), "repair": None},
        {**row(ids[1], "HUMAN_EXPERT_REVIEW"), "repair": {"action_code": "X", "description": "do"}},
        {**row(ids[2], "NOT_A_DECISION"), "repair": None},
    ]
    parsed = convert_model_items(
        rows, doc=doc, pair=pair, expected_ids=ids[:3], supplied_sids=set(), trace_step="t"
    )
    assert len(parsed.decisions) == 2
    kinds = [i.kind for i in parsed.issues]
    assert kinds.count("coerced_free_text") == 3 and kinds.count("invalid_output") == 1
    assert parsed.decisions[1].repair.description == "do"

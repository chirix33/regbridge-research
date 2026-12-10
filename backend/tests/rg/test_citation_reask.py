"""An unsupported-citation reply gets one re-ask from the shared invalid-output budget.

If the second reply still cites identifiers that are not in the input, the batch fails as
before: bad citations are never dropped while the rest of the reply is kept.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import httpx
import pytest
from app.rg.corpus import load_document
from app.rg.llm import (
    Completion,
    ModelCallError,
    ModelRequest,
    SemanticOutput,
    TaggingOutput,
    TagOut,
)
from app.rg.pipeline import CITATION_NOTE_KEY, analyze
from app.rg.schemas import AnalysisResult, ExecutionStatus

from .conftest import PAIR, ScriptedModel
from .test_llm_and_api import _live, _no_sleep, _ok, _request

VERDICTS = {"4": ("partial", 0.9), "2": ("absent", 0.9)}


class _CitingModel(ScriptedModel):
    """Cites an unknown id in the first `bad_replies` replies of `stage`, then answers correctly."""

    def __init__(
        self,
        stage: str,
        *,
        bad_replies: int = 1,
        budget: int = 1,
        schema_retries_used: int = 0,
        **kwargs: Any,
    ) -> None:
        super().__init__(verdicts=VERDICTS, **kwargs)
        self.stage, self.bad_left, self.budget = stage, bad_replies, budget
        self.schema_retries_used = schema_retries_used

    def config(self) -> dict[str, Any]:
        return {"profile": "scripted", "invalid_output_retries": self.budget}

    async def complete(self, request: ModelRequest, output_type: type[Any]) -> Completion[Any]:
        completion = await super().complete(request, output_type)
        if request.stage != self.stage or self.bad_left <= 0:
            return completion
        self.bad_left -= 1
        output = completion.output
        if isinstance(output, TaggingOutput):
            tags = [*output.tags, TagOut(sid="s9999", items=["1"], confidence=0.9)]
            bad: Any = TaggingOutput(tags=tags, abstained=False, abstain_reason=None)
        else:
            assert isinstance(output, SemanticOutput)
            first = output.results[0].model_copy(update={"evidence_sids": ["s9999"]})
            bad = SemanticOutput(results=[first, *output.results[1:]])
        return replace(completion, output=bad, invalid_output_retries=self.schema_retries_used)

    def stage_requests(self) -> list[ModelRequest]:
        return [r for r in self.requests if r.stage == self.stage]


async def _run(model: ScriptedModel) -> AnalysisResult:
    return await analyze(load_document("toy-prot-0001"), PAIR, model)


@pytest.mark.parametrize("stage", ["tagging", "semantic"])
async def test_one_reask_recovers_a_bad_citation(stage: str) -> None:
    model = _CitingModel(stage)
    result = await _run(model)
    calls = [c for c in result.model_calls if c.stage == stage]
    assert result.execution_status is ExecutionStatus.COMPLETED
    assert all(c.status is not ExecutionStatus.FAILED for c in calls)
    assert [c.invalid_output_retries for c in calls].count(1) == 1
    retried = next(c for c in calls if c.invalid_output_retries == 1)
    assert retried.input_tokens == 200 and retried.output_tokens == 20  # discarded reply counted
    asked = [r for r in model.stage_requests() if CITATION_NOTE_KEY in r.payload]
    assert len(asked) == 1 and "s9999" in asked[0].payload[CITATION_NOTE_KEY]
    assert asked[0].invalid_output_budget == 0
    assert retried.request_digest == asked[0].digest


@pytest.mark.parametrize("stage", ["tagging", "semantic"])
async def test_still_unsupported_after_reask_fails_the_batch(stage: str) -> None:
    model = _CitingModel(stage, bad_replies=99)
    result = await _run(model)
    failed = [c for c in result.model_calls if c.status is ExecutionStatus.FAILED]
    assert failed and {c.failure_kind for c in failed} == {"unsupported_citation"}
    assert {c.invalid_output_retries for c in failed} == {1}
    assert len([r for r in model.stage_requests() if CITATION_NOTE_KEY in r.payload]) == len(failed)
    for decision in result.decisions:  # a failed batch never yields evidence from the bad reply
        assert "s9999" not in decision.evidence_sids


async def test_no_reask_without_budget() -> None:
    model = _CitingModel("semantic", budget=0)
    result = await _run(model)
    assert any(c.failure_kind == "unsupported_citation" for c in result.model_calls)
    assert not any(CITATION_NOTE_KEY in r.payload for r in model.requests)


async def test_budget_is_shared_with_schema_retries() -> None:
    model = _CitingModel("semantic", schema_retries_used=1)
    result = await _run(model)
    assert any(c.failure_kind == "unsupported_citation" for c in result.model_calls)
    assert not any(CITATION_NOTE_KEY in r.payload for r in model.requests)


async def test_live_model_honours_request_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.rg.llm.asyncio.sleep", _no_sleep)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _ok("no json at all")

    capped = replace(_request(), invalid_output_budget=0)
    with pytest.raises(ModelCallError) as error:
        await _live(monkeypatch, handler).complete(capped, TaggingOutput)
    assert error.value.kind == "invalid_output" and error.value.invalid_output_retries == 0
    assert len(seen) == 1  # the configured budget of 1 is capped to 0 for this request
    assert replace(_request(), invalid_output_budget=0).digest == _request().digest

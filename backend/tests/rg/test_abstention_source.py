"""Abstentions say where they came from, so the UI can label model abstentions honestly."""

from __future__ import annotations

from typing import Any

from app.rg.corpus import load_document
from app.rg.llm import Completion, ModelCallError, ModelRequest, TaggingOutput
from app.rg.pipeline import analyze
from app.rg.schemas import AnalysisResult, AnalyzeOptions

from .conftest import PAIR, ScriptedModel

SMALL_BATCHES = AnalyzeOptions(tagging_batch_size=2)


class _FirstBatchModel(ScriptedModel):
    """Abstains on (or fails) the tagging batch holding the first sentence; tags the rest."""

    def __init__(self, *, fail: bool = False, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.fail = fail

    async def complete(self, request: ModelRequest, output_type: type[Any]) -> Completion[Any]:
        if output_type is TaggingOutput and request.payload["sentences"][0]["sid"] == "s0001":
            self.requests.append(request)
            if self.fail:
                raise ModelCallError("scripted failure")
            output = TaggingOutput(tags=[], abstained=True, abstain_reason="text is garbled")
            return Completion(output, self.name, request.digest)
        return await super().complete(request, output_type)


async def _run(model: ScriptedModel, options: AnalyzeOptions = SMALL_BATCHES) -> AnalysisResult:
    return await analyze(load_document("toy-prot-0001"), PAIR, model, options)


def _sources(result: AnalysisResult) -> set[str | None]:
    return {d.abstention_source for d in result.decisions if d.abstained}


async def test_model_tagging_abstention_is_labelled_as_a_model_abstention() -> None:
    result = await _run(_FirstBatchModel(verdicts={"4": ("partial", 0.9)}))
    assert "model_tagging" in _sources(result)
    abstained = next(d for d in result.decisions if d.abstention_source == "model_tagging")
    step = next(t for t in abstained.trace if t.step == "tagging")
    assert step.data["batches_model_abstained"] == 1 and step.data["batches_failed"] == 0
    assert step.data["model_abstain_reasons"] == ["text is garbled"]
    assert "model abstained on 1 tagging batch" in step.detail


async def test_failed_tagging_batches_are_not_called_model_abstentions() -> None:
    result = await _run(_FirstBatchModel(fail=True, verdicts={"4": ("partial", 0.9)}))
    sources = _sources(result)
    assert "tagging_failure" in sources and "model_tagging" not in sources


async def test_semantic_sources_distinguish_model_and_threshold() -> None:
    model = await _run(ScriptedModel(verdicts={"4": ("abstain", 0.5), "2": ("absent", 0.9)}))
    assert _sources(model) == {"model_semantic"}
    low = await _run(ScriptedModel(verdicts={"4": ("adequate", 0.3), "2": ("absent", 0.9)}))
    assert _sources(low) == {"confidence_threshold"}


async def test_non_abstained_decisions_have_no_source() -> None:
    result = await _run(ScriptedModel(verdicts={"4": ("partial", 0.9), "2": ("absent", 0.9)}))
    assert all(d.abstention_source is None for d in result.decisions if not d.abstained)

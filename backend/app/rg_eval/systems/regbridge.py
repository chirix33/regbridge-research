"""RegBridge and its ablations, run through W3's ``analyze()`` (contract §3).

The same model profile as the baselines is used: a live profile becomes W3's ``LiveChatModel``
with identical endpoint, model, temperature and output cap; the ``fixture`` profile becomes W3's
deterministic ``OfflineModel`` (harness validation only).
"""

from __future__ import annotations

import importlib
from typing import Any

from app.rg_eval import data as D
from app.rg_eval.data import Document, GuidelinePair
from app.rg_eval.llm import ChatModel, ModelProfile
from app.rg_eval.systems.base import INVALID_OUTPUT_RETRIES, RunLog, SystemConfig, SystemOutput

ABLATIONS: dict[str, dict[str, bool]] = {
    "regbridge": {},
    "regbridge-no-graph": {"use_graph": False},
    "regbridge-no-rules": {"use_rules": False},
    "regbridge-no-semantic": {"use_semantic": False},
    "regbridge-no-abstention": {"use_abstention": False},
}


class PipelineNotReadyError(RuntimeError):
    """W3's app.rg pipeline is not importable yet."""


def _w3() -> tuple[Any, Any, Any, Any]:
    try:
        pipeline = importlib.import_module("app.rg.pipeline")
        schemas = importlib.import_module("app.rg.schemas")
        llm = importlib.import_module("app.rg.llm")
        config = importlib.import_module("app.rg.config")
    except ImportError as error:
        raise PipelineNotReadyError(f"app.rg not importable: {error}") from error
    return pipeline, schemas, llm, config


def settings_for(profile: ModelProfile | None) -> Any:
    """W3 ``LLMSettings`` for a W4 profile (``mode="fixture"`` for the offline model)."""

    _, _, _, config = _w3()
    if profile is None or profile.is_fixture:
        return config.LLMSettings(
            mode="fixture",
            base_url=None,
            api_key=None,
            model=None,
            timeout_seconds=300.0,
            max_output_tokens=16000,
            json_mode="prompt",
            temperature=None,
            retries=0,
            invalid_output_retries=INVALID_OUTPUT_RETRIES,
            price_input_per_mtok=None,
            price_output_per_mtok=None,
        )
    return config.LLMSettings(
        mode="live",
        base_url=profile.base_url,
        api_key=profile.api_key(),
        model=profile.model,
        timeout_seconds=300.0,
        max_output_tokens=profile.max_output_tokens,
        # W3 supports json_schema | json_object; "prompt" (schema in prompt, no response_format)
        # is requested from W3 for Ollama Cloud. Until then the closest mode is passed through.
        json_mode=profile.json_mode,
        temperature=profile.temperature,
        retries=3,
        # parity with the baselines' re-ask in call_json (W3's dataclass default is 0)
        invalid_output_retries=INVALID_OUTPUT_RETRIES,
        price_input_per_mtok=profile.input_usd_per_mtok,
        price_output_per_mtok=profile.output_usd_per_mtok,
        token_param=profile.token_param,
        reasoning_effort=profile.reasoning_effort,
    )


def structured_model_for(profile: ModelProfile | None) -> Any:
    """Build W3's StructuredModel for a W4 model profile (same endpoint and settings)."""

    _, _, llm, _ = _w3()
    if profile is None or profile.is_fixture:
        return llm.OfflineModel(None)
    return llm.LiveChatModel(settings_for(profile))


class RegBridgeSystem:
    def __init__(self, config: SystemConfig, model: ChatModel | None) -> None:
        if config.system_id not in ABLATIONS:
            raise ValueError(f"unknown RegBridge variant {config.system_id}")
        self.config = config
        pipeline, schemas, _, _ = _w3()
        self._analyze = pipeline.analyze
        self._options_type = schemas.AnalyzeOptions
        self._doc_type = schemas.RGDocument
        profile = model.profile if model is not None else None
        self._structured = structured_model_for(profile)

    async def run(self, doc: Document, pair: GuidelinePair) -> SystemOutput:
        log = RunLog(doc_id=doc.doc_id, system_id=self.config.system_id)
        rg_doc = self._doc_type.model_validate(doc.raw)
        options = self._options_type(
            system_id=self.config.system_id,
            **ABLATIONS[self.config.system_id],
            **{k: v for k, v in self.config.extra.items() if k in self._options_type.model_fields},
        )
        result = await self._analyze(
            rg_doc, pair.pair_id, self._structured, options, standards_root=D.GUIDELINES_DIR
        )
        log.failures.extend(f"failed_item:{item}" for item in result.failed_items)
        return SystemOutput(result, log)

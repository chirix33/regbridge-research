from __future__ import annotations

from typing import Any

import pytest
from app.rg_eval.data import load_document, load_pair
from app.rg_eval.systems import build_system
from app.rg_eval.systems.base import SystemConfig

pytest.importorskip("app.rg.pipeline")


@pytest.mark.parametrize("system_id", ["regbridge", "regbridge-no-semantic"])
async def test_regbridge_wrapper_runs_w3_pipeline_offline(
    world: dict[str, Any], system_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.rg_eval.llm import build_chat_model

    # The app's own env (e.g. a repo .env with LLM_MODE=llm) must not leak into eval runs.
    monkeypatch.setenv("LLM_MODE", "llm")

    system = build_system(SystemConfig(system_id, "fixture"), build_chat_model("fixture"))
    out = await system.run(load_document("doc-a"), load_pair("spirit-2013-2025"))
    assert out.result.system_id == system_id
    assert out.result.model_mode == "fixture"
    assert out.result.decisions


def test_regbridge_settings_follow_the_eval_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.rg_eval.llm import load_profile
    from app.rg_eval.systems.regbridge import settings_for

    monkeypatch.setenv("OPENAI_API_KEY", "k")
    profile = load_profile("gpt-5.5")
    live = settings_for(profile)
    assert (live.mode, live.model, live.token_param) == ("live", "gpt-5.5", "max_completion_tokens")
    assert live.price_input_per_mtok == profile.input_usd_per_mtok
    assert settings_for(None).mode == "fixture"


def test_every_model_based_system_gets_the_same_invalid_output_retry_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fairness: RegBridge variants and the prompted baselines re-ask once after invalid output."""

    import inspect

    from app.rg_eval.llm import EVAL_PROFILES, load_profile
    from app.rg_eval.systems import agent, base, llm_baselines, rag
    from app.rg_eval.systems.regbridge import settings_for

    budget = base.INVALID_OUTPUT_RETRIES
    assert budget == 1
    default = inspect.signature(base.call_json).parameters["invalid_retries"].default
    assert default == budget
    # no prompted baseline overrides the shared default at its call site
    for module in (llm_baselines, rag, agent):
        assert "invalid_retries=" not in inspect.getsource(module), module.__name__
    monkeypatch.setenv("OLLAMA_API_KEY", "k")
    for name in EVAL_PROFILES:
        settings = settings_for(load_profile(name))
        assert settings.invalid_output_retries == budget, name
        assert settings.public()["invalid_output_retries"] == budget
    assert settings_for(None).invalid_output_retries == budget

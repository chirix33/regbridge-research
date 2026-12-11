"""Models a visitor may choose for a live run.

The three open-weight models of the evaluation, all on Ollama Cloud with ``OLLAMA_API_KEY``.
gpt-oss-120b and Beam come from the evaluation presets (``app.rg_eval.llm.PRESETS``). DeepSeek was
configured for the held-out runs through ``RG_EVAL_DEEPSEEK_V4_1_FLASH_*`` variables; its profile
below repeats the values recorded in that run's manifest
(``results/rg/heldout-headline-regbridge-deepseek-v4.1-flash/manifest.json``).

Deployment settings (environment variables):

- ``RG_API_LIVE_ENABLED=true`` turns live runs on (off by default);
- ``OLLAMA_API_KEY`` is the provider key (never logged or returned);
- ``RG_LIVE_MODELS`` optionally restricts the list (comma-separated ids);
- ``RG_LIVE_DEFAULT_MODEL`` picks the preselected model (default ``gpt-oss-120b``).

Locally these can sit in the repo-root ``.env``, which fills unset variables (as in the evaluation).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from app.rg.config import api_live_enabled
from app.rg_eval.llm import ModelConfigError, ModelProfile, load_dotenv_once, load_profile


@dataclass(frozen=True)
class LiveModel:
    id: str
    label: str
    provider: str
    provider_model: str
    licence: str


LIVE_MODELS: tuple[LiveModel, ...] = (
    LiveModel("gpt-oss-120b", "gpt-oss-120b", "Ollama Cloud", "gpt-oss:120b-cloud", "Apache 2.0"),
    LiveModel("beam", "Beam", "Ollama Cloud", "beam:cloud", "Apache 2.0"),
    LiveModel(
        "deepseek-v4.1-flash",
        "DeepSeek-V4.1-Flash",
        "Ollama Cloud",
        "deepseek-v4.1-flash:1017-cloud",
        "MIT",
    ),
)
DEFAULT_MODEL = "gpt-oss-120b"

_DEEPSEEK = ModelProfile(
    name="deepseek-v4.1-flash",
    model="deepseek-v4.1-flash:1017-cloud",
    base_url="https://ollama.com/v1",
    input_usd_per_mtok=0.30,
    output_usd_per_mtok=1.20,
    context_tokens=128_000,
    max_output_tokens=16_000,
    json_mode="prompt",
    temperature=0.0,
    api_key_envs=("OLLAMA_API_KEY",),
    token_param="max_tokens",
    reasoning_effort="medium",
)


def enabled_models() -> tuple[LiveModel, ...]:
    load_dotenv_once()
    raw = os.environ.get("RG_LIVE_MODELS", "").strip()
    if not raw:
        return LIVE_MODELS
    wanted = {part.strip() for part in raw.split(",") if part.strip()}
    return tuple(model for model in LIVE_MODELS if model.id in wanted)


def default_model() -> str:
    ids = [model.id for model in enabled_models()]
    chosen = os.environ.get("RG_LIVE_DEFAULT_MODEL", "").strip() or DEFAULT_MODEL
    if chosen in ids:
        return chosen
    return ids[0] if ids else chosen


def find(model_id: str) -> LiveModel | None:
    return next((model for model in enabled_models() if model.id == model_id), None)


def profile_for(model_id: str) -> ModelProfile:
    """The evaluation profile of a model; raises ModelConfigError when no key is configured."""
    if model_id == _DEEPSEEK.name:
        if not _DEEPSEEK.api_key():
            raise ModelConfigError("model profile 'deepseek-v4.1-flash' has no API key")
        return _DEEPSEEK
    return load_profile(model_id)


def is_available(model_id: str) -> bool:
    load_dotenv_once()
    if not api_live_enabled() or find(model_id) is None:
        return False
    try:
        profile_for(model_id)
    except ModelConfigError:
        return False
    return True


def catalogue() -> dict[str, Any]:
    load_dotenv_once()  # before api_live_enabled(), so a local .env counts from the first request
    return {
        "live_enabled": api_live_enabled(),
        "default_model": default_model(),
        "models": [
            {
                "id": model.id,
                "label": model.label,
                "provider": model.provider,
                "provider_model": model.provider_model,
                "licence": model.licence,
                "available": is_available(model.id),
            }
            for model in enabled_models()
        ],
    }

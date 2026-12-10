"""Environment configuration of the RG pipeline (no secrets are logged or serialised)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
RG_PACKAGE_DIR = Path(__file__).resolve().parent


def _path(env: str, default: Path) -> Path:
    value = os.environ.get(env)
    return Path(value).resolve() if value else default


def guidelines_dir() -> Path:
    return _path("RG_GUIDELINES_DIR", REPO_ROOT / "data" / "guidelines")


def corpus_dir() -> Path:
    return _path("RG_CORPUS_DIR", REPO_ROOT / "data" / "rg-corpus")


def results_dir() -> Path:
    return _path("RG_RESULTS_DIR", REPO_ROOT / "results" / "rg")


def store_dir() -> Path:
    return _path("RG_STORE_DIR", RG_PACKAGE_DIR / "_store")


@dataclass(frozen=True)
class LLMSettings:
    mode: str  # fixture | live
    base_url: str | None
    api_key: str | None = field(repr=False)
    model: str | None
    timeout_seconds: float
    max_output_tokens: int
    json_mode: str  # prompt (schema in the prompt; default for every profile) | json_schema
    temperature: float | None
    retries: int
    price_input_per_mtok: float | None
    price_output_per_mtok: float | None
    token_param: str = "max_tokens"  # max_completion_tokens for OpenAI reasoning models
    reasoning_effort: str | None = None
    profile: str = "custom"
    invalid_output_retries: int = 0

    def public(self) -> dict[str, object]:
        """Configuration safe to record in manifests and the config digest (never the key)."""
        return {
            "profile": self.profile,
            "mode": self.mode,
            "base_url_host": (self.base_url or "").split("//")[-1].split("/")[0] or None,
            "model": self.model,
            "max_output_tokens": self.max_output_tokens,
            "json_mode": self.json_mode,
            "temperature": self.temperature,
            "retries": self.retries,
            "invalid_output_retries": self.invalid_output_retries,
            "token_param": self.token_param,
            "reasoning_effort": self.reasoning_effort,
            "timeout_seconds": self.timeout_seconds,
            "price_input_per_mtok": self.price_input_per_mtok,
            "price_output_per_mtok": self.price_output_per_mtok,
        }


@dataclass(frozen=True)
class ModelProfile:
    """A fixed model configuration (sprint plan section 3, "Model profiles")."""

    name: str
    base_url: str
    key_envs: tuple[str, ...]  # first one set wins
    model: str
    token_param: str
    reasoning_effort: str | None
    price_input_per_mtok: float | None = None
    price_output_per_mtok: float | None = None


# Same prompts, caps and JSON handling for every profile. Reasoning effort is medium wherever the
# endpoint accepts it; Beam thinks by default and exposes no documented effort setting.
MODEL_PROFILES: dict[str, ModelProfile] = {
    "gpt-oss-120b": ModelProfile(
        name="gpt-oss-120b",
        base_url="https://ollama.com/v1",
        key_envs=("OLLAMA_API_KEY",),
        model="gpt-oss:120b-cloud",
        token_param="max_tokens",
        reasoning_effort="medium",
    ),
    "beam": ModelProfile(
        name="beam",
        base_url="https://ollama.com/v1",
        key_envs=("OLLAMA_API_KEY",),
        model="beam:cloud",
        token_param="max_tokens",
        reasoning_effort=None,
    ),
}


# Archived profiles cannot be selected by env or CLI unless RG_ALLOW_ARCHIVED_PROFILE=true is set
# explicitly. GPT-5.5 was removed from the project on 6 Dec 2026 (cost); it is kept only so that
# earlier recorded runs stay reproducible.
ARCHIVED_PROFILES: dict[str, ModelProfile] = {
    "gpt-5.5": ModelProfile(
        name="gpt-5.5",
        base_url="https://api.openai.com/v1",
        key_envs=("LLM_API_KEY", "OPENAI_API_KEY"),
        model="gpt-5.5",
        token_param="max_completion_tokens",
        reasoning_effort="medium",
        price_input_per_mtok=5.0,
        price_output_per_mtok=30.0,
    ),
}


# The default live profile for the API, the CLI and W4 (user decision, 6 Dec 2026: GPT-5.5 is out
# of the project because of cost; its profile stays defined but is never a default).
DEFAULT_PROFILE = "gpt-oss-120b"
CUSTOM_PROFILE = "custom"  # RG_MODEL_PROFILE=custom selects the raw LLM_* settings


def _float(env: str) -> float | None:
    value = os.environ.get(env)
    return float(value) if value else None


def _env(name: str, default: str) -> str:
    return os.environ.get(name) or default


def llm_settings() -> LLMSettings:
    """Live settings come from RG_MODEL_PROFILE (default ``gpt-oss-120b``).

    ``RG_MODEL_PROFILE=custom`` selects the raw LLM_* settings instead.

    Shared caps (LLM_MAX_OUTPUT_TOKENS, LLM_TIMEOUT_SECONDS, LLM_RETRIES) apply to every profile.
    """
    mode = os.environ.get("LLM_MODE", "fixture").strip().lower()
    if mode not in {"fixture", "live"}:
        raise ValueError("LLM_MODE must be 'fixture' or 'live'")
    shared = {
        "mode": mode,
        "timeout_seconds": float(_env("LLM_TIMEOUT_SECONDS", "180")),
        "max_output_tokens": int(_env("LLM_MAX_OUTPUT_TOKENS", "16000")),
        "retries": int(_env("LLM_RETRIES", "2")),
        "invalid_output_retries": int(_env("LLM_INVALID_OUTPUT_RETRIES", "1")),
    }
    profile_name = os.environ.get("RG_MODEL_PROFILE", "").strip() or DEFAULT_PROFILE
    if profile_name != CUSTOM_PROFILE:
        if profile_name in ARCHIVED_PROFILES:
            if os.environ.get("RG_ALLOW_ARCHIVED_PROFILE", "").lower() not in {"1", "true", "yes"}:
                raise ValueError(
                    f"profile {profile_name!r} is archived and disabled; set "
                    "RG_ALLOW_ARCHIVED_PROFILE=true only to reproduce an archived run"
                )
            profile = ARCHIVED_PROFILES[profile_name]
        elif profile_name in MODEL_PROFILES:
            profile = MODEL_PROFILES[profile_name]
        else:
            raise ValueError(
                f"RG_MODEL_PROFILE must be one of {sorted([*MODEL_PROFILES, CUSTOM_PROFILE])}"
            )
        key = next((os.environ[k] for k in profile.key_envs if os.environ.get(k)), None)
        return LLMSettings(
            base_url=os.environ.get("RG_BASE_URL_OVERRIDE") or profile.base_url,
            api_key=key,
            model=profile.model,
            json_mode="prompt",
            temperature=None,
            price_input_per_mtok=profile.price_input_per_mtok,
            price_output_per_mtok=profile.price_output_per_mtok,
            token_param=profile.token_param,
            reasoning_effort=profile.reasoning_effort,
            profile=profile.name,
            **shared,  # type: ignore[arg-type]
        )
    temperature = os.environ.get("LLM_TEMPERATURE", "omit")
    return LLMSettings(
        base_url=os.environ.get("LLM_BASE_URL") or None,
        api_key=os.environ.get("LLM_API_KEY") or None,
        model=os.environ.get("LLM_MODEL") or None,
        json_mode=_env("LLM_JSON_MODE", "prompt"),
        temperature=None if temperature.lower() in {"", "none", "omit"} else float(temperature),
        price_input_per_mtok=_float("LLM_PRICE_INPUT_PER_MTOK"),
        price_output_per_mtok=_float("LLM_PRICE_OUTPUT_PER_MTOK"),
        token_param=_env("LLM_TOKEN_PARAM", "max_tokens"),
        reasoning_effort=os.environ.get("LLM_REASONING_EFFORT") or None,
        **shared,  # type: ignore[arg-type]
    )


def api_live_enabled() -> bool:
    return os.environ.get("RG_API_LIVE_ENABLED", "false").lower() in {"1", "true", "yes"}


def api_fixture_enabled() -> bool:
    """Whether POST /analyze may run the offline fixture model (local demos and tests only)."""
    return os.environ.get("RG_API_FIXTURE_ENABLED", "false").lower() in {"1", "true", "yes"}

# ruff: noqa: E501 - preset table in the module docstring
"""Provider-neutral chat client for baselines (OpenAI-compatible HTTP + offline fixtures).

Model profiles (sprint plan §3 "Model profiles"). Built-in presets:

    gpt-5.5       https://api.openai.com/v1   key OPENAI_API_KEY or LLM_API_KEY   model gpt-5.5
    gpt-oss-120b  https://ollama.com/v1       key OLLAMA_API_KEY                  model gpt-oss:120b-cloud
    beam          https://ollama.com/v1       key OLLAMA_API_KEY                  model beam:cloud

Every preset field can be overridden, and new profiles defined, with environment variables
``RG_EVAL_<NAME>_<FIELD>`` where NAME is the profile name upper-cased with non-alphanumerics as
``_`` (``gpt-5.5`` -> ``RG_EVAL_GPT_5_5_``): BASE_URL, API_KEY (or API_KEY_ENV naming the
variable to read), MODEL, INPUT_USD_PER_MTOK, OUTPUT_USD_PER_MTOK, CONTEXT_TOKENS,
MAX_OUTPUT_TOKENS, JSON_MODE (prompt | json_object | json_schema), TEMPERATURE (number or
``omit``), TOKEN_PARAM (max_tokens | max_completion_tokens), REASONING_EFFORT, EXTRA_BODY (JSON).

Default JSON mode is ``prompt``: the JSON schema is appended to the prompt and no
``response_format`` is sent (Ollama Cloud models do not support structured outputs), so every
model runs under the same conditions; replies are validated after parsing. Keys are read from the
environment (a repo-root ``.env`` fills unset variables) and never written anywhere.

The special profile ``fixture`` needs no env and is for harness validation only.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx


class ModelTransportError(RuntimeError):
    """Transport/provider failure. Never converted into a decision."""


# User decision, 7 Dec 2026: the evaluation uses only these profiles (both on Ollama Cloud).
EVAL_PROFILES: tuple[str, ...] = ("gpt-oss-120b", "beam")
# Profiles kept only so their pilot records stay interpretable; no new runs, never in paper output.
RETIRED_PROFILES: dict[str, str] = {
    "gpt-5.5": "removed from the evaluation by user decision on 7 Dec 2026 (cost); "
    "its 3-document pilot runs are kept as dev/pilot, non-reportable records",
}


class RetiredProfileError(RuntimeError):
    """A retired model profile was requested for a new run or for paper output."""


def check_not_retired(profile_name: str | None) -> None:
    if profile_name in RETIRED_PROFILES:
        raise RetiredProfileError(
            f"model profile {profile_name!r} is retired: {RETIRED_PROFILES[profile_name]}"
        )


class ModelConfigError(RuntimeError):
    """A model profile is not configured."""


@dataclass
class Usage:
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0

    def add(self, other: Usage) -> None:
        self.requests += other.requests
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.latency_ms += other.latency_ms

    def as_dict(self) -> dict[str, Any]:
        return {
            "requests": self.requests,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "latency_ms": round(self.latency_ms, 3),
        }


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class ChatResponse:
    content: str | None
    tool_calls: list[ToolCall]
    usage: Usage
    finish_reason: str | None = None
    # Responses API only: the raw output items (reasoning + function calls) to send back verbatim
    provider_items: list[dict[str, Any]] | None = None


@dataclass(frozen=True)
class ModelProfile:
    name: str
    model: str
    base_url: str | None
    input_usd_per_mtok: float | None
    output_usd_per_mtok: float | None
    context_tokens: int = 128_000
    max_output_tokens: int = 8_192
    json_mode: str = "prompt"
    temperature: float | None = 0.0
    extra_body: dict[str, Any] = field(default_factory=dict)
    is_fixture: bool = False
    api_key_envs: tuple[str, ...] = ()
    token_param: str = "max_tokens"
    reasoning_effort: str | None = None
    price_note: str | None = None
    # "chat" = /chat/completions for tool calls; "responses" = /responses (OpenAI reasoning models
    # reject function tools with reasoning_effort on /chat/completions)
    tools_api: str = "chat"

    def public(self) -> dict[str, Any]:
        """Manifest-safe description (no secrets)."""

        return {
            "profile": self.name,
            "model": self.model,
            "base_url_host": _host(self.base_url),
            "input_usd_per_mtok": self.input_usd_per_mtok,
            "output_usd_per_mtok": self.output_usd_per_mtok,
            "context_tokens": self.context_tokens,
            "max_output_tokens": self.max_output_tokens,
            "json_mode": self.json_mode,
            "temperature": self.temperature,
            "token_param": self.token_param,
            "reasoning_effort": self.reasoning_effort,
            "tools_api": self.tools_api,
            "extra_body": self.extra_body,
            "is_fixture": self.is_fixture,
            "api_key_env": self.api_key_envs[0] if self.api_key_envs else None,
            "price_note": self.price_note,
        }

    def api_key(self) -> str | None:
        for env in self.api_key_envs:
            value = os.environ.get(env)
            if value:
                return value
        return None

    def cost_usd(self, usage: Usage) -> float | None:
        if self.input_usd_per_mtok is None or self.output_usd_per_mtok is None:
            return None
        return (
            usage.input_tokens * self.input_usd_per_mtok
            + usage.output_tokens * self.output_usd_per_mtok
        ) / 1_000_000


def _host(url: str | None) -> str | None:
    if not url:
        return None
    match = re.match(r"^[a-z]+://([^/]+)", url)
    return match.group(1) if match else None


def _float_env(name: str) -> float | None:
    raw = os.environ.get(name)
    return float(raw) if raw else None


PRESETS: dict[str, dict[str, Any]] = {
    "gpt-5.5": {
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-5.5",
        "api_key_envs": ("OPENAI_API_KEY", "LLM_API_KEY"),
        "context_tokens": 400_000,
        "max_output_tokens": 16_000,
        "temperature": None,  # reasoning model: temperature is not settable
        "token_param": "max_completion_tokens",
        "reasoning_effort": "medium",
        "tools_api": "responses",
        "input_usd_per_mtok": 5.00,
        "output_usd_per_mtok": 30.00,
        "price_note": "standard list price per aggregators citing openai.com/api/pricing (6 Dec 2026); verify; reasoning tokens bill as output",
    },
    "gpt-oss-120b": {
        "base_url": "https://ollama.com/v1",
        "model": "gpt-oss:120b-cloud",
        "api_key_envs": ("OLLAMA_API_KEY",),
        "context_tokens": 128_000,
        "max_output_tokens": 16_000,
        "temperature": 0.0,
        "reasoning_effort": "medium",
        "input_usd_per_mtok": 0.15,
        "output_usd_per_mtok": 0.60,
        "price_note": "Ollama pay-as-you-go rate for gpt-oss:120b-cloud (ollama.com library page, 6 Dec 2026); plan credits may differ",
    },
    "beam": {
        "base_url": "https://ollama.com/v1",
        "model": "beam:cloud",
        "api_key_envs": ("OLLAMA_API_KEY",),
        "context_tokens": 128_000,
        "max_output_tokens": 16_000,
        "temperature": 0.0,
        "reasoning_effort": "medium",
        "input_usd_per_mtok": 0.125,
        "output_usd_per_mtok": 0.40,
        "price_note": "Ollama list price for Beam (coordinator, 6 Dec 2026)",
    },
}


def env_prefix(name: str) -> str:
    return "RG_EVAL_" + re.sub(r"[^A-Za-z0-9]+", "_", name).upper().strip("_") + "_"


_DOTENV_LOADED = False


def load_dotenv_once() -> None:
    """Fill unset environment variables from the repo-root ``.env`` (values never printed)."""

    global _DOTENV_LOADED
    if _DOTENV_LOADED:
        return
    _DOTENV_LOADED = True
    from app.rg_eval.data import REPO_ROOT

    path = REPO_ROOT / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.removeprefix("export ").partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def load_profile(name: str) -> ModelProfile:
    if name == "fixture":
        return ModelProfile(
            name="fixture",
            model="fixture",
            base_url=None,
            input_usd_per_mtok=None,
            output_usd_per_mtok=None,
            is_fixture=True,
        )
    load_dotenv_once()
    prefix = env_prefix(name)
    preset = dict(PRESETS.get(name, {}))

    def get(field_name: str) -> Any:
        raw = os.environ.get(prefix + field_name.upper())
        return raw if raw not in (None, "") else preset.get(field_name)

    key_envs: tuple[str, ...] = (prefix + "API_KEY",)
    if os.environ.get(prefix + "API_KEY_ENV"):
        key_envs = (os.environ[prefix + "API_KEY_ENV"], *key_envs)
    key_envs = (*key_envs, *preset.get("api_key_envs", ()))
    model, base_url = get("model"), get("base_url")
    temperature = get("temperature")
    if isinstance(temperature, str):
        temperature = None if temperature.lower() in ("omit", "none") else float(temperature)
    extra = get("extra_body")
    profile = ModelProfile(
        name=name,
        model=str(model or ""),
        base_url=str(base_url).rstrip("/") if base_url else None,
        input_usd_per_mtok=float(v) if (v := get("input_usd_per_mtok")) is not None else None,
        output_usd_per_mtok=float(v) if (v := get("output_usd_per_mtok")) is not None else None,
        context_tokens=int(get("context_tokens") or 128_000),
        max_output_tokens=int(get("max_output_tokens") or 8_192),
        json_mode=str(get("json_mode") or "prompt"),
        temperature=temperature,
        extra_body=json.loads(extra) if isinstance(extra, str) else dict(extra or {}),
        api_key_envs=key_envs,
        token_param=str(get("token_param") or "max_tokens"),
        reasoning_effort=get("reasoning_effort"),
        price_note=preset.get("price_note"),
        tools_api=str(get("tools_api") or "chat"),
    )
    if not profile.model or not profile.base_url or not profile.api_key():
        raise ModelConfigError(
            f"model profile {name!r} is not configured; need a base URL, model and API key "
            f"(presets: {', '.join(PRESETS)}; or set {prefix}BASE_URL, {prefix}MODEL, "
            f"{prefix}API_KEY)"
        )
    return profile


def schema_in_prompt(
    messages: list[dict[str, Any]], json_schema: dict[str, Any]
) -> list[dict[str, Any]]:
    """Append the JSON schema to the last user message (structured outputs not assumed)."""

    out = [dict(m) for m in messages]
    for message in reversed(out):
        if message.get("role") == "user":
            message["content"] = (
                str(message.get("content") or "")
                + "\n\nJSON schema for your reply (return only one JSON object):\n"
                + json.dumps(json_schema, separators=(",", ":"))
            )
            break
    return out


def estimate_tokens(text: str) -> int:
    """Conservative provider-neutral token estimate (about 3.5 characters per token)."""

    return int(len(text) / 3.5) + 1


class ChatModel(Protocol):
    profile: ModelProfile

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        json_schema: dict[str, Any] | None = None,
        schema_name: str = "output",
        tools: list[dict[str, Any]] | None = None,
        max_output_tokens: int | None = None,
    ) -> ChatResponse: ...


class OpenAICompatibleChat:
    """Minimal OpenAI-compatible ``/chat/completions`` client with redacted errors."""

    RATE_LIMIT_RETRIES = 12

    def __init__(
        self,
        profile: ModelProfile,
        *,
        api_key: str | None = None,
        timeout_seconds: float = 300.0,
        transport_retries: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
        concurrency: int = 4,
    ) -> None:
        self.profile = profile
        self._api_key = api_key or profile.api_key() or ""
        self._timeout = timeout_seconds
        self._retries = transport_retries
        self._transport = transport
        self._semaphore = asyncio.Semaphore(concurrency)

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        json_schema: dict[str, Any] | None = None,
        schema_name: str = "output",
        tools: list[dict[str, Any]] | None = None,
        max_output_tokens: int | None = None,
    ) -> ChatResponse:
        if tools and self.profile.tools_api == "responses":
            return await self._responses_with_tools(messages, tools, max_output_tokens)
        if json_schema is not None and not tools and self.profile.json_mode == "prompt":
            messages = schema_in_prompt(messages, json_schema)
        messages = [{k: v for k, v in m.items() if not k.startswith("_")} for m in messages]
        payload: dict[str, Any] = {
            "model": self.profile.model,
            "messages": messages,
            self.profile.token_param: max_output_tokens or self.profile.max_output_tokens,
        }
        if self.profile.temperature is not None:
            payload["temperature"] = self.profile.temperature
        if self.profile.reasoning_effort:
            payload["reasoning_effort"] = self.profile.reasoning_effort
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        elif json_schema is not None and self.profile.json_mode == "json_schema":
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "strict": False, "schema": json_schema},
            }
        elif json_schema is not None and self.profile.json_mode == "json_object":
            payload["response_format"] = {"type": "json_object"}
        payload.update(self.profile.extra_body)
        async with self._semaphore:
            started = time.perf_counter()
            body = await self._post(payload)
            latency = (time.perf_counter() - started) * 1000
        try:
            choice = body["choices"][0]
            message = choice["message"]
            calls = [
                ToolCall(
                    id=str(call.get("id", f"call_{index}")),
                    name=str(call["function"]["name"]),
                    arguments=str(call["function"].get("arguments") or "{}"),
                )
                for index, call in enumerate(message.get("tool_calls") or [])
            ]
            usage = body.get("usage") or {}
            return ChatResponse(
                content=message.get("content"),
                tool_calls=calls,
                usage=Usage(
                    requests=1,
                    input_tokens=int(usage.get("prompt_tokens") or 0),
                    output_tokens=int(usage.get("completion_tokens") or 0),
                    latency_ms=latency,
                ),
                finish_reason=choice.get("finish_reason"),
            )
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise ModelTransportError(
                f"provider response malformed: {type(error).__name__}"
            ) from error

    async def _responses_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        max_output_tokens: int | None,
    ) -> ChatResponse:
        """Tool calling through ``/responses``; same ChatResponse shape as the chat path."""

        payload: dict[str, Any] = {
            "model": self.profile.model,
            "input": responses_input(messages),
            "tools": [
                {
                    "type": "function",
                    "name": t["function"]["name"],
                    "description": t["function"].get("description", ""),
                    "parameters": t["function"].get("parameters", {}),
                }
                for t in tools
            ],
            "tool_choice": "auto",
            "max_output_tokens": max_output_tokens or self.profile.max_output_tokens,
            "store": False,
            "include": ["reasoning.encrypted_content"],
        }
        if self.profile.reasoning_effort:
            payload["reasoning"] = {"effort": self.profile.reasoning_effort}
        if self.profile.temperature is not None:
            payload["temperature"] = self.profile.temperature
        payload.update(self.profile.extra_body)
        async with self._semaphore:
            started = time.perf_counter()
            body = await self._post(payload, path="/responses")
            latency = (time.perf_counter() - started) * 1000
        try:
            items = [dict(i) for i in body.get("output") or []]
            calls = [
                ToolCall(
                    id=str(i["call_id"]),
                    name=str(i["name"]),
                    arguments=str(i.get("arguments") or "{}"),
                )
                for i in items
                if i.get("type") == "function_call"
            ]
            text = "".join(
                str(part.get("text") or "")
                for i in items
                if i.get("type") == "message"
                for part in i.get("content") or []
                if part.get("type") == "output_text"
            )
            usage = body.get("usage") or {}
            return ChatResponse(
                content=text or None,
                tool_calls=calls,
                usage=Usage(
                    requests=1,
                    input_tokens=int(usage.get("input_tokens") or 0),
                    output_tokens=int(usage.get("output_tokens") or 0),
                    latency_ms=latency,
                ),
                finish_reason=str(body.get("status")) if body.get("status") else None,
                provider_items=items,
            )
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise ModelTransportError(
                f"provider response malformed: {type(error).__name__}"
            ) from error

    async def _post(
        self, payload: dict[str, Any], path: str = "/chat/completions"
    ) -> dict[str, Any]:
        url = f"{self.profile.base_url}{path}"
        last: str = "unknown"
        rate_limited = 0
        attempt = 0
        async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
            while True:
                wait: float | None = None
                try:
                    response = await client.post(
                        url,
                        headers={"Authorization": f"Bearer {self._api_key}"},
                        json=payload,
                    )
                except (httpx.ConnectError, httpx.TimeoutException, httpx.ReadError) as error:
                    last = type(error).__name__
                else:
                    if response.status_code == 200:
                        try:
                            parsed: dict[str, Any] = response.json()
                        except ValueError as error:
                            raise ModelTransportError("provider returned non-JSON body") from error
                        return parsed
                    last = f"HTTP {response.status_code}{_error_excerpt(response, self._api_key)}"
                    if response.status_code not in (408, 409, 429, 500, 502, 503, 504):
                        break
                    if response.status_code == 429:
                        # Concurrency/rate limits (e.g. a shared Ollama Cloud subscription) are
                        # waited out with their own, longer budget; they are not model failures.
                        rate_limited += 1
                        if rate_limited > self.RATE_LIMIT_RETRIES:
                            break
                        wait = _retry_after(response) or min(5.0 * 2 ** min(rate_limited, 4), 60.0)
                        await asyncio.sleep(wait)
                        continue
                if attempt >= self._retries:
                    break
                await asyncio.sleep(min(2**attempt * 2.0, 30.0))
                attempt += 1
        raise ModelTransportError(f"provider call failed: {last}")


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    try:
        return min(max(float(value), 0.5), 120.0) if value else None
    except ValueError:
        return None


def responses_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Chat-style messages (with tool calls and tool results) as ``/responses`` input items.

    An assistant turn that came from ``/responses`` carries its raw output items (including
    encrypted reasoning) under ``_provider_items``; those are replayed verbatim.
    """

    items: list[dict[str, Any]] = []
    for m in messages:
        role = m.get("role")
        if role == "tool":
            items.append(
                {
                    "type": "function_call_output",
                    "call_id": str(m.get("tool_call_id")),
                    "output": str(m.get("content") or ""),
                }
            )
        elif role == "assistant" and m.get("_provider_items") is not None:
            items.extend(m["_provider_items"])
        elif role == "assistant":
            if m.get("content"):
                items.append({"role": "assistant", "content": str(m["content"])})
            for call in m.get("tool_calls") or []:
                items.append(
                    {
                        "type": "function_call",
                        "call_id": str(call["id"]),
                        "name": str(call["function"]["name"]),
                        "arguments": str(call["function"].get("arguments") or "{}"),
                    }
                )
        else:
            items.append(
                {
                    "role": "developer" if role == "system" else str(role),
                    "content": str(m.get("content") or ""),
                }
            )
    return items


_SECRETISH = re.compile(r"(sk-[A-Za-z0-9_\-]{6,}|Bearer\s+\S+|[A-Za-z0-9_\-]{32,})")


def _error_excerpt(response: httpx.Response, api_key: str | None) -> str:
    """Short provider error message for 4xx diagnosis, with anything key-like removed."""

    try:
        body = response.json()
        error = body.get("error", body) if isinstance(body, dict) else body
        message = error.get("message") if isinstance(error, dict) else str(error)
    except ValueError:
        message = response.text
    text = " ".join(str(message or "").split())[:300]
    if api_key:
        text = text.replace(api_key, "[redacted]")
    text = _SECRETISH.sub("[redacted]", text)
    return f": {text}" if text else ""


Responder = Callable[
    [list[dict[str, Any]], dict[str, Any] | None, list[dict[str, Any]] | None],
    "ChatResponse | str | dict[str, Any] | Awaitable[ChatResponse | str | dict[str, Any]]",
]


class FixtureChat:
    """Deterministic offline chat model driven by a responder callable.

    The responder receives (messages, json_schema, tools) and returns a ChatResponse, a raw
    content string, or a dict (serialised as JSON content). Token usage is estimated from text
    so cost-projection code paths are exercised without any network call.
    """

    def __init__(self, responder: Responder, profile: ModelProfile | None = None) -> None:
        self.profile = profile or load_profile("fixture")
        self._responder = responder
        self.calls: list[list[dict[str, Any]]] = []

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        json_schema: dict[str, Any] | None = None,
        schema_name: str = "output",
        tools: list[dict[str, Any]] | None = None,
        max_output_tokens: int | None = None,
    ) -> ChatResponse:
        if json_schema is not None and not tools and self.profile.json_mode == "prompt":
            messages = schema_in_prompt(messages, json_schema)
        self.calls.append(messages)
        result = self._responder(messages, json_schema, tools)
        if asyncio.iscoroutine(result):
            result = await result
        if isinstance(result, ChatResponse):
            return result
        content = result if isinstance(result, str) else json.dumps(result)
        prompt_text = "".join(str(m.get("content") or "") for m in messages)
        return ChatResponse(
            content=content,
            tool_calls=[],
            usage=Usage(
                requests=1,
                input_tokens=estimate_tokens(prompt_text),
                output_tokens=estimate_tokens(content),
                latency_ms=0.0,
            ),
            finish_reason="stop",
        )


def build_chat_model(profile_name: str, responder: Responder | None = None) -> ChatModel:
    profile = load_profile(profile_name)
    if profile.is_fixture:
        if responder is None:
            from app.rg_eval.fixtures import heuristic_responder

            responder = heuristic_responder
        return FixtureChat(responder, profile)
    return OpenAICompatibleChat(profile)


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def extract_json(content: str | None) -> Any:
    """Parse a JSON object from model content (tolerates code fences / leading prose)."""

    if content is None:
        raise ValueError("empty model content")
    text = _FENCE.sub("", content.strip()).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise
        return json.loads(text[start : end + 1])

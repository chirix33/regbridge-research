"""Provider-neutral structured model access for the RG pipeline.

The pilot adapter in ``app.llm`` injects the FDA decision vocabulary and FDA case-ID aliasing into
every packet, so the RG pipeline uses this module instead. It follows the same contract:
structured output, validated at the boundary, with failures raised (never mapped into decisions).

``model_from_env()`` returns
- ``OfflineModel`` (``LLM_MODE=fixture``, default): deterministic, network-free, lexical.
  Fixture runs
  validate the harness only and are never reported as model performance.
- ``LiveChatModel`` (``LLM_MODE=live``): OpenAI-compatible ``/chat/completions`` configured by
  ``LLM_BASE_URL``, ``LLM_API_KEY``, ``LLM_MODEL``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol, TypeVar

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.rg.config import LLMSettings, llm_settings
from app.rg.retrieval import coverage, lexical_tags

T = TypeVar("T", bound=BaseModel)
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


# --------------------------------------------------------------------------------------------
# Prompts
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Prompt:
    id: str
    version: str
    template: str
    digest: str

    def render(self, **values: str) -> str:
        return self.template.format(**values)


def load_prompt(name: str) -> Prompt:
    raw = (PROMPTS_DIR / name).read_bytes()
    text = raw.decode("utf-8").replace("\r\n", "\n")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not match:
        raise ValueError(f"prompt {name} lacks a front-matter header")
    header = dict(line.split(":", 1) for line in match.group(1).splitlines() if ":" in line)
    return Prompt(
        header["id"].strip(),
        header["version"].strip(),
        match.group(2).strip(),
        hashlib.sha256(raw).hexdigest(),
    )


def prompt_digests() -> dict[str, str]:
    return {path.name: load_prompt(path.name).digest for path in sorted(PROMPTS_DIR.glob("*.md"))}


# --------------------------------------------------------------------------------------------
# Output schemas
# --------------------------------------------------------------------------------------------


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TagOut(_Out):
    sid: str
    items: list[str]
    confidence: float = Field(ge=0.0, le=1.0)


class TaggingOutput(_Out):
    tags: list[TagOut]
    abstained: bool
    abstain_reason: str | None


class SemanticItemOut(_Out):
    unit: str
    verdict: Literal["adequate", "partial", "absent", "abstain"]
    evidence_sids: list[str]
    missing: str | None
    confidence: float = Field(ge=0.0, le=1.0)
    abstain_reason: str | None
    rationale: str


class SemanticOutput(_Out):
    results: list[SemanticItemOut]


# --------------------------------------------------------------------------------------------
# Requests, completions, protocol
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ModelRequest:
    stage: Literal["tagging", "semantic", "baseline", "other"]
    prompt: Prompt
    system: str
    payload: dict[str, Any]  # serialised as the user message; contains no reference labels
    # Caps this call's invalid-reply re-asks below the configured budget (a citation re-ask
    # spends the shared budget). Not part of the digest. None = the configured budget.
    invalid_output_budget: int | None = None

    @property
    def user(self) -> str:
        return json.dumps(self.payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    @property
    def digest(self) -> str:
        return hashlib.sha256((self.system + "\n" + self.user).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Completion[OutT]:
    output: OutT
    model_name: str
    request_digest: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0
    raw_text: str | None = field(default=None, repr=False)
    invalid_output_retries: int = 0  # invalid replies discarded before this valid one


_SAFE_KEY = re.compile(r"[^A-Za-z0-9_]")
_SUMMARY_PATTERNS = 6
_SUMMARY_KEYS = 8


def _safe_key(key: object) -> str:
    """A reply's field name, reduced to identifier characters and truncated (never free text)."""
    return _SAFE_KEY.sub("", str(key))[:30] or "?"


def _validation_summary(error: Exception, finish_reason: object) -> str:
    """A diagnosable description of an invalid reply that never includes the reply's values.

    Gives the error type, every distinct error pattern (type at location, list indices folded
    to ``*``) with counts, the field names the reply used where a required field was missing
    (so a renamed field such as ``reason`` for ``rationale`` is visible), the JSON parser's own
    message for unparseable replies, and the finish reason.
    """
    detail = type(error).__name__
    if isinstance(error, ValidationError) and error.errors():
        patterns: Counter[str] = Counter()
        seen_keys: dict[str, set[str]] = {}
        parse_error = ""
        for item in error.errors(include_url=False):
            location = (
                ".".join("*" if isinstance(part, int) else str(part) for part in item["loc"])
                or "<root>"
            )
            patterns[f"{item['type']} at {location}"] += 1
            given = item.get("input")
            if item["type"] == "missing" and isinstance(given, dict):
                parent = location.rsplit(".", 1)[0] if "." in location else "<root>"
                seen_keys.setdefault(parent, set()).update(_safe_key(k) for k in given)
            if item["type"] == "json_invalid" and not parse_error:
                parse_error = _SAFE_KEY.sub(" ", str((item.get("ctx") or {}).get("error", "")))
                parse_error = " ".join(parse_error.split())[:80]
        shown = [f"{p} x{n}" if n > 1 else p for p, n in patterns.most_common(_SUMMARY_PATTERNS)]
        if len(patterns) > _SUMMARY_PATTERNS:
            shown.append(f"+{len(patterns) - _SUMMARY_PATTERNS} more pattern(s)")
        detail += f" [{'; '.join(shown)}; {error.error_count()} error(s)]"
        for parent, keys in sorted(seen_keys.items()):
            names = sorted(keys)
            listed = ",".join(names[:_SUMMARY_KEYS]) + (
                ",..." if len(names) > _SUMMARY_KEYS else ""
            )
            detail += f" keys at {parent}: {listed}"
        if parse_error:
            detail += f" parser: {parse_error}"
    return f"{detail}; finish_reason={finish_reason}"


FailureKind = Literal["invalid_output", "unsupported_citation", "provider", "transport", "config"]


class ModelCallError(RuntimeError):
    """A redacted transport, provider, or schema failure. Never becomes a decision."""

    def __init__(
        self,
        message: str,
        kind: FailureKind = "provider",
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
        invalid_output_retries: int = 0,
    ) -> None:
        super().__init__(message)
        self.kind: FailureKind = kind
        # Tokens billed before the failure, so usage never undercounts a failed call.
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.invalid_output_retries = invalid_output_retries


class StructuredModel(Protocol):
    mode: Literal["fixture", "live"]
    name: str

    def config(self) -> dict[str, Any]: ...

    async def complete(self, request: ModelRequest, output_type: type[T]) -> Completion[T]: ...


# --------------------------------------------------------------------------------------------
# Offline deterministic model
# --------------------------------------------------------------------------------------------


class OfflineModel:
    """Deterministic, network-free stand-in. Replays recorded outputs when present, else lexical."""

    mode: Literal["fixture", "live"] = "fixture"

    def __init__(self, replay_dir: Path | None = None, *, name: str = "fixture:lexical-v1") -> None:
        self.replay_dir = replay_dir
        self.name = name

    def config(self) -> dict[str, Any]:
        return {"profile": "fixture", "mode": "fixture", "model": self.name}

    async def complete(self, request: ModelRequest, output_type: type[T]) -> Completion[T]:
        if self.replay_dir is not None:
            path = self.replay_dir / f"{request.digest}.json"
            if path.is_file():
                output = output_type.model_validate_json(path.read_bytes())
                return Completion(output, f"{self.name}:replay", request.digest)
        if output_type is TaggingOutput:
            result: BaseModel = self._tag(request.payload)
        elif output_type is SemanticOutput:
            result = self._semantic(request.payload)
        else:
            raise ModelCallError(f"offline model has no handler for {output_type.__name__}")
        return Completion(
            output_type.model_validate(result.model_dump()), self.name, request.digest
        )

    @staticmethod
    def _tag(payload: dict[str, Any]) -> TaggingOutput:
        sentences = [(s["sid"], s["text"]) for s in payload["sentences"]]
        items = [(i["item"], f"{i.get('section') or ''} {i['text']}") for i in payload["items"]]
        tags = [
            TagOut(sid=sid, items=ids, confidence=conf)
            for sid, ids, conf in lexical_tags(sentences, items)
        ]
        return TaggingOutput(tags=tags, abstained=False, abstain_reason=None)

    @staticmethod
    def _semantic(payload: dict[str, Any]) -> SemanticOutput:
        allow_abstain = bool(payload.get("abstention_allowed", True))
        results = []
        for unit in payload["units"]:
            sentences = unit["sentences"]
            scored = sorted(
                ((coverage(unit["new_item_text"], [s["text"]]), s["sid"]) for s in sentences),
                key=lambda pair: (-pair[0], pair[1]),
            )
            best_sids = [sid for score, sid in scored[:3] if score > 0]
            value = coverage(
                unit["new_item_text"], [s["text"] for s in sentences if s["sid"] in best_sids]
            )
            if value >= 0.5:
                verdict, confidence = "adequate", 0.55 + value / 3
            elif value >= 0.35 and allow_abstain:
                verdict, confidence = "abstain", 0.4
            elif value >= 0.15:
                verdict, confidence = "partial", 0.6
            else:
                verdict, confidence, best_sids = "absent", 0.65, []
            results.append(
                SemanticItemOut(
                    unit=unit["unit"],
                    verdict=verdict,
                    evidence_sids=best_sids if verdict != "abstain" else [],
                    missing="lexical coverage below threshold" if verdict == "partial" else None,
                    confidence=round(min(confidence, 0.95), 3),
                    abstain_reason="lexical coverage is borderline"
                    if verdict == "abstain"
                    else None,
                    rationale=f"offline lexical coverage {value:.2f}",
                )
            )
        return SemanticOutput(results=results)


# --------------------------------------------------------------------------------------------
# Live OpenAI-compatible model
# --------------------------------------------------------------------------------------------


def strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    normalized = json.loads(json.dumps(schema))

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            node.pop("default", None)
            node.pop("title", None)
            properties = node.get("properties")
            if isinstance(properties, dict):
                node["required"] = sorted(properties)
                node["additionalProperties"] = False
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(normalized)
    return dict(normalized)


def _json_text(content: str) -> str:
    """Extract the JSON object from a reply: bare, fenced, or surrounded by stray prose."""
    content = content.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", content, re.S)
    if fenced:
        return fenced.group(1)
    if content.startswith("{"):
        return content
    start, end = content.find("{"), content.rfind("}")
    return content[start : end + 1] if 0 <= start < end else content


def schema_instruction(output_type: type[BaseModel]) -> str:
    schema = json.dumps(strict_schema(output_type.model_json_schema()), separators=(",", ":"))
    return (
        "\n\nOutput format: reply with one JSON object only, no prose and no code fence. It must "
        f"validate against this JSON schema (every property is required):\n{schema}"
    )


class LiveChatModel:
    mode: Literal["fixture", "live"] = "live"

    def __init__(
        self,
        settings: LLMSettings,
        transport: httpx.AsyncBaseTransport | None = None,
        concurrency: int = 4,
    ) -> None:
        if not (settings.base_url and settings.api_key and settings.model):
            raise ModelCallError(
                f"live profile {settings.profile!r} needs a base URL, an API key and a model",
                "config",
            )
        self.settings = settings
        self.name = settings.model
        self.transport = transport
        self.semaphore = asyncio.Semaphore(concurrency)

    def config(self) -> dict[str, Any]:
        return self.settings.public()

    def _payload(self, request: ModelRequest, output_type: type[BaseModel]) -> dict[str, Any]:
        settings = self.settings
        system = request.system
        payload: dict[str, Any] = {
            "model": settings.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": request.user},
            ],
            settings.token_param: settings.max_output_tokens,
        }
        if settings.reasoning_effort:
            payload["reasoning_effort"] = settings.reasoning_effort
        if settings.temperature is not None:
            payload["temperature"] = settings.temperature
        if settings.json_mode == "json_schema":
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": output_type.__name__,
                    "strict": True,
                    "schema": strict_schema(output_type.model_json_schema()),
                },
            }
        else:  # "prompt": the schema travels in the prompt, for parity across providers
            payload["messages"][0]["content"] = system + schema_instruction(output_type)
        return payload

    async def complete(self, request: ModelRequest, output_type: type[T]) -> Completion[T]:
        settings = self.settings
        payload = self._payload(request, output_type)
        started = time.perf_counter()
        last_error, last_kind = "unknown", "transport"
        budget = settings.invalid_output_retries
        if request.invalid_output_budget is not None:
            budget = max(0, min(budget, request.invalid_output_budget))
        invalid_left = budget
        input_tokens = output_tokens = 0
        async with self.semaphore:
            attempt = 0
            while attempt <= settings.retries:
                if attempt:
                    await asyncio.sleep(min(2**attempt, 20))
                attempt += 1
                try:
                    async with httpx.AsyncClient(
                        timeout=settings.timeout_seconds, transport=self.transport
                    ) as client:
                        response = await client.post(
                            f"{(settings.base_url or '').rstrip('/')}/chat/completions",
                            headers={"Authorization": f"Bearer {settings.api_key}"},
                            json=payload,
                        )
                except httpx.HTTPError as error:
                    last_error, last_kind = f"transport:{type(error).__name__}", "transport"
                    continue
                if response.status_code == 429 or response.status_code >= 500:
                    last_error, last_kind = f"http:{response.status_code}", "provider"
                    continue
                if response.status_code >= 400:
                    raise ModelCallError(
                        f"provider rejected the request: http {response.status_code}", "provider"
                    )
                try:
                    body = response.json()
                    message = body["choices"][0]["message"]
                    usage = body.get("usage") or {}
                except (KeyError, IndexError, TypeError, ValueError):
                    raise ModelCallError("malformed provider envelope", "provider") from None
                input_tokens += int(usage.get("prompt_tokens") or 0)
                output_tokens += int(usage.get("completion_tokens") or 0)
                if message.get("refusal"):
                    raise ModelCallError("provider refusal", "provider")
                text = _json_text(message.get("content") or "")
                try:
                    output = output_type.model_validate_json(text)
                except (ValueError, ValidationError) as error:
                    if invalid_left > 0:
                        invalid_left -= 1
                        attempt -= 1  # an invalid reply does not consume a transport retry
                        continue
                    raise ModelCallError(
                        "invalid_output: "
                        + _validation_summary(error, body["choices"][0].get("finish_reason")),
                        "invalid_output",
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        invalid_output_retries=budget - invalid_left,
                    ) from None
                return Completion(
                    output=output,
                    model_name=str(body.get("model") or settings.model),
                    request_digest=request.digest,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    latency_ms=(time.perf_counter() - started) * 1000,
                    raw_text=text,
                    invalid_output_retries=budget - invalid_left,
                )
        raise ModelCallError(
            f"model call failed after retries: {last_error}",
            last_kind,  # type: ignore[arg-type]
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            invalid_output_retries=budget - invalid_left,
        )


def model_from_env(transport: httpx.AsyncBaseTransport | None = None) -> StructuredModel:
    settings = llm_settings()
    if settings.mode == "live":
        return LiveChatModel(settings, transport=transport)
    replay = Path(__file__).resolve().parent / "fixtures" / "replay"
    return OfflineModel(replay if replay.is_dir() else None)

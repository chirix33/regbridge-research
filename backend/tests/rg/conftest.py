from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from app.rg.llm import (
    Completion,
    ModelCallError,
    ModelRequest,
    SemanticItemOut,
    SemanticOutput,
    TaggingOutput,
    TagOut,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
GUIDELINES = FIXTURES / "guidelines"
CORPUS = FIXTURES / "corpus"
PAIR = "spirit-2013-2025"

# Synthetic fixture: sentence -> old item number (what a perfect tagger would return).
DEFAULT_TAGS = {
    "s0001": ["1"],
    "s0002": ["2"],
    "s0003": ["3"],
    "s0004": ["4"],
    "s0005": ["5a"],
    "s0006": ["5b"],
    "s0007": ["7"],
}


class ScriptedModel:
    """Deterministic test double that answers from explicit scripts. No network."""

    mode = "fixture"
    name = "scripted-test-model"

    def config(self) -> dict[str, Any]:
        return {"profile": "scripted"}

    def __init__(
        self,
        tags: dict[str, list[str]] | None = None,
        verdicts: dict[str, tuple[str, float]] | None = None,
        *,
        fail_stage: str | None = None,
        tag_confidence: float = 0.9,
        bad_sid: bool = False,
        tag_abstain: bool = False,
    ) -> None:
        self.tags = DEFAULT_TAGS if tags is None else tags
        self.verdicts = verdicts or {}
        self.fail_stage = fail_stage
        self.tag_confidence = tag_confidence
        self.bad_sid = bad_sid
        self.tag_abstain = tag_abstain
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest, output_type: type[Any]) -> Completion[Any]:
        self.requests.append(request)
        if request.stage == self.fail_stage:
            raise ModelCallError("scripted failure")
        payload = request.payload
        if output_type is TaggingOutput:
            if self.tag_abstain:
                output: Any = TaggingOutput(tags=[], abstained=True, abstain_reason="unsure")
            else:
                batch = [s["sid"] for s in payload["sentences"]]
                tags = [
                    TagOut(sid=sid, items=self.tags[sid], confidence=self.tag_confidence)
                    for sid in batch
                    if sid in self.tags
                ]
                if self.bad_sid:
                    tags.append(TagOut(sid="s9999", items=["1"], confidence=0.9))
                output = TaggingOutput(tags=tags, abstained=False, abstain_reason=None)
        else:
            results = []
            for unit in payload["units"]:
                number = unit["new_item"].split()[-1]
                verdict, confidence = self.verdicts.get(number, ("absent", 0.9))
                offered = [s["sid"] for s in unit["sentences"]]
                sids = offered[:1] if verdict in {"adequate", "partial"} else []
                results.append(
                    SemanticItemOut(
                        unit=unit["unit"],
                        verdict=verdict,
                        evidence_sids=sids,  # type: ignore[arg-type]
                        missing="role of funders" if verdict == "partial" else None,
                        confidence=confidence,
                        abstain_reason="ambiguous" if verdict == "abstain" else None,
                        rationale="scripted",
                    )
                )
            output = SemanticOutput(results=results)
        return Completion(
            output, self.name, request.digest, input_tokens=100, output_tokens=10, latency_ms=1.0
        )


@pytest.fixture(autouse=True)
def rg_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("RG_GUIDELINES_DIR", str(GUIDELINES))
    monkeypatch.setenv("RG_CORPUS_DIR", str(CORPUS))
    monkeypatch.setenv("RG_STORE_DIR", str(tmp_path / "store"))
    monkeypatch.setenv("RG_RESULTS_DIR", str(tmp_path / "results"))
    monkeypatch.setenv("LLM_MODE", "fixture")
    monkeypatch.setenv("RG_API_FIXTURE_ENABLED", "true")
    import os

    for key in list(os.environ):
        if (key.startswith("LLM_") and key != "LLM_MODE") or key in {
            "RG_MODEL_PROFILE",
            "RG_BASE_URL_OVERRIDE",
            "OLLAMA_API_KEY",
            "OPENAI_API_KEY",
            "RG_API_LIVE_ENABLED",
            "RG_API_LIVE_RATE_PER_HOUR",
            "RG_API_LIVE_DAILY_CAP",
        }:
            monkeypatch.delenv(key, raising=False)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """RG tests are network-free: a connection to any non-loopback host fails the test.

    Loopback stays allowed because asyncio uses a local socket pair on Windows.
    """
    import socket

    loopback = {"127.0.0.1", "::1", "localhost"}
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def host_of(address: Any) -> str:
        return str(address[0]) if isinstance(address, tuple) else str(address)

    def guard(host: str) -> None:
        if host not in loopback:
            raise AssertionError(f"network access to {host!r} attempted in a network-free RG test")

    def connect(self: socket.socket, address: Any) -> None:
        guard(host_of(address))
        real_connect(self, address)

    def connect_ex(self: socket.socket, address: Any) -> int:
        guard(host_of(address))
        return real_connect_ex(self, address)

    def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        guard(str(host))
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


def copy_guidelines(tmp_path: Path, *, review_status: str | None = None, edit: Any = None) -> Path:
    """Copy the fixture pair, optionally setting every edge/pattern review_status."""
    root = tmp_path / "guidelines"
    shutil.copytree(GUIDELINES, root)
    base = root / PAIR
    if review_status or edit:
        crosswalk = yaml.safe_load((base / "crosswalk.yaml").read_text(encoding="utf-8"))
        patterns = yaml.safe_load((base / "stale_patterns.yaml").read_text(encoding="utf-8"))
        if review_status:
            for entry in crosswalk["edges"] + patterns["patterns"]:
                entry["review_status"] = review_status
        if edit:
            edit(crosswalk, patterns)
        (base / "crosswalk.yaml").write_text(yaml.safe_dump(crosswalk), encoding="utf-8")
        (base / "stale_patterns.yaml").write_text(yaml.safe_dump(patterns), encoding="utf-8")
    return root

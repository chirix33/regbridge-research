"""Offline fixture responder for harness validation (``--model fixture``).

It returns schema-valid, deterministic decisions derived only from the prompt text (never from
gold). Results produced with it validate the harness only and are never model performance;
manifests mark them ``reportable: false``.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.rg_eval.llm import ChatResponse, ToolCall, Usage, estimate_tokens

_IDS_LINE = re.compile(r"REQUESTED ITEM IDS: (.+)")
_SINGLE = re.compile(r'Return exactly one entry, with item_id "([^"]+)"')
_AGENT_IDS = re.compile(r"Requested item IDs \(every .*?\):\n(.+)", re.DOTALL)
_SID = re.compile(r"^\[([^\]\s]+)\]", re.MULTILINE)


def _row(item_id: str, sid: str | None) -> dict[str, Any]:
    return {
        "item_id": item_id,
        "decision": "HUMAN_EXPERT_REVIEW",
        "evidence_sids": [sid] if sid else [],
        "rationale": "fixture response (harness validation only)",
        "repair": "escalate",
        "confidence": 0.5,
        "abstain": True,
        "abstain_reason": "fixture model",
    }


def heuristic_responder(
    messages: list[dict[str, Any]],
    json_schema: dict[str, Any] | None,
    tools: list[dict[str, Any]] | None,
) -> ChatResponse | dict[str, Any]:
    prompt = str(messages[-1].get("content") or "") if messages else ""
    first_user = next((str(m.get("content")) for m in messages if m.get("role") == "user"), "")
    sids = _SID.findall(prompt)
    first_sid = sids[0] if sids else None
    if tools:
        match = _AGENT_IDS.search(first_user)
        ids = [i.strip() for i in match.group(1).split("\n")[0].split(",")] if match else []
        args = json.dumps({"decisions": [_row(i, None) for i in ids if i]})
        return ChatResponse(
            content=None,
            tool_calls=[ToolCall(id="call_0", name="submit_decisions", arguments=args)],
            usage=Usage(1, estimate_tokens(first_user), estimate_tokens(args), 0.0),
            finish_reason="tool_calls",
        )
    single = _SINGLE.search(prompt)
    if single:
        return {"decisions": [_row(single.group(1), first_sid)]}
    match = _IDS_LINE.search(prompt)
    ids = [i.strip() for i in match.group(1).split(",")] if match else []
    return {"decisions": [_row(i, first_sid) for i in ids if i]}

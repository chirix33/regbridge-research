# ruff: noqa: E501 - tool descriptions are kept verbatim
"""B-Agent: function-calling agent with document/checklist tools and step and token caps."""

from __future__ import annotations

import json
from typing import Any

from app.rg_eval import prompts as P
from app.rg_eval.data import Document, GuidelinePair
from app.rg_eval.llm import ChatModel, ModelTransportError, Usage
from app.rg_eval.retrieval import BM25
from app.rg_eval.systems.base import (
    ItemIssue,
    RunLog,
    SystemConfig,
    SystemOutput,
    convert_model_items,
    make_result,
)

DECISION_ROW_SCHEMA = P.DECISION_OUTPUT_JSON_SCHEMA["properties"]["decisions"]

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_document",
            "description": "Keyword search over the legacy document's sentences. Returns the best-matching sentences with their IDs and sections.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "k": {"type": "integer", "minimum": 1, "maximum": 20},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_section",
            "description": "Read the sentences of one document section (paginated, 60 sentences per page).",
            "parameters": {
                "type": "object",
                "properties": {
                    "section": {"type": "string"},
                    "offset": {"type": "integer", "minimum": 0},
                },
                "required": ["section"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_item_text",
            "description": "Get checklist item text. version is 'old' or 'new'. With item_id, returns that item; without, returns the whole checklist of that version.",
            "parameters": {
                "type": "object",
                "properties": {
                    "version": {"type": "string", "enum": ["old", "new"]},
                    "item_id": {"type": "string"},
                },
                "required": ["version"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_decisions",
            "description": "Submit the final decisions, one per requested item ID. Ends the task.",
            "parameters": {
                "type": "object",
                "properties": {"decisions": DECISION_ROW_SCHEMA},
                "required": ["decisions"],
            },
        },
    },
]

PAGE = 60


class AgentTools:
    def __init__(self, doc: Document, pair: GuidelinePair) -> None:
        self.doc = doc
        self.pair = pair
        self.bm25 = BM25([s.text for s in doc.sentences])
        self.seen_sids: set[str] = set()

    def _render(self, indices: list[int]) -> str:
        lines = []
        for i in indices:
            s = self.doc.sentences[i]
            self.seen_sids.add(s.sid)
            lines.append(f"[{s.sid}] ({s.section}) {s.text}")
        return "\n".join(lines) or "(no results)"

    def call(self, name: str, args: dict[str, Any]) -> str:
        if name == "search_document":
            k = max(1, min(int(args.get("k", 8)), 20))
            scores = self.bm25.scores(str(args.get("query", "")))
            ranked = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
            return self._render([i for i in ranked[:k] if scores[i] > 0])
        if name == "read_section":
            section = str(args.get("section", "")).strip().lower()
            offset = max(0, int(args.get("offset", 0)))
            idx = [
                i for i, s in enumerate(self.doc.sentences) if s.section.strip().lower() == section
            ]
            if not idx:
                return f"(no such section; sections are: {', '.join(self.doc.sections())})"
            page = idx[offset : offset + PAGE]
            more = (
                f"\n(more: call again with offset={offset + PAGE})"
                if len(idx) > offset + PAGE
                else ""
            )
            return self._render(page) + more
        if name == "get_item_text":
            items = self.pair.items_old if args.get("version") == "old" else self.pair.items_new
            item_id = args.get("item_id")
            if item_id:
                match = [i for i in items if i.id == item_id or i.number == item_id]
                return P.render_items(match) if match else "(no such item)"
            return P.render_items(items)
        return f"(unknown tool {name})"


class AgentBaseline:
    def __init__(self, config: SystemConfig, model: ChatModel) -> None:
        self.config = config
        self.model = model
        self.max_steps = int(config.extra.get("max_steps", 20))
        self.max_total_input_tokens = int(config.extra.get("max_total_input_tokens", 400_000))

    async def run(self, doc: Document, pair: GuidelinePair) -> SystemOutput:
        log = RunLog(doc_id=doc.doc_id, system_id=self.config.system_id)
        usage = Usage()
        tools = AgentTools(doc, pair)
        item_ids = P.requested_item_ids(pair)
        change_context = "\n\n".join(
            part
            for part in (
                P.render_change_text(pair),
                P.render_alignment(pair, self.config.alignment_mode),
            )
            if part
        )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": P.AGENT_SYSTEM},
            {
                "role": "user",
                "content": P.AGENT_TASK.format(
                    new_version=pair.new_version,
                    old_version=pair.old_version,
                    doc_type=doc.doc_type,
                    sections=", ".join(doc.sections()),
                    item_ids=", ".join(item_ids),
                    change_context=change_context,
                    decision_guide=P.DECISION_GUIDE,
                ),
            },
        ]
        submitted: Any = None
        output_cap = self.config.max_output_tokens or self.model.profile.max_output_tokens
        for step in range(self.max_steps + 1):
            final = step == self.max_steps or usage.input_tokens >= self.max_total_input_tokens
            if final:
                messages.append(
                    {
                        "role": "user",
                        "content": "Tool budget exhausted. Call submit_decisions now.",
                    }
                )
            log.attempts += 1
            try:
                response = await self.model.chat(
                    messages,
                    tools=[TOOLS[-1]] if final else TOOLS,
                    max_output_tokens=output_cap,
                )
            except ModelTransportError as error:
                log.failures.append(f"transport: {error}")
                break
            usage.add(response.usage)
            if not response.tool_calls:
                messages.append({"role": "assistant", "content": response.content or ""})
                log.trace.append({"step": step, "text_only": True})
                if final:
                    break
                messages.append(
                    {"role": "user", "content": "Use the tools, then call submit_decisions."}
                )
                continue
            assistant: dict[str, Any] = {
                "role": "assistant",
                "content": response.content,
                "tool_calls": [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {"name": c.name, "arguments": c.arguments},
                    }
                    for c in response.tool_calls
                ],
            }
            if response.provider_items is not None:
                assistant["_provider_items"] = response.provider_items
            messages.append(assistant)
            for call in response.tool_calls:
                try:
                    args = json.loads(call.arguments or "{}")
                    if not isinstance(args, dict):
                        raise ValueError("arguments not an object")
                except ValueError:
                    log.invalid_responses += 1
                    result = "(invalid JSON arguments)"
                    args = {}
                else:
                    if call.name == "submit_decisions":
                        submitted = args.get("decisions")
                        result = "submitted"
                    else:
                        result = tools.call(call.name, args)
                log.trace.append(
                    {
                        "step": step,
                        "tool": call.name,
                        "args": args if call.name != "submit_decisions" else "<decisions>",
                    }
                )
                messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
            if submitted is not None or final:
                break
        decisions: list[Any] = []
        if submitted is None:
            log.failures.append("agent did not submit decisions within the step budget")
            log.issues.extend(ItemIssue(i, "missing", "no submission") for i in item_ids)
        else:
            parsed = convert_model_items(
                submitted,
                doc=doc,
                pair=pair,
                expected_ids=item_ids,
                supplied_sids=tools.seen_sids,
                trace_step="b-agent.submit",
            )
            decisions = parsed.decisions
            log.issues.extend(parsed.issues)
        return SystemOutput(
            make_result(
                system_id=self.config.system_id,
                doc=doc,
                pair=pair,
                decisions=decisions,
                usage=usage,
                config_digest=self.config.digest(),
                status="completed" if decisions else "failed",
            ),
            log,
        )

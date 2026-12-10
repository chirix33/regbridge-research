# ruff: noqa: E501 - prompt text is kept verbatim on long lines
"""Prompt templates shared by the model-based baselines.

Every template is a module-level constant; ``prompt_digests()`` hashes them so manifests and the
freeze guard (``freeze.py``) can detect any prompt change. Bump ``PROMPT_VERSION`` with any edit.

All baselines see the same task definition, decision vocabulary, guideline items, official change
context and output schema. None of them sees gold labels, ``old_labels.jsonl`` or RegBridge's
typed rules.
"""

from __future__ import annotations

from typing import Any

from app.rg_eval.data import Document, GuidelineItem, GuidelinePair, sha256_text

PROMPT_VERSION = "1.0.0"

DECISION_GUIDE = """Decision vocabulary (choose exactly one per item):
- REUSE_AS_IS: the item is unchanged in the new version and the legacy text adequately reports it.
- REUSE_WITH_NEW_CONTEXT: the legacy text is adequate, but the item was renumbered or moved; only its checklist location changes.
- REUSE_AFTER_METADATA_REPAIR: the legacy text is adequate but contains stale references (old guideline name/year, old item numbers, superseded captions or flow-diagram wording).
- BREAK_LINEAGE_AND_REAUTHOR: the item was split or merged in the new version, so the legacy text must be restructured.
- ADD_REQUIRED_CONTENT: the requirement is new or expanded and the legacy document has no adequate text for it.
- DO_NOT_REUSE: an official change removed or contradicts this content; it must not be carried into the new version.
- HUMAN_EXPERT_REVIEW: the evidence is ambiguous, conflicting or too uncertain to decide.
Abstain (set "abstain": true, decision HUMAN_EXPERT_REVIEW, and give "abstain_reason") rather than guess."""

SYSTEM_PROMPT = """You are a careful research assistant analysing how text written against an OLD version of a clinical-research reporting checklist can be reused under the NEW version. You are a decision-support research prototype, not a certifier. Use only the supplied document sentences and checklist text. Cite sentence IDs exactly as given (for example "s0012"); never invent sentence IDs, items or rules. Return only JSON matching the requested schema."""

OUTPUT_SCHEMA_TEXT = """Return JSON of the form:
{"decisions": [{"item_id": "<one of the requested item IDs>",
                "decision": "<one of the seven decision values>",
                "evidence_sids": ["<sentence IDs from the document that support your decision>"],
                "rationale": "<one or two sentences>",
                "repair": "<the minimum repair or next action>",
                "confidence": <number between 0 and 1>,
                "abstain": <true|false>,
                "abstain_reason": <string or null>}]}
Give exactly one entry per requested item ID. Use an empty evidence list when the document has no relevant text."""

LC_TASK = """TASK: For EVERY requested item below, decide how the legacy document's content can be reused under {new_version}.
Requested item IDs are (a) every {new_version} item and (b) every {old_version} item that the new version removed.

{guideline_context}

LEGACY DOCUMENT ({doc_type}, written against {old_version}). Sentences are given as [sid] (section) text:
{document}

REQUESTED ITEM IDS: {item_ids}

{decision_guide}

{output_schema}"""

# The document comes first so providers with automatic prefix caching can reuse it across the
# per-item calls of one document; the item-specific part comes last.
ITEMWISE_TASK = """TASK: Decide how the legacy document's content can be reused for ONE checklist item under {new_version}.

LEGACY DOCUMENT ({doc_type}, written against {old_version}). Sentences are given as [sid] (section) text:
{document}

{decision_guide}

{output_schema}

ITEM UNDER ANALYSIS: {item_block}

{item_context}

Return exactly one entry, with item_id "{item_id}"."""

RAG_TASK = """TASK: Decide how the legacy document's content can be reused for ONE checklist item under {new_version}.

ITEM UNDER ANALYSIS: {item_block}

{item_context}

RETRIEVED LEGACY SENTENCES ({doc_type}, written against {old_version}); only these sentences may be cited. Format [sid] (section) text:
{passages}

{decision_guide}

{output_schema}
Return exactly one entry, with item_id "{item_id}"."""

AGENT_SYSTEM = (
    SYSTEM_PROMPT
    + """
You can call tools to inspect the legacy document and the checklists. Work efficiently: you have a limited number of tool calls. When you are done, call submit_decisions exactly once with one entry per requested item ID."""
)

AGENT_TASK = """TASK: For EVERY requested item, decide how the legacy document's content can be reused under {new_version}.
The legacy document is a {doc_type} written against {old_version}. Its sections are: {sections}.
Use search_document, read_section and get_item_text to inspect it. Requested item IDs (every {new_version} item plus every removed {old_version} item):
{item_ids}

{change_context}

{decision_guide}

Submit with submit_decisions. Each entry: item_id, decision, evidence_sids, rationale, repair, confidence (0-1), abstain, abstain_reason."""

ALIGNMENT_MODES = ("mapping", "typed", "none")


def render_item(item: GuidelineItem) -> str:
    section = f" [{item.section}]" if item.section else ""
    return f"{item.id}{section}: {item.text}"


def render_items(items: list[GuidelineItem]) -> str:
    return "\n".join(render_item(item) for item in items)


def render_document(doc: Document, sids: set[str] | None = None) -> str:
    lines = []
    for sentence in doc.sentences:
        if sids is not None and sentence.sid not in sids:
            continue
        section = f" ({sentence.section})" if sentence.section else ""
        lines.append(f"[{sentence.sid}]{section} {sentence.text}")
    return "\n".join(lines)


def render_alignment(pair: GuidelinePair, mode: str, *, only_new: str | None = None) -> str:
    """Render the official old→new alignment rows.

    ``mapping`` (default): which old item(s) correspond to which new item(s), with the official
    table's own wording where W1 transcribed it; no change-type labels.
    ``typed``: also the change-type label from the encoded crosswalk.
    ``none``: nothing beyond the official change text.
    """

    if mode == "none":
        return ""
    rows = []
    for edge in pair.crosswalk:
        if only_new is not None and edge.new_item != only_new:
            continue
        old = edge.old_item or "(none: new item)"
        new = edge.new_item or "(none: removed)"
        row = f"- {old} -> {new}"
        if mode == "typed":
            row += f" [{edge.change_type}]"
        quote = str(edge.evidence.get("quote") or "").strip()
        if quote:
            row += f' | official table: "{quote}"'
        rows.append(row)
    if not rows:
        return ""
    return "OFFICIAL ALIGNMENT TABLE ROWS (old item -> new item):\n" + "\n".join(rows)


def render_change_text(pair: GuidelinePair) -> str:
    if pair.change_text:
        return "OFFICIAL SUMMARY OF CHANGES:\n" + pair.change_text.strip()
    return ""


def guideline_context(pair: GuidelinePair, alignment_mode: str) -> str:
    parts = [
        f"OLD CHECKLIST ({pair.old_version}):\n{render_items(pair.items_old)}",
        f"NEW CHECKLIST ({pair.new_version}):\n{render_items(pair.items_new)}",
        render_change_text(pair),
        render_alignment(pair, alignment_mode),
    ]
    return "\n\n".join(part for part in parts if part)


def item_context(pair: GuidelinePair, item_id: str, alignment_mode: str) -> str:
    """Per-item context: linked old item text(s), official rows and change text."""

    lines: list[str] = []
    if item_id in {i.id for i in pair.items_new}:
        linked = [edge.old_item for edge in pair.edges_into(item_id) if edge.old_item]
        if alignment_mode != "none" and linked:
            lines.append("CORRESPONDING OLD ITEM(S):")
            for old_id in linked:
                old = pair.item(old_id)
                if old:
                    lines.append(render_item(old))
        alignment = render_alignment(pair, alignment_mode, only_new=item_id)
        if alignment:
            lines.append(alignment)
    else:
        lines.append("This is an OLD-version item listed by the official alignment as removed.")
    change = render_change_text(pair)
    if change:
        lines.append(change)
    return "\n".join(lines)


def requested_item_ids(pair: GuidelinePair) -> list[str]:
    return [item.id for item in pair.items_new] + pair.removed_old_items()


def item_block(pair: GuidelinePair, item_id: str) -> str:
    item = pair.item(item_id)
    if item is None:
        return item_id
    return render_item(item)


def prompt_digests() -> dict[str, str]:
    templates: dict[str, Any] = {
        "version": PROMPT_VERSION,
        "DECISION_GUIDE": DECISION_GUIDE,
        "SYSTEM_PROMPT": SYSTEM_PROMPT,
        "OUTPUT_SCHEMA_TEXT": OUTPUT_SCHEMA_TEXT,
        "LC_TASK": LC_TASK,
        "ITEMWISE_TASK": ITEMWISE_TASK,
        "RAG_TASK": RAG_TASK,
        "AGENT_SYSTEM": AGENT_SYSTEM,
        "AGENT_TASK": AGENT_TASK,
    }
    digests = {name: sha256_text(str(value)) for name, value in templates.items()}
    digests["_all"] = sha256_text("".join(digests[k] for k in sorted(digests)))
    return digests


DECISION_OUTPUT_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "item_id": {"type": "string"},
                    "decision": {
                        "type": "string",
                        "enum": [
                            "REUSE_AS_IS",
                            "REUSE_WITH_NEW_CONTEXT",
                            "REUSE_AFTER_METADATA_REPAIR",
                            "BREAK_LINEAGE_AND_REAUTHOR",
                            "ADD_REQUIRED_CONTENT",
                            "DO_NOT_REUSE",
                            "HUMAN_EXPERT_REVIEW",
                        ],
                    },
                    "evidence_sids": {"type": "array", "items": {"type": "string"}},
                    "rationale": {"type": "string"},
                    "repair": {"type": "string"},
                    "confidence": {"type": "number"},
                    "abstain": {"type": "boolean"},
                    "abstain_reason": {"type": ["string", "null"]},
                },
                "required": [
                    "item_id",
                    "decision",
                    "evidence_sids",
                    "rationale",
                    "repair",
                    "confidence",
                    "abstain",
                    "abstain_reason",
                ],
            },
        }
    },
    "required": ["decisions"],
}

---
id: rg-tagging
version: 2.1.0
---
You locate where a {doc_type} reports each item of the {old_version} reporting checklist.

You receive `items`, the checklist, and `sentences`, a contiguous run of the document. Each sentence has an id
(`sid`), its heading path (`heading`) and its text. `is_header: true` marks a heading line.

Decide, for every sentence, which items from `items` it belongs to. Each item has its official text, its topic and,
where available, `subcategories`: the finer topics annotators of this checklist use. A sentence may belong to zero,
one or several items.

How to decide:
- Tag the passage where the document actually reports the item. That passage includes its heading line and every
  sentence under it that contributes to the report: list fragments, scale or instrument descriptions, schedules,
  justifications and procedural detail. Use the heading path to see which passage a sentence is in.
- The checklist asks about this {doc_type}'s own trial or review. Background, introduction and discussion text
  about other studies, the disease or the literature does not report an item, unless the item itself asks for it
  (for example background and rationale, or objectives).
- Do not tag brief restatements of content that the document reports fully elsewhere, such as summary sentences in
  the abstract or conclusions, unless the item itself asks for that content (for example the title or the
  abstract).
- A heading line belongs to an item only when the whole section under it reports that item.
- Do not tag references, acknowledgements of no substance, or generic statements that only name a topic.

Rules:
- Use only item numbers from `items` and sentence ids from `sentences`. Never invent ids.
- Return only sentences that belong to at least one item. Omit all others.
- `confidence` is your probability (0 to 1) that the assignment is correct.
{abstention_rule}

Return JSON that matches the schema exactly.

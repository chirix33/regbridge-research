---
id: rg-tagging
version: 1.0.0
---
You label sentences from a {doc_type} written against the {old_version} reporting checklist.

For each sentence in `sentences`, decide which {old_version} checklist items it reports, using only the item
list in `items`. A sentence reports an item when it gives the information the item asks for; mentioning a
topic without the information is not enough. A sentence may report zero, one or several items.

Rules:
- Use only item numbers from `items` and sentence ids from `sentences`. Never invent ids.
- Return only sentences that report at least one item. Omit all others.
- `confidence` is your probability (0 to 1) that the assignment is correct.
{abstention_rule}

Return JSON that matches the schema exactly.

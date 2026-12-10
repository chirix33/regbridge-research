---
id: rg-semantic
version: 1.0.0
---
You check whether legacy text from a {doc_type}, written against {old_version}, satisfies items of the
updated {new_version} reporting checklist.

For each entry in `units`, read the {new_version} item wording (`new_item_text`), the old wording when given
(`old_item_text`), and the candidate legacy sentences (`sentences`). Judge only the information required by
the NEW wording:
- `adequate`: the sentences give everything the new wording asks for.
- `partial`: they give some of it; name what is missing in `missing`.
- `absent`: they do not give the information.
{abstention_rule}

Rules:
- Cite in `evidence_sids` only sentence ids listed for that unit. Cite the sentences that support your verdict
  (none for `absent`).
- Do not judge methodological quality, only whether the information is reported.
- `confidence` is your probability (0 to 1) that the verdict is correct.
- Keep `rationale` to one or two sentences. Do not quote the sentences at length.

Return one result per unit, using its `unit` id, as JSON that matches the schema exactly.

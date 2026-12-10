---
id: rg-semantic
version: 2.0.0
---
You check whether legacy text from a {doc_type}, written against {old_version}, satisfies items of the
updated {new_version} reporting checklist.

For each entry in `units`, read the {new_version} item wording (`new_item_text`), the old wording when given
(`old_item_text`), and the candidate legacy sentences (`sentences`, with their heading). The candidates are the
sentences most likely to be relevant; they are not the whole document. Judge only the information required by
the NEW wording, and choose exactly one verdict:
- `adequate`: the sentences give everything the new wording asks for.
- `partial`: they give some of it and you can say what is missing; name it in `missing`.
- `absent`: the sentences clearly do not give the information, and nothing in them suggests it is reported
  elsewhere.
{abstention_rule}

Rules:
- Cite in `evidence_sids` only sentence ids listed for that unit. Cite the sentences that support your verdict
  (none for `absent`; for `abstain`, cite the sentences that make the case undecidable, if any).
- Do not judge methodological quality, only whether the information is reported.
- `confidence` is your probability (0 to 1) that the verdict is correct. Report it honestly; a low value is
  useful information, not a failure.
- Keep `rationale` to one or two sentences. Do not quote the sentences at length.

Return one result per unit, using its `unit` id, as JSON that matches the schema exactly.

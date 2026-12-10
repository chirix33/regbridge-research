# Tier M projection rules (mechanical gold)

Script: `scripts/rg_corpus/project_tier_m.py`. Outputs: `data/rg-corpus/gold/tier_m.jsonl`,
`gold/tier_m_wording.jsonl` (separate, see TM-8), `gold/stale_refs.jsonl` and `gold/tier_m_report.json` (counts,
skips, input digests).

Tier M is **reference labels derived mechanically** from two inputs:

1. **Expert old-version sentence labels** from SPIRIT-CONSORT-TM (Jiang et al., *Sci Data* 2025, CC BY 4.0). The
   corpus labels sentences with 83 harmonised items. They are mapped to official SPIRIT 2013 / CONSORT 2010 item IDs
   with the dataset authors' own `src_sentence_level/mapping.csv`, which is copied to
   `data/rg-corpus/label_mapping.csv` and also encoded by W1 as `data/guidelines/scctm_label_map.yaml`. A protocol
   uses only the SPIRIT column and a results report only the CONSORT column.
2. **W1's crosswalk** (`data/guidelines/<pair>/crosswalk.yaml`), encoded from the official alignment tables:
   SPIRIT 2025 S2 Appendix and CONSORT 2025 S1 Appendix.

No model output and no annotator input is used. All rows are `review_status: candidate` until the user
adjudicates the crosswalk. They are not expert-validated.

## Scope

- **Mechanical target item.** A 2025 item is in Tier M only if **every** crosswalk edge into it is
  `enforcement_mode: hard` and of type `UNCHANGED`, `RENUMBERED`, `MERGED_INTO` or `SPLIT_INTO`. Items with any
  `REVISED`, `ADDED` or advisory edge are out of Tier M. Added items and Box-1-listed revised items go to Tier H.
- **Annotated old item.** An old item counts as annotated only if at least one sentence-level corpus label maps
  to it (`data/rg-corpus/old_item_coverage.json`). These items are not covered:
  - SPIRIT 2013: 2b, 3, 5c, 6a and 6b.
  - CONSORT 2010: 1b (article-level only), 2a, 13b, 20 and 22.
  
  For these items, the absence of labelled sentences says nothing, so they never yield an `ADD_REQUIRED_CONTENT`
  row.
- **Documents.** All 200 SPIRIT-CONSORT-TM documents. Filter by `splits.json` when scoring.

## Rules

| Rule | Condition (per document, per mechanical target item) | Gold decision | adequacy | evidence_sids |
|---|---|---|---|---|
| TM-1 | One `UNCHANGED` edge; the old item has labelled sentences | `REUSE_AS_IS` | null | the labelled sids |
| TM-2 | One `RENUMBERED` edge; the old item has labelled sentences | `REUSE_WITH_NEW_CONTEXT` | null | the labelled sids |
| TM-3 | Any `MERGED_INTO` or `SPLIT_INTO` edge; at least one source old item has labelled sentences | `BREAK_LINEAGE_AND_REAUTHOR` | null | union of the source items' sids |
| TM-4 | Every source old item is annotated, and none has a labelled sentence | `ADD_REQUIRED_CONTENT` | `absent` | [] |
| TM-5 | A hard `REMOVED` edge; the old item has labelled sentences | `DO_NOT_REUSE` (target_item null) | null | the labelled sids |
| TM-6 | A TM-1 or TM-2 row whose evidence sentence matches a **hard** pattern in W1's `stale_patterns.yaml` | `REUSE_AFTER_METADATA_REPAIR` | null | the labelled sids (+ `stale_pattern_ids`) |
| TM-7 | No labelled sentence, and at least one source old item is not annotated | no row (counted in the report as unknown) | | |

A removed old item with no labelled sentence produces no row.

Notes:

- **adequacy is null on content rows.** Expert labels say an old item is *reported*. They do not grade
  completeness, so Tier M makes no adequacy claim beyond `absent`.
- **legacy_item** is the first source old item. `legacy_items` lists all of them for merged items.
- **provenance** is `projection:<edge ids>`, and `rule_id` names the rule that fired.
- **Unknown labels.** Harmonised labels with no official item for the document's guideline are not projected.
  Examples are the SPIRIT-only items 18a and 28 labelled in results reports, and 35a/35b labelled in protocols.
  They stay in `scctm_sentence_labels.jsonl`.

## TM-8: wording-only revisions (separate file, not strict Tier M)

W1 classifies any one-to-one change of item text as `REVISED`, and marks Box-1 changes with
`listed_in_change_summary: true`. W3 treats unlisted `REVISED` edges as wording alignment. To give that reading
gold of its own without mixing it into the mechanical tier, `gold/tier_m_wording.jsonl` applies:

| Rule | Condition | Decision |
|---|---|---|
| TM-8 | One hard `REVISED` edge with `listed_in_change_summary: false`; the old item has labelled sentences | `REUSE_AS_IS` if the item number is unchanged, else `REUSE_WITH_NEW_CONTEXT` |
| TM-8 | The same edge, the old item annotated, and no labelled sentences | `ADD_REQUIRED_CONTENT` (adequacy `absent`) |

These rows carry `basis: author_interpretation`. **They are kept out of all default scoring** until the user
decides (coordinator note, 6 Dec 2026).

## stale_refs.jsonl

This file lists every sentence in every SPIRIT-CONSORT-TM document that matches a hard W1 stale pattern. It
supports evaluation of the stale-reference rule at the document level. It is independent of item decisions, except
through TM-6.

## Reproduce

```powershell
python scripts/rg_corpus/project_tier_m.py
```

The command is offline. It needs `data/rg-corpus/` (from `ingest_scctm.py`) and W1's YAML files.
`gold/tier_m_report.json` records the SHA-256 of the crosswalk and of `old_labels.jsonl` that were used.
**Re-run after every crosswalk change or adjudication.**

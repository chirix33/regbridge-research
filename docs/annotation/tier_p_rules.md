# Tier P rules (PRISMA 2009 → 2020)

Scripts: `scripts/rg_corpus/ingest_prisma_ai.py` (texts, judgements and era filter) and
`scripts/rg_corpus/convert_tier_p.py` (gold). Outputs: `data/rg-corpus/prisma_era.json`,
`prisma_ai_judgements.jsonl`, `gold/tier_p.jsonl` and `gold/tier_p_report.json`.

## Source

PRISMA-AI (Kataoka et al., arXiv:2511.16707). Its Zenodo record (10.5281/zenodo.17547700) is CC BY-SA 4.0, but
its files were access-restricted on 6 Dec 2026. We therefore use the public companion repository
`youkiti/PRISMA-AI-Share`, pinned at commit `ba62ca8e`, file `results/license_filter/enriched/*.json`. Each entry
holds:
- the review's metadata, including its article Creative Commons licence;
- PRISMA-AI's "Usage of PRISMA 2009" field (Tsuge cohort only);
- the human **PRISMA 2020** Yes/No judgement per item, as two-rater consensus codings from Suda et al. 2025 and
  Tsuge et al. 2025.

We keep only CC-licensed entries: 40 Suda, 68 Tsuge "PRISMA2020" and 36 Tsuge "others", 144 in total. The
first two groups make up the 108-review release. The 36 "others" are also CC-licensed and human-coded, and are
kept and labelled `subset: others`.

**User decision, 6 Dec 2026: Tier P includes all 41 PRISMA 2009-era reviews.** Of these, 18 come from the Zenodo
release and 23 are "others" from the share repository only. Every review, judgement and gold row records
`prisma_ai_release` (`zenodo-17547700` or `prisma-ai-share-others`). Review records and documents also carry:
- `label_file`: the pinned path to the source file;
- `label_source_license`: CC BY-SA 4.0 for the Zenodo subset, MIT for the share repository;
- `label_origin`: the source coding study.

Derived labels are released under CC BY-SA 4.0. Report Tier P metrics for both subsets as well as overall. Full texts come from Europe PMC (PMC open-access copies) and are pinned by
SHA-256 in `_cache/fetch_manifest.json`.

Labels derived from PRISMA-AI are **CC BY-SA 4.0**. Every gold row carries `license: CC-BY-SA-4.0`.

**Article text licences vary.** They include cc-by, cc-by-sa, cc-by-nc and cc-by-nc-nd.
`documents/prisma-*.json` records the licence and sets `redistributable_text: true` only for cc-by and cc-by-sa.
**Before any public release, the user decides whether NC or ND texts may be shipped**, or only their IDs plus the
fetch script.

## PRISMA 2009-era filter (era = "2009")

Each review is classified by the first rule that applies:

| Order | Evidence | Era |
|---|---|---|
| 1 | No full text: first published before 2021 → 2009; otherwise unclear | 2009 / unclear |
| 2 | Cites the PRISMA 2020 statement, or the text mentions "PRISMA 2020" | 2020 |
| 3 | Cites the PRISMA 2009 statement, or the text mentions "PRISMA 2009" | 2009 |
| 4 | Cites neither, and was first published before 1 Jan 2021 (PRISMA 2020 appeared in March 2021) | 2009 |
| 5 | Cites neither; PRISMA-AI "Usage of PRISMA 2009" = Yes | 2009 |
| 6 | Otherwise | unclear |

Citations are detected in the JATS reference list by statement title phrases. Mentions are detected in the body
text by the regexes `PRISMA[\s-]*2020` and `PRISMA[\s-]*2009`. **Tier P = era "2009" with full text.** If fewer than
20 reviews qualify, the sprint plan's cut-list rule (§6) makes PRISMA a qualitative case with no metrics table.

## Conversion to gold rows

Scope: Tier P reviews, and the main-body PRISMA 2020 items in W1's `items_new.yaml`. Two parts are out of scope:
- PRISMA 2020 for Abstracts, whose judgements are kept in `prisma_ai_judgements.jsonl`;
- main item 2, which PRISMA-AI does not judge.

| Rule | Judgement and crosswalk | Decision | adequacy |
|---|---|---|---|
| TP-1 | No | `ADD_REQUIRED_CONTENT` | `absent` (No also covers partial reporting) |
| TP-2 | Yes; the 2020 item is `ADDED` | `REUSE_WITH_NEW_CONTEXT` | `adequate` |
| TP-3 | Yes; one `UNCHANGED`, `RENUMBERED` or `REVISED` edge | `REUSE_AS_IS` if the item number is unchanged, else `REUSE_WITH_NEW_CONTEXT` | `adequate` |
| TP-4 | Yes; any `MERGED_INTO` or `SPLIT_INTO` edge | `BREAK_LINEAGE_AND_REAUTHOR` | `adequate` |
| TP-5 | Any edge is advisory | as above, with `edge_basis: advisory` | |

**Primary Tier P target.** Use `content_present` (Yes/No). It is what the human coders actually judged. The
7-class decision is derived through the crosswalk and is secondary. Tier P rows have **no evidence sids**, because
PRISMA-AI codes at item level only. The judgements are PRISMA 2020 adherence codings. They are not judgements about
reuse.

## Reproduce

```powershell
python scripts/rg_corpus/fetch_sources.py
```

Run this once. It is the only step that uses the network.

```powershell
python scripts/rg_corpus/ingest_prisma_ai.py
```

```powershell
python scripts/rg_corpus/make_splits.py
```

```powershell
python scripts/rg_corpus/convert_tier_p.py
```

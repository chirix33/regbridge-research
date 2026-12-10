# data/rg-corpus: corpus and gold labels for the reporting-guideline pivot (W2)

Owned by W2. Built by `scripts/rg_corpus/*.py`. The schemas follow `docs/pivot/06-interface-contracts.md` §2.
Everything here is `review_status: candidate`, and nothing is expert-validated. The SPIRIT-CONSORT-TM labels
were made by the corpus authors' annotators. Tier H labels come from trained annotators.

## Contents

| Path | What | Licence | May be used at inference? |
|---|---|---|---|
| `documents/scctm-prot-NNNN.json` | 100 trial protocols, pair `spirit-2013-2025` (NNNN = SPIRIT-CONSORT-TM PairID) | text: PMC OA article licence (recorded); dataset CC BY 4.0 | yes (text only) |
| `documents/scctm-res-NNNN.json` | 100 results reports, pair `consort-2010-2025`; `source.paired_doc_id` links each to its protocol | as above | yes (text only) |
| `documents/prisma-*.json` | PRISMA-AI reviews with PMC OA full text, pair `prisma-2009-2020`; `source.prisma_era` and `source.redistributable_text` | article licence varies (cc-by … cc-by-nc-nd) | yes (text only) |
| `old_labels.jsonl` | sentence → official SPIRIT 2013 / CONSORT 2010 item (+ `source_labels`) | CC BY 4.0 | **no**: gold construction and tagging evaluation only |
| `scctm_sentence_labels.jsonl` | lossless raw harmonised labels per sentence (incl. labels with no item in the doc's guideline) | CC BY 4.0 | **no** |
| `old_article_labels.jsonl` | article-level reported 0/1 per official old item | CC BY 4.0 | **no** |
| `label_mapping.csv` | 83 harmonised labels → SPIRIT 2013 / CONSORT 2010 IDs (dataset authors' `mapping.csv`) | MIT / CC BY 4.0 | yes (it is a schema, not labels) |
| `old_item_coverage.json` | which official old items the annotation scheme covers | — | — |
| `prisma_ai_judgements.jsonl` | human PRISMA 2020 Yes/No per item (main + abstract checklists) | **CC BY-SA 4.0** | **no** |
| `prisma_era.json` | per-review PRISMA 2009-era evidence, classification, and summary | CC BY-SA 4.0 (derived) | no |
| `splits.json` | dev / heldout / tier_h (24) / tier_h_double (12) / tier_p (41) (+ meta with change log and content digest) | — | — |
| `text_stubs/<doc_id>.json` | text-free stand-ins for documents whose licence forbids redistribution: IDs, sections, offsets, per-sentence SHA-256 | — | — |
| `licences.csv` | per-document licence table (same as the table at the end of this file) | — | — |
| `gold/tier_m.jsonl` | Tier M mechanical gold (`docs/annotation/tier_m_rules.md`) | CC BY 4.0 (derived) | **no** |
| `gold/tier_m_wording.jsonl` | TM-8 wording-only revisions; author interpretation. **Excluded from all default scoring** until the user decides | CC BY 4.0 (derived) | **no** |
| `gold/stale_refs.jsonl` | sentences matching hard stale patterns | — | **no** |
| `gold/tier_h.jsonl` | Tier H from returned packets (`import_packets.py`). **Late addition:** the 36 forms arrived 2026-12-10 04:19Z, after the noon 9 Dec gold freeze (18:00Z); nothing frozen was changed. Provenance, form digests and agreement in `gold/tier_h_report.json`; disagreements left out until adjudicated (`annotation/adjudication_queue.csv`) | — | **no** |
| `gold/tier_p.jsonl` | Tier P (`docs/annotation/tier_p_rules.md`) | **CC BY-SA 4.0** | **no** |
| `annotation/` | Tier H item specs, assignment plan, packets, rating packets | — | — |
| `_cache/` | raw downloads (git-ignored, except `fetch_manifest.json` with digests) | as upstream | — |

**Licence rules.** AGENTS.md §3 and the user's decision of 6 Dec 2026 apply:
- CONSORT-TM is not used anywhere.
- Labels derived from PRISMA-AI are released under CC BY-SA 4.0. The Tsuge "others" subset comes from the
  PRISMA-AI-Share repository, which is MIT-licensed. It is outside the Zenodo release, and each review records
  `prisma_ai_release`.
- **Full text is in git only for documents with `source.redistributable_text: true`:**
  - SPIRIT-CONSORT-TM: an article licence of CC BY or CC0.
  - PRISMA: both licence sources say CC BY or CC BY-SA.
- Every other document is git-ignored. It ships as `text_stubs/<doc_id>.json` (PMCID, sentence IDs, offsets and
  hashes) and is rebuilt locally with `python scripts/rg_corpus/release_texts.py rebuild`. That command fetches
  from the original public sources, re-ingests, and verifies every sentence hash.
- Tier H packets of those documents are git-ignored too. Rating packets and the rating key are never committed.
- **Demo showcase documents must be CC BY.** Use only rows marked `cc by` in the table below.

  CC BY dev-split candidates:
  - protocols: `scctm-prot-0001`, `-0002`, `-0003`, `-0020`, `-0069`, `-0075`;
  - results reports: `scctm-res-0002`, `-0003`, `-0020`, `-0036`, `-0065`, `-0069`, `-0075`.

  Check `licences.csv` for a PRISMA showcase, and use only a review that is `cc-by` in both sources.

## Rebuild

All steps after `fetch_sources.py` run offline. The commands use the backend venv, plus `openpyxl` for packets.

```powershell
python scripts/rg_corpus/fetch_sources.py
```

This is the only step that uses the network. It fills `_cache/`.

```powershell
python scripts/rg_corpus/ingest_scctm.py
```

```powershell
python scripts/rg_corpus/ingest_prisma_ai.py
```

```powershell
python scripts/rg_corpus/make_splits.py
```

`make_splits.py` refuses to change existing splits without `--force`.

```powershell
python scripts/rg_corpus/release_texts.py stub
```

Run this after any ingest. It writes the stubs, the `.gitignore` files and the licence table. On a fresh clone,
run `release_texts.py rebuild` instead of the three commands above it.

```powershell
python scripts/rg_corpus/project_tier_m.py
```

```powershell
python scripts/rg_corpus/convert_tier_p.py
```

```powershell
python scripts/rg_corpus/tier_h_items.py
```

```powershell
python scripts/rg_corpus/build_packets.py
```

```powershell
python scripts/rg_corpus/import_packets.py
```

Run `import_packets.py` after the annotators return their packets to `annotation/returned/`.

```powershell
python scripts/rg_corpus/build_rating_packet.py --template
```

Once W4 has outputs, build the real rating packets:

```powershell
python scripts/rg_corpus/build_rating_packet.py --pred-a <run>/predictions.jsonl --name-a regbridge --pred-b <run>/predictions.jsonl --name-b <baseline>
```

## Conventions

- Sentence IDs are `s` plus four digits.
  - SPIRIT-CONSORT-TM keeps the corpus's own `SentenceID`, which starts at `s0000` and includes section-header
    sentences (`is_header: true`) with their character offsets.
  - PRISMA reviews are split by `scripts/rg_corpus/sentences.py`, a deterministic rule-based splitter. The text
    covers the title, abstract, body paragraphs, figure and table captions, and back matter. Reference lists and
    table bodies are left out.
- Seed `20261206` (`common.SEED`).

## Per-document licence table

<!-- LICENCE-TABLE:START -->
_Generated by `release_texts.py stub`; also in `licences.csv`. 323 documents: 210 with full text in the repository, 113 as text-free stubs._

| doc_id | pair_id | split | pmcid | article_licence | full_text_in_repo | labels_licence | label_source |
|---|---|---|---|---|---|---|---|
| prisma-suda2025-10 | prisma-2009-2020 | prisma_excluded | PMC9712287 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-100 | prisma-2009-2020 | prisma_excluded | PMC7866961 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-102 | prisma-2009-2020 | prisma_excluded | PMC9054406 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-108 | prisma-2009-2020 | prisma_excluded | PMC9137214 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-109 | prisma-2009-2020 | heldout | PMC9013977 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-11 | prisma-2009-2020 | heldout | PMC10280979 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-121 | prisma-2009-2020 | prisma_excluded | PMC8612789 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-125 | prisma-2009-2020 | prisma_excluded | PMC8091999 | cc-by-sa (PRISMA-AI) / cc by-nc-sa (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-143 | prisma-2009-2020 | heldout | PMC8328162 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-151 | prisma-2009-2020 | dev | PMC7972398 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-16 | prisma-2009-2020 | prisma_excluded | PMC9867878 | cc-by-nc-nd (PRISMA-AI) / cc by-nc-nd (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-22 | prisma-2009-2020 | prisma_excluded | PMC10040118 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-24 | prisma-2009-2020 | prisma_excluded | PMC8474891 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-25 | prisma-2009-2020 | prisma_excluded | PMC10924018 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-29 | prisma-2009-2020 | heldout | PMC7992835 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-31 | prisma-2009-2020 | dev | PMC8042972 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-34 | prisma-2009-2020 | heldout | PMC7845034 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-4 | prisma-2009-2020 | heldout | PMC8785536 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-40 | prisma-2009-2020 | dev | PMC8419906 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-41 | prisma-2009-2020 | heldout | PMC10111768 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-42 | prisma-2009-2020 | heldout | PMC8358549 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-46 | prisma-2009-2020 | prisma_excluded | PMC9532312 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-47 | prisma-2009-2020 | heldout | PMC10061696 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-50 | prisma-2009-2020 | prisma_excluded | PMC10520166 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-51 | prisma-2009-2020 | prisma_excluded | PMC10520076 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-57 | prisma-2009-2020 | prisma_excluded | PMC10166294 | cc-by-sa (PRISMA-AI) / cc by-nc-sa (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-60 | prisma-2009-2020 | heldout | PMC10061899 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-61 | prisma-2009-2020 | heldout | PMC10012735 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-64 | prisma-2009-2020 | heldout | PMC9192420 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-7 | prisma-2009-2020 | prisma_excluded | PMC10284511 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-71 | prisma-2009-2020 | dev | PMC10229449 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-74 | prisma-2009-2020 | prisma_excluded | PMC9259292 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-77 | prisma-2009-2020 | prisma_excluded | PMC10389098 | cc-by-sa (PRISMA-AI) / cc by-nc-sa (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-85 | prisma-2009-2020 | prisma_excluded | PMC9532337 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-suda2025-98 | prisma-2009-2020 | heldout | PMC7864130 | cc-by-sa (PRISMA-AI) / cc by-nc-sa (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-others-10 | prisma-2009-2020 | heldout | PMC9426300 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-101 | prisma-2009-2020 | prisma_excluded | PMC9981398 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-102 | prisma-2009-2020 | prisma_excluded | PMC10594930 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-104 | prisma-2009-2020 | heldout | PMC11606985 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-108 | prisma-2009-2020 | prisma_excluded | PMC10180745 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-110 | prisma-2009-2020 | prisma_excluded | PMC9837916 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-111 | prisma-2009-2020 | heldout | PMC11146002 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-115 | prisma-2009-2020 | prisma_excluded | PMC11309731 | cc-by-nc (PRISMA-AI) / cc by-nc (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-117 | prisma-2009-2020 | dev | PMC10983729 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-118 | prisma-2009-2020 | heldout | PMC11245794 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-119 | prisma-2009-2020 | prisma_excluded | PMC11316363 | cc-by-nc-nd (PRISMA-AI) / cc by-nc-nd (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-19 | prisma-2009-2020 | heldout | PMC8422488 | cc-by-nc (PRISMA-AI) / cc by-nc (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-2 | prisma-2009-2020 | heldout | PMC7939162 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-21 | prisma-2009-2020 | prisma_excluded | PMC9239808 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-25 | prisma-2009-2020 | heldout | PMC8360724 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-29 | prisma-2009-2020 | heldout | PMC7853376 | cc-by-nc-nd (PRISMA-AI) / cc by-nc-nd (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-32 | prisma-2009-2020 | dev | PMC8843943 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-34 | prisma-2009-2020 | dev | PMC9575722 | cc-by-nc (PRISMA-AI) / cc by-nc (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-35 | prisma-2009-2020 | dev | PMC9664020 | cc-by-nc-nd (PRISMA-AI) / cc by-nc-nd (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-37 | prisma-2009-2020 | heldout | PMC9306153 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-42 | prisma-2009-2020 | heldout | PMC7036136 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-45 | prisma-2009-2020 | dev | PMC9417762 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-46 | prisma-2009-2020 | heldout | PMC8612794 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-47 | prisma-2009-2020 | heldout | PMC9345505 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-51 | prisma-2009-2020 | heldout | PMC7015581 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-56 | prisma-2009-2020 | heldout | PMC9368558 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-6 | prisma-2009-2020 | heldout | PMC7265021 | cc-by-nc (PRISMA-AI) / cc by-nc (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-62 | prisma-2009-2020 | prisma_excluded | PMC9998734 | cc-by-nc-nd (PRISMA-AI) / cc by-nc-nd (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-64 | prisma-2009-2020 | heldout | PMC7282413 | cc-by-nc (PRISMA-AI) / cc by-nc (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-73 | prisma-2009-2020 | prisma_excluded | PMC9771204 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-81 | prisma-2009-2020 | heldout | PMC7411485 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-others-93 | prisma-2009-2020 | heldout | PMC8234518 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | prisma-ai-share-others |
| prisma-tsuge2025-prisma2020-10 | prisma-2009-2020 | prisma_excluded | PMC9785795 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-100 | prisma-2009-2020 | prisma_excluded | PMC8998732 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-101 | prisma-2009-2020 | prisma_excluded | PMC10532597 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-102 | prisma-2009-2020 | prisma_excluded | PMC10451922 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-104 | prisma-2009-2020 | prisma_excluded | PMC10285394 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-106 | prisma-2009-2020 | prisma_excluded | PMC10347518 | cc-by-nc (PRISMA-AI) / cc by-nc (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-109 | prisma-2009-2020 | prisma_excluded | PMC9849940 | cc-by-nc-nd (PRISMA-AI) / cc by-nc-nd (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-110 | prisma-2009-2020 | prisma_excluded | PMC10388597 | cc-by-nc (PRISMA-AI) / cc by-nc (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-111 | prisma-2009-2020 | prisma_excluded | PMC11493822 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-112 | prisma-2009-2020 | prisma_excluded | PMC11002232 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-113 | prisma-2009-2020 | prisma_excluded | PMC11002812 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-115 | prisma-2009-2020 | prisma_excluded | PMC10932173 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-117 | prisma-2009-2020 | prisma_excluded | PMC10969943 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-119 | prisma-2009-2020 | prisma_excluded | PMC11155524 | cc-by-nc (PRISMA-AI) / unknown (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-12 | prisma-2009-2020 | prisma_excluded | PMC9616118 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-120 | prisma-2009-2020 | prisma_excluded | PMC11110294 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-18 | prisma-2009-2020 | prisma_excluded | PMC9454975 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-19 | prisma-2009-2020 | prisma_excluded | PMC9099943 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-20 | prisma-2009-2020 | prisma_excluded | PMC9639467 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-21 | prisma-2009-2020 | prisma_excluded | PMC9102865 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-25 | prisma-2009-2020 | prisma_excluded | PMC9228711 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-26 | prisma-2009-2020 | prisma_excluded | PMC8776086 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-29 | prisma-2009-2020 | prisma_excluded | PMC8874573 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-30 | prisma-2009-2020 | prisma_excluded | PMC9776732 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-32 | prisma-2009-2020 | prisma_excluded | PMC9281491 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-34 | prisma-2009-2020 | prisma_excluded | PMC9148274 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-35 | prisma-2009-2020 | prisma_excluded | PMC9568842 | cc-by-nc-nd (PRISMA-AI) / cc by-nc-nd (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-37 | prisma-2009-2020 | prisma_excluded | PMC9735845 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-42 | prisma-2009-2020 | prisma_excluded | PMC9099984 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-43 | prisma-2009-2020 | prisma_excluded | PMC9312973 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-45 | prisma-2009-2020 | prisma_excluded | PMC8976404 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-47 | prisma-2009-2020 | prisma_excluded | PMC8296019 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-5 | prisma-2009-2020 | prisma_excluded | PMC8538417 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-51 | prisma-2009-2020 | prisma_excluded | PMC8534581 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-56 | prisma-2009-2020 | prisma_excluded | PMC9316964 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-59 | prisma-2009-2020 | prisma_excluded | PMC9720824 | cc-by-nc (PRISMA-AI) / cc by-nc (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-62 | prisma-2009-2020 | prisma_excluded | PMC8310609 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-63 | prisma-2009-2020 | prisma_excluded | PMC9925155 | cc-by-nc (PRISMA-AI) / cc by-nc (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-7 | prisma-2009-2020 | prisma_excluded | PMC8741480 | cc-by-nc-nd (PRISMA-AI) / cc by-nc-nd (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-70 | prisma-2009-2020 | prisma_excluded | PMC8999801 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-71 | prisma-2009-2020 | prisma_excluded | PMC9820837 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-74 | prisma-2009-2020 | prisma_excluded | PMC8583600 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-76 | prisma-2009-2020 | prisma_excluded | PMC10468470 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-77 | prisma-2009-2020 | prisma_excluded | PMC8708668 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-8 | prisma-2009-2020 | prisma_excluded | PMC9350530 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-85 | prisma-2009-2020 | prisma_excluded | PMC8473399 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-86 | prisma-2009-2020 | prisma_excluded | PMC9213388 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-88 | prisma-2009-2020 | prisma_excluded | PMC8617566 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-9 | prisma-2009-2020 | prisma_excluded | PMC9122671 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-90 | prisma-2009-2020 | prisma_excluded | PMC9428153 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-91 | prisma-2009-2020 | prisma_excluded | PMC9819760 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-92 | prisma-2009-2020 | prisma_excluded | PMC8811995 | cc-by-nc-nd (PRISMA-AI) / cc by (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-94 | prisma-2009-2020 | prisma_excluded | PMC8920738 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-95 | prisma-2009-2020 | dev | PMC8649587 | cc-by-nc-nd (PRISMA-AI) / cc by-nc-nd (Europe PMC) | no (stub + rebuild) | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-96 | prisma-2009-2020 | prisma_excluded | PMC9381818 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| prisma-tsuge2025-prisma2020-99 | prisma-2009-2020 | prisma_excluded | PMC8538965 | cc-by (PRISMA-AI) / cc by (Europe PMC) | yes | CC-BY-SA-4.0 | zenodo-17547700 |
| scctm-prot-0001 | spirit-2013-2025 | dev | PMC3117715 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0002 | spirit-2013-2025 | dev | PMC3120681 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0003 | spirit-2013-2025 | dev | PMC3355035 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0004 | spirit-2013-2025 | heldout | PMC3418177 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0005 | spirit-2013-2025 | heldout | PMC6069849 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0006 | spirit-2013-2025 | heldout | PMC3751729 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0007 | spirit-2013-2025 | heldout | PMC6311046 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0008 | spirit-2013-2025 | heldout | PMC4219009 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0009 | spirit-2013-2025 | heldout | PMC3297520 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0010 | spirit-2013-2025 | heldout | PMC3898142 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0011 | spirit-2013-2025 | heldout | PMC6112404 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0012 | spirit-2013-2025 | heldout | PMC5153683 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0013 | spirit-2013-2025 | heldout | PMC4025413 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0014 | spirit-2013-2025 | heldout | PMC4446829 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0015 | spirit-2013-2025 | heldout | PMC3973868 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0016 | spirit-2013-2025 | heldout | PMC5379660 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0017 | spirit-2013-2025 | heldout | PMC3481366 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0018 | spirit-2013-2025 | heldout | PMC4570710 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0019 | spirit-2013-2025 | heldout | PMC5859815 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0020 | spirit-2013-2025 | dev | PMC4710982 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0021 | spirit-2013-2025 | heldout | PMC3406972 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0022 | spirit-2013-2025 | heldout | PMC7745514 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0023 | spirit-2013-2025 | heldout | PMC3345610 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0024 | spirit-2013-2025 | heldout | PMC5935890 | cc by-nc-nd | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0025 | spirit-2013-2025 | heldout | PMC3651718 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0026 | spirit-2013-2025 | heldout | PMC5857085 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0027 | spirit-2013-2025 | heldout | PMC6893558 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0028 | spirit-2013-2025 | heldout | PMC5832903 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0029 | spirit-2013-2025 | heldout | PMC3061925 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0030 | spirit-2013-2025 | heldout | PMC3148988 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0031 | spirit-2013-2025 | heldout | PMC5994046 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0032 | spirit-2013-2025 | heldout | PMC3045905 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0033 | spirit-2013-2025 | heldout | PMC3192674 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0034 | spirit-2013-2025 | heldout | PMC4676178 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0035 | spirit-2013-2025 | heldout | PMC3045306 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0036 | spirit-2013-2025 | dev | PMC3816245 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0037 | spirit-2013-2025 | heldout | PMC4235173 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0038 | spirit-2013-2025 | heldout | PMC3727984 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0039 | spirit-2013-2025 | heldout | PMC5826976 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0040 | spirit-2013-2025 | heldout | PMC6452278 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0041 | spirit-2013-2025 | heldout | PMC6421712 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0042 | spirit-2013-2025 | heldout | PMC3652773 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0043 | spirit-2013-2025 | heldout | PMC7574300 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0044 | spirit-2013-2025 | heldout | PMC3189404 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0045 | spirit-2013-2025 | heldout | PMC4464611 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0046 | spirit-2013-2025 | heldout | PMC3476981 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0047 | spirit-2013-2025 | heldout | PMC4127193 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0048 | spirit-2013-2025 | heldout | PMC5968465 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0049 | spirit-2013-2025 | heldout | PMC6935101 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0050 | spirit-2013-2025 | heldout | PMC3699393 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0051 | spirit-2013-2025 | heldout | PMC5584035 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0052 | spirit-2013-2025 | heldout | PMC5719477 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0053 | spirit-2013-2025 | heldout | PMC3720554 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0054 | spirit-2013-2025 | heldout | PMC4248299 | unknown | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0055 | spirit-2013-2025 | heldout | PMC5134092 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0056 | spirit-2013-2025 | heldout | PMC5654192 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0057 | spirit-2013-2025 | dev | PMC6887087 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0058 | spirit-2013-2025 | heldout | PMC6327461 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0059 | spirit-2013-2025 | heldout | PMC6647387 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0060 | spirit-2013-2025 | heldout | PMC3567958 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0061 | spirit-2013-2025 | heldout | PMC6869182 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0062 | spirit-2013-2025 | heldout | PMC4031497 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0063 | spirit-2013-2025 | heldout | PMC3179718 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0064 | spirit-2013-2025 | heldout | PMC4672547 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0065 | spirit-2013-2025 | dev | PMC3263442 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0066 | spirit-2013-2025 | heldout | PMC3503643 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0067 | spirit-2013-2025 | heldout | PMC5337660 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0068 | spirit-2013-2025 | heldout | PMC6180640 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0069 | spirit-2013-2025 | dev | PMC3260439 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0070 | spirit-2013-2025 | heldout | PMC4919867 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0071 | spirit-2013-2025 | heldout | PMC3193523 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0072 | spirit-2013-2025 | heldout | PMC6597746 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0073 | spirit-2013-2025 | heldout | PMC5765655 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0074 | spirit-2013-2025 | heldout | PMC4037747 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0075 | spirit-2013-2025 | dev | PMC5634880 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0076 | spirit-2013-2025 | heldout | PMC4363354 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0077 | spirit-2013-2025 | heldout | PMC4328054 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0078 | spirit-2013-2025 | heldout | PMC7931026 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0079 | spirit-2013-2025 | heldout | PMC4074338 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0080 | spirit-2013-2025 | dev | PMC5838559 | cc by-nc-nd | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0081 | spirit-2013-2025 | heldout | PMC3039582 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0082 | spirit-2013-2025 | heldout | PMC8053307 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0083 | spirit-2013-2025 | heldout | PMC5422966 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0084 | spirit-2013-2025 | heldout | PMC4617887 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0085 | spirit-2013-2025 | heldout | PMC4738785 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0086 | spirit-2013-2025 | heldout | PMC4660775 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0087 | spirit-2013-2025 | heldout | PMC4696142 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0088 | spirit-2013-2025 | heldout | PMC5961554 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0089 | spirit-2013-2025 | heldout | PMC3407514 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0090 | spirit-2013-2025 | heldout | PMC5898565 | cc by-nc-nd | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0091 | spirit-2013-2025 | heldout | PMC4683762 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0092 | spirit-2013-2025 | heldout | PMC6503132 | cc by-nc-nd | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0093 | spirit-2013-2025 | heldout | PMC4966873 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0094 | spirit-2013-2025 | heldout | PMC3146889 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0095 | spirit-2013-2025 | heldout | PMC3155829 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0096 | spirit-2013-2025 | heldout | PMC4807574 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0097 | spirit-2013-2025 | heldout | PMC4827169 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0098 | spirit-2013-2025 | heldout | PMC3543344 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0099 | spirit-2013-2025 | heldout | PMC3165063 | unknown | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-prot-0100 | spirit-2013-2025 | heldout | PMC3661346 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0001 | consort-2010-2025 | dev | PMC3698942 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0002 | consort-2010-2025 | dev | PMC6040068 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0003 | consort-2010-2025 | dev | PMC4260077 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0004 | consort-2010-2025 | heldout | PMC3770709 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0005 | consort-2010-2025 | heldout | PMC6977217 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0006 | consort-2010-2025 | heldout | PMC4210495 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0007 | consort-2010-2025 | heldout | PMC6537555 | cc by-nc-nd | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0008 | consort-2010-2025 | heldout | PMC5732507 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0009 | consort-2010-2025 | heldout | PMC3524425 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0010 | consort-2010-2025 | heldout | PMC3781531 | cc by-nc-nd | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0011 | consort-2010-2025 | heldout | PMC9047644 | cc by-nc-nd | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0012 | consort-2010-2025 | heldout | PMC7939944 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0013 | consort-2010-2025 | heldout | PMC8710519 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0014 | consort-2010-2025 | heldout | PMC5741924 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0015 | consort-2010-2025 | heldout | PMC8296136 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0016 | consort-2010-2025 | heldout | PMC9380327 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0017 | consort-2010-2025 | heldout | PMC6853170 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0018 | consort-2010-2025 | heldout | PMC5466913 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0019 | consort-2010-2025 | heldout | PMC7877039 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0020 | consort-2010-2025 | dev | PMC7244232 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0021 | consort-2010-2025 | heldout | PMC3794862 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0022 | consort-2010-2025 | heldout | PMC8852666 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0023 | consort-2010-2025 | heldout | PMC4055800 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0024 | consort-2010-2025 | heldout | PMC6546207 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0025 | consort-2010-2025 | heldout | PMC6323792 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0026 | consort-2010-2025 | heldout | PMC7038903 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0027 | consort-2010-2025 | heldout | PMC8144928 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0028 | consort-2010-2025 | heldout | PMC7076411 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0029 | consort-2010-2025 | heldout | PMC3894173 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0030 | consort-2010-2025 | heldout | PMC4961392 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0031 | consort-2010-2025 | heldout | PMC6814122 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0032 | consort-2010-2025 | heldout | PMC3781106 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0033 | consort-2010-2025 | heldout | PMC3625218 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0034 | consort-2010-2025 | heldout | PMC6593322 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0035 | consort-2010-2025 | heldout | PMC4511259 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0036 | consort-2010-2025 | dev | PMC4407900 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0037 | consort-2010-2025 | heldout | PMC9007089 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0038 | consort-2010-2025 | heldout | PMC6529670 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0039 | consort-2010-2025 | heldout | PMC8660785 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0040 | consort-2010-2025 | heldout | PMC8678693 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0041 | consort-2010-2025 | heldout | PMC8277064 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0042 | consort-2010-2025 | heldout | PMC7962797 | unknown | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0043 | consort-2010-2025 | heldout | PMC8104015 | cc by-nc-nd | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0044 | consort-2010-2025 | heldout | PMC3816864 | cc by-nc-nd | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0045 | consort-2010-2025 | heldout | PMC6503937 | cc by-nc-nd | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0046 | consort-2010-2025 | heldout | PMC4679993 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0047 | consort-2010-2025 | heldout | PMC5506677 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0048 | consort-2010-2025 | heldout | PMC9066809 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0049 | consort-2010-2025 | heldout | PMC9171654 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0050 | consort-2010-2025 | heldout | PMC4115267 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0051 | consort-2010-2025 | heldout | PMC9012360 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0052 | consort-2010-2025 | heldout | PMC7164585 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0053 | consort-2010-2025 | heldout | PMC4371624 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0054 | consort-2010-2025 | heldout | PMC6365841 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0055 | consort-2010-2025 | heldout | PMC6714428 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0056 | consort-2010-2025 | heldout | PMC7787382 | cc0 | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0057 | consort-2010-2025 | dev | PMC8475664 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0058 | consort-2010-2025 | heldout | PMC7511540 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0059 | consort-2010-2025 | heldout | PMC7540547 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0060 | consort-2010-2025 | heldout | PMC5833494 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0061 | consort-2010-2025 | heldout | PMC7439552 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0062 | consort-2010-2025 | heldout | PMC5152707 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0063 | consort-2010-2025 | heldout | PMC6371462 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0064 | consort-2010-2025 | heldout | PMC7457274 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0065 | consort-2010-2025 | dev | PMC4947351 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0066 | consort-2010-2025 | heldout | PMC4243194 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0067 | consort-2010-2025 | heldout | PMC7592285 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0068 | consort-2010-2025 | heldout | PMC7451542 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0069 | consort-2010-2025 | dev | PMC7846038 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0070 | consort-2010-2025 | heldout | PMC8938762 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0071 | consort-2010-2025 | heldout | PMC4266388 | unknown | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0072 | consort-2010-2025 | heldout | PMC8539308 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0073 | consort-2010-2025 | heldout | PMC7282578 | unknown | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0074 | consort-2010-2025 | heldout | PMC7242434 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0075 | consort-2010-2025 | dev | PMC9822771 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0076 | consort-2010-2025 | heldout | PMC5873374 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0077 | consort-2010-2025 | heldout | PMC8538243 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0078 | consort-2010-2025 | heldout | PMC9225274 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0079 | consort-2010-2025 | heldout | PMC4919206 | unknown | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0080 | consort-2010-2025 | dev | PMC7654934 | cc by-nc | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0081 | consort-2010-2025 | heldout | PMC3636795 | unknown | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0082 | consort-2010-2025 | heldout | PMC8747778 | cc by-nc-nd | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0083 | consort-2010-2025 | heldout | PMC8820776 | cc by-nc-nd | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0084 | consort-2010-2025 | heldout | PMC6613852 | cc by-nc-nd | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0085 | consort-2010-2025 | heldout | PMC7083321 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0086 | consort-2010-2025 | heldout | PMC8899208 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0087 | consort-2010-2025 | heldout | PMC5562172 | unknown | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0088 | consort-2010-2025 | heldout | PMC8801800 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0089 | consort-2010-2025 | heldout | PMC5293604 | unknown | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0090 | consort-2010-2025 | heldout | PMC6347742 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0091 | consort-2010-2025 | heldout | PMC9131673 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0092 | consort-2010-2025 | heldout | PMC8228047 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0093 | consort-2010-2025 | heldout | PMC9224093 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0094 | consort-2010-2025 | heldout | PMC4010222 | unknown | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0095 | consort-2010-2025 | heldout | PMC5023160 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0096 | consort-2010-2025 | heldout | PMC6657860 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0097 | consort-2010-2025 | heldout | PMC6296522 | cc by | yes | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0098 | consort-2010-2025 | heldout | PMC5412730 | unknown | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0099 | consort-2010-2025 | heldout | PMC6355152 | unknown | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
| scctm-res-0100 | consort-2010-2025 | heldout | PMC6982403 | unknown | no (stub + rebuild) | CC-BY-4.0 | SPIRIT-CONSORT-TM |
<!-- LICENCE-TABLE:END -->

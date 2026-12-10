# Data licences

The MIT licence in `LICENSE` covers the source code only. The data in this repository comes from
published sources and keeps their licences. If you reuse a file, follow the licence listed here and
credit the original source.

## Standards text (`data/guidelines/`)

The checklist items and the official old-to-new crosswalks are taken from journal publications under
the Creative Commons Attribution licence (CC BY):

| Source | Licence |
|---|---|
| SPIRIT 2025 statement and its S1 and S2 appendices (PLOS Medicine) | CC BY 4.0 |
| CONSORT 2025 statement and its S1 and S2 appendices (PLOS Medicine) | CC BY 4.0 |
| CONSORT 2010 statement (PLOS Medicine) | CC BY |
| PRISMA 2020 statement and its S1 checklist (PLOS Medicine) | CC BY 4.0 |
| PRISMA 2009 statement (PLOS Medicine) | CC BY |
| SPIRIT-CONSORT-TM label mapping (`mapping.csv`) | MIT (code) / CC BY 4.0 (dataset) |

The pinned copies are in `data/guidelines/snapshots/`, with SHA-256 digests in each
`sources.yaml` and in `data/guidelines/ledger.md`.

One further source, the supplement to the PRISMA 2020 development paper (Journal of Clinical
Epidemiology, Elsevier), has no verified Creative Commons licence. It is **not** included. The
crosswalk uses only item-number mappings and short quotes from it, each marked with its source.

No checklist files from consort-spirit.org are included.

## Trial protocols and results reports (`data/rg-corpus/`, SPIRIT and CONSORT)

The documents and sentence labels come from the SPIRIT-CONSORT-TM corpus (CC BY 4.0). Each article
keeps its own licence, recorded per document in `data/rg-corpus/licences.csv`:

- Full text is included only for articles under CC BY or CC0.
- Every other article is **not** included. It is replaced by a text-free stub in
  `data/rg-corpus/text_stubs/` (identifiers, offsets and sentence hashes). You can rebuild it locally
  from the public source with `python scripts/rg_corpus/release_texts.py rebuild`.

Labels and gold files derived from SPIRIT-CONSORT-TM are released under CC BY 4.0. CONSORT-TM is not
used or included.

## Systematic reviews (`data/rg-corpus/`, PRISMA)

The reviews and the human PRISMA 2020 judgements come from PRISMA-AI. Full text is included only when
both licence sources for the article say CC BY or CC BY-SA; other reviews ship as text-free stubs, as
above.

All labels derived from PRISMA-AI (`prisma_ai_judgements.jsonl`, `prisma_era.json`,
`gold/tier_p.jsonl` and their reports) are released under **CC BY-SA 4.0**, the licence of the
source labels.

## Human judgements (`data/rg-corpus/gold/tier_h*`, `data/rg-corpus/annotation/`)

The SPIRIT and CONSORT human judgements were made by trained graduate-student annotators, shown only
by the pseudonyms A1 to A4. They are released under CC BY 4.0. Annotation packets are included only
for documents whose full text may be redistributed. Annotation packets quote the documents; those
quotes keep the article's licence. The annotators' returned forms, the output-rating files and the
rating key are not included.

## Results (`results/rg/`)

The frozen evaluation tables, run manifests, metrics and per-item scoring rows are released under
CC BY 4.0. They contain identifiers and labels, not document text. Each `predictions.jsonl` (stored
model outputs used by the demo) keeps only documents whose full text is in this repository, so its
SHA-256 differs from the `predictions_sha256` recorded when the runs were scored. Raw outputs and run
logs for the other documents are not released. Where a run had failed documents,
`document_status.jsonl` keeps each document's status and token counts, without text. Local file paths
in run manifests and `*_sources.json` were shortened to repository-relative paths.

`results/rg/paper-tables/` is written by `scripts/paper_tables.py` from the files above.

## Other files

- `frontend/public/fonts/`: DM Mono, SIL Open Font License 1.1 (`OFL.txt`).

# RegBridge

RegBridge is a research prototype for **decision support** when a reporting guideline gets a new
version. It reads a document written for the old version and decides, for each item of the new
version, whether the old text can be reused, needs repair, or needs new content. Every decision
comes with evidence: the sentences it relied on, the official change it applied, and the rule that
fired.

It covers three guideline pairs:

| Old version | New version | Document type |
|---|---|---|
| SPIRIT 2013 | SPIRIT 2025 | trial protocol |
| CONSORT 2010 | CONSORT 2025 | trial results report |
| PRISMA 2009 | PRISMA 2020 | systematic review |

This repository holds the code, data and frozen results behind the paper:

> *RegBridge: Determining What to Keep, Revise, or Add When Reporting Guidelines Change.*
> NAACL 2027 System Demonstrations (submitted). Paper: `<paper link: TBD>`

Every number in the paper can be regenerated from the files here (see
[Reproduce the paper's tables](#reproduce-the-papers-tables)).

**What RegBridge is not.** It is a research prototype. It does not certify that a document follows
a guideline, does not predict acceptance by a journal or any other body, and does not replace review
by a person. Its decisions are suggestions to check, not verdicts.

## How it works

1. **Standards graph.** The old and new checklists and the official old-to-new tables published with
   each new statement are stored as data (`data/guidelines/`). They form a typed graph: renumbered,
   split, merged, revised, new and removed items.
2. **Rules.** Deterministic rules apply the official changes. A rule backed by an exact official
   source is *hard*; one that relies on interpretation is only *advisory*.
3. **Reading the text.** A language model tags which sentences cover which old item, and checks
   whether the legacy text still covers the new item. It must cite sentence IDs it was shown, and it
   may abstain. It can never overrule a hard rule.
4. **Decision.** One of seven outcomes per item (reuse as is, reuse in a new place, reuse after
   metadata repair, break lineage and re-author, do not reuse, add required content, human review),
   with severity, confidence, evidence and a suggested repair.

## Repository layout

| Folder | What it holds |
|---|---|
| `backend/app/rg/` | The RegBridge pipeline: parsing, standards graph, rules, model calls, decisions, and the web API |
| `backend/app/rg_eval/` | Evaluation harness: the baselines, ablations, scoring, tables and the freeze check |
| `backend/app/rg_results/` | Read-only API over the frozen evaluation tables, used by the demo's Evaluation page |
| `backend/app/domain/`, `backend/app/evaluation/` | Small shared modules (decision vocabulary, confidence intervals) |
| `backend/tests/` | Network-free tests |
| `frontend/` | The demo web interface (React, TypeScript, Tailwind CSS) |
| `data/guidelines/` | Checklist items, official crosswalks and pinned copies of the source publications |
| `data/rg-corpus/` | Documents, gold labels, splits, annotation guideline material and annotation forms |
| `results/rg/` | Frozen results: freeze record, held-out tables, run manifests, metrics and per-item scores |
| `results/rg/paper-tables/` | Every number and table in the paper, as written by `scripts/paper_tables.py` |
| `scripts/paper_tables.py` | Regenerates `results/rg/paper-tables/` from the frozen results |
| `scripts/rg_corpus/` | Scripts that built the corpus, gold labels, splits, annotation packets and the output-rating forms |
| `docs/annotation/` | Annotation guideline, output-rating rubric, and the rules used to build the gold labels |

## Systems compared

| System | What it does |
|---|---|
| Long-Context | Whole document, both checklists and the official change table in one prompt |
| ItemWise | One prompt per new item, in the style of published checklist-adherence tools |
| RAG | Per item: hybrid retrieval (BM25 + dense, fused, then reranked), then a judgement |
| Agent | A model with tools to search the document, read sections and look up items |
| Rules-only | Keyword tagger, the official crosswalk and deterministic rules; no model |
| RegBridge | Typed standards graph, rules and evidence-bounded model reading |

Ablations remove the graph, the rules, the semantic check, or abstention from RegBridge.

The model-based systems ran with three open-weight models on Ollama Cloud, under the same prompts and
limits:

| Model | Profile name | Ollama Cloud model |
|---|---|---|
| gpt-oss-120b | `gpt-oss-120b` | `gpt-oss:120b-cloud` |
| Beam | `beam` | `beam:cloud` |
| DeepSeek-V4.1-Flash | `deepseek-v4.1-flash` | `deepseek-v4.1-flash:1017-cloud` |

The ablations ran with gpt-oss-120b only.

## Install

You need Python 3.12 or 3.13, Node.js 22 or later, and npm.

With GNU Make (Linux, macOS, or Windows with Make):

```sh
make setup
```

Or by hand (Windows PowerShell shown; on Linux and macOS use `.venv/bin/python`):

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend/requirements.lock
.venv\Scripts\python.exe -m pip install --no-deps --no-build-isolation -e ./backend
npm --prefix frontend ci --ignore-scripts --no-audit --no-fund
```

All Python packages are pinned in `backend/requirements.lock`, and all frontend packages in
`frontend/package-lock.json`.

## Run the tests

No model key and no network are needed. Tests always use the offline fixture model.

```sh
make test
```

or

```powershell
cd backend; ..\.venv\Scripts\python.exe -m pytest tests; cd ..
npm --prefix frontend run test
```

## Reproduce the paper's tables

One script regenerates every number and table in the paper from the frozen results in this
repository. It makes no model or network call and needs only the Python setup above.

```sh
make tables
```

or

```powershell
.venv\Scripts\python.exe -I scripts/paper_tables.py
```

It writes `results/rg/paper-tables/`:

- `values.csv`: every number in the paper (2,266 values), each with the file it came from;
- `SOURCES.md`: the same as a Markdown table;
- `numbers.tex` and five `.tex` tables (`main`, `ablations`, `itemwise`, `crosswalk`, `human`):
  the same numbers in the form the paper's LaTeX uses.

The committed copies are the reference: after `make tables`, `git status results/rg/paper-tables`
should show no change. The per-model CSV and Markdown tables these are built from are in
`results/rg/heldout-tables/` (PRISMA human labels and crosswalk-derived labels) and
`results/rg/heldout-tables-human/` (SPIRIT and CONSORT human judgements).

## Check the freeze

`results/rg/FREEZE.json` holds SHA-256 digests of everything that decided the held-out numbers: the
prompts, the baseline and RegBridge code, the scoring code, the guideline data, the splits and the
declared document subsets. It was written before the held-out runs.

The subset check needs the full corpus. Articles whose licence does not allow redistribution are not
in this repository (see `DATA_LICENSE.md`), so first rebuild them from their public sources. This is
the only step that uses the network; it verifies every sentence against stored hashes.

```powershell
.venv\Scripts\python.exe scripts/rg_corpus/release_texts.py rebuild
```

Then:

```sh
make check-freeze
```

or `cd backend; ..\.venv\Scripts\python.exe -m app.rg_eval check-freeze`. One logged, layout-only
change to the table code (`results/rg/heldout-tables/LAYOUT_CHANGE.json`) is accepted. Run the check
before using the demo's live analysis: stored analyses go to `backend/app/rg/_store/`, which is part of
the pipeline digest. Set `RG_STORE_DIR` to another folder to keep it unchanged.

## Start the demo

Start the API and the web interface in two terminals:

```sh
make api
make web
```

or

```powershell
cd backend; ..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
npm --prefix frontend run dev
```

Open http://127.0.0.1:5173/. The demo shows stored results, so it needs no model key:

- **Home**: what RegBridge does and a summary of the held-out results.
- **Analyze**: pick a guideline change and a benchmark document with a stored analysis. The result
  page groups the new items by what must change and shows, for each item, the decision, the cited
  sentences, the path in the standards graph, the rules that fired, the repair and the uncertainty.
  Its tabs are **Decisions**, **Document** (the text with each sentence's item tags), **Graph** and
  **Compare systems** (what each baseline decided for the same items with the same model). Items can
  be filtered, ticked off and exported as CSV or Markdown.
- **Evaluation**: the frozen held-out tables for gpt-oss-120b, Beam and DeepSeek-V4.1-Flash.
- **About**: scope, data sources and limits.

Stored model outputs are shipped only for documents whose full text is in this repository. API
documentation is at http://127.0.0.1:8000/docs.

### Live analysis of new text

With a model key, the demo can also analyze pasted text or an uploaded PubMed Central XML file with
any of the three models. Live runs are off by default. To turn them on locally:

```powershell
$env:RG_API_LIVE_ENABLED = "true"
$env:OLLAMA_API_KEY = "<your key>"
cd backend; ..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Runs are queued, rate-limited per visitor (10 per hour by default) and capped per day; the limits
are listed in `.env.example`. A run takes from under a minute to several minutes. Only submit
public text you may share: it is sent to the model provider.

### One container

The `Dockerfile` builds the web app and the API into one image that serves both from the same
origin, as on the public demo. Its build removes any text that may not be redistributed.

```powershell
docker build -t regbridge-demo .
docker run --rm -p 8000:8000 regbridge-demo
```

Then open http://127.0.0.1:8000/. `docs/deploy/railway.md` describes the hosted setup and its
settings.

## Rerun live models

Live runs call an OpenAI-compatible endpoint. The paper used Ollama Cloud (`https://ollama.com/v1`)
with the three profiles listed above. `gpt-oss-120b` and `beam` are built in. `deepseek-v4.1-flash`
is defined with environment variables, as it was for the paper's runs (the values are also recorded
in each run's `manifest.json`):

```powershell
$env:RG_EVAL_DEEPSEEK_V4_1_FLASH_BASE_URL = "https://ollama.com/v1"
$env:RG_EVAL_DEEPSEEK_V4_1_FLASH_MODEL = "deepseek-v4.1-flash:1017-cloud"
$env:RG_EVAL_DEEPSEEK_V4_1_FLASH_API_KEY_ENV = "OLLAMA_API_KEY"
$env:RG_EVAL_DEEPSEEK_V4_1_FLASH_MAX_OUTPUT_TOKENS = "16000"
$env:RG_EVAL_DEEPSEEK_V4_1_FLASH_REASONING_EFFORT = "medium"
$env:RG_EVAL_DEEPSEEK_V4_1_FLASH_INPUT_USD_PER_MTOK = "0.3"
$env:RG_EVAL_DEEPSEEK_V4_1_FLASH_OUTPUT_USD_PER_MTOK = "1.2"
```

The key is read only from an environment variable; never put it in a file you commit.

```powershell
$env:OLLAMA_API_KEY = "<your key>"
cd backend
# one document through RegBridge
..\.venv\Scripts\python.exe -m app.rg.cli --docs prisma-tsuge2025-others-93 --out ..\results\rg\my-run --live
# a system on the development split (paid runs over 3 documents need a budget cap)
..\.venv\Scripts\python.exe -m app.rg_eval run --model gpt-oss-120b --split dev --system regbridge --run-id my-dev-run --approved-budget-usd 5
```

`python -m app.rg_eval systems` lists all systems. Held-out runs are refused unless the freeze check
passes. Use a new `--run-id`, so you do not overwrite the frozen runs. Model outputs vary between
calls, so a live rerun reproduces the setup, not the exact outputs.

To use another OpenAI-compatible server, set `RG_MODEL_PROFILE=custom` with `LLM_BASE_URL`,
`LLM_API_KEY` and `LLM_MODEL`. To let the demo API analyze new text, set `RG_API_LIVE_ENABLED=true`
and `LLM_MODE=live` (see `.env.example`); it is off by default.

The RAG baseline downloads two small public models (bge-small-en-v1.5 and ms-marco-MiniLM-L-6-v2)
on first use.

## Data and labels

- **Standards.** Item text and crosswalks come only from the CC BY journal publications of each
  statement (`data/guidelines/snapshots/`, with digests in `data/guidelines/ledger.md`).
- **Documents.** Trial protocols and results reports come from the SPIRIT-CONSORT-TM corpus;
  systematic reviews come from PRISMA-AI. `data/rg-corpus/licences.csv` lists each document's licence.
- **Gold labels.** Three kinds, in `data/rg-corpus/gold/`:
  - *Crosswalk-derived labels* (`tier_m.jsonl`): computed from the official crosswalk and the corpus's
    sentence labels.
  - *PRISMA human labels* (`tier_p.jsonl`): converted from the PRISMA-AI human item judgements. These
    give the headline results.
  - *SPIRIT and CONSORT human judgements* (`tier_h.jsonl`): made by four trained graduate-student
    annotators (pseudonyms A1 to A4) using `docs/annotation/guideline.md`, with agreement in
    `tier_h_report.json`.
- **Output rating.** Material for a blinded rating of system outputs by trained raters: the rubric
  `docs/annotation/rating_rubric.html`, and `scripts/rg_corpus/build_rating_packet.py`,
  `build_rating_kits.py` and `import_ratings.py`, which build the forms and read them back. The paper
  reports no rating results. The rating forms, any returned files and the key that maps rows to
  systems are not included.
- **Splits.** `data/rg-corpus/splits.json` fixes the development and held-out documents.
- No label in this repository has been reviewed by a domain expert; annotators are trained, not
  experts.

## Licences

Code: MIT (`LICENSE`). Data: see `DATA_LICENSE.md`. Standards text is CC BY; labels derived from
PRISMA-AI are CC BY-SA 4.0; other derived data is CC BY 4.0. Article texts that may not be
redistributed are not included.

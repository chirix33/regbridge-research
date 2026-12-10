# rg_eval: baselines and evaluation harness (W4)

All commands run from `backend/` with the project environment. Tests are network-free:

```
python -m pytest tests/rg_eval -q
python -m ruff check app/rg_eval tests/rg_eval
python -m mypy app/rg_eval tests/rg_eval
```

## Systems

`python -m app.rg_eval systems` lists them.

| id | what | model |
|---|---|---|
| `b-lc` | whole document, both checklists, official change context, one call; overflow fails the document (no truncation) | yes |
| `b-itemwise` | one call per requested item with the full document (document first, so provider prefix caching can apply) | yes |
| `b-rag` | per item: BM25 + dense (bge-small-en-v1.5) fused by RRF, cross-encoder rerank (ms-marco-MiniLM-L-6-v2), top-k sentences, then a judgement; only retrieved sentences may be cited | yes |
| `b-agent` | function calling with `search_document`, `read_section`, `get_item_text(version)`, `submit_decisions`; step cap 20, input-token cap 400k | yes |
| `b-rules` | keyword (BM25) tagger + W1 crosswalk + deterministic rules; no model | no |
| `regbridge`, `regbridge-no-{graph,rules,semantic,abstention}` | W3 `app.rg.pipeline.analyze` with `AnalyzeOptions` switches | yes |

Tables, figures and reports never show these ids: `systems.DISPLAY_NAMES` maps them to Long-Context,
ItemWise, RAG, Agent, Rules-only, GraphRAG, RegBridge and "RegBridge w/o graph | rules | semantic check |
abstention".

Requested items per document = every new-version item plus every old item the crosswalk marks
`REMOVED`. All model systems share one decision vocabulary, output schema and alignment context
(`--alignment-mode mapping`: the official old→new rows and their quotes, no change-type labels;
`typed` adds labels; `none` gives only the checklists). No system ever receives gold tiers or
`old_labels.jsonl`. Invalid rows (outside vocabulary, unknown item, citation of a sentence the
system was not shown, duplicate conflicts) are logged in `run_log.jsonl` and never become decisions.

## Model profiles (provider-neutral)

Evaluation profiles (user decision, 7 Dec 2026): `gpt-oss-120b` (`gpt-oss:120b-cloud`) and `beam`
(`beam:cloud`), both on `https://ollama.com/v1` with `OLLAMA_API_KEY`, run every system and ablation
on dev and held-out (`llm.EVAL_PROFILES`). `gpt-5.5` was removed for cost: it is a retired profile
(`llm.RETIRED_PROFILES`), new runs refuse it, and `discover_runs`, tables, figures and samplers exclude
or refuse its runs. Its 3-document pilot runs stay on disk under `results/rg/pilot-20261207T004633Z/`
as dev/pilot, non-reportable records. Keys come from the environment; a repo-root `.env` fills unset
variables and is never printed. All profiles use reasoning effort `medium` and JSON mode `prompt`
(schema appended to the prompt, no `response_format`); replies are validated with Pydantic and
failures are counted as `invalid_output` per system x model, never as decisions. Preset prices
(USD per 1M tokens, in/out): gpt-oss-120b 0.15/0.60, beam 0.125/0.40 (Ollama list prices, used only
for cost projections; the runs are covered by the Ollama subscription). The spend guard
(`--approved-budget-usd` for paid runs over 3 documents) stays in force. Any field can be
overridden with `RG_EVAL_<NAME>_<FIELD>` (`gpt-oss-120b` -> `RG_EVAL_GPT_OSS_120B_`); see the
`llm.py` docstring. `--model fixture` needs nothing and is harness validation only.

## Workflow

```
# 1. cost pilot: 3 dev documents per system, projected dev + held-out cost
python -m app.rg_eval pilot --system b-lc --system b-itemwise --system b-rag --system b-agent --system regbridge

# 2. dev runs (paid runs over 3 documents require an approved budget; the run stops at it)
python -m app.rg_eval run --model gpt-oss-120b --split dev --system b-lc --approved-budget-usd 5

# 3. user freeze step (writes results/rg/FREEZE.json: prompt, inference-code, W3 pipeline,
#    guideline and split digests)
python -m app.rg_eval freeze --confirm --note "prompts and rules frozen 8 Dec 20:00"
python -m app.rg_eval check-freeze

# 4. held-out runs (refused unless FREEZE.json exists and matches)
python -m app.rg_eval run --model gpt-oss-120b --split heldout --system regbridge --approved-budget-usd ...

# 5. post-freeze showcase runs for the public demo (live analysis off): regbridge and every
#    baseline on the CC BY showcase documents (dev split, every licence source plain CC BY,
#    full text in the repo; derived from data/rg-corpus/licences.csv). Run ids are
#    showcase-<system>-<model>; live models need a matching FREEZE.json; the budget applies per run.
python -m app.rg_eval showcase --model gpt-oss-120b --approved-budget-usd ...

# 6. tables/figures, failure sample, blinded packet
python -m app.rg_eval report --split heldout --model gpt-oss-120b
python -m app.rg_eval failures --split heldout --model gpt-oss-120b
python -m app.rg_eval blinded --split heldout --model gpt-oss-120b --tier H --items 30
```

**Declared held-out subsets.** `run --split heldout --declared-subset NAME` selects a subset fixed in `subsets.py` before the freeze: `headline` (all held-out Tier H + Tier P, 55 docs), `itemwise` (all 24 Tier H + 12 Tier P drawn with seed 20261206, 36 docs) and `tier-m-only` (the 156 remaining held-out docs). The manifest records the definition, seed, doc list and its SHA-256 under `subset`; such runs stay reportable. `report --split heldout --subset headline` also loads ItemWise from the `itemwise` subset and writes `<tag>_itemwise_subset_tier{H,P}`, which re-scores every system on exactly ItemWise's documents. It also merges each system's `tier-m-only` run into the Tier M table, which then lists only systems run on both subsets (RegBridge, Rules-only, Long-Context) plus the Crosswalk-only reference, all over the same 211 documents.

**Reportable runs.** Only a complete held-out run (no `--doc`/`--max-docs`) recorded against a
matching `FREEZE.json`, with a real model profile (or a model-free system), is `reportable: true`.
Dev, pilot, checkpoint and showcase runs are never reportable, deterministic ones included; the
manifest's `reportable_note` says why.

`--subset-size N [--subset-seed S]` draws a seeded subset stratified across pairs (smaller subsets with the same seed nest in larger ones; recorded under `subset` in the manifest, never reportable); `--max-docs N` interleaves pairs; `--doc ID` selects documents; `--resume` continues a run;
`--retrieval-backend hashing` replaces the local embedding/reranker models with deterministic
stand-ins (non-reportable). `--retrieval-backend local` downloads the pinned fastembed models on
first use (needs the `rag` extra).

## Outputs (contract §4)

`results/rg/<run_id>/`: `manifest.json` (git commit and dirty count, config digest, model profile
without secrets, prompt and component digests, corpus/gold/split digests, guideline digests, seed,
UTC timestamps, freeze record, reportable flag, spend estimate), `predictions.jsonl` (one
`AnalysisResult` per line), `run_log.jsonl` (issues, failures, retrieval/agent traces),
`metrics.json`, `rows.jsonl` (one evaluated gold row per line).

Paper artefacts go to `paper/naacl2027/tables/` (Markdown, CSV, LaTeX) and
`paper/naacl2027/figures/` (PDF/PNG + CSV data). The blinded packet goes to
`results/rg/blinded/<stamp>/`; its identity key goes to `results/rg/blinded-keys/<stamp>/` and
must not be shared with raters.

## Metric definitions

See the module docstring of `metrics.py`. Headline: unsafe FNR (action-required gold row predicted
`REUSE_AS_IS` without abstention or review flag) with plain Wilson, design-effect-clustered Wilson
and document-cluster bootstrap CIs; a worst-case row counts missing/invalid output as unsafe.
Macro-F1 and balanced accuracy are over the gold classes present in each tier. Each tier (M, H, P)
is reported separately, with a per-pair breakdown. Paired comparisons use a document-level paired
bootstrap with Holm correction across baselines.

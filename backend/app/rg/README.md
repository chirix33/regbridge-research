# `app.rg`: the reporting-guideline pipeline (W3)

The pipeline analyses a legacy document written against an old checklist (SPIRIT 2013, CONSORT 2010 or PRISMA 2009).
For every item of the new checklist it returns one decision, with cited sentences, rules, standards evidence, a
repair, its confidence and any abstention. The contracts it implements are in
`docs/pivot/06-interface-contracts.md` §3, and the models are in [schemas.py](schemas.py).

```python
from app.rg.pipeline import analyze           # async def analyze(doc, pair_id, model, options) -> AnalysisResult
from app.rg.llm import model_from_env          # fixture (default) or live OpenAI-compatible model
from app.rg.corpus import load_document
from app.rg.schemas import AnalyzeOptions      # use_graph / use_rules / use_semantic / use_abstention
```

## Pipeline

| Step | Module | Kind |
|---|---|---|
| Parse corpus JSON, pasted text or PMC JATS. XML is hardened: no entities, no DTD loading, no network | `corpus.py`, `parse.py` | deterministic |
| Tag sentences with old items, in batches; the model cites sentence IDs and may abstain | `pipeline._tag`, `prompts/tagging.v2.md` | model |
| Build the version graph from the crosswalk, then project the tags and stale-pattern hits onto it | `graph.py` | deterministic |
| Compute facts per unit **by querying the graph**, then evaluate the declarative rules | `rules_engine.py`, `rules/core.yaml` | deterministic |
| Semantic check, only where a rule needs a verdict: substantive REVISED items and ADDED items | `pipeline._semantic`, `prompts/semantic.v1.md` | model, `semantic_signal` |
| Synthesis by precedence, then the repair from the winning rule | `rules_engine.synthesize` | deterministic |

**Tagging prompt.** `tagging.v2.md` is the default (`AnalyzeOptions.tagging_prompt`; `tagging.v1.md` stays
selectable for reproducibility). Each sentence carries its heading path and an `is_header` flag. Each item carries
its topic and, as `subcategories`, the readable corpus label names W1 records as `aliases`. Batches are contiguous
and close at a top-level section boundary when one is near. The prompt asks for the passage that reports an item,
including its heading line and supporting detail, and not for brief restatements in the abstract, introduction or
discussion. These choices were tuned on the dev split only.

**Units.** There is one unit per new item. There is also one unit per REMOVED old item, with `target_item: null`.

**Precedence.** Modes rank `hard > gate > advisory > semantic_signal > default`, and ties go to the rule's
`precedence`.
- A semantic signal can only escalate to a strictly higher severity, and it never beats a gate.
- `DO_NOT_REUSE` and `BREAK_LINEAGE_AND_REAUTHOR` need a hard basis. Without one they escalate to
  `HUMAN_EXPERT_REVIEW`, and the trace records the would-be decision. The exception is an informational no-text
  removal, which affects no content.
- An abstention never counts as a finding. It qualifies a hard decision but never replaces it.
- Every abstained decision carries `abstention_source`. Values:
  - `model_tagging`: the model abstained on a tagging batch;
  - `model_semantic`: the model abstained in the semantic check;
  - `confidence_threshold`: a model confidence fell below the configured threshold;
  - `tagging_failure`: tagging batches failed, which is not a model abstention.

  The rule's `abstention_basis` (data in `rules/core.yaml`) selects which of these applies. The decision's
  `tagging` trace step records `batches_model_abstained`, `batches_failed` and the model's
  `model_abstain_reasons`.
- A model **failure** never becomes a decision. The unit is listed in `failed_items` and the call in `model_calls`.

**Governance.** A crosswalk edge or pattern acts as `hard` only when all of these hold:
- it is declared `hard`;
- its basis is `direct_standard_encoding` or `mechanical_derivation`;
- a human has reviewed it: its `review_status` is `source_verified` (the user checked the pinned source) or
  `author_adjudicated_for_demo`. `candidate` and `rejected` never act as hard. This was widened on 2026-12-07 from
  `author_adjudicated_for_demo` only, after the user's review promoted the SPIRIT and CONSORT hard edges to
  `source_verified`;
- it has no `conflict_group`.

Every other edge or pattern acts as `advisory`, and the reason appears in `governance_notes`, in the edge data and
in each decision's `uncertainty`. Model-originated graph edges (`TAGGED_AS`, `SUPPORTS`) are always `candidate`, and
the graph's integrity check enforces this.

**REVISED policy.** This follows W1's note. A REVISED edge with `listed_in_change_summary: true` is substantive and
gets the semantic check. Any other REVISED edge is treated as wording alignment: `REUSE_WITH_NEW_CONTEXT` or
`REUSE_AS_IS`, as `advisory`. The policy is data in `rules/core.yaml`.

**Ablations** (set through `AnalyzeOptions`):

| Switch | Effect |
|---|---|
| `use_graph=False` | Tags go straight to new items, there are no crosswalk facts, and only the `model_only`, metadata, gate and default rules apply |
| `use_rules=False` | Only the `model_only` and `default` rules apply, and the semantic check runs for every item |
| `use_semantic=False` | No semantic calls are made |
| `use_abstention=False` | Prompts forbid abstention, low-confidence tags count as text, and abstention-only rules are switched off |

## Models

Settings come from the environment and are never read from `.env` automatically. Select a model with
`RG_MODEL_PROFILE` (see `config.MODEL_PROFILES`). The default is **`gpt-oss-120b`**. GPT-5.5 was removed from the
project on 6 Dec 2026 because of cost. Its profile is archived (`config.ARCHIVED_PROFILES`): it is not a CLI choice, and
selecting it through the environment fails unless `RG_ALLOW_ARCHIVED_PROFILE=true` is set, which is only for
reproducing an archived run. `RG_MODEL_PROFILE=custom` selects the raw `LLM_*` settings.

| Profile | Endpoint | Model | Key variable | Reasoning effort |
|---|---|---|---|---|
| `gpt-5.5` (removed; not used) | `https://api.openai.com/v1` | `gpt-5.5` | `LLM_API_KEY` or `OPENAI_API_KEY` | `medium` |
| `gpt-oss-120b` | `https://ollama.com/v1` | `gpt-oss:120b-cloud` | `OLLAMA_API_KEY` | `medium` |
| `beam` | `https://ollama.com/v1` | `beam:cloud` | `OLLAMA_API_KEY` | not settable |

Every profile uses the same prompts, the same caps, and **schema-in-prompt** JSON: the output schema is appended to
the system message, no `response_format` is sent, and the reply is parsed and validated with Pydantic. A reply that
fails validation is a failed call with `failure_kind: "invalid_output"`; it is recorded in `model_calls` and the
affected items go to `failed_items`, never to a decision. Other failure kinds are `unsupported_citation`, `provider`,
`transport` and `config`. A reply that cites unit, sentence or item ids not in its input is re-asked once, with a
short note naming those ids, from the same `invalid_output_retries` budget as a schema failure (one re-ask in all per
call). If the second reply still cites unsupported ids, the batch fails as `unsupported_citation`; bad citations are
never dropped while the rest is kept. The profile's public settings (never the key) are in `AnalysisResult.model_settings` and in
`config_digest`.

| Variable | Meaning |
|---|---|
| `LLM_MODE` | `fixture` (the default) or `live` |
| `RG_MODEL_PROFILE` | `gpt-oss-120b` (default) or `beam`; `custom` means the raw `LLM_*` settings below |
| `RG_BASE_URL_OVERRIDE` | Optional endpoint override for a profile |
| `LLM_MAX_OUTPUT_TOKENS` (16000), `LLM_TIMEOUT_SECONDS` (180), `LLM_RETRIES` (2) | Shared caps for every profile |
| `LLM_INVALID_OUTPUT_RETRIES` | Re-asks after an invalid reply; `0` by default |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Custom profile only: an OpenAI-compatible `/chat/completions` endpoint |
| `LLM_TOKEN_PARAM`, `LLM_TEMPERATURE` (`omit` by default), `LLM_REASONING_EFFORT` | Custom profile only |
| `LLM_JSON_MODE` | Custom profile only: `prompt` (the default) or `json_schema` (strict) |
| `LLM_PRICE_INPUT_PER_MTOK`, `LLM_PRICE_OUTPUT_PER_MTOK` | Custom profile only; filling them in produces `usage.estimated_cost_usd`  |

A custom `StructuredModel` must implement `config()`, which returns its public settings.

The fixture model (`OfflineModel`) is lexical and deterministic. It validates the harness only and is **never
reported as model performance**. Prompts are versioned files under `prompts/`, and their SHA-256 digests go into
`config_digest`.

## Commands (from `backend/`)

```
python -m pytest tests/rg                     # network-free
python -m app.rg.cli --docs <doc_id> --out <dir>     # pair defaults to the document's pair_id
python -m app.rg.cli --pair spirit-2013-2025 --docs <doc_id> --out <dir> --live \
  --env-file ../.env                              # gpt-oss-120b by default; or --profile beam
```

## HTTP API

The prefix is `/api/v2/rg`. The routes are `GET /pairs`, `GET /pairs/{id}`, `GET /documents?pair_id=`,
`GET /documents/{id}`, `POST /analyze`, `GET /analyses/{id}` and `GET /comparison/{doc_id}`.
- `GET /pairs` rows: `pair_id, available, doc_type, label, old_version, new_version, license, n_items_*, digest`.
- `GET /documents` rows: `doc_id, pair_id, doc_type, title, source, n_sentences, split, showcase`, showcase rows
  first. A document is a showcase document when it is in the dev split, its text ships in the repository
  (`redistributable_text`) and every licence field it records is CC BY or CC0. `splits.json["showcase"]`, if W2
  adds it, overrides the rule.
- `POST /analyze` takes exactly one of `doc_id`, `text` or `jats_xml`.
  - `doc_id` with default options returns the stored precomputed RegBridge result when a run under `results/rg/`
    holds a live one from an allowlisted model (`store.SERVABLE_PROFILES`: `gpt-oss-120b`, `beam`; never GPT-5.5),
    reportable runs first, with no model call. Stored fixture results are served only when
    `RG_API_FIXTURE_ENABLED=true`.
  - Otherwise a live model runs only when `RG_API_LIVE_ENABLED=true`, under a per-IP hourly limit
    (`RG_API_LIVE_RATE_PER_HOUR`, default 10; the IP comes from `x-real-ip` or `x-forwarded-for`) and a daily cap
    (`RG_API_LIVE_DAILY_CAP`, default 200). The limits are in-process and best-effort, so the edge rate limit in
    `docs/demo/DEPLOY.md` is the binding one.
  - The offline fixture model runs through the API only when `RG_API_FIXTURE_ENABLED=true` (local demos and tests),
    so a public deployment never presents lexical fixture output as an analysis.
  - Status codes: `503` when no permitted model is available, `429` over the rate limit, `413` over the size limit
    (body 5 MB, `text` 400,000 characters, `jats_xml` 4,000,000 characters), `422` for unparseable input.
- Analyses are stored as JSON under `app/rg/_store/`, which is git-ignored.
- `/comparison` reads `results/rg/<run>/predictions.jsonl`. Each `systems[i]` is
  `{run_id, system_id, label, model, model_mode, reportable, result}`, reportable runs first. It returns 404 when no
  run covers the document.

## Not in the inference path

`corpus.py` cannot read `old_labels.jsonl` or `gold/`, and a test checks this.

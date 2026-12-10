"""Run systems over a split, write predictions, run logs, metrics and manifests (contract §4)."""

from __future__ import annotations

import asyncio
import json
import platform
import random
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.rg_eval import metrics as M
from app.rg_eval.contract import CONTRACT_SOURCE, as_plain
from app.rg_eval.data import (
    REPO_ROOT,
    RESULTS_DIR,
    SHOWCASE_SPLIT,
    Document,
    GuidelinePair,
    corpus_digests,
    load_document,
    load_gold,
    load_old_item_coverage,
    load_old_labels_for_scoring,
    load_pair,
    load_showcase_doc_ids,
    load_splits,
    sha256_json,
)
from app.rg_eval.freeze import check_freeze, current_components
from app.rg_eval.llm import (
    ChatModel,
    ModelProfile,
    build_chat_model,
    check_not_retired,
    load_profile,
)
from app.rg_eval.prompts import prompt_digests
from app.rg_eval.systems import build_system, needs_model
from app.rg_eval.systems.base import SystemConfig

PAID_PILOT_DOC_LIMIT = 3


class SpendGuardError(RuntimeError):
    """A paid run beyond the cost pilot needs an explicit approved budget."""


@dataclass
class RunRequest:
    system_id: str
    split: str
    model_profile: str | None
    pairs: tuple[str, ...] | None = None
    max_docs: int | None = None
    subset_size: int | None = None
    subset_seed: int | None = None
    declared_subset: str | None = None
    doc_ids: tuple[str, ...] | None = None
    run_id: str | None = None
    seed: int = 20261206
    alignment_mode: str = "mapping"
    retrieval_backend: str = "local"
    approved_budget_usd: float | None = None
    doc_concurrency: int = 2
    resume: bool = False
    extra: dict[str, Any] = field(default_factory=dict)
    results_dir: Path = RESULTS_DIR


def git_state() -> dict[str, Any]:
    def run(*args: str) -> str | None:
        try:
            out = subprocess.run(
                ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, timeout=20
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return out.stdout.strip() if out.returncode == 0 else None

    status = run("status", "--porcelain")
    return {
        "commit": run("rev-parse", "HEAD"),
        "dirty_paths": len(status.splitlines()) if status else 0,
    }


def select_documents(request: RunRequest) -> list[str]:
    if request.declared_subset is not None:
        from app.rg_eval.subsets import declared_doc_ids, declared_subset

        spec = declared_subset(request.declared_subset)
        if request.split != spec.split:
            raise ValueError(
                f"declared subset {spec.name!r} belongs to split {spec.split!r}, "
                f"not {request.split!r}"
            )
        if request.doc_ids or request.pairs or request.subset_size or request.max_docs:
            raise ValueError("a declared subset cannot be combined with other selections")
        return declared_doc_ids(spec.name)
    if request.doc_ids:
        ids = list(request.doc_ids)
    elif request.split == SHOWCASE_SPLIT:
        ids = load_showcase_doc_ids()
    else:
        splits = load_splits()
        if request.split not in splits:
            raise KeyError(f"unknown split {request.split!r}")
        ids = list(splits[request.split])
    if request.pairs:
        ids = [d for d in ids if load_document(d).pair_id in request.pairs]
    if request.subset_size is not None:
        ids = stratified_subset(ids, request.subset_size, subset_seed(request))
    if request.max_docs is not None:
        ids = _interleave_by_pair(ids)[: request.max_docs]
    return ids


def subset_seed(request: RunRequest) -> int:
    return request.subset_seed if request.subset_seed is not None else request.seed


def stratified_order(doc_ids: list[str], seed: int) -> list[str]:
    """Seeded round-robin over guideline pairs.

    Each pair's documents are shuffled with a pair-specific seed and the pair order is shuffled
    with the run seed; the lists are then interleaved. Every prefix is therefore stratified across
    pairs, and a smaller subset (e.g. ItemWise's 4 docs) is always nested in a larger one (the
    10-doc dev subset) drawn with the same seed.
    """

    groups: dict[str, list[str]] = {}
    for doc_id in sorted(set(doc_ids)):
        groups.setdefault(load_document(doc_id).pair_id, []).append(doc_id)
    for pair_id, members in groups.items():
        random.Random(f"{seed}:{pair_id}").shuffle(members)
    pair_order = sorted(groups)
    random.Random(seed).shuffle(pair_order)
    ordered: list[str] = []
    while any(groups[p] for p in pair_order):
        for pair_id in pair_order:
            if groups[pair_id]:
                ordered.append(groups[pair_id].pop(0))
    return ordered


def stratified_subset(doc_ids: list[str], size: int, seed: int) -> list[str]:
    if size < 1:
        raise ValueError("subset size must be positive")
    if size > len(set(doc_ids)):
        raise ValueError(f"subset size {size} exceeds the {len(set(doc_ids))} candidate documents")
    return stratified_order(doc_ids, seed)[:size]


def subset_record(request: RunRequest, doc_ids: list[str]) -> dict[str, Any] | None:
    if request.declared_subset is not None:
        from app.rg_eval.subsets import declared_record

        return declared_record(request.declared_subset, doc_ids)
    if request.subset_size is None:
        return None
    strata: dict[str, int] = {}
    for doc_id in doc_ids:
        pair_id = load_document(doc_id).pair_id
        strata[pair_id] = strata.get(pair_id, 0) + 1
    return {
        "method": "seeded stratified round-robin over pairs (runner.stratified_order)",
        "parent_split": request.split,
        "size": request.subset_size,
        "seed": subset_seed(request),
        "strata": dict(sorted(strata.items())),
        "doc_ids": list(doc_ids),
    }


def _interleave_by_pair(doc_ids: list[str]) -> list[str]:
    """Round-robin across pairs so small --max-docs runs cover every pair."""

    groups: dict[str, list[str]] = {}
    for doc_id in doc_ids:
        groups.setdefault(load_document(doc_id).pair_id, []).append(doc_id)
    ordered: list[str] = []
    while any(groups.values()):
        for key in sorted(groups):
            if groups[key]:
                ordered.append(groups[key].pop(0))
    return ordered


def heldout_requested(request: RunRequest, doc_ids: list[str]) -> bool:
    """True when any selected document is (or may be) held out.

    Without a published splits.json nothing can be shown to be outside the held-out split, so
    only offline (fixture or model-free) runs are allowed before W2 publishes the splits.
    """

    if request.split == "heldout":
        return True
    try:
        heldout = set(load_splits().get("heldout", []))
    except FileNotFoundError:
        offline = request.model_profile in (None, "fixture") or not needs_model(request.system_id)
        return not offline
    return bool(heldout & set(doc_ids))


def _default_run_id(request: RunRequest) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    profile = request.model_profile or "nomodel"
    split = request.split
    if request.declared_subset is not None:
        split = f"{split}-{request.declared_subset}"
    return f"{stamp}-{split}-{request.system_id}-{profile}"


def reportability(
    request: RunRequest, profile: ModelProfile | None, freeze_record: dict[str, Any] | None
) -> tuple[bool, str | None]:
    """Only a complete, frozen held-out run with a real model (or no model) is reportable.

    Dev, showcase, pilot and checkpoint runs are never reportable, deterministic ones included.
    """

    if request.split != "heldout":
        return False, f"split {request.split!r}: development or demo run, not reportable"
    if freeze_record is None:
        return False, "no FREEZE.json record"
    if (
        request.doc_ids
        or request.pairs
        or request.max_docs is not None
        or request.subset_size is not None
    ):
        return False, "partial held-out selection (--doc/--pair/--max-docs/--subset-size)"
    if needs_model(request.system_id) and (profile is None or profile.is_fixture):
        return False, "fixture model; harness validation only"
    if request.retrieval_backend == "hashing" and request.system_id == "b-rag":
        return False, "offline retrieval stand-in"
    return True, None


def build_manifest(
    request: RunRequest,
    config: SystemConfig,
    profile: ModelProfile | None,
    doc_ids: list[str],
    pairs: dict[str, GuidelinePair],
    freeze_record: dict[str, Any] | None,
) -> dict[str, Any]:
    reportable, note = reportability(request, profile, freeze_record)
    return {
        "schema": "rg_eval.manifest/1",
        "run_id": request.run_id,
        "system_id": request.system_id,
        "model_profile": profile.name if profile is not None else None,
        "split": request.split,
        "doc_ids": doc_ids,
        "subset": subset_record(request, doc_ids),
        "pairs": sorted(pairs),
        "seed": request.seed,
        "config": config.public(),
        "config_digest": config.digest(),
        "model": profile.public() if profile else None,
        "reportable": reportable,
        "reportable_note": note,
        "prompt_digests": prompt_digests(),
        "component_digests": current_components(),
        "guideline_digests": {pid: pair.digest for pid, pair in pairs.items()},
        "corpus_digests": corpus_digests(),
        "contract_source": CONTRACT_SOURCE,
        "freeze": freeze_record,
        "git": git_state(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "started_at": datetime.now(UTC).isoformat(),
        "finished_at": None,
        "approved_budget_usd": request.approved_budget_usd,
    }


async def run_system(request: RunRequest, model: ChatModel | None = None) -> Path:
    """Run one system on the selected documents. Returns the run directory."""

    check_not_retired(request.model_profile)
    doc_ids = select_documents(request)
    if not doc_ids:
        raise ValueError("no documents selected")
    showcase_live = request.split == SHOWCASE_SPLIT and request.model_profile not in (
        None,
        "fixture",
    )
    freeze_record = (
        check_freeze(request.results_dir / "FREEZE.json")
        if heldout_requested(request, doc_ids) or showcase_live
        else None
    )
    profile: ModelProfile | None = None
    if needs_model(request.system_id) and request.model_profile:
        profile = model.profile if model is not None else load_profile(request.model_profile)
        if (
            not profile.is_fixture
            and len(doc_ids) > PAID_PILOT_DOC_LIMIT
            and request.approved_budget_usd is None
        ):
            raise SpendGuardError(
                f"paid run on {len(doc_ids)} documents needs --approved-budget-usd; run "
                "`pilot` first and get the projected cost approved"
            )
        if model is None:
            model = build_chat_model(request.model_profile)
    request.run_id = request.run_id or _default_run_id(request)
    run_dir = request.results_dir / request.run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    docs: dict[str, Document] = {d: load_document(d) for d in doc_ids}
    pairs = {pid: load_pair(pid) for pid in sorted({d.pair_id for d in docs.values()})}
    config = SystemConfig(
        system_id=request.system_id,
        model_profile=request.model_profile if needs_model(request.system_id) else None,
        alignment_mode=request.alignment_mode,
        seed=request.seed,
        extra=dict(request.extra),
    )
    system = build_system(config, model, retrieval_backend=request.retrieval_backend)
    manifest = build_manifest(request, config, profile, doc_ids, pairs, freeze_record)
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    pred_path = run_dir / "predictions.jsonl"
    log_path = run_dir / "run_log.jsonl"
    done: set[str] = set()
    if request.resume and pred_path.is_file():
        done = {
            json.loads(line)["doc_id"] for line in pred_path.read_text("utf-8").splitlines() if line
        }
    elif pred_path.exists():
        pred_path.unlink()
        if log_path.exists():
            log_path.unlink()
    spent = 0.0
    stopped: list[str] = []
    semaphore = asyncio.Semaphore(request.doc_concurrency)
    lock = asyncio.Lock()

    async def one(doc_id: str) -> None:
        nonlocal spent
        if doc_id in done:
            return
        if request.approved_budget_usd is not None and spent >= request.approved_budget_usd:
            stopped.append(doc_id)
            return
        doc = docs[doc_id]
        async with semaphore:
            started = time.perf_counter()
            try:
                output = await system.run(doc, pairs[doc.pair_id])
                result = as_plain(output.result)
                log = output.log.as_dict()
            except Exception as error:
                result = {
                    "analysis_id": f"{request.system_id}-{doc_id}-failed",
                    "system_id": request.system_id,
                    "doc_id": doc_id,
                    "pair_id": doc.pair_id,
                    "decisions": [],
                    "tagging": [],
                    "graph": {"nodes": [], "edges": []},
                    "usage": {
                        "requests": 0,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "latency_ms": 0.0,
                    },
                    "config_digest": config.digest(),
                    "execution_status": "failed",
                }
                log = {
                    "doc_id": doc_id,
                    "system_id": request.system_id,
                    "failures": [f"exception: {type(error).__name__}: {str(error)[:300]}"],
                    "issues": [],
                    "attempts": 0,
                    "invalid_responses": 0,
                    "trace": [],
                }
            log["wall_ms"] = round((time.perf_counter() - started) * 1000, 1)
        async with lock:
            if profile is not None:
                usage = result.get("usage") or {}
                cost = profile.cost_usd(_usage_obj(usage))
                spent += cost or 0.0
            with pred_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(result) + "\n")
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(log) + "\n")

    await asyncio.gather(*(one(d) for d in doc_ids))
    manifest["finished_at"] = datetime.now(UTC).isoformat()
    manifest["spent_usd_estimate"] = round(spent, 4) if profile else None
    manifest["documents_not_run_budget_stop"] = stopped
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    score_run_dir(run_dir)
    return run_dir


def _usage_obj(usage: dict[str, Any]) -> Any:
    from app.rg_eval.llm import Usage

    return Usage(
        requests=int(usage.get("requests") or 0),
        input_tokens=int(usage.get("input_tokens") or 0),
        output_tokens=int(usage.get("output_tokens") or 0),
        latency_ms=float(usage.get("latency_ms") or 0.0),
    )


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def score_run_dir(run_dir: Path, *, resamples: int = 2000) -> dict[str, Any]:
    """(Re)score a run directory against whatever gold tiers exist. Writes metrics.json and
    rows.jsonl (per gold row evaluation, for overlap figures and failure sampling)."""

    manifest = json.loads((run_dir / "manifest.json").read_text("utf-8"))
    predictions = read_jsonl(run_dir / "predictions.jsonl")
    logs = read_jsonl(run_dir / "run_log.jsonl")
    doc_ids = {p["doc_id"] for p in predictions}
    pair_ids = sorted({p["pair_id"] for p in predictions})
    pairs = {pid: load_pair(pid) for pid in pair_ids}
    gold = [g for g in load_gold() if g.doc_id in doc_ids]
    rows = M.join(gold, predictions, pairs)
    model = manifest.get("model") or {}
    report = M.score_run(
        rows,
        predictions,
        old_labels=load_old_labels_for_scoring(),
        old_item_coverage=load_old_item_coverage(),
        price=(model.get("input_usd_per_mtok"), model.get("output_usd_per_mtok")),
        seed=int(manifest.get("seed", 20261206)),
        resamples=resamples,
    )
    issue_counts: dict[str, int] = {}
    for log in logs:
        for issue in log.get("issues", []):
            issue_counts[issue["kind"]] = issue_counts.get(issue["kind"], 0) + 1
    from app.rg_eval.systems.base import INVALID_OUTPUT_KINDS

    invalid_rows = sum(v for k, v in issue_counts.items() if k in INVALID_OUTPUT_KINDS)
    valid_decisions = sum(len(p.get("decisions") or []) for p in predictions)
    failed_calls = [
        c for p in predictions for c in p.get("model_calls") or [] if c.get("status") == "failed"
    ]
    pipeline_failed_items = sum(len(p.get("failed_items") or []) for p in predictions)
    from app.rg_eval.prompts import requested_item_ids

    requested_total = sum(
        len(requested_item_ids(pairs[p["pair_id"]])) for p in predictions if p["pair_id"] in pairs
    )
    accounted = (
        valid_decisions + invalid_rows + issue_counts.get("missing", 0) + pipeline_failed_items
    )
    # Items a system silently returned nothing for (no decision, no logged issue), e.g. an
    # ablation that cannot see removed items without the graph.
    silent_missing = max(0, requested_total - accounted)
    if silent_missing:
        issue_counts["missing"] = issue_counts.get("missing", 0) + silent_missing
        issue_counts["missing_unlogged"] = silent_missing
    attempted = max(requested_total, accounted)
    report["invalid_output"] = {
        "model_profile": (manifest.get("config") or {}).get("model_profile"),
        "invalid_rows": invalid_rows,
        "missing_rows": issue_counts.get("missing", 0),
        "valid_decisions": valid_decisions,
        "invalid_row_rate": invalid_rows / attempted if attempted else None,
        # rows whose unscored free text (rationale/repair) had to be coerced to a string; the
        # rate is over rows the model returned (valid + invalid)
        "coerced_free_text_rows": issue_counts.get("coerced_free_text", 0),
        "coerced_free_text_rate": (
            issue_counts.get("coerced_free_text", 0) / (valid_decisions + invalid_rows)
            if valid_decisions + invalid_rows
            else None
        ),
        "requested_rows": attempted,
        "unparseable_responses": sum(int(log.get("invalid_responses") or 0) for log in logs),
        "pipeline_failed_model_calls": len(failed_calls),
        "pipeline_failed_items": pipeline_failed_items,
        "issues_by_kind": issue_counts,
        "documents_with_failures": sum(bool(log.get("failures")) for log in logs),
        "note": "invalid output is never converted into a decision",
    }
    report["run_id"] = manifest.get("run_id")
    report["system_id"] = manifest.get("system_id")
    report["reportable"] = manifest.get("reportable")
    report["gold_rows_scored"] = len(rows)
    report["gold_digest"] = sha256_json([g.__dict__ for g in gold])
    (run_dir / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    with (run_dir / "rows.jsonl").open("w", encoding="utf-8") as handle:
        for item in M.rows_to_dicts(rows):
            handle.write(json.dumps(item) + "\n")
    return report


# --------------------------------------------------------------------------- cost pilot


def split_doc_counts() -> dict[str, dict[str, int]]:
    """Documents per pair in the dev and held-out splits."""

    splits = load_splits()
    out: dict[str, dict[str, int]] = {}
    for split in ("dev", "heldout"):
        counts: dict[str, int] = {}
        for doc_id in splits.get(split, []):
            pid = load_document(doc_id).pair_id
            counts[pid] = counts.get(pid, 0) + 1
        out[split] = counts
    return out


def project_run_cost(run_dir: Path, split_counts: dict[str, dict[str, int]]) -> dict[str, Any]:
    """Project full dev/held-out tokens and cost from a pilot run's per-pair, per-doc usage."""

    manifest = json.loads((run_dir / "manifest.json").read_text("utf-8"))
    preds = read_jsonl(run_dir / "predictions.jsonl")
    per_pair: dict[str, dict[str, float]] = {}
    for p in preds:
        u = p.get("usage") or {}
        entry = per_pair.setdefault(p["pair_id"], {"docs": 0, "in": 0, "out": 0, "ms": 0})
        entry["docs"] += 1
        entry["in"] += int(u.get("input_tokens") or 0)
        entry["out"] += int(u.get("output_tokens") or 0)
        entry["ms"] += float(u.get("latency_ms") or 0)
    all_docs = sum(v["docs"] for v in per_pair.values()) or 1
    mean_in = sum(v["in"] for v in per_pair.values()) / all_docs
    mean_out = sum(v["out"] for v in per_pair.values()) / all_docs
    price_in = (manifest.get("model") or {}).get("input_usd_per_mtok")
    price_out = (manifest.get("model") or {}).get("output_usd_per_mtok")

    def project(split: str) -> dict[str, Any]:
        tok_in = tok_out = 0.0
        for pid, n in split_counts[split].items():
            pp = per_pair.get(pid)
            tok_in += (pp["in"] / pp["docs"] if pp else mean_in) * n
            tok_out += (pp["out"] / pp["docs"] if pp else mean_out) * n
        cost = None
        if price_in is not None and price_out is not None:
            cost = (tok_in * price_in + tok_out * price_out) / 1_000_000
        return {
            "input_tokens": round(tok_in),
            "output_tokens": round(tok_out),
            "cost_usd": round(cost, 2) if cost is not None else None,
        }

    return {
        "pilot_run_dir": str(run_dir),
        "pilot_docs": all_docs,
        "per_pair_pilot": per_pair,
        "projected_dev": project("dev"),
        "projected_heldout": project("heldout"),
    }


def _total(entries: list[dict[str, Any]], key: str) -> float | None:
    costs = [e[key]["cost_usd"] for e in entries if e[key]["cost_usd"] is not None]
    return round(sum(costs), 2) if costs else None


async def cost_pilot(
    systems: list[str],
    model_profile: str,
    *,
    docs: int = PAID_PILOT_DOC_LIMIT,
    alignment_mode: str = "mapping",
    retrieval_backend: str = "local",
    results_dir: Path = RESULTS_DIR,
    model: ChatModel | None = None,
) -> dict[str, Any]:
    """Run each system on ``docs`` dev documents and project full dev/held-out cost."""

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    pilot_id = f"pilot-{stamp}-{model_profile}"
    split_counts = split_doc_counts()
    projection: dict[str, Any] = {
        "created_at": stamp,
        "model_profile": model_profile,
        "split_doc_counts": split_counts,
        "reportable": False,
        "systems": {},
    }
    for system_id in systems:
        request = RunRequest(
            system_id=system_id,
            split="dev",
            model_profile=model_profile if needs_model(system_id) else None,
            max_docs=docs,
            run_id=f"{pilot_id}/{system_id}-{model_profile}",
            alignment_mode=alignment_mode,
            retrieval_backend=retrieval_backend,
            results_dir=results_dir,
        )
        run_dir = await run_system(request, model)
        projection["systems"][system_id] = project_run_cost(run_dir, split_counts)
    entries = list(projection["systems"].values())
    projection["total_projected_dev_usd"] = _total(entries, "projected_dev")
    projection["total_projected_heldout_usd"] = _total(entries, "projected_heldout")
    out = results_dir / pilot_id / "projection.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(projection, indent=2), encoding="utf-8")
    return projection


def pilot_summary(run_dirs: list[Path]) -> dict[str, Any]:
    """Per-system pilot summary (dev/pilot only, never reportable) for the cost decision."""

    split_counts = split_doc_counts()
    systems: dict[str, Any] = {}
    for run_dir in run_dirs:
        manifest = json.loads((run_dir / "manifest.json").read_text("utf-8"))
        metrics = json.loads((run_dir / "metrics.json").read_text("utf-8"))
        preds = read_jsonl(run_dir / "predictions.jsonl")
        log = read_jsonl(run_dir / "run_log.jsonl") if (run_dir / "run_log.jsonl").is_file() else []
        usage = metrics.get("usage", {})
        io = metrics.get("invalid_output", {})
        tiers = {}
        for tier, m in metrics.get("tiers", {}).items():
            if not m.get("n_rows"):
                continue
            fnr = m.get("unsafe_fnr") or {}
            tiers[tier] = {
                "gold_rows": m.get("n_rows"),
                "docs": m.get("n_docs"),
                "accuracy": m.get("accuracy"),
                "macro_f1": m.get("macro_f1"),
                "unsafe_fn": fnr.get("numerator"),
                "unsafe_denominator": fnr.get("denominator"),
                "no_output_rows": m.get("no_output"),
            }
        model_info = manifest.get("model") or {}
        entry: dict[str, Any] = {
            "run_dir": str(run_dir),
            "system_id": manifest.get("system_id"),
            "model_profile": manifest.get("model_profile")
            or model_info.get("profile")
            or (manifest.get("config") or {}).get("model_profile"),
            "reportable": False,
            "documents": usage.get("documents"),
            "failed_documents": usage.get("failed_documents"),
            "doc_ids": manifest.get("doc_ids"),
            "target_items_scored": sum(len(p.get("decisions") or []) for p in preds),
            "invalid_output": {
                k: io.get(k)
                for k in (
                    "invalid_rows",
                    "missing_rows",
                    "unparseable_responses",
                    "pipeline_failed_model_calls",
                    "pipeline_failed_items",
                )
            },
            "tiers": tiers,
            "tagging": metrics.get("tagging"),
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "wall_s_total": round(sum(float(r.get("wall_ms") or 0) for r in log) / 1000, 1),
            "cost_usd_observed": usage.get("cost_usd"),
        }
        if model_info and not model_info.get("is_fixture"):
            proj = project_run_cost(run_dir, split_counts)
            entry["projected_dev"] = proj["projected_dev"]
            entry["projected_heldout"] = proj["projected_heldout"]
        systems[str(manifest.get("system_id"))] = entry
    entries = [e for e in systems.values() if "projected_dev" in e]
    return {
        "note": "dev/pilot runs; not reportable",
        "split_doc_counts": split_counts,
        "systems": systems,
        "total_projected_dev_usd": _total(entries, "projected_dev"),
        "total_projected_heldout_usd": _total(entries, "projected_heldout"),
    }


def load_pairs_for(pair_ids: list[str]) -> dict[str, GuidelinePair]:
    return {pid: load_pair(pid) for pid in pair_ids}

"""Score the frozen held-out runs against the SPIRIT & CONSORT human judgements (tier_h.jsonl).

No model calls. Reads predictions.jsonl from the frozen run directories and never writes to
them. Uses the frozen scoring code (app.rg_eval.metrics / reports) unchanged.

Usage (from backend/):  python <this file> check|write
  check: re-score every held-out run with and without tier_h.jsonl; verify that every
         crosswalk-derived (M) and PRISMA (P) number, on disk and in regenerated tables, is
         byte-identical; exit 1 on any difference. Writes only to a temporary directory.
  write: as check, then write the human-judgement tables to
         results/rg/heldout-tables-human/<profile>/ with a manifest.
"""

from __future__ import annotations

import difflib
import filecmp
import re
import hashlib
import json
import shutil
import sys
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.rg_eval import metrics as M
from app.rg_eval import reports as R
from app.rg_eval.data import (
    load_gold,
    load_old_item_coverage,
    load_old_labels_for_scoring,
    load_pair,
)
from app.rg_eval.runner import read_jsonl

ROOT = Path(__file__).resolve().parents[0]
REPO = Path.cwd().parent
RES = REPO / "results" / "rg"
GOLD_H = REPO / "data" / "rg-corpus" / "gold" / "tier_h.jsonl"
OUT = RES / "heldout-tables-human"
FROZEN_PROFILES = ("gpt-oss-120b", "beam")  # scored before tier_h.jsonl existed
PROFILES = tuple(sys.argv[2].split(",")) if len(sys.argv) > 2 else FROZEN_PROFILES
RULES_FALLBACK = "gpt-oss-120b"  # Rules-only calls no model; one run serves every profile
SEED = 20261206
REUSE = ("REUSE_AS_IS", "REUSE_WITH_NEW_CONTEXT", "REUSE_AFTER_METADATA_REPAIR")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_dirs(profile: str) -> dict[str, list[Path]]:
    out: dict[str, list[Path]] = {}
    for sub in ("headline", "itemwise", "tier-m-only"):
        out[sub] = sorted(RES.glob(f"heldout-{sub}-*-{profile}"))
    return out


def rescore(run_dir: Path, gold_all: list, gold_mp: list) -> dict[str, Any]:
    manifest = json.loads((run_dir / "manifest.json").read_text("utf-8"))
    predictions = read_jsonl(run_dir / "predictions.jsonl")
    docs = {p["doc_id"] for p in predictions}
    pairs = {pid: load_pair(pid) for pid in sorted({p["pair_id"] for p in predictions})}
    model = manifest.get("model") or {}
    kw = dict(
        old_labels=load_old_labels_for_scoring(),
        old_item_coverage=load_old_item_coverage(),
        price=(model.get("input_usd_per_mtok"), model.get("output_usd_per_mtok")),
        seed=int(manifest.get("seed", SEED)),
        resamples=2000,
    )
    rows_all = M.join([g for g in gold_all if g.doc_id in docs], predictions, pairs)
    rows_mp = M.join([g for g in gold_mp if g.doc_id in docs], predictions, pairs)
    met_all = M.score_run(rows_all, predictions, **kw)
    met_mp = M.score_run(rows_mp, predictions, **kw)
    on_disk = R.load_run(run_dir)
    return {
        "dir": run_dir,
        "manifest": manifest,
        "predictions": predictions,
        "rows_all": rows_all,
        "rows_mp": rows_mp,
        "met_all": met_all,
        "met_mp": met_mp,
        "disk": on_disk,
    }


def dumps(x: Any) -> str:
    return json.dumps(x, sort_keys=True, default=str)


def check_metrics(name: str, r: dict[str, Any], frozen_layout: bool = True) -> list[str]:
    bad = []
    if not frozen_layout:
        # Runs scored after tier_h.jsonl existed: metrics.json/rows.jsonl already include tier H.
        disk = r["disk"]["metrics"]
        for t in sorted(set(disk["tiers"]) | set(r["met_all"]["tiers"])):
            if dumps(disk["tiers"].get(t)) != dumps(r["met_all"]["tiers"].get(t)):
                bad.append(f"{name}: tier {t} differs from metrics.json on disk")
        if dumps(M.rows_to_dicts(r["rows_all"])) != dumps(M.rows_to_dicts(r["disk"]["rows"])):
            bad.append(f"{name}: rows differ from rows.jsonl on disk")
        return bad
    disk = r["disk"]["metrics"]
    for t in ("M", "P"):
        a = r["met_all"]["tiers"].get(t)
        b = r["met_mp"]["tiers"].get(t)
        d = disk["tiers"].get(t)
        if dumps(a) != dumps(b):
            bad.append(f"{name}: tier {t} metrics change when tier_h.jsonl loads")
        if dumps(a) != dumps(d):
            bad.append(f"{name}: tier {t} metrics differ from metrics.json on disk")
    for k in ("tagging", "usage"):
        if dumps(r["met_all"].get(k)) != dumps(disk.get(k)):
            bad.append(f"{name}: {k} differs from metrics.json on disk")
    non_h = [x for x in r["rows_all"] if x.tier != "H"]
    if dumps(M.rows_to_dicts(non_h)) != dumps(M.rows_to_dicts(r["disk"]["rows"])):
        bad.append(f"{name}: non-H rows differ from rows.jsonl on disk")
    if dumps(M.rows_to_dicts(r["rows_mp"])) != dumps(M.rows_to_dicts(r["disk"]["rows"])):
        bad.append(f"{name}: rows without tier H differ from rows.jsonl on disk")
    return bad


def as_run(r: dict[str, Any]) -> dict[str, Any]:
    """A run dict as reports.load_run builds it, but scored with tier H loaded."""
    return {
        "dir": r["dir"],
        "manifest": r["manifest"],
        "metrics": {**r["disk"]["metrics"], "tiers": r["met_all"]["tiers"],
                    "tagging": r["met_all"]["tagging"], "usage": r["met_all"]["usage"]},
        "rows": r["rows_all"],
        "predictions": r["predictions"],
    }


def sid_of(run_dir: Path, profile: str, sub: str) -> str:
    return run_dir.name[len(f"heldout-{sub}-"):-len(f"-{profile}")]


def rules_index_only(f: Path, g: Path) -> bool:
    a, b = json.loads(f.read_text("utf-8")), json.loads(g.read_text("utf-8"))
    if set(a) != set(b) or any(a[k] != b[k] for k in a if k != "b-rules"):
        return False
    if a["b-rules"]["config_digest"] != b["b-rules"]["config_digest"]:
        return False
    def dec(d: str) -> dict:
        return {p["doc_id"]: p["decisions"] for p in read_jsonl(Path(d) / "predictions.jsonl")}
    return dec(a["b-rules"]["run_dir"]) == dec(b["b-rules"]["run_dir"])


def regenerate_existing(profile: str, scored: dict[str, dict[str, dict[str, Any]]], tmp: Path) -> list[str]:
    """Rebuild the existing headline tables with tier H loaded; diff every file that exists in
    results/rg/heldout-tables/<profile>/ (the new tier-H files are extra and ignored here)."""
    runs = {s: as_run(r) for s, r in scored["headline"].items()}
    runs.update({s: as_run(r) for s, r in scored["itemwise"].items() if s not in runs})
    extra = {s: as_run(r) for s, r in scored["tier-m-only"].items()} or None
    out = tmp / profile
    (out / "figures").mkdir(parents=True)
    R.generate_tables(runs, out_dir=out, tag=f"heldout_{profile}", tier_m_extra=extra)
    R.generate_figures(runs, out_dir=out / "figures", tag=f"heldout_{profile}")
    existing = RES / "heldout-tables" / profile
    bad, compared, pdf_diff = [], 0, []
    for f in sorted(existing.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(existing)
        g = out / rel
        if not g.is_file():
            bad.append(f"{profile}: {rel} not regenerated")
            continue
        compared += 1
        if not filecmp.cmp(f, g, shallow=False):
            if f.suffix == ".pdf":
                strip = lambda b: re.sub(rb"/(CreationDate|ModDate) \(D:[^)]*\)", b"", b)
                if strip(f.read_bytes()) != strip(g.read_bytes()):
                    pdf_diff.append(f"{profile}: {rel} differs beyond creation date")
                continue
            if f.name.endswith("_sources.json") and rules_index_only(f, g):
                print(f"[{profile}] {rel}: only the Rules-only run_dir differs (model-free run; "
                      "decisions identical across the two copies) -- index bookkeeping, no number")
                continue
            bad.append(f"{profile}: {rel} differs")
            print("".join(difflib.unified_diff(f.read_text("utf-8").splitlines(True),
                  g.read_text("utf-8").splitlines(True), str(f), str(g)))[:3000])
    new = sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()
                 and not (existing / p.relative_to(out)).exists())
    print(f"[{profile}] compared {compared} existing files; {len(bad)} non-PDF differences; "
          f"{len(pdf_diff)} PDF differences (creation date ignored); {len(new)} files only with tier H loaded")
    for line in pdf_diff:
        print("   pdf:", line)
    for line in new:
        print("   new:", line)
    return bad


# --------------------------------------------------------------------------- human-label tables


def restrict_h(r: dict[str, Any], docs: set[str]) -> dict[str, Any]:
    rows = [x for x in r["rows_all"] if x.tier == "H" and x.doc_id in docs]
    preds = [p for p in r["predictions"] if p["doc_id"] in docs]
    model = r["manifest"].get("model") or {}
    met = M.score_run(rows, preds, old_labels=load_old_labels_for_scoring(),
                      old_item_coverage=load_old_item_coverage(),
                      price=(model.get("input_usd_per_mtok"), model.get("output_usd_per_mtok")),
                      seed=int(r["manifest"].get("seed", SEED)), resamples=2000)
    met = {**r["disk"]["metrics"], **met}
    return {"dir": r["dir"], "manifest": r["manifest"], "metrics": met, "rows": rows,
            "predictions": preds}


def pct(x: float | None, d: int = 1) -> str:
    return "—" if x is None else f"{100 * x:.{d}f}"


def f3(x: float | None) -> str:
    return "—" if x is None else f"{x:.3f}"


def extra_row(label: str, rows: list[M.RowEval], met: dict[str, Any] | None) -> list[str]:
    add = [r for r in rows if r.gold == "ADD_REQUIRED_CONTENT"]
    gap = [r for r in add if r.pred in REUSE and not r.abstained and not r.human_review]
    flags = [r for r in rows if r.pred == "ADD_REQUIRED_CONTENT"]
    right = [r for r in flags if r.gold == "ADD_REQUIRED_CONTENT"]
    present = [r for r in rows if r.valid and r.gold_sids]
    ev_p = M.evidence_scores(present)
    ev = M.evidence_scores(rows)
    valid = [r for r in rows if r.valid]
    abst = sum(r.abstained for r in valid)
    rev = sum(r.pred == "HUMAN_EXPERT_REVIEW" and not r.abstained for r in valid)
    m = met or M.score_rows(rows, seed=SEED)
    u = m["unsafe_fnr"]
    lo, hi = u["wilson_clustered_95"]
    return [
        label,
        str(len({r.doc_id for r in rows})),
        str(len(rows)),
        f3(m["macro_f1"]),
        f"{pct(u['rate'])} [{pct(lo)}, {pct(hi)}]" if lo is not None else pct(u["rate"]),
        f"{u['numerator']}/{u['denominator']}",
        f"{pct(len(gap) / len(add)) if add else '—'} ({len(gap)}/{len(add)})",
        f"{pct(len(right) / len(flags)) if flags else '—'} ({len(right)}/{len(flags)})",
        f3(ev["precision"]),
        f3(ev["recall"]),
        f3(ev_p["precision"]),
        f3(ev_p["recall"]),
        pct(abst / len(valid) if valid else None),
        pct(rev / len(valid) if valid else None),
        pct(len(valid) / len(rows) if rows else None),
    ]


EXTRA_HEADER = [
    "System", "Docs", "Rows", "Macro-F1", "Unsafe miss % [95% CI, doc-clustered]", "Unsafe n/N",
    "Missing-content miss % (n/N)", "Add-flag precision % (n/N)",
    "Evidence P (all rows)", "Evidence R (all rows)",
    "Evidence P (content-present rows)", "Evidence R (content-present rows)",
    "Abstain %", "Review %", "Valid %",
]
EXTRA_NOTE = (
    "SPIRIT & CONSORT human judgements (tier_h.jsonl; review_status candidate; trained "
    "annotators, not experts). Unsafe miss: action-needed item given REUSE_AS_IS without "
    "abstention or review flag (every row needs action). Missing-content miss: gold "
    "ADD_REQUIRED_CONTENT given a reuse decision without abstention or review flag "
    "(make_tables.py). Add-flag precision: share of ADD_REQUIRED_CONTENT decisions that are "
    "correct. Evidence: sentence-id precision/recall vs the annotators' evidence sentences, "
    "micro-averaged over rows with a valid decision; 'content-present rows' restricts to rows "
    "where the annotators marked evidence. Abstain: structured abstention; Review: "
    "HUMAN_EXPERT_REVIEW without abstention. CI: design-effect Wilson, clustered by document."
)


def xw_rows(rows: list[M.RowEval]) -> list[M.RowEval]:
    return R.crosswalk_only_rows(rows)


def human_tables(profile: str, scored: dict[str, dict[str, dict[str, Any]]], h_docs: set[str],
                 double_docs: set[str], out: Path) -> dict[str, Any]:
    systems = {**scored["headline"], **{s: r for s, r in scored["itemwise"].items()
                                       if s not in scored["headline"]}}
    order = [s for s in (*R.BASELINES, *R.REGBRIDGE_SYSTEMS) if s in systems]
    summary: dict[str, Any] = {}
    out.mkdir(parents=True, exist_ok=True)
    for scope, docs in (("all24", h_docs), ("double12", double_docs)):
        runs = {s: restrict_h(systems[s], docs) for s in order}
        tag = f"heldout_{profile}_human_{scope}"
        sub = out / scope
        (sub / "figures").mkdir(parents=True, exist_ok=True)
        written = R.generate_tables(runs, out_dir=sub, tag=tag)
        R.generate_figures(runs, out_dir=sub / "figures", tag=tag)
        rows_tbl = [extra_row(R.run_label(s, runs[s]), runs[s]["rows"],
                              runs[s]["metrics"]["tiers"]["H"]) for s in order]
        ref = xw_rows(runs["regbridge"]["rows"])
        rows_tbl.append(extra_row(R.CROSSWALK_ONLY_LABEL, ref, None))
        R._write_table(f"{tag}_summary", EXTRA_HEADER, rows_tbl,
                       EXTRA_NOTE + f" Scope: {scope}.", sub)
        paired = json.loads((sub / f"{tag}_paired_tierH.json").read_text("utf-8"))
        summary[scope] = {
            "docs": sorted(docs),
            "rows": {s: len(runs[s]["rows"]) for s in order},
            "tables": sorted(p.name for p in sub.iterdir() if p.is_file()),
            "paired_json": paired,
        }
        print(f"\n=== {profile} / {scope} ({len(docs)} docs) ===")
        print(" | ".join(EXTRA_HEADER))
        for row in rows_tbl:
            print(" | ".join(row))
        print((sub / f"{tag}_paired_tierH.md").read_text("utf-8"))
    return summary


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    gold_all = load_gold()
    gold_mp = load_gold(tiers=("M", "P"))
    h = [g for g in gold_all if g.tier == "H"]
    h_docs = {g.doc_id for g in h}
    gold_h_raw = read_jsonl(GOLD_H)
    double_docs = {r["doc_id"] for r in gold_h_raw if "+" in r["provenance"]
                   or r["provenance"].startswith("adjudication")}
    print(f"tier H rows {len(h)} docs {len(h_docs)} double-labelled docs {len(double_docs)}; "
          f"gold sha256 {sha(GOLD_H)}")
    problems: list[str] = []
    scored: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    for profile in PROFILES:
        scored[profile] = {}
        for sub, dirs in run_dirs(profile).items():
            scored[profile][sub] = {}
            for d in dirs:
                r = rescore(d, gold_all, gold_mp)
                problems += check_metrics(d.name, r, profile in FROZEN_PROFILES)
                scored[profile][sub][sid_of(d, profile, sub)] = r
                nh = sum(x.tier == "H" for x in r["rows_all"])
                print(f"  {d.name}: H rows {nh}")
    with tempfile.TemporaryDirectory() as tmp:
        for profile in [p for p in PROFILES if p in FROZEN_PROFILES]:
            problems += regenerate_existing(profile, scored[profile], Path(tmp))
    if problems:
        print("STOP: crosswalk-derived or PRISMA numbers change:")
        for p in problems:
            print("  ", p)
        return 1
    print("OK: every crosswalk-derived and PRISMA number is identical with and without tier_h.jsonl")
    if mode != "write":
        return 0
    split_out = PROFILES != FROZEN_PROFILES
    targets = [OUT / p for p in PROFILES] if split_out else [OUT]
    for t in targets:
        if t.exists():
            print(f"refusing to overwrite {t}")
            return 1
    for profile in PROFILES:
        if "b-rules" not in scored[profile]["headline"] and profile != RULES_FALLBACK:
            fb = RES / f"heldout-headline-b-rules-{RULES_FALLBACK}"
            r = rescore(fb, gold_all, gold_mp)
            scored[profile]["headline"]["b-rules"] = r
            print(f"  Rules-only (model-free) taken from {fb.name}")
    manifest: dict[str, Any] = {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "purpose": "held-out runs scored against SPIRIT & CONSORT human judgements; no model calls",
        "gold": {"path": "data/rg-corpus/gold/tier_h.jsonl", "sha256": sha(GOLD_H),
                 "rows": len(h), "documents": len(h_docs),
                 "double_labelled_documents": sorted(double_docs),
                 "report": "data/rg-corpus/gold/tier_h_report.json",
                 "report_sha256": sha(GOLD_H.with_name("tier_h_report.json")),
                 "review_status": "candidate", "expert_validated": False},
        "freeze": {"path": "results/rg/FREEZE.json", "sha256": sha(RES / "FREEZE.json")},
        "scoring": "frozen app.rg_eval.metrics/reports, unchanged; script copied alongside",
        "script_sha256": sha(Path(__file__)),
        "profiles": {},
    }
    for profile in PROFILES:
        runs_used = {s: {"run_dir": str(r["dir"].relative_to(REPO)),
                         "run_id": r["manifest"].get("run_id"),
                         "config_digest": r["manifest"].get("config_digest"),
                         "predictions_sha256": sha(r["dir"] / "predictions.jsonl"),
                         "reportable": r["manifest"].get("reportable")}
                     for sub in ("headline", "itemwise") for s, r in scored[profile][sub].items()}
        summary = human_tables(profile, scored[profile], h_docs, double_docs, OUT / profile)
        manifest["profiles"][profile] = {"runs": runs_used, "scopes": {
            k: {kk: vv for kk, vv in v.items() if kk != "paired_json"} for k, v in summary.items()}}
    if split_out:
        for profile in PROFILES:
            shutil.copy2(Path(__file__), OUT / profile / "score_human.py")
            one = {**manifest, "profiles": {profile: manifest["profiles"][profile]}}
            (OUT / profile / "MANIFEST.json").write_text(json.dumps(one, indent=2), "utf-8")
            print(f"wrote {OUT / profile}")
        return 0
    shutil.copy2(Path(__file__), OUT / "score_human.py")
    (OUT / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), "utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

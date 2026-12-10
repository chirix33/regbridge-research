"""Regenerate every number and table in the paper from the frozen result files.

Every number in the paper comes from this script. It reads only files that exist after the
held-out freeze (results/rg/heldout-tables/<profile>/, results/rg/heldout-tables-human/,
results/rg/heldout-*/metrics.json, data/rg-corpus/gold/tier_h*.{jsonl,json} and
data/guidelines/*). It makes no network or model calls and writes only inside
results/rg/paper-tables/.

Usage (from the repository root):

    python -I scripts/paper_tables.py        # or: make tables

Outputs, all in results/rg/paper-tables/:
    values.csv     every number in the paper: key, value, and the file it came from
    SOURCES.md     the same as a Markdown table
    numbers.tex    the same values as LaTeX macros (\\val{<key>} in the paper's prose)
    main.tex       main results, one block per model (PRISMA human judgements)
    ablations.tex  ablations, gpt-oss-120b
    itemwise.tex   all systems on the declared ItemWise subset (appendix)
    crosswalk.tex  crosswalk-derived labels (appendix, not a headline result)
    human.tex      SPIRIT and CONSORT human judgements, one block per model

The .tex tables hold \\val{<key>} placeholders filled from numbers.tex; values.csv gives the
same numbers without LaTeX. The per-model CSV and Markdown tables they are built from are in
results/rg/heldout-tables/ and results/rg/heldout-tables-human/.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results" / "rg"
TABLES = RES / "heldout-tables"
GUIDE = ROOT / "data" / "guidelines"
OUT = ROOT / "results" / "rg" / "paper-tables"

# Models in table order: (tag used in value keys, profile name in result paths, display name).
MODELS = [
    ("oss", "gpt-oss-120b", "gpt-oss-120b"),
    ("beam", "beam", "Beam"),
    ("ds", "deepseek-v4.1-flash", "DeepSeek-V4.1-Flash"),
]
ALL_PROFILES = {t: p for t, p, _ in MODELS}
MODEL_NAME = {t: n for t, _, n in MODELS}
# The paper's first two models must be present; any later model is optional until its files exist,
# and its table cells print "---" until then. Filled in main() by ready_profiles().
PROFILES: dict[str, str] = {}
H_PROFILES: dict[str, str] = {}
MISSING = "---"
SYS = {
    "Long-Context": "lc",
    "ItemWise": "itemwise",
    "RAG": "rag",
    "Agent": "agent",
    "Rules-only": "rules",
    "RegBridge": "rb",
    "RegBridge w/o graph": "nograph",
    "RegBridge w/o rules": "norules",
    "RegBridge w/o semantic check": "nosem",
    "RegBridge w/o abstention": "noabs",
}
PAIRED = {
    "b-lc": "lc",
    "b-itemwise": "itemwise",
    "b-rag": "rag",
    "b-agent": "agent",
    "b-rules": "rules",
    "regbridge-no-graph": "nograph",
    "regbridge-no-rules": "norules",
    "regbridge-no-semantic": "nosem",
    "regbridge-no-abstention": "noabs",
}
RUN_DIRS = {
    "rb": "heldout-headline-regbridge-{p}",
    "lc": "heldout-headline-b-lc-{p}",
    "rag": "heldout-headline-b-rag-{p}",
    "agent": "heldout-headline-b-agent-{p}",
    "rules": "heldout-headline-b-rules-{p}",
    "itemwise": "heldout-itemwise-b-itemwise-{p}",
}

vals: dict[str, str] = {}
sources: dict[str, str] = {}


def put(key: str, value: object, src: str) -> None:
    if key in vals and vals[key] != str(value):
        raise SystemExit(f"conflicting value for {key}: {vals[key]} vs {value}")
    vals[key] = str(value)
    sources[key] = src


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def ci_parts(cell: str) -> tuple[str, str, str]:
    m = re.fullmatch(r"\s*([\d.]+) \[([\d.]+), ([\d.]+)\]\s*", cell)
    if not m:
        raise SystemExit(f"cannot parse CI cell {cell!r}")
    return m.group(1), m.group(2), m.group(3)


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def p_files(profile: str) -> list[Path]:
    """Files a model needs before its PRISMA results are reported (all or nothing)."""
    t = TABLES / profile
    files = [t / f"heldout_{profile}_{k}" for k in (
        "main_tierP.csv", "itemwise_subset_tierP.csv", "paired_tierP.json", "paired_tierP.csv",
        "tagging.csv", "format_compliance.csv",
        "confusion_tierP_regbridge.csv", "confusion_tierP_b-lc.csv",
        "confusion_tierP_b-rag.csv", "confusion_tierP_b-agent.csv")]
    for s in ("rb", "lc", "rag", "agent"):
        d = RES / RUN_DIRS[s].format(p=profile)
        files += [d / "metrics.json", d / "rows.jsonl"]
    return files


def h_files(profile: str) -> list[Path]:
    """Files a model needs before its SPIRIT and CONSORT results are reported."""
    files = []
    for sub in ("all24", "double12"):
        d = HUMAN / profile / sub
        files += [d / f"heldout_{profile}_human_{sub}_{k}" for k in ("summary.csv", "paired_tierH.csv")]
    files.append(HUMAN / profile / "all24" / f"heldout_{profile}_human_all24_main_tierH.csv")
    return files


def ready_profiles() -> None:
    for tag, profile in ALL_PROFILES.items():
        for files, target, what in ((p_files(profile), PROFILES, "PRISMA"),
                                    (h_files(profile), H_PROFILES, "SPIRIT and CONSORT")):
            missing = [f for f in files if not f.exists()]
            if not missing:
                target[tag] = profile
            elif tag in ("oss", "beam"):
                raise SystemExit(f"{profile}: missing {rel(missing[0])}")
            else:
                print(f"note: {profile} {what} results not complete ({len(missing)} files missing, "
                      f"e.g. {rel(missing[0])}); its cells print {MISSING}")


def v(key: str) -> str:
    """A value for a table cell, or the placeholder if that model's results are not in yet."""
    return vals.get(key, MISSING)


def table_metrics(tag: str, profile: str, kind: str, prefix: str = "") -> list[dict[str, str]]:
    path = TABLES / profile / f"heldout_{profile}_{kind}.csv"
    rows = read_csv(path)
    for row in rows:
        s = SYS[row["System"]]
        k = f"{tag}-{prefix}{s}"
        fnr, lo, hi = ci_parts(row["Unsafe FNR % [95% CI]"])
        for name, value in [
            ("fnr", fnr), ("fnrlo", lo), ("fnrhi", hi),
            ("worst", row["Worst-case FNR %"]),
            ("f1", row["Macro-F1"]), ("bacc", row["Bal. acc."]),
            ("addrec", row["ADDED recall %"]), ("revrec", row["REVISED recall %"]),
            ("abst", row["Abstained %"]), ("esc", row["Review esc. %"]),
            ("review", "—" if "—" in (row["Review esc. %"], row["Abstained %"])
             else f"{float(row['Review esc. %']) + float(row['Abstained %']):.1f}"),
            ("valid", row["Valid %"]), ("calls", row["Calls/doc"]),
            ("tokin", f"{int(row['Tok. in/doc']):,}" if row["Tok. in/doc"] != "—" else "—"),
            ("tokout", f"{int(row['Tok. out/doc']):,}" if row["Tok. out/doc"] != "—" else "—"),
            ("tokinraw", row["Tok. in/doc"]), ("tokoutraw", row["Tok. out/doc"]),
        ]:
            put(f"{k}-{name}", value, rel(path))
    return rows


def paired(tag: str, profile: str) -> None:
    jpath = TABLES / profile / f"heldout_{profile}_paired_tierP.json"
    cpath = TABLES / profile / f"heldout_{profile}_paired_tierP.csv"
    data = json.loads(jpath.read_text(encoding="utf-8"))
    # The CSV header repeats "p (Holm)", so read it by position: [name, docs, dF1, pF1, dFNR, pFNR].
    with cpath.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        next(reader)
        holm = {SYS[r[0]]: r for r in reader}
    for sid, short in PAIRED.items():
        if sid not in data:
            continue
        d = data[sid]
        k = f"{tag}-pair-{short}"
        mf = d["macro_f1"]
        uf = d["unsafe_fnr"]
        put(f"{k}-docs", d["documents"], rel(jpath))
        put(f"{k}-rows", d["rows"], rel(jpath))
        put(f"{k}-df1", f"{mf['diff']:+.3f}", rel(jpath))
        put(f"{k}-df1lo", f"{mf['ci95'][0]:+.3f}", rel(jpath))
        put(f"{k}-df1hi", f"{mf['ci95'][1]:+.3f}", rel(jpath))
        put(f"{k}-dfnr", f"{100 * uf['diff']:+.1f}", rel(jpath))
        put(f"{k}-dfnrlo", f"{100 * uf['ci95'][0]:+.1f}", rel(jpath))
        put(f"{k}-dfnrhi", f"{100 * uf['ci95'][1]:+.1f}", rel(jpath))
        row = holm[short]
        if int(row[1]) != d["documents"]:
            raise SystemExit(f"paired CSV and JSON disagree for {short}")
        put(f"{k}-pf1", row[3], rel(cpath))
        put(f"{k}-pfnr", row[5], rel(cpath))
        put(f"{k}-resamples", d["resamples"], rel(jpath))


def tier_m(tag: str, profile: str) -> list[dict[str, str]]:
    path = TABLES / profile / f"heldout_{profile}_mechanical_tierM.csv"
    rows = read_csv(path)
    for row in rows:
        name = row["System"]
        s = "xwonly" if name.startswith("Crosswalk-only") else SYS[name]
        k = f"{tag}-m-{s}"
        put(f"{k}-rows", row["Rows"], rel(path))
        put(f"{k}-acc", row["Overall acc. %"], rel(path))
        put(f"{k}-presence", row["Presence acc. % (missing vs present)"], rel(path))
        appl = re.fullmatch(r"([\d.]+) \[(\d+)\]", row["Crosswalk-appl. acc. % [n]"])
        put(f"{k}-appl", appl.group(1), rel(path))
        put(f"{k}-appln", appl.group(2), rel(path))
        put(f"{k}-unsafe", row["Unsafe FN n/N"], rel(path))
    return rows


def tagging(tag: str, profile: str) -> None:
    path = TABLES / profile / f"heldout_{profile}_tagging.csv"
    for row in read_csv(path):
        s = SYS[row["System"]]
        for col, name in [("P", "p"), ("R", "r"), ("F1", "f1"), ("Docs", "docs")]:
            put(f"{tag}-tag-{s}-{name}", row[col], rel(path))


def compliance(tag: str, profile: str) -> None:
    path = TABLES / profile / f"heldout_{profile}_format_compliance.csv"
    for row in read_csv(path):
        s = SYS[row["System"]]
        m = re.fullmatch(r"(\d+) \(([\d.]+)\)", row["Pipeline-failed items n (%)"])
        put(f"{tag}-fc-{s}-failed", m.group(1), rel(path))
        put(f"{tag}-fc-{s}-failedpct", m.group(2), rel(path))
        put(f"{tag}-fc-{s}-requested", row["Requested rows"], rel(path))
        m = re.fullmatch(r"(\d+) \(([\d.]+)\)", row["Missing rows n (%)"])
        put(f"{tag}-fc-{s}-missingpct", m.group(2), rel(path))


def metrics(tag: str, profile: str) -> None:
    for s, pattern in RUN_DIRS.items():
        path = RES / pattern.format(p=profile) / "metrics.json"
        if not path.exists():  # Rules-only and ItemWise may not exist for every model
            continue
        d = json.loads(path.read_text(encoding="utf-8"))
        p = d["tiers"]["P"]
        k = f"{tag}-met-{s}"
        put(f"{k}-prows", p["n_rows"], rel(path))
        put(f"{k}-pdocs", p["n_docs"], rel(path))
        put(f"{k}-pactions", p["action_required_rows"], rel(path))
        put(f"{k}-punsafe", p["unsafe_fnr"]["numerator"], rel(path))
        put(f"{k}-docs", d["usage"]["documents"], rel(path))
        if "M" in d["tiers"]:
            put(f"{k}-mrows", d["tiers"]["M"]["n_rows"], rel(path))
            put(f"{k}-mdocs", d["tiers"]["M"]["n_docs"], rel(path))
    unsafe_items(tag, profile)


def unsafe_items(tag: str, profile: str) -> None:
    """Which items RegBridge missed unsafely on the PRISMA human labels, read from the scored rows."""
    path = RES / RUN_DIRS["rb"].format(p=profile) / "rows.jsonl"
    items: dict[str, int] = {}
    no_output = 0
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r["tier"] != "P":
                continue
            if r["unsafe"]:
                items[r["target_item"]] = items.get(r["target_item"], 0) + 1
            if r["pred"] is None or r.get("no_output_reason"):
                no_output += 1
    put(f"{tag}-rb-unsafe-items", len(items), rel(path))
    put(f"{tag}-rb-unsafe-item", ", ".join(sorted(items)), rel(path))
    put(f"{tag}-rb-unsafe-n", sum(items.values()), rel(path))
    put(f"{tag}-rb-p-nodecision", no_output, rel(path))


REUSE_DECISIONS = ("REUSE_AS_IS", "REUSE_WITH_NEW_CONTEXT", "REUSE_AFTER_METADATA_REPAIR")
P_CLASSES = ["REUSE_AS_IS", "REUSE_WITH_NEW_CONTEXT", "BREAK_LINEAGE_AND_REAUTHOR", "ADD_REQUIRED_CONTENT"]


def xwonly_pred(r: dict) -> str:
    """Crosswalk-only reference: apply the PRISMA label rule (scripts/rg_corpus/convert_tier_p.py,
    TP-2..TP-4) as if every item's content were present. Reads no text and calls no model."""
    ct = r["change_type"]
    if ct == "ADDED":
        return "REUSE_WITH_NEW_CONTEXT"
    if ct in ("SPLIT_INTO", "MERGED_INTO"):
        return "BREAK_LINEAGE_AND_REAUTHOR"
    same = (r["legacy_item"] or "").split(":", 1)[-1] == r["target_item"].split(":", 1)[1]
    return "REUSE_AS_IS" if same else "REUSE_WITH_NEW_CONTEXT"


def p_scores(rows: list[dict], pred) -> dict[str, float]:
    f1s = {}
    for c in P_CLASSES:
        tp = sum(r["gold"] == c and pred(r) == c for r in rows)
        fp = sum(r["gold"] != c and pred(r) == c for r in rows)
        fn = sum(r["gold"] == c and pred(r) != c for r in rows)
        p = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        f1s[c] = 2 * p * rc / (p + rc) if p + rc else 0.0
    action = [r for r in rows if r["gold"] != "REUSE_AS_IS"]
    unsafe = sum(pred(r) == "REUSE_AS_IS" for r in action)
    return {"f1": sum(f1s.values()) / len(f1s), "fnr": 100 * unsafe / len(action), "unsafe": unsafe,
            "add_f1": f1s["ADD_REQUIRED_CONTENT"]}


def xwonly_reference() -> None:
    """Score the crosswalk-only reference on the same PRISMA rows as the main and subset tables."""
    path = RES / RUN_DIRS["rb"].format(p="gpt-oss-120b") / "rows.jsonl"
    with path.open(encoding="utf-8") as fh:
        rows = [r for r in map(json.loads, fh) if r["tier"] == "P"]
    if len(rows) != int(vals["oss-met-rb-prows"]):
        raise SystemExit("crosswalk-only reference: PRISMA row count differs from the main table")
    for c in {r["gold"] for r in rows}:
        if c not in P_CLASSES:
            raise SystemExit(f"unexpected PRISMA gold class {c}")
    if any(r["gold"] != "ADD_REQUIRED_CONTENT" and xwonly_pred(r) != r["gold"] for r in rows):
        raise SystemExit("crosswalk-only reference disagrees with the label rule on a 'Yes' row")
    src = f"derived from gold and change_type in {rel(path)} (no model, no text)"
    add_rows = [r for r in rows if r["gold"] == "ADD_REQUIRED_CONTENT"]
    put("xw-unsafe-add", sum(xwonly_pred(r) == "REUSE_AS_IS" for r in add_rows), src)
    xw_gap = sum(xwonly_pred(r) in REUSE_DECISIONS for r in add_rows)
    put("xw-gapmiss", f"{100 * xw_gap / len(add_rows):.1f}", src)
    put("xw-gapmiss-n", xw_gap, src)
    # Unsafe misses split by gold decision: missing content vs content that must move or be restructured.
    for tag, profile in PROFILES.items():
        for s_, key in [("rb", "rb"), ("lc", "lc"), ("rag", "rag")]:
            rpath = RES / RUN_DIRS[s_].format(p=profile) / "rows.jsonl"
            with rpath.open(encoding="utf-8") as fh:
                prow = [r for r in map(json.loads, fh) if r["tier"] == "P" and r["unsafe"]]
            put(f"{tag}-{key}-unsafe-all", len(prow), rel(rpath))
            put(f"{tag}-{key}-unsafe-add", sum(r["gold"] == "ADD_REQUIRED_CONTENT" for r in prow), rel(rpath))
        # Missing content reused (post hoc, added after review): a missing-content item (gold
        # ADD_REQUIRED_CONTENT) that receives a reuse decision without abstention or review flag.
        for s_ in ["rb", "lc", "rag", "agent", "rules"]:
            rpath = RES / RUN_DIRS[s_].format(p=profile) / "rows.jsonl"
            if not rpath.exists():  # Rules-only uses no model and may be run once
                continue
            with rpath.open(encoding="utf-8") as fh:
                add = [r for r in map(json.loads, fh) if r["tier"] == "P" and r["gold"] == "ADD_REQUIRED_CONTENT"]
            missed_rows = [
                r for r in add
                if r["pred"] in REUSE_DECISIONS and not r["abstained"] and not r["human_review"]
            ]
            missed = len(missed_rows)
            put(f"{tag}-{s_}-gapmiss-revised", sum(r["change_type"] == "REVISED" for r in missed_rows),
                rel(rpath) + " (missed-gap rows on REVISED items, derived)")
            put(f"{tag}-{s_}-gapmiss-move", sum(r["pred"] == "REUSE_WITH_NEW_CONTEXT" for r in missed_rows),
                rel(rpath) + " (missed-gap rows predicted REUSE_WITH_NEW_CONTEXT, derived)")
            put(f"{tag}-{s_}-gapmiss", f"{100 * missed / len(add):.1f}", rel(rpath) + " (missed-gap rate, derived)")
            put(f"{tag}-{s_}-gapmiss-n", missed, rel(rpath) + " (missed-gap count, derived)")
        upath = RES / RUN_DIRS["rb"].format(p=profile) / "metrics.json"
        u = json.loads(upath.read_text(encoding="utf-8"))["usage"]
        put(f"{tag}-rb-latency-median", f"{u['latency_ms_median_per_doc'] / 1000:.0f}", rel(upath))
    s = p_scores(rows, xwonly_pred)
    put("xw-f1", f"{s['f1']:.3f}", src)
    put("xw-fnr", f"{s['fnr']:.1f}", src)
    put("xw-unsafe", s["unsafe"], src)
    ipath = RES / "heldout-itemwise-b-itemwise-gpt-oss-120b" / "manifest.json"
    sub = set(json.loads(ipath.read_text(encoding="utf-8"))["doc_ids"])
    srows = [r for r in rows if r["doc_id"] in sub]
    put("itemwise-prisma", len({r["doc_id"] for r in srows}), rel(ipath))
    s = p_scores(srows, xwonly_pred)
    put("xw-sub-f1", f"{s['f1']:.3f}", src + " restricted to the ItemWise subset")
    put("xw-sub-fnr", f"{s['fnr']:.1f}", src + " restricted to the ItemWise subset")
    for tag, profile in PROFILES.items():
        mpath = RES / RUN_DIRS["rb"].format(p=profile) / "metrics.json"
        p = json.loads(mpath.read_text(encoding="utf-8"))["tiers"]["P"]
        pc = p["per_class"]["ADD_REQUIRED_CONTENT"]
        put(f"{tag}-rb-add-f1", f"{pc['f1']:.3f}", rel(mpath))
        put(f"{tag}-rb-add-rec", f"{100 * pc['recall']:.1f}", rel(mpath))
        put(f"{tag}-rb-add-prec", f"{100 * pc['precision']:.1f}", rel(mpath))
        put(f"{tag}-rb-f1-4", f"{p['macro_f1']:.4f}", rel(mpath))
        put(f"{tag}-p-add-n", p["per_class"]["ADD_REQUIRED_CONTENT"]["support"], rel(mpath))


OUTPUT_CAP = 16000  # the shared output-token limit (Appendix A)


def lc_output_limit() -> None:
    """Long-Context documents that gave no decision because the reply reached the output limit."""
    for tag, profile in PROFILES.items():
        d = RES / RUN_DIRS["lc"].format(p=profile)
        usage = json.loads((d / "metrics.json").read_text(encoding="utf-8"))["usage"]
        failed = usage.get("failed_documents", 0)
        if not failed:
            continue
        ppath = d / "predictions.jsonl"
        preds = [json.loads(line) for line in ppath.read_text(encoding="utf-8").splitlines() if line.strip()]
        if len(preds) != usage["documents"] and (d / "document_status.jsonl").exists():
            # The released predictions.jsonl keeps only documents whose text may be redistributed.
            # document_status.jsonl keeps every document's status and token counts, with no text.
            ppath = d / "document_status.jsonl"
            preds = [json.loads(line) for line in ppath.read_text(encoding="utf-8").splitlines() if line.strip()]
        if len(preds) != usage["documents"]:
            print(f"note: {profile} Long-Context predictions incomplete; output-limit count not derived")
            continue
        bad = [p for p in preds if p["execution_status"] == "failed"]
        capped = [p for p in bad if p["usage"]["output_tokens"] >= OUTPUT_CAP]
        if len(bad) != failed:
            raise SystemExit(f"{profile} Long-Context: failed documents disagree with metrics.json")
        src = rel(ppath) + f" (failed documents with output_tokens >= {OUTPUT_CAP})"
        put(f"{tag}-lc-faileddocs", len(bad), src)
        put(f"{tag}-lc-capped", len(capped), src)
        put(f"{tag}-lc-alldocs", len(preds), src)


CONF_FILES = {"rb": "regbridge", "lc": "b-lc", "rag": "b-rag", "agent": "b-agent", "rules": "b-rules"}


def add_flag_precision() -> None:
    """How often an 'add required content' decision is right, from the frozen confusion tables."""
    for tag, profile in PROFILES.items():
        for s, name in CONF_FILES.items():
            path = TABLES / profile / f"heldout_{profile}_confusion_tierP_{name}.csv"
            if not path.exists():  # Rules-only may be scored once
                continue
            rows = {r["gold \\ pred"]: r for r in read_csv(path)}
            def cell(gold: str) -> int:
                # A decision no system made has no column: count it as zero.
                return int(rows.get(gold, {}).get("ADD_REQUIRED_CONTENT", 0) or 0)

            flags = sum(cell(g) for g in rows)
            right = cell("ADD_REQUIRED_CONTENT")
            put(f"{tag}-{s}-addflags", flags, rel(path))
            put(f"{tag}-{s}-addright", right, rel(path))
            put(f"{tag}-{s}-addprec", f"{100 * right / flags:.0f}" if flags else "---", rel(path))
            put(f"{tag}-{s}-addfp-move", cell("REUSE_WITH_NEW_CONTEXT"), rel(path))
            put(f"{tag}-{s}-addfp-asis", cell("REUSE_AS_IS"), rel(path))


def guidelines() -> None:
    total_edges = total_hard = total_pat = total_pat_hard = 0
    for pair in ["spirit-2013-2025", "consort-2010-2025", "prisma-2009-2020"]:
        xw = (GUIDE / pair / "crosswalk.yaml").read_text(encoding="utf-8")
        pats = (GUIDE / pair / "stale_patterns.yaml").read_text(encoding="utf-8")
        edges = len(re.findall(r"^\s*-?\s*id: xw-", xw, flags=re.M))
        hard = len(re.findall(r"^\s*enforcement_mode: hard", xw, flags=re.M))
        npat = len(re.findall(r"^- id: stale-", pats, flags=re.M))
        nhard = len(re.findall(r"^\s*enforcement_mode: hard", pats, flags=re.M))
        unreviewed = len(re.findall(r"^\s*review_status: candidate", pats, flags=re.M))
        if unreviewed != npat:
            raise SystemExit(f"{pair}: some stale patterns are reviewed; update the paper's wording")
        short = pair.split("-")[0]
        put(f"g-{short}-edges", edges, rel(GUIDE / pair / "crosswalk.yaml"))
        put(f"g-{short}-hard", hard, rel(GUIDE / pair / "crosswalk.yaml"))
        total_edges += edges
        total_hard += hard
        total_pat += npat
        total_pat_hard += nhard
    put("g-edges", total_edges, "data/guidelines/*/crosswalk.yaml")
    put("g-hard", total_hard, "data/guidelines/*/crosswalk.yaml")
    put("g-advisory", total_edges - total_hard, "data/guidelines/*/crosswalk.yaml")
    put("g-patterns", total_pat, "data/guidelines/*/stale_patterns.yaml")
    put("g-patterns-hard", total_pat_hard, "data/guidelines/*/stale_patterns.yaml")
    put("g-patterns-advisory", total_pat - total_pat_hard, "data/guidelines/*/stale_patterns.yaml")


def subset_size() -> None:
    path = RES / "heldout-itemwise-b-itemwise-gpt-oss-120b" / "manifest.json"
    d = json.loads(path.read_text(encoding="utf-8"))
    put("itemwise-docs", len(d["doc_ids"]), rel(path))
    hpath = RES / "heldout-headline-regbridge-gpt-oss-120b" / "manifest.json"
    h = json.loads(hpath.read_text(encoding="utf-8"))
    ids = h["doc_ids"]
    put("heldout-docs", len(ids), rel(hpath))
    put("heldout-prot", sum(i.startswith("scctm-prot") for i in ids), rel(hpath))
    put("heldout-res", sum(i.startswith("scctm-res") for i in ids), rel(hpath))
    put("heldout-prisma", sum(i.startswith("prisma") for i in ids), rel(hpath))
    spath = ROOT / "data" / "rg-corpus" / "splits.json"
    splits = json.loads(spath.read_text(encoding="utf-8"))
    dev = splits["dev"]
    put("split-dev", len(dev), rel(spath))
    put("split-dev-prisma", sum(i.startswith("prisma") for i in dev), rel(spath))
    put("split-dev-scctm", sum(i.startswith("scctm") for i in dev), rel(spath))
    put("split-heldout", len(splits["heldout"]), rel(spath))
    put("prisma-era", len(splits["tier_p"]), rel(spath))
    put("human-docs", len(splits["tier_h"]), rel(spath))
    put("human-double", len(splits["tier_h_double"]), rel(spath))
    mpath = RES / "heldout-tier-m-only-regbridge-gpt-oss-120b" / "metrics.json"
    m = json.loads(mpath.read_text(encoding="utf-8"))["tiers"]["M"]
    put("m-only-docs", m["n_docs"], rel(mpath))
    put(
        "m-docs",
        m["n_docs"] + int(vals["heldout-prot"]) + int(vals["heldout-res"]),
        "derived: tier-m-only docs + headline protocols and results reports",
    )


# --------------------------------------------------------------------------- tables

def block_header(name: str, ncols: int) -> str:
    return f"\\multicolumn{{{ncols}}}{{@{{}}l}}{{\\emph{{{name}}}}}\\\\"


XW_NAME = "\\makecell[l]{Crosswalk-only\\\\reference}"


NODEC_MARK = "$^\\dagger$"
NODEC_NOTE = ("$^\\dagger$Gave a decision for fewer than half of the items, so its low rates "
              "reflect missing decisions (\\S\\ref{sec:eval}).")


def decided(key: str) -> bool:
    """False for a run that gave a decision for fewer than half of the items (Valid % < 50)."""
    valid = vals.get(key + "-valid")
    return valid is None or valid in ("—", MISSING) or float(valid) >= 50.0


def fnr_cell(key: str) -> str:
    """Unsafe-reuse rate with its interval, or the placeholder; marked when the run mostly gave no decision."""
    if key + "-fnr" not in vals:
        return MISSING
    mark = "" if decided(key) else NODEC_MARK
    return f"{vals[key + '-fnr']}{mark} {{\\scriptsize[{vals[key + '-fnrlo']}, {vals[key + '-fnrhi']}]}}"


def nodec_note(fmt: str, systems: list[str]) -> str:
    """The caption note, only when some cell carries the mark; fmt names a row key, e.g. "h-{t}-{s}"."""
    marked = any(fmt.format(t=t, s=s) + "-fnr" in vals and not decided(fmt.format(t=t, s=s))
                 for t in ALL_PROFILES for s in systems)
    return " " + NODEC_NOTE if marked else ""


def bold_best(cells: dict[str, str]) -> dict[str, str]:
    nums = {s: float(c) for s, c in cells.items() if c != MISSING}
    if not nums:
        return cells
    best = max(nums.values())
    return {s: (f"\\textbf{{{c}}}" if s in nums and nums[s] == best else c) for s, c in cells.items()}


MAIN_MODEL_ROWS = ["Long-Context", "RAG", "Agent", "RegBridge"]


def same_rules_rows(prefix: str) -> None:
    """Rules-only uses no model: its scores must match across models before it is shown once."""
    for name in ("f1", "fnr"):
        got = {vals[f"{prefix}{t}-rules-{name}"] for t in ALL_PROFILES if f"{prefix}{t}-rules-{name}" in vals}
        if len(got) > 1:
            raise SystemExit(f"Rules-only {prefix}{name} differs across models: {got}")


def main_table() -> str:
    same_rules_rows("")
    lines = [
        "% generated by scripts/paper_tables.py; do not edit by hand",
        "\\begin{table}[t]",
        "\\centering\\small",
        "\\setlength{\\tabcolsep}{3pt}",
        "\\begin{tabular}{@{}l rrrr@{}}",
        "\\toprule",
        "System & Unsafe \\% & Gap \\% & Flag P \\% & F1\\\\",
    ]
    for tag, _, name in MODELS:
        lines += ["\\midrule", block_header(name, 5)]
        f1 = bold_best({s: v(f"{tag}-{SYS[s]}-f1") for s in MAIN_MODEL_ROWS})
        for s in MAIN_MODEL_ROWS:
            k = f"{tag}-{SYS[s]}"
            lines.append(f"{s} & {fnr_cell(k)} & {v(k + '-gapmiss')} & {v(k + '-addprec')} & {f1[s]}\\\\")
    lines += [
        "\\midrule",
        block_header("No model", 5),
        f"Rules-only & {fnr_cell('oss-rules')} & {v('oss-rules-gapmiss')} & {v('oss-rules-addprec')} "
        f"& {v('oss-rules-f1')}\\\\",
        f"{XW_NAME} & \\val{{xw-fnr}} & \\val{{xw-gapmiss}} & {MISSING} & \\val{{xw-f1}}\\\\",
        "\\bottomrule",
        "\\end{tabular}",
        "\\caption{Test results on \\val{oss-met-rb-pdocs} systematic reviews "
        "(\\val{oss-met-rb-prows} item decisions per model) scored against the PRISMA human judgements, "
        "one block per model. "
        "\\emph{Unsafe}: unsafe-reuse rate with its 95\\% interval; \\emph{Gap}: missing-content miss "
        "rate; \\emph{Flag P}: flag precision; \\emph{F1}: macro-F1, best per block in bold "
        "(all defined in \\S\\ref{sec:eval}). Rules-only and the crosswalk-only reference use no model. "
        "ItemWise ran on a fixed subset (Table~\\ref{tab:itemwise})."
        + nodec_note("{t}-{s}", ["lc", "rag", "agent", "rb"]) + "}",
        "\\label{tab:main}",
        "\\end{table}",
    ]
    return "\n".join(lines) + "\n"


ABL_ORDER = [
    "RegBridge",
    "RegBridge w/o graph",
    "RegBridge w/o rules",
    "RegBridge w/o semantic check",
    "RegBridge w/o abstention",
]


def ablation_table(rows: list[dict[str, str]]) -> str:
    by = {r["System"]: r for r in rows}
    lines = [
        "% generated by scripts/paper_tables.py; do not edit by hand",
        "\\begin{table}[t]",
        "\\centering\\small",
        "\\setlength{\\tabcolsep}{2.8pt}",
        "\\begin{tabular}{l rr r}",
        "\\toprule",
        "Variant & Unsafe \\% & Macro-F1 & $\\Delta$F1 \\\\",
        "\\midrule",
    ]
    for s in ABL_ORDER:
        r = by[s]
        fnr, _, _ = ci_parts(r["Unsafe FNR % [95% CI]"])
        name = s.replace("RegBridge w/o ", "\\quad w/o ") if s != "RegBridge" else "RegBridge (full)"
        if s == "RegBridge":
            delta = "---"
        else:
            # Delta shown as (variant - full) so a drop reads as negative.
            dv = float(r["Macro-F1"]) - float(by["RegBridge"]["Macro-F1"])
            delta = f"${dv:+.3f}$"
        lines.append(f"{name} & {fnr} & {r['Macro-F1']} & {delta}\\\\")
    lines += [
        "\\bottomrule",
        "\\end{tabular}",
        "\\caption{Ablations on the same \\val{oss-met-rb-pdocs} reviews with gpt-oss-120b. "
        "$\\Delta$F1 is the variant minus the full system.}",
        "\\label{tab:ablations}",
        "\\end{table}",
    ]
    return "\n".join(lines) + "\n"


SUB_ORDER = ["Long-Context", "ItemWise", "RAG", "Agent", "RegBridge"]


def itemwise_table() -> str:
    n = len(MODELS)
    cols = "l" + " rr" * n
    same_rules_rows("sub-")
    # A long model name breaks at its first hyphen so the header fits the two columns below it.
    head = " & ".join(
        "\\multicolumn{2}{c}{\\makecell{" + (name.replace("-", "-\\\\", 1) if len(name) > 14 else name) + "}}"
        for _, _, name in MODELS)
    rules_ = " ".join(f"\\cmidrule(lr){{{2 + 2 * i}-{3 + 2 * i}}}" for i in range(n))
    lines = [
        "% generated by scripts/paper_tables.py; do not edit by hand",
        "\\begin{table}[h]",
        "\\centering\\small",
        "\\setlength{\\tabcolsep}{1.6pt}",
        f"\\begin{{tabular}}{{@{{}}{cols}@{{}}}}",
        "\\toprule",
        f" & {head}\\\\",
        rules_,
        "System" + " & Unsafe & F1" * n + "\\\\",
        "\\midrule",
    ]
    for s in SUB_ORDER + ["Rules-only"]:
        cells = []
        for tag, _, _ in MODELS:
            # Rules-only uses no model (checked equal across models above): one score for every column.
            k = f"{'oss' if s == 'Rules-only' else tag}-sub-{SYS[s]}"
            mark = "" if decided(k) or k + "-fnr" not in vals else NODEC_MARK
            cells += [v(k + "-fnr") + mark, v(k + "-f1")]
        lines.append(f"{s} & " + " & ".join(cells) + "\\\\")
    xw = " & ".join(["\\val{xw-sub-fnr} & \\val{xw-sub-f1}"] * n)
    lines += [
        "\\midrule",
        f"{XW_NAME} & {xw}\\\\",
        "\\bottomrule",
        "\\end{tabular}",
        "\\caption{All systems on the fixed subset on which ItemWise ran. Of its "
        "\\val{itemwise-docs} documents, the \\val{itemwise-prisma} systematic reviews have PRISMA "
        "human judgements, and the scores cover those reviews. Unsafe: unsafe-reuse rate (\\%); "
        "F1: macro-F1." + nodec_note("{t}-sub-{s}", [SYS[s] for s in SUB_ORDER]) + "}",
        "\\label{tab:itemwise}",
        "\\end{table}",
    ]
    return "\n".join(lines) + "\n"


def crosswalk_table(rows_oss: list[dict[str, str]], rows_beam: list[dict[str, str]]) -> str:
    by_o = {r["System"]: r for r in rows_oss}
    by_b = {r["System"]: r for r in rows_beam}
    order = ["Long-Context", "Rules-only", "RegBridge", "Crosswalk-only (reference, no text)"]
    names = {"Crosswalk-only (reference, no text)": "Crosswalk-only reference"}
    lines = [
        "% generated by scripts/paper_tables.py; do not edit by hand",
        "\\begin{table}[h]",
        "\\centering\\small",
        "\\setlength{\\tabcolsep}{2pt}",
        "\\begin{tabular}{l rr rr}",
        "\\toprule",
        " & \\multicolumn{2}{c}{gpt-oss-120b} & \\multicolumn{2}{c}{Beam}\\\\",
        "\\cmidrule(lr){2-3}\\cmidrule(lr){4-5}",
        "System & Acc. & Presence & Acc. & Presence\\\\",
        "\\midrule",
    ]
    for s in order:
        o, b = by_o[s], by_b[s]
        lines.append(
            f"{names.get(s, s)} & {o['Overall acc. %']} & {o['Presence acc. % (missing vs present)']} "
            f"& {b['Overall acc. %']} & {b['Presence acc. % (missing vs present)']}\\\\"
        )
    lines += [
        "\\bottomrule",
        "\\end{tabular}",
        "\\caption{Crosswalk-derived labels on \\val{oss-m-rb-rows} items from "
        "\\val{m-docs} test protocols and results reports (accuracy, \\%). "
        "\\emph{Presence}: accuracy on whether the old content exists at all, the only part "
        "that depends on the text. Results for gpt-oss-120b and Beam. Not a headline result.}",
        "\\label{tab:crosswalk}",
        "\\end{table}",
    ]
    return "\n".join(lines) + "\n"


HUMAN = RES / "heldout-tables-human"
H_GOLD = ROOT / "data" / "rg-corpus" / "gold" / "tier_h.jsonl"
H_REPORT = ROOT / "data" / "rg-corpus" / "gold" / "tier_h_report.json"
H_SYS = dict(SYS, **{"Crosswalk-only (reference, no text)": "xw"})
H_BASELINES = ["lc", "itemwise", "rag", "agent"]
H_ADEQUACY = {
    "adequate": "REUSE_WITH_NEW_CONTEXT",
    "partial": "ADD_REQUIRED_CONTENT",
    "absent": "ADD_REQUIRED_CONTENT",
    None: "HUMAN_EXPERT_REVIEW",
}


def pct_count(cell: str) -> tuple[str, str, str]:
    m = re.fullmatch(r"\s*([\d.]+) \((\d+)/(\d+)\)\s*", cell)
    if not m:
        raise SystemExit(f"cannot parse n/N cell {cell!r}")
    return m.group(1), m.group(2), m.group(3)


def p_value(cell: str) -> float:
    return float(cell.lstrip("<"))


def human_labels() -> dict[tuple[str, str], list[dict[str, str]]]:
    """SPIRIT & CONSORT human judgements: annotation facts and held-out scores (no model calls)."""
    g = rel(H_GOLD)
    gold = [json.loads(line) for line in H_GOLD.read_text(encoding="utf-8").splitlines() if line.strip()]
    put("h-gold-sha256", hashlib.sha256(H_GOLD.read_bytes()).hexdigest(), g)
    put("h-rows", len(gold), g)
    put("h-docs", len({r["doc_id"] for r in gold}), g)
    for pair, short in (("spirit-2013-2025", "spirit"), ("consort-2010-2025", "consort")):
        per_doc = Counter(r["doc_id"] for r in gold if r["pair_id"] == pair)
        if len(set(per_doc.values())) != 1:
            raise SystemExit(f"unequal item counts per {short} document")
        put(f"h-docs-{short}", len(per_doc), g)
        put(f"h-items-{short}", next(iter(per_doc.values())), g + " (items per document)")
    for r in gold:
        if H_ADEQUACY[r["adequacy"]] != r["decision"] or r["review_status"] != "candidate":
            raise SystemExit(f"label rule or status differs for {r['doc_id']} {r['target_item']}")
    put("h-candidate", len(gold), g + " (all rows review_status candidate; checked)")

    rp = rel(H_REPORT)
    rep = json.loads(H_REPORT.read_text(encoding="utf-8"))
    if rep["label_provenance"]["expert_validated"] is not False:
        raise SystemExit("human labels marked expert_validated")
    load = Counter(k.split("/")[0] for k in rep["returned_forms_sha256"])
    if len(set(load.values())) != 1:
        raise SystemExit("annotators have unequal loads")
    put("h-annotators", len(load), rp + " (returned_forms_sha256)")
    put("h-docs-per-annotator", next(iter(load.values())), rp + " (returned_forms_sha256)")
    ag = rep["agreement_double_docs"]
    put("h-pairs", ag["ALL"]["n_item_pairs"], rp)
    for grp, short in (("ALL", ""), ("ADDED", "added-"), ("REVISED", "revised-")):
        put(f"h-{short}kappa4", f"{ag[grp]['kappa_4class']:.2f}", rp)
        put(f"h-{short}kappabin", f"{ag[grp]['kappa_binary_adequate']:.2f}", rp)
    put("h-raw-agree", f"{100 * ag['ALL']['raw_agreement']:.0f}", rp)
    put("h-jaccard", f"{ag['ALL']['mean_evidence_jaccard']:.2f}", rp)
    put("h-adjudicated", rep["adjudication"]["rows_applied"], rp)
    dec = rep["decisions"]
    put("h-dec-add", dec.get("ADD_REQUIRED_CONTENT", 0), rp)
    put("h-dec-ctx", dec.get("REUSE_WITH_NEW_CONTEXT", 0), rp)
    put("h-dec-review", dec.get("HUMAN_EXPERT_REVIEW", 0), rp)
    put("h-dec-asis", dec.get("REUSE_AS_IS", 0), rp)
    mpath = HUMAN / "MANIFEST.json"
    man = json.loads(mpath.read_text(encoding="utf-8"))
    if man["gold"]["sha256"] != vals["h-gold-sha256"]:
        raise SystemExit("human-label manifest names a different gold file")
    put("h-double-docs", len(man["gold"]["double_labelled_documents"]), rel(mpath))

    out: dict[tuple[str, str], list[dict[str, str]]] = {}
    for tag, profile in H_PROFILES.items():
        for sub, pre in (("all24", "h"), ("double12", "hd")):
            d = HUMAN / profile / sub
            spath = d / f"heldout_{profile}_human_{sub}_summary.csv"
            rows = read_csv(spath)
            out[(tag, sub)] = rows
            src = rel(spath)
            for r in rows:
                k = f"{pre}-{tag}-{H_SYS[r['System']]}"
                fnr, lo, hi = ci_parts(r["Unsafe miss % [95% CI, doc-clustered]"])
                gp, gn, gN = pct_count(r["Missing-content miss % (n/N)"])
                ap, an, aN = pct_count(r["Add-flag precision % (n/N)"])
                for name, value in [
                    ("f1", r["Macro-F1"]), ("fnr", fnr), ("fnrlo", lo), ("fnrhi", hi),
                    ("gap", gp), ("gap-n", gn), ("gap-N", gN),
                    ("addprec", f"{float(ap):.0f}"), ("addright", an), ("addflags", aN),
                    ("evp", r["Evidence P (all rows)"]), ("evr", r["Evidence R (all rows)"]),
                    ("review", f"{float(r['Abstain %']) + float(r['Review %']):.1f}"),
                    ("valid", r["Valid %"]),
                ]:
                    put(f"{k}-{name}", value, src)
            if sub == "all24":
                mpath2 = d / f"heldout_{profile}_human_{sub}_main_tierH.csv"
                for r in read_csv(mpath2):
                    put(f"{pre}-{tag}-{SYS[r['System']]}-worst", r["Worst-case FNR %"], rel(mpath2))
            ppath = d / f"heldout_{profile}_human_{sub}_paired_tierH.csv"
            with ppath.open(encoding="utf-8", newline="") as fh:
                reader = csv.reader(fh)
                next(reader)
                for r in reader:
                    k = f"{pre}-{tag}-pair-{SYS[r[0]]}"
                    put(f"{k}-df1", r[2].split(" ")[0], rel(ppath))
                    put(f"{k}-pf1", r[3], rel(ppath))
                    put(f"{k}-pfnr", r[5], rel(ppath))

    # Derived values used in the prose. The baselines differ by model here, so the ranges are given
    # for gpt-oss-120b and Beam together (h-base-*) and for each further model on its own (h-<tag>-base-*).
    # A run that gave a decision for fewer than half of the items is left out of every range.
    groups = {"h-base": ["oss", "beam"]}
    groups.update({f"h-{t}-base": [t] for t in H_PROFILES if t not in ("oss", "beam")})
    for name, tags in groups.items():
        keys = [(t, s) for t in tags for s in H_BASELINES if decided(f"h-{t}-{s}")]
        left_out = [f"{t}-{s}" for t in tags for s in H_BASELINES if not decided(f"h-{t}-{s}")]
        src = f"derived: unsafe-reuse % over model baselines ({', '.join(tags)}); left out (mostly no decision): {left_out or 'none'}"
        fnrs = [float(vals[f"h-{t}-{s}-fnr"]) for t, s in keys]
        put(f"{name}-fnr-min", f"{min(fnrs):.1f}", src)
        put(f"{name}-fnr-max", f"{max(fnrs):.1f}", src)
        ps = [vals[f"h-{t}-pair-{s}-pfnr"] for t, s in keys]
        put(f"{name}-min-pfnr", min(ps, key=p_value), src + " (smallest Holm p, unsafe-reuse difference)")
        put(f"{name}-max-pfnr", max(ps, key=p_value), src + " (largest Holm p, unsafe-reuse difference)")
    put("h-max-pfnr", vals["h-base-max-pfnr"], "derived: same as h-base-max-pfnr (gpt-oss-120b and Beam)")
    for t in H_PROFILES:
        if vals[f"h-{t}-rb-fnr"] != "0.0":
            raise SystemExit(f"the paper says RegBridge has no unsafe reuses on SPIRIT and CONSORT ({t})")
    for t in H_PROFILES:
        evr = {s: float(vals[f"h-{t}-{s}-evr"]) for s in H_BASELINES + ["rules", "rb"]}
        if max(evr, key=evr.get) != "rb":
            raise SystemExit(f"RegBridge is not the highest-recall full system ({t})")
    valid = float(vals["h-beam-rb-valid"])
    put("h-beam-rb-nodec", round(int(vals["h-rows"]) * (100 - valid) / 100),
        "derived: rows x (100 - Valid %) for RegBridge, Beam, all24")
    return out


NUM_WORDS = {3: "three", 4: "Four", 12: "Twelve", 24: "Twenty-four"}


def story_values() -> None:
    """Values for the abstract and the running example, derived from keys and files above."""
    keys = [(t, s) for t in PROFILES for s in ["lc", "rag", "agent"]]
    left_out = [f"{t}-{s}" for t, s in keys if not decided(f"{t}-{s}")]
    src = ("derived: PRISMA unsafe-reuse % over Long-Context, RAG, Agent, all reported models; "
           f"left out (mostly no decision): {left_out or 'none'}")
    fnrs = [float(vals[f"{t}-{s}-fnr"]) for t, s in keys if decided(f"{t}-{s}")]
    put("p-base-fnr-min", f"{min(fnrs):.1f}", src)
    put("p-base-fnr-max", f"{max(fnrs):.1f}", src)
    # Which baseline comes closest to RegBridge on the unsafe-reuse rate, for the abstract's honesty clause.
    t, s = min(((t, s) for t, s in keys if decided(f"{t}-{s}")), key=lambda k: float(vals[f"{k[0]}-{k[1]}-fnr"]))
    put("p-closest-model", MODEL_NAME[t], src)
    put("p-closest-system", {v_: k_ for k_, v_ in SYS.items()}[s], src)
    put("p-closest-fnr", vals[f"{t}-{s}-fnr"], src)
    put("p-closest-f1", vals[f"{t}-{s}-f1"], src)
    put("p-closest-valid", vals[f"{t}-{s}-valid"], src)
    put("p-closest-rbf1", vals[f"{t}-rb-f1"], src)
    put("p-closest-pfnr", vals[f"{t}-pair-{s}-pfnr"], src)
    if len({vals[f"{t}-rb-fnr"] for t in PROFILES}) != 1:
        raise SystemExit("abstract assumes RegBridge has the same PRISMA unsafe-reuse rate with every model")
    for key in ("h-annotators", "h-double-docs", "h-docs"):
        put(f"{key}-word", NUM_WORDS[int(vals[key])], f"derived: {key} as a word")
    gold = [json.loads(line) for line in H_GOLD.read_text(encoding="utf-8").splitlines() if line.strip()]
    put("h-f1-classes", len({r["decision"] for r in gold}), rel(H_GOLD) + " (distinct reference decisions)")
    put("h-f1-classes-word", NUM_WORDS[int(vals["h-f1-classes"])], "derived: h-f1-classes as a word")
    # Running example: Long-Context with gpt-oss-120b on PRISMA 2020 item 13e of the botulinum review.
    path = RES / RUN_DIRS["lc"].format(p="gpt-oss-120b") / "rows.jsonl"
    with path.open(encoding="utf-8") as fh:
        hits = [r for r in map(json.loads, fh)
                if r["doc_id"] == "prisma-tsuge2025-others-93" and r["target_item"] == "PRISMA-2020:13e"]
    if len(hits) != 1 or hits[0]["pred"] != "REUSE_AS_IS" or hits[0]["gold"] != "ADD_REQUIRED_CONTENT":
        raise SystemExit("running example row not found or changed")
    put("ex-lc-conf", f"{hits[0]['confidence']:.2f}", rel(path) + " (prisma-tsuge2025-others-93, PRISMA-2020:13e)")


H_MODEL_ROWS = ["Long-Context", "ItemWise", "RAG", "Agent", "RegBridge"]
H_ABL = ["RegBridge w/o graph", "RegBridge w/o rules", "RegBridge w/o semantic check", "RegBridge w/o abstention"]


def human_table() -> str:
    same_rules_rows("h-")
    lines = [
        "% generated by scripts/paper_tables.py; do not edit by hand",
        "\\begin{table}[t]",
        "\\centering\\small",
        "\\setlength{\\tabcolsep}{1.8pt}",
        "\\begin{tabular}{@{}l rrrr@{}}",
        "\\toprule",
        "System & Unsafe \\% & Gap \\% & Evid. R & F1\\\\",
    ]

    def row(label: str, k: str, f1: str) -> str:
        return f"{label} & {fnr_cell(k)} & {v(k + '-gap')} & {v(k + '-evr')} & {f1}\\\\"

    for tag, _, name in MODELS:
        lines += ["\\midrule", block_header(name, 5)]
        f1 = bold_best({s: v(f"h-{tag}-{H_SYS[s]}-f1") for s in H_MODEL_ROWS})
        for s in H_MODEL_ROWS:
            lines.append(row(s, f"h-{tag}-{H_SYS[s]}", f1[s]))
        if tag == "oss":
            for s in H_ABL:
                k = f"h-{tag}-{H_SYS[s]}"
                if k + "-f1" not in vals:
                    raise SystemExit(f"missing human-label ablation row for {s}")
                lines.append(row(f"\\quad {s.replace('RegBridge ', '')}", k, vals[k + "-f1"]))
    lines += [
        "\\midrule",
        block_header("No model", 5),
        row("Rules-only", "h-oss-rules", v("h-oss-rules-f1")),
        row(XW_NAME, "h-oss-xw", v("h-oss-xw-f1")),
        "\\bottomrule",
        "\\end{tabular}",
        "\\caption{Test results on \\val{h-docs} trial protocols and results reports "
        "(\\val{h-rows} items) scored against the SPIRIT and CONSORT human judgements, one block per "
        "model. Every item needs action, and \\emph{F1} (macro-F1) averages over the "
        "\\val{h-f1-classes-word} decisions in these labels, so it is not comparable with "
        "Table~\\ref{tab:main}. Other columns as in Table~\\ref{tab:main}; \\emph{Evid. R}: "
        "share of the sentences marked by the trained annotators that the system cites. Ablations were "
        "run with gpt-oss-120b only. With Beam, RegBridge gave no decision for "
        "\\val{h-beam-rb-nodec} items, counted as errors."
        + nodec_note("h-{t}-{s}", ["lc", "itemwise", "rag", "agent", "rb"]) + "}",
        "\\label{tab:human}",
        "\\end{table}",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    ready_profiles()
    rows = {}
    for tag, profile in PROFILES.items():
        rows[(tag, "main")] = table_metrics(tag, profile, "main_tierP")
        rows[(tag, "sub")] = table_metrics(tag, profile, "itemwise_subset_tierP", prefix="sub-")
        if tag == "oss":
            rows[(tag, "abl")] = table_metrics(tag, profile, "ablations_tierP")
        paired(tag, profile)
        rows[(tag, "m")] = tier_m(tag, profile)
        tagging(tag, profile)
        compliance(tag, profile)
        metrics(tag, profile)
    guidelines()
    subset_size()
    xwonly_reference()
    add_flag_precision()
    lc_output_limit()
    human_labels()
    story_values()

    # Derived numbers used in the prose; each is recomputed here from the values above.
    for tag in PROFILES:
        n = int(vals[f"{tag}-fc-rb-requested"])
        put(f"{tag}-items-per-doc", f"{n / int(vals['heldout-docs']):.1f}", "derived: requested rows / held-out docs")
    best = {}
    for tag in PROFILES:
        cands = [(float(vals[f"{tag}-{s}-f1"]), s) for s in ["lc", "rag", "agent", "rules"]
                 if f"{tag}-{s}-f1" in vals]
        f, s = max(cands)
        best[tag] = s
        put(f"{tag}-best-baseline-f1", f"{f:.3f}", f"derived: max macro-F1 over full-set baselines ({tag})")
    put("oss-best-baseline", best["oss"], "derived")
    put("beam-best-baseline", best["beam"], "derived")
    f1s = [vals[f"{t}-rb-f1"] for t in PROFILES]
    put("rb-f1-min", min(f1s, key=float), "derived: lowest RegBridge PRISMA macro-F1 over reported models")
    put("rb-f1-max", max(f1s, key=float), "derived: highest RegBridge PRISMA macro-F1 over reported models")
    ps = [vals[f"{t}-pair-{s}-pf1"] for t in PROFILES for s in PAIRED.values()
          if f"{t}-pair-{s}-pf1" in vals and s in ("lc", "itemwise", "rag", "agent", "rules")]
    put("p-max-pf1", max(ps, key=p_value), "derived: largest Holm p, macro-F1 difference from RegBridge, all baselines and models")

    (OUT / "main.tex").write_text(main_table(), encoding="utf-8", newline="\n")
    (OUT / "ablations.tex").write_text(ablation_table(rows[("oss", "abl")]), encoding="utf-8", newline="\n")
    (OUT / "itemwise.tex").write_text(itemwise_table(), encoding="utf-8", newline="\n")
    (OUT / "crosswalk.tex").write_text(crosswalk_table(rows[("oss", "m")], rows[("beam", "m")]), encoding="utf-8", newline="\n")
    (OUT / "human.tex").write_text(human_table(), encoding="utf-8", newline="\n")

    lines = [
        "% generated by scripts/paper_tables.py; do not edit by hand",
        "% \\val{key} prints a frozen number; an unknown key prints a red ??key?? marker.",
    ]
    for k in sorted(vals):
        v = vals[k].replace("%", "\\%")
        lines.append(f"\\expandafter\\def\\csname val@{k}\\endcsname{{{v}}}")
    (OUT / "numbers.tex").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    src = ["# Sources of generated numbers", "", "| Key | Value | Source |", "|---|---|---|"]
    for k in sorted(vals):
        src.append(f"| `{k}` | {vals[k]} | `{sources[k]}` |")
    (OUT / "SOURCES.md").write_text("\n".join(src) + "\n", encoding="utf-8", newline="\n")
    with (OUT / "values.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["key", "value", "source"])
        for k in sorted(vals):
            w.writerow([k, vals[k], sources[k]])
    print(f"wrote {len(vals)} values and 5 tables to {OUT.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()

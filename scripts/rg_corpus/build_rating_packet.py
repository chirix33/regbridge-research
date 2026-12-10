"""Blinded output-rating packets: 60 decisions x 2 raters, system identity hidden, order randomised.

  python scripts/rg_corpus/build_rating_packet.py --template
      -> annotation/rating/rating_template.xlsx (columns and drop-downs only; nothing system-specific)
  python scripts/rg_corpus/build_rating_packet.py --pred-a results/rg/<run>/predictions.jsonl --name-a regbridge \
      --pred-b results/rg/<run>/predictions.jsonl --name-b b-itemwise [--pair PAIR_ID] [--slots 30] [--out DIR]

Blinding: decisions are shown by their plain names (paper Table 1); the repair shows only its plain-language
description (no action code); rule IDs (RG-...) and any system, model or run names are stripped from every shown
field and the strips are listed in blinding_log.json (next to the key; never given to raters).

Design (sprint plan §2): 30 (document, item) slots are sampled from held-out documents where BOTH systems output a
decision; both systems' decisions for each slot are rated -> 60 decisions. Slots are stratified so that half come
from items where the two systems disagree (when enough exist). Each decision gets 2 of the 4 raters: the 6 rater
pairs take 10 decisions each, so every rater sees 30. Order is shuffled per rater with a fixed seed.

The key (rating_id -> system) goes to rating_key.json, which must NOT be given to raters.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ANNOT, CORPUS, DOCS, GUIDELINES, load_yaml, read_json, read_jsonl, rng, write_json  # noqa: E402

RATERS = ["A1", "A2", "A3", "A4"]
QUESTIONS = [
    ("Q1 decision correct?", ["yes", "no", "unsure"]),
    ("Q2 evidence sufficient?", ["yes", "partial", "no"]),
    ("Q3 repair useful?", ["yes", "no", "n.a."]),
    ("Q4 abstention warranted?", ["yes", "no", "n.a."]),
]
COLUMNS = [
    "rating_id", "document", "item", "item text (target version)", "decision", "cited evidence (sid: text)",
    "rationale", "repair", "abstained / review flag",
]
PLAIN_DECISION = {  # paper Table 1 wording
    "REUSE_AS_IS": "Reuse as is", "REUSE_WITH_NEW_CONTEXT": "Reuse in new location",
    "REUSE_AFTER_METADATA_REPAIR": "Reuse after repair", "BREAK_LINEAGE_AND_REAUTHOR": "Restructure",
    "ADD_REQUIRED_CONTENT": "Add required content", "DO_NOT_REUSE": "Do not reuse", "HUMAN_EXPERT_REVIEW": "Human review",
}
# tokens that could reveal a system: rule IDs are removed; the rest are searched for and reported
RULE_ID = re.compile(r"\s*\(?\bRG-[A-Z0-9][A-Z0-9_-]*\b\)?")
REVEAL = re.compile(r"regbridge|\brag\b|\bbeam\b|gpt|ollama|\bb-(?:rag|lc|agent|itemwise|rules)\b|heldout-|dev10"
                    r"|\brule\s+[A-Z]{2,}-|\bretriev|\bgraph\b|\bcrosswalk\b", re.I)
SHOWN = ["item text (target version)", "decision", "cited evidence (sid: text)", "rationale", "repair",
         "abstained / review flag"]


def blind(text: str, where: str, log: list[dict]) -> str:
    for m in RULE_ID.finditer(text):
        log.append({"where": where, "removed": m.group(0).strip()})
    out = RULE_ID.sub("", text)
    # internal decision codes inside free text -> the same plain names the decision column shows
    for code, plain in PLAIN_DECISION.items():
        if code in out:
            log.append({"where": where, "replaced": code, "with": f'"{plain}"'})
            out = out.replace(code, f'"{plain}"')
    for m in REVEAL.finditer(out):
        log.append({"where": where, "found_not_removed": m.group(0), "context": out[max(0, m.start() - 40): m.end() + 40]})
    return out


INPUT = PatternFill("solid", fgColor="DDEBF7")
WRAP = Alignment(wrap_text=True, vertical="top")


def item_texts() -> dict[str, str]:
    out = {}
    for pair_dir in GUIDELINES.glob("*-*-*"):
        for fn in ("items_new.yaml", "items_old.yaml"):
            p = pair_dir / fn
            if p.exists():
                for it in load_yaml(p).get("items", []):
                    out[it["id"]] = it["text"]
    return out


def write_sheet(path: Path, rows: list[dict], rater: str | None) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Rate"
    ws.append(["Rater ID", rater or "", "", "Rate each row independently. System identity is hidden on purpose."])
    ws["B1"].fill = INPUT
    ws.append([])
    ws.append(COLUMNS + [q for q, _ in QUESTIONS] + ["comment"])
    for c in ws[3]:
        c.font = Font(bold=True)
    dvs = []
    for _, opts in QUESTIONS:
        dv = DataValidation(type="list", formula1='"' + ",".join(opts) + '"', allow_blank=True)
        ws.add_data_validation(dv)
        dvs.append(dv)
    for r in rows:
        ws.append([r.get(c, "") for c in COLUMNS] + [None] * (len(QUESTIONS) + 1))
        n = ws.max_row
        for k, dv in enumerate(dvs):
            cell = ws.cell(row=n, column=len(COLUMNS) + 1 + k)
            cell.fill = INPUT
            dv.add(cell.coordinate)
        ws.cell(row=n, column=len(COLUMNS) + len(QUESTIONS) + 1).fill = INPUT
        for col in (4, 6, 7, 8):
            ws.cell(row=n, column=col).alignment = WRAP
    if not rows:  # template: give the drop-downs 60 empty rows
        for n in range(4, 64):
            for k, dv in enumerate(dvs):
                dv.add(ws.cell(row=n, column=len(COLUMNS) + 1 + k).coordinate)
    for col, w in zip("ABCDEFGHIJKLMN", (10, 16, 16, 40, 22, 60, 45, 35, 14, 12, 12, 12, 12, 30), strict=True):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "B4"
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def load_preds(path: Path) -> dict[tuple[str, str], dict]:
    out = {}
    for res in read_jsonl(path):
        for d in res.get("decisions", []):
            key = d.get("target_item") or f"removed:{d.get('legacy_item')}"
            out[(res["doc_id"], key)] = d
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", action="store_true")
    ap.add_argument("--pred-a", type=Path)
    ap.add_argument("--name-a")
    ap.add_argument("--pred-b", type=Path)
    ap.add_argument("--name-b")
    ap.add_argument("--slots", type=int, default=30)
    ap.add_argument("--pair", help="only documents of this pair_id, e.g. prisma-2009-2020")
    ap.add_argument("--out", type=Path, default=ANNOT / "rating")
    args = ap.parse_args()
    if args.template:
        write_sheet(args.out / "rating_template.xlsx", [], None)
        print(f"template -> {args.out / 'rating_template.xlsx'}")
        return
    if not (args.pred_a and args.pred_b and args.name_a and args.name_b):
        sys.exit("need --pred-a/--name-a and --pred-b/--name-b (or --template)")

    held = set(read_json(CORPUS / "splits.json")["heldout"])
    a, b = load_preds(args.pred_a), load_preds(args.pred_b)
    pair_of = {d: read_json(DOCS / f"{d}.json")["pair_id"] for d in {k[0] for k in set(a) & set(b)} if d in held}
    common_keys = sorted(k for k in set(a) & set(b) if k[0] in pair_of and (not args.pair or pair_of[k[0]] == args.pair))
    if not common_keys:
        sys.exit("no held-out (document, item) decided by both systems for this filter")
    disagree = [k for k in common_keys if a[k]["decision"] != b[k]["decision"]]
    agree = [k for k in common_keys if a[k]["decision"] == b[k]["decision"]]
    r = rng("rating-slots")
    n_dis = min(len(disagree), args.slots // 2)
    slots = r.sample(disagree, n_dis) + r.sample(agree, min(len(agree), args.slots - n_dis))
    texts = item_texts()
    sent_cache: dict[str, dict[str, str]] = {}

    def sent(doc_id: str, sid: str) -> str:
        if doc_id not in sent_cache:
            sent_cache[doc_id] = {s["sid"]: s["text"] for s in read_json(DOCS / f"{doc_id}.json")["sentences"]}
        return sent_cache[doc_id].get(sid, "?")

    decisions, key, log = [], {}, []
    for doc_id, item in slots:
        for sys_name, preds in ((args.name_a, a), (args.name_b, b)):
            d = preds[(doc_id, item)]
            decisions.append((doc_id, item, sys_name, d))
    r.shuffle(decisions)
    rows = []
    for i, (doc_id, item, sys_name, d) in enumerate(decisions, start=1):
        rid = f"R{i:03d}"
        key[rid] = {"system": sys_name, "doc_id": doc_id, "item": item}
        ev = "\n".join(f"{s}: {sent(doc_id, s)}" for s in d.get("evidence_sids", []))
        rep = d.get("repair") or {}
        flag = "abstained: " + (d.get("abstain_reason") or "") if d.get("abstained") else (
            "human review requested" if d.get("human_review_required") else "")
        row = {
            "rating_id": rid, "document": doc_id, "item": item,
            "item text (target version)": texts.get(d.get("target_item") or d.get("legacy_item") or "", ""),
            "decision": PLAIN_DECISION.get(d.get("decision"), d.get("decision")), "cited evidence (sid: text)": ev,
            "rationale": d.get("rationale") or "", "repair": rep.get("description") or "",
            "abstained / review flag": flag,
        }
        for col in SHOWN:
            row[col] = blind(str(row[col]), f"{rid}/{col}", log)
        rows.append(row)
    # 2 raters per decision, balanced over the 6 rater pairs
    rater_pairs = list(combinations(RATERS, 2))
    per_rater: dict[str, list[dict]] = defaultdict(list)
    assignment = {}
    for i, row in enumerate(rows):
        pr = rater_pairs[i % len(rater_pairs)]
        assignment[row["rating_id"]] = list(pr)
        for rater in pr:
            per_rater[rater].append(row)
    for rater, rr in per_rater.items():
        rr = rr[:]
        rng(f"rating-order-{rater}").shuffle(rr)
        write_sheet(args.out / f"rating_{rater}.xlsx", rr, rater)
    write_json(args.out / "rating_key.json", {"WARNING": "do not share with raters", "key": key,
                                               "rater_assignment": assignment,
                                               "systems": {"a": str(args.pred_a), "b": str(args.pred_b)},
                                               "names": {"a": args.name_a, "b": args.name_b}, "pair": args.pair})
    write_json(args.out / "blinding_log.json", {"WARNING": "do not share with raters (names systems by context)",
                                                "removed": [x for x in log if "removed" in x],
                                                "replaced": [x for x in log if "replaced" in x],
                                                "found_not_removed": [x for x in log if "found_not_removed" in x]})
    print(f"blinding: {sum('removed' in x for x in log)} rule-ID tokens removed; "
          f"{sum('replaced' in x for x in log)} decision codes in text replaced by plain names; "
          f"{sum('found_not_removed' in x for x in log)} other matches to inspect (blinding_log.json)")
    print(f"{len(rows)} decisions ({len(slots)} slots, {n_dis} disagreements); per rater:",
          {k: len(v) for k, v in per_rater.items()})


if __name__ == "__main__":
    main()

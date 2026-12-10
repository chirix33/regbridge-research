"""Import returned Tier H packets -> gold/tier_h.jsonl, agreement statistics and an adjudication queue.

  python scripts/rg_corpus/import_packets.py [--returned DIR] [--adjudication CSV] [--out-dir DIR]

- DIR (default data/rg-corpus/annotation/returned/) holds the filled .xlsx files, any sub-folder layout.
- Every packet is validated: doc_id and item list match the packet manifest, the annotator is assigned to the
  document, adequacy is one of the drop-down values, evidence sids exist in the document, NOTE given for "unclear".
- Double-labelled documents: Cohen's kappa per item type (ADDED / REVISED / all) on adequacy (4 classes) and on
  the binary adequate vs not-adequate, plus mean Jaccard of evidence sids.
- Gold: single-labelled -> the annotator's label; double-labelled -> the shared label when both agree on
  adequacy (evidence = union), otherwise the user's row in the adjudication CSV; unadjudicated disagreements are
  written to annotation/adjudication_queue.csv and left OUT of tier_h.jsonl.
- Adequacy -> decision (docs/annotation/guideline.md §5):
    adequate: REUSE_AS_IS if the REVISED item keeps its number, else REUSE_WITH_NEW_CONTEXT
    partial | absent: ADD_REQUIRED_CONTENT
    unclear: HUMAN_EXPERT_REVIEW
"""

from __future__ import annotations

import argparse
import datetime as dt
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ANNOT, CORPUS, DOCS, GOLD, read_json, sha256_file, write_json, write_jsonl  # noqa: E402

ADEQ = {"adequate", "partial", "absent", "unclear"}
# Sprint plan (docs/pivot/05) froze the benchmark gold at noon Tue 9 Dec 2026 (US Central = 18:00Z).
# Labels received after that are recorded as a late addition; nothing frozen is rewritten.
GOLD_FREEZE_UTC = "2026-12-09T18:00:00Z"


def cohen_kappa(a: list[str], b: list[str]) -> float | None:
    n = len(a)
    if n == 0:
        return None
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    if pe == 1:
        return 1.0 if po == 1 else 0.0
    return round((po - pe) / (1 - pe), 4)


def parse_sids(text: str | None) -> list[str]:
    if not text:
        return []
    out = []
    for tok in re.split(r"[,\s;]+", str(text).strip()):
        if not tok:
            continue
        tok = tok.lower()
        if re.fullmatch(r"\d+", tok):
            tok = f"s{int(tok):04d}"
        out.append(tok)
    return sorted(set(out))


def read_packet(path: Path) -> dict:
    wb = load_workbook(path, data_only=True)
    meta = {r[0].value: r[1].value for r in wb["_meta"].iter_rows()}
    ws = wb["Items"]
    annotator = (ws["E1"].value or "").strip()
    rows = []
    for r in ws.iter_rows(min_row=4, values_only=True):
        if not r or not r[0]:
            continue
        rows.append(
            {"target_item": r[0], "item_type": r[1], "evidence_sids": parse_sids(r[5]),
             "adequacy": (str(r[6]).strip().lower() if r[6] else None), "confidence": r[7], "note": r[8]}
        )
    return {"path": str(path), "doc_id": meta["doc_id"], "pair_id": meta["pair_id"], "items": meta["items"].split(","),
            "packet_version": meta["packet_version"], "annotator": annotator, "rows": rows}


def decide(adequacy: str, item: dict) -> str:
    if adequacy == "unclear":
        return "HUMAN_EXPERT_REVIEW"
    if adequacy in ("partial", "absent"):
        return "ADD_REQUIRED_CONTENT"
    if item["item_type"] == "REVISED" and all(o["number"] == item["number"] for o in item["old_items"]):
        return "REUSE_AS_IS"
    return "REUSE_WITH_NEW_CONTEXT"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--returned", type=Path, default=ANNOT / "returned")
    ap.add_argument("--adjudication", type=Path, default=ANNOT / "adjudication.csv")
    ap.add_argument("--out-dir", type=Path, default=GOLD)
    ap.add_argument("--adjudicated-on", help="date the adjudication CSV was decided (YYYY-MM-DD), for the report")
    ap.add_argument("--adjudication-note", help="who decided the adjudication and how, for the report")
    ap.add_argument("--received-utc", help="when the forms were received (ISO, UTC); default newest form mtime")
    args = ap.parse_args()

    splits = read_json(CORPUS / "splits.json")
    assign = read_json(ANNOT / "assignment.json")["per_document"]
    tier_items = read_json(ANNOT / "tier_h_items.json")
    item_spec = {i["target_item"]: i for p in tier_items["pairs"].values() for i in p["items"]}
    errors: list[str] = []
    labels: dict[tuple[str, str], dict[str, dict]] = defaultdict(dict)
    pair_of: dict[str, str] = {}
    files = sorted(args.returned.rglob("*.xlsx"))
    for f in files:
        if f.name.startswith("~$"):
            continue
        p = read_packet(f)
        did, ann = p["doc_id"], p["annotator"]
        if did not in splits["tier_h"]:
            errors.append(f"{f.name}: {did} is not a Tier H document")
            continue
        if ann not in assign.get(did, []):
            errors.append(f"{f.name}: annotator '{ann}' is not assigned to {did}")
            continue
        sids = {s["sid"] for s in read_json(DOCS / f"{did}.json")["sentences"]}
        pair_of[did] = p["pair_id"]
        got = {r["target_item"] for r in p["rows"]}
        if got != set(p["items"]):
            errors.append(f"{f.name}: item rows changed")
        for r in p["rows"]:
            loc = f"{f.name}:{r['target_item']}"
            if r["adequacy"] not in ADEQ:
                errors.append(f"{loc}: adequacy missing or invalid ({r['adequacy']!r})")
                continue
            bad = [s for s in r["evidence_sids"] if s not in sids]
            if bad:
                errors.append(f"{loc}: unknown sids {bad}")
            if r["adequacy"] == "unclear" and not r["note"]:
                errors.append(f"{loc}: NOTE required for 'unclear'")
            if r["adequacy"] in ("adequate", "partial") and not r["evidence_sids"]:
                errors.append(f"{loc}: '{r['adequacy']}' needs at least one evidence sid")
            if (did, r["target_item"]) in labels and ann in labels[(did, r["target_item"])]:
                errors.append(f"{loc}: duplicate packet for annotator {ann}")
            labels[(did, r["target_item"])][ann] = r

    # agreement on double-labelled documents
    pairs_by_type: dict[str, tuple[list, list]] = defaultdict(lambda: ([], []))
    jacc: dict[str, list[float]] = defaultdict(list)
    for (did, item), by_ann in labels.items():
        if did not in splits["tier_h_double"] or len(by_ann) != 2:
            continue
        (a, ra), (b, rb) = sorted(by_ann.items())
        typ = item_spec[item]["item_type"]
        for key in (typ, "ALL"):
            pairs_by_type[key][0].append(ra["adequacy"])
            pairs_by_type[key][1].append(rb["adequacy"])
            sa, sb = set(ra["evidence_sids"]), set(rb["evidence_sids"])
            if sa or sb:
                jacc[key].append(len(sa & sb) / len(sa | sb))
    agreement = {}
    for key, (xa, xb) in sorted(pairs_by_type.items()):
        bin_a = ["adequate" if x == "adequate" else "not" for x in xa]
        bin_b = ["adequate" if x == "adequate" else "not" for x in xb]
        agreement[key] = {
            "n_item_pairs": len(xa),
            "kappa_4class": cohen_kappa(xa, xb),
            "kappa_binary_adequate": cohen_kappa(bin_a, bin_b),
            "raw_agreement": round(sum(x == y for x, y in zip(xa, xb, strict=True)) / len(xa), 4) if xa else None,
            "mean_evidence_jaccard": round(sum(jacc[key]) / len(jacc[key]), 4) if jacc[key] else None,
        }

    # adjudication
    adjud: dict[tuple[str, str], dict] = {}
    if args.adjudication.exists():
        with args.adjudication.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("adequacy"):
                    adjud[(r["doc_id"], r["target_item"])] = {"adequacy": r["adequacy"].strip().lower(),
                                                              "evidence_sids": parse_sids(r.get("evidence_sids"))}
    for (did, item), lab in adjud.items():
        loc = f"adjudication {did}:{item}"
        if (did, item) not in labels:
            errors.append(f"{loc}: no annotated item to adjudicate")
            continue
        if lab["adequacy"] not in ADEQ:
            errors.append(f"{loc}: adequacy invalid ({lab['adequacy']!r})")
        dsids = {s["sid"] for s in read_json(DOCS / f"{did}.json")["sentences"]}
        if bad := [s for s in lab["evidence_sids"] if s not in dsids]:
            errors.append(f"{loc}: unknown sids {bad}")
    gold, queue = [], []
    for (did, item), by_ann in sorted(labels.items()):
        spec = item_spec[item]
        anns = sorted(by_ann)
        if (did, item) in adjud:
            lab, prov = adjud[(did, item)], "adjudication:user"
        elif len(anns) == 1:
            lab, prov = by_ann[anns[0]], f"annotation:{anns[0]}"
        elif by_ann[anns[0]]["adequacy"] == by_ann[anns[1]]["adequacy"]:
            ev = sorted(set(by_ann[anns[0]]["evidence_sids"]) | set(by_ann[anns[1]]["evidence_sids"]))
            lab, prov = {"adequacy": by_ann[anns[0]]["adequacy"], "evidence_sids": ev}, f"annotation:{'+'.join(anns)}:agreed"
        else:
            queue.append({"doc_id": did, "target_item": item, "item_type": spec["item_type"],
                          **{f"{a}_adequacy": by_ann[a]["adequacy"] for a in anns},
                          **{f"{a}_evidence": ",".join(by_ann[a]["evidence_sids"]) for a in anns},
                          **{f"{a}_note": by_ann[a]["note"] or "" for a in anns}})
            continue
        gold.append({
            "doc_id": did, "pair_id": pair_of[did], "target_item": item,
            "legacy_item": spec["old_items"][0]["id"] if spec["old_items"] else None,
            "decision": decide(lab["adequacy"], spec), "evidence_sids": lab["evidence_sids"],
            "adequacy": None if lab["adequacy"] == "unclear" else lab["adequacy"],
            "item_type": spec["item_type"], "tier": "H", "provenance": prov, "review_status": "candidate",
        })
    args.out_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(args.out_dir / "tier_h.jsonl", gold)
    qpath = (args.out_dir if args.out_dir != GOLD else ANNOT) / "adjudication_queue.csv"
    with qpath.open("w", encoding="utf-8", newline="") as fh:
        cols = sorted({k for q in queue for k in q}, key=lambda k: (k not in ("doc_id", "target_item", "item_type"), k))
        w = csv.DictWriter(fh, fieldnames=cols or ["doc_id", "target_item"])
        w.writeheader()
        w.writerows(queue)
    received = args.received_utc or (dt.datetime.fromtimestamp(max(f.stat().st_mtime for f in files), dt.timezone.utc)
                                     .strftime("%Y-%m-%dT%H:%M:%SZ") if files else None)
    expected = sum(len(assign.get(d, [])) for d in splits["tier_h"])
    report = {
        "packets_read": len(files), "labellings_expected": expected,
        "documents_with_labels": len({d for d, _ in labels}), "errors": errors,
        "agreement_double_docs": agreement, "gold_rows": len(gold), "adjudication_queue": len(queue),
        "decisions": dict(Counter(g["decision"] for g in gold)),
        "tier_h_items_sha256": sha256_file(ANNOT / "tier_h_items.json"),
        "returned_forms_sha256": {f.relative_to(args.returned).as_posix(): sha256_file(f) for f in files},
        "adjudication": {
            "csv": args.adjudication.name if args.adjudication.exists() else None,
            "csv_sha256": sha256_file(args.adjudication) if args.adjudication.exists() else None,
            "rows_applied": sum(g["provenance"] == "adjudication:user" for g in gold),
            "decided_on": args.adjudicated_on, "note": args.adjudication_note,
            "agreement_basis": "kappa and Jaccard are computed on the annotators' labels before adjudication",
        },
        "label_provenance": {
            "source": "trained graduate annotators A1-A4 (pseudonyms), docs/annotation/guideline.md v1",
            "review_status": "candidate", "expert_validated": False,
            "received_utc": received, "gold_freeze_utc": GOLD_FREEZE_UTC,
            "late_addition": received > GOLD_FREEZE_UTC,
            "note": ("Received after the noon 9 Dec 2026 gold freeze: a late addition. No frozen file, split or "
                     "label was changed; the frozen benchmark held no human SPIRIT/CONSORT labels.")
            if received > GOLD_FREEZE_UTC else "Received before the gold freeze.",
        },
    }
    write_json(args.out_dir / "tier_h_report.json", report)
    print({k: v for k, v in report.items() if k not in ("errors", "returned_forms_sha256")})
    if errors:
        print(f"{len(errors)} validation errors (see tier_h_report.json); first ones:")
        for e in errors[:15]:
            print("  ", e)


if __name__ == "__main__":
    main()

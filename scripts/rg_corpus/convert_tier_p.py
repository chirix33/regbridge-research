"""Tier P gold: PRISMA-AI human PRISMA 2020 item judgements on 2009-era reviews -> gold/tier_p.jsonl.

Rules (docs/annotation/tier_p_rules.md, rule ids TP-1 ... TP-5):
- Scope: reviews in splits.json "tier_p" (2009-era, full text); main-body PRISMA 2020 items present in W1's
  items_new.yaml. The abstract checklist (PRISMA 2020 for Abstracts) and main item 2 (not judged in PRISMA-AI) are
  out of scope.
- TP-1 judgement "No"  -> ADD_REQUIRED_CONTENT, adequacy "absent" (the binary label collapses partial into No)
- judgement "Yes" -> adequacy "adequate", decision by the crosswalk edges into the 2020 item:
  - TP-2 ADDED item                                   -> REUSE_WITH_NEW_CONTEXT
  - TP-3 one-to-one UNCHANGED / RENUMBERED / REVISED -> REUSE_AS_IS if the number is unchanged, else
         REUSE_WITH_NEW_CONTEXT
  - TP-4 any MERGED_INTO / SPLIT_INTO edge            -> BREAK_LINEAGE_AND_REAUTHOR
- TP-5 rows whose edges include an advisory edge carry edge_basis "advisory"; W4 should report them separately.
- Every row has content_present (Yes/No). This binary is the primary Tier P target; the 7-class decision is
  derived and secondary. Rows carry no evidence sids: PRISMA-AI has no sentence-level evidence.
Labels derived from PRISMA-AI stay CC BY-SA 4.0 (license field on every row).
"""

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CORPUS, GOLD, GUIDELINES, PAIR_PRISMA, load_yaml, read_json, read_jsonl, sha256_file, write_json, write_jsonl  # noqa: E402


def num(item_id: str) -> str:
    return item_id.split(":", 1)[1]


def main() -> None:
    splits = read_json(CORPUS / "splits.json")
    tier_p = set(splits["tier_p"])
    xw = load_yaml(GUIDELINES / PAIR_PRISMA / "crosswalk.yaml")
    new_ids = {i["id"] for i in load_yaml(GUIDELINES / PAIR_PRISMA / "items_new.yaml")["items"]}
    inc: dict[str, list[dict]] = defaultdict(list)
    for e in xw["edges"]:
        if e.get("new_item"):
            inc[e["new_item"]].append(e)
    era = read_json(CORPUS / "prisma_era.json")["reviews"]
    rows, skipped = [], Counter()
    for j in read_jsonl(CORPUS / "prisma_ai_judgements.jsonl"):
        if j["doc_id"] not in tier_p:
            continue
        if j["checklist"] != "main":
            skipped["abstract checklist (out of scope)"] += 1
            continue
        item = j["item"]
        if item not in new_ids:
            skipped[f"item not in W1 items_new: {item}"] += 1
            continue
        val = str(j["judgement"]).strip().lower()
        if val not in ("yes", "no"):
            skipped[f"judgement not Yes/No: {j['judgement']!r}"] += 1
            continue
        edges = inc.get(item, [])
        types = {e["change_type"] for e in edges}
        olds = sorted({e["old_item"] for e in edges if e.get("old_item")})
        if val == "no":
            dec, rule, adeq = "ADD_REQUIRED_CONTENT", "TP-1", "absent"
        elif "ADDED" in types:
            dec, rule, adeq = "REUSE_WITH_NEW_CONTEXT", "TP-2", "adequate"
        elif types & {"MERGED_INTO", "SPLIT_INTO"}:
            dec, rule, adeq = "BREAK_LINEAGE_AND_REAUTHOR", "TP-4", "adequate"
        elif len(edges) == 1:
            same = num(olds[0]) == num(item) if olds else False
            dec, rule, adeq = ("REUSE_AS_IS" if same else "REUSE_WITH_NEW_CONTEXT"), "TP-3", "adequate"
        else:
            skipped[f"no usable crosswalk edge: {item}"] += 1
            continue
        rows.append({
            "doc_id": j["doc_id"], "pair_id": PAIR_PRISMA, "target_item": item,
            "legacy_item": olds[0] if olds else None, "legacy_items": olds, "change_types": sorted(types),
            "decision": dec, "evidence_sids": [], "adequacy": adeq, "content_present": val == "yes",
            "edge_basis": "advisory" if any(e.get("enforcement_mode") != "hard" for e in edges) else "hard",
            "rule_id": rule, "tier": "P",
            "provenance": f"prisma-ai:{j['prisma_ai_id']}+" + "+".join(e["id"] for e in edges),
            "review_status": "candidate", "license": "CC-BY-SA-4.0",
            "prisma_ai_release": era[j["doc_id"]]["prisma_ai_release"],
            "label_source_license": era[j["doc_id"]]["label_source_license"],
        })
    rows.sort(key=lambda r: (r["doc_id"], r["target_item"]))
    write_jsonl(GOLD / "tier_p.jsonl", rows)
    report = {
        "documents": len({r["doc_id"] for r in rows}),
        "rows": len(rows),
        "decisions": dict(Counter(r["decision"] for r in rows)),
        "content_present": dict(Counter(str(r["content_present"]) for r in rows)),
        "rules": dict(Counter(r["rule_id"] for r in rows)),
        "advisory_rows": sum(1 for r in rows if r["edge_basis"] == "advisory"),
        "skipped": dict(skipped),
        "crosswalk_sha256": sha256_file(GUIDELINES / PAIR_PRISMA / "crosswalk.yaml"),
        "gold_sha256": sha256_file(GOLD / "tier_p.jsonl"),
        "license": "CC-BY-SA-4.0 (derived from PRISMA-AI)",
        "documents_by_release": dict(Counter(era[d]["prisma_ai_release"] for d in {r["doc_id"] for r in rows})),
    }
    write_json(GOLD / "tier_p_report.json", report)
    print(report)


if __name__ == "__main__":
    main()

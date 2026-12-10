"""Tier M (mechanical) gold: project expert SPIRIT 2013 / CONSORT 2010 sentence labels through W1's crosswalk.

Rules are specified in docs/annotation/tier_m_rules.md (rule ids TM-1 ... TM-7). Summary:
- A 2025 target item is in Tier M only if EVERY crosswalk edge into it is `enforcement_mode: hard` and of type
  UNCHANGED, RENUMBERED, MERGED_INTO or SPLIT_INTO. Items with any REVISED, ADDED or advisory edge are left to
  Tier H (or to no tier).
- An old item counts as "annotated" only if the corpus annotation scheme covers it (old_item_coverage.json).
- TM-1 UNCHANGED, legacy sentences present            -> REUSE_AS_IS
- TM-2 RENUMBERED, legacy sentences present           -> REUSE_WITH_NEW_CONTEXT
- TM-3 any MERGED_INTO/SPLIT_INTO, sentences present  -> BREAK_LINEAGE_AND_REAUTHOR
- TM-4 all source old items covered, none labelled    -> ADD_REQUIRED_CONTENT (adequacy "absent")
- TM-5 hard REMOVED edge, legacy sentences present    -> DO_NOT_REUSE (target_item null)
- TM-6 TM-1/TM-2 row whose evidence sentence matches a hard stale pattern -> REUSE_AFTER_METADATA_REPAIR
- TM-7 skip: no sentence labelled and >= 1 source old item not covered by the annotation scheme (unknown)
Separate file gold/tier_m_wording.jsonl (NOT strict Tier M; author_interpretation):
- TM-8 one-to-one hard REVISED edge with listed_in_change_summary: false (W1/W3 read these as wording alignment):
  sentences present -> REUSE_AS_IS if the item number is unchanged, else REUSE_WITH_NEW_CONTEXT;
  old item covered and no sentences -> ADD_REQUIRED_CONTENT.
Also writes gold/stale_refs.jsonl: every sentence in every SCCTM document matching a W1 hard stale pattern.

  python scripts/rg_corpus/project_tier_m.py
"""

from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    CORPUS,
    DOCS,
    GOLD,
    GUIDELINES,
    PAIR_CONSORT,
    PAIR_SPIRIT,
    load_yaml,
    read_json,
    read_jsonl,
    sha256_file,
    write_json,
    write_jsonl,
)

MECH = {"UNCHANGED", "RENUMBERED", "MERGED_INTO", "SPLIT_INTO"}
OLD_PREFIX = {PAIR_SPIRIT: "SPIRIT-2013", PAIR_CONSORT: "CONSORT-2010"}


def load_stale(pair_id: str) -> list[tuple[str, re.Pattern]]:
    path = GUIDELINES / pair_id / "stale_patterns.yaml"
    if not path.exists():
        return []
    out = []
    for p in load_yaml(path).get("patterns", []):
        if p.get("enforcement_mode") != "hard":
            continue
        flags = re.I if "IGNORECASE" in str(p.get("flags", "")) else 0
        out.append((p["id"], re.compile(p["regex"], flags)))
    return out


def _num(item_id: str) -> str:
    return item_id.split(":", 1)[1]


def project_pair(pair_id: str, coverage: dict, labels: dict, report: dict) -> tuple[list[dict], list[dict], list[dict]]:
    xw_path = GUIDELINES / pair_id / "crosswalk.yaml"
    xw = load_yaml(xw_path)
    report["crosswalk_sha256"][pair_id] = sha256_file(xw_path)
    covered = set(coverage[OLD_PREFIX[pair_id]]["sentence_level_covered"])
    incoming: dict[str, list[dict]] = defaultdict(list)
    removed: list[dict] = []
    for e in xw["edges"]:
        if e["change_type"] == "REMOVED":
            if e.get("enforcement_mode") == "hard" and e.get("old_item"):
                removed.append(e)
            continue
        if e.get("new_item"):
            incoming[e["new_item"]].append(e)
    mech_items: dict[str, list[dict]] = {}
    wording_items: dict[str, dict] = {}
    for item, edges in sorted(incoming.items()):
        if (len(edges) == 1 and edges[0]["change_type"] == "REVISED" and edges[0].get("enforcement_mode") == "hard"
                and not edges[0].get("listed_in_change_summary") and edges[0].get("old_item")):
            wording_items[item] = edges[0]
        if all(e.get("enforcement_mode") == "hard" and e["change_type"] in MECH and e.get("old_item") for e in edges):
            mech_items[item] = edges
        else:
            report["items_not_mechanical"][pair_id].append(
                {"item": item, "edges": [f"{e['id']}:{e['change_type']}:{e.get('enforcement_mode')}" for e in edges]}
            )
    report["mechanical_items"][pair_id] = sorted(mech_items)
    report["removed_edges"][pair_id] = [e["id"] for e in removed]
    stale = load_stale(pair_id)

    report["wording_items"][pair_id] = sorted(wording_items)
    rows: list[dict] = []
    stale_rows: list[dict] = []
    wording_rows: list[dict] = []
    for path in sorted(DOCS.glob("scctm-*.json")):
        doc = read_json(path)
        if doc["pair_id"] != pair_id:
            continue
        did = doc["doc_id"]
        text_by_sid = {s["sid"]: s["text"] for s in doc["sentences"]}
        stale_hits: dict[str, list[str]] = defaultdict(list)
        for sid, txt in text_by_sid.items():
            for pid, rx in stale:
                if rx.search(txt):
                    stale_hits[sid].append(pid)
        for sid, pids in sorted(stale_hits.items()):
            stale_rows.append({"doc_id": did, "pair_id": pair_id, "sid": sid, "pattern_ids": pids, "tier": "M"})
        lab = labels.get(did, {})
        for item, edges in mech_items.items():
            olds = sorted({e["old_item"] for e in edges})
            types = {e["change_type"] for e in edges}
            sids = sorted({s for o in olds for s in lab.get(o, [])})
            prov = "projection:" + "+".join(e["id"] for e in edges)
            base = {
                "doc_id": did, "pair_id": pair_id, "target_item": item, "legacy_item": olds[0],
                "legacy_items": olds, "change_types": sorted(types),
            }
            if not sids:
                if any(o not in covered for o in olds):
                    report["skipped"][pair_id]["TM-7 unknown (old item not annotated in corpus)"] += 1
                    continue
                rows.append({**base, "decision": "ADD_REQUIRED_CONTENT", "evidence_sids": [], "adequacy": "absent",
                             "rule_id": "TM-4"} | _tail(prov))
                continue
            one_to_one = len(edges) == 1
            if one_to_one and types == {"UNCHANGED"}:
                decision, rule = "REUSE_AS_IS", "TM-1"
            elif one_to_one and types == {"RENUMBERED"}:
                decision, rule = "REUSE_WITH_NEW_CONTEXT", "TM-2"
            else:
                decision, rule = "BREAK_LINEAGE_AND_REAUTHOR", "TM-3"
            stale_ids = sorted({p for s in sids for p in stale_hits.get(s, [])})
            if rule in ("TM-1", "TM-2") and stale_ids:
                decision, rule = "REUSE_AFTER_METADATA_REPAIR", "TM-6"
            row = {**base, "decision": decision, "evidence_sids": sids, "adequacy": None, "rule_id": rule}
            if stale_ids:
                row["stale_pattern_ids"] = stale_ids
            rows.append(row | _tail(prov))
        for item, e in wording_items.items():
            o = e["old_item"]
            sids = sorted(lab.get(o, []))
            base = {"doc_id": did, "pair_id": pair_id, "target_item": item, "legacy_item": o, "legacy_items": [o],
                    "change_types": ["REVISED"], "basis": "author_interpretation: unlisted REVISED = wording alignment"}
            if sids:
                dec = "REUSE_AS_IS" if _num(o) == _num(item) else "REUSE_WITH_NEW_CONTEXT"
                wording_rows.append({**base, "decision": dec, "evidence_sids": sids, "adequacy": None,
                                     "rule_id": "TM-8"} | _tail(f"projection:{e['id']}"))
            elif o in covered:
                wording_rows.append({**base, "decision": "ADD_REQUIRED_CONTENT", "evidence_sids": [],
                                     "adequacy": "absent", "rule_id": "TM-8"} | _tail(f"projection:{e['id']}"))
            else:
                report["skipped"][pair_id]["TM-8 unknown (old item not annotated)"] += 1
        for e in removed:
            o = e["old_item"]
            sids = sorted(lab.get(o, []))
            if not sids:
                key = "removed item without legacy content (no row)" if o in covered else "TM-7 removed item not annotated"
                report["skipped"][pair_id][key] += 1
                continue
            rows.append(
                {"doc_id": did, "pair_id": pair_id, "target_item": None, "legacy_item": o, "legacy_items": [o],
                 "change_types": ["REMOVED"], "decision": "DO_NOT_REUSE", "evidence_sids": sids, "adequacy": None,
                 "rule_id": "TM-5"} | _tail(f"projection:{e['id']}")
            )
    return rows, stale_rows, wording_rows


def _tail(prov: str) -> dict:
    return {"tier": "M", "provenance": prov, "review_status": "candidate"}


def main() -> None:
    coverage = read_json(CORPUS / "old_item_coverage.json")
    labels: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for r in read_jsonl(CORPUS / "old_labels.jsonl"):
        labels[r["doc_id"]][r["old_item"]].append(r["sid"])
    report: dict = {
        "crosswalk_sha256": {}, "mechanical_items": {}, "removed_edges": {},
        "items_not_mechanical": defaultdict(list), "skipped": defaultdict(Counter), "wording_items": {},
        "old_labels_sha256": sha256_file(CORPUS / "old_labels.jsonl"),
    }
    all_rows, all_stale, all_wording = [], [], []
    for pair in (PAIR_SPIRIT, PAIR_CONSORT):
        rows, stale, wording = project_pair(pair, coverage, labels, report)
        all_rows += rows
        all_stale += stale
        all_wording += wording
    all_wording.sort(key=lambda r: (r["doc_id"], r["target_item"]))
    write_jsonl(GOLD / "tier_m_wording.jsonl", all_wording)
    report["wording_rows"] = len(all_wording)
    report["wording_counts"] = {f"{p}|{d}": n for (p, d), n in sorted(Counter((r["pair_id"], r["decision"]) for r in all_wording).items())}
    all_rows.sort(key=lambda r: (r["doc_id"], r["target_item"] or "~", r["legacy_item"] or ""))
    write_jsonl(GOLD / "tier_m.jsonl", all_rows)
    write_jsonl(GOLD / "stale_refs.jsonl", all_stale)
    by = Counter((r["pair_id"], r["decision"]) for r in all_rows)
    report["counts_by_pair_decision"] = {f"{p}|{d}": n for (p, d), n in sorted(by.items())}
    report["counts_by_rule"] = dict(sorted(Counter(r["rule_id"] for r in all_rows).items()))
    report["rows_total"] = len(all_rows)
    report["stale_ref_sentences"] = len(all_stale)
    report["skipped"] = {k: dict(v) for k, v in report["skipped"].items()}
    report["items_not_mechanical"] = dict(report["items_not_mechanical"])
    report["gold_sha256"] = sha256_file(GOLD / "tier_m.jsonl")
    write_json(GOLD / "tier_m_report.json", report)
    print(f"tier_m rows: {len(all_rows)}")
    for k, v in report["counts_by_pair_decision"].items():
        print(f"  {k}: {v}")
    print("skipped:", report["skipped"])
    print("stale-ref sentences:", len(all_stale))
    print("tier_m_wording (TM-8, separate file):", report["wording_counts"])


if __name__ == "__main__":
    main()

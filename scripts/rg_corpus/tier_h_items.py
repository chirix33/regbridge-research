"""Select the Tier H target items from W1's crosswalk and attach the 2025 expanded-checklist elements.

Tier H item rule (docs/annotation/guideline.md §1): a 2025 item is labelled by annotators if it has
- an ADDED edge, or
- a REVISED edge with listed_in_change_summary: true (named in the statement's Box 1).
Items reachable only through advisory edges are excluded (no official item-level mapping to judge against).

Elements to look for come verbatim from the CC BY 4.0 expanded checklists (SPIRIT 2025 S1 Appendix,
CONSORT 2025 S2 Appendix; PLoS Med 2025), pinned by W1 under data/guidelines/snapshots/.

  python scripts/rg_corpus/tier_h_items.py   -> data/rg-corpus/annotation/tier_h_items.json
"""

from __future__ import annotations

import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ANNOT, GUIDELINES, PAIR_CONSORT, PAIR_SPIRIT, load_yaml, sha256_file, write_json  # noqa: E402

EXPANDED = {
    PAIR_SPIRIT: ("spirit2025_plosmed_S1.docx", "spirit2025-plosmed-s1", "SPIRIT 2025 expanded checklist (S1 Appendix)"),
    PAIR_CONSORT: ("consort2025_plosmed_S2.docx", "consort2025-plosmed-s2", "CONSORT 2025 expanded checklist (S2 Appendix)"),
}


def docx_lines(path: Path) -> list[str]:
    xml = zipfile.ZipFile(path).read("word/document.xml").decode("utf-8")
    paras = [re.sub(r"<[^>]+>", "", p) for p in re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S)]
    lines = []
    for p in paras:
        t = re.sub(r"\s+", " ", p.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")).strip()
        if t:
            lines.append(t)
    return lines


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def expanded_elements(pair_id: str, items: list[dict]) -> dict[str, list[str]]:
    fname, _, _ = EXPANDED[pair_id]
    lines = docx_lines(GUIDELINES / "snapshots" / fname)
    headings = {_norm(i.get("section", "")) for i in items} | {_norm(i.get("topic", "")) for i in items}
    starts: list[tuple[int, str]] = []
    pos = 0
    for it in items:  # items are in checklist order; find "<number>" followed by the item text
        key = _norm(it["text"])[:25]
        for j in range(pos, len(lines) - 1):
            if lines[j] == str(it["number"]) and _norm(lines[j + 1])[:25] == key:
                starts.append((j, it["id"]))
                pos = j + 2
                break
    out: dict[str, list[str]] = {}
    for k, (j, iid) in enumerate(starts):
        end = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
        body = [ln for ln in lines[j + 2 : end] if _norm(ln) not in headings and not re.fullmatch(r"\d+[a-z]?", ln)]
        out[iid] = body
    return out


def build() -> dict:
    result: dict = {"rule": __doc__.split("\n\n")[1].strip(), "pairs": {}}
    for pair in (PAIR_SPIRIT, PAIR_CONSORT):
        xw = load_yaml(GUIDELINES / pair / "crosswalk.yaml")
        new = load_yaml(GUIDELINES / pair / "items_new.yaml")["items"]
        old = {i["id"]: i for i in load_yaml(GUIDELINES / pair / "items_old.yaml")["items"]}
        by_id = {i["id"]: i for i in new}
        inc: dict[str, list[dict]] = defaultdict(list)
        for e in xw["edges"]:
            if e.get("new_item"):
                inc[e["new_item"]].append(e)
        elements = expanded_elements(pair, new)
        fname, src_id, src_title = EXPANDED[pair]
        sel = []
        for it in new:
            edges = inc.get(it["id"], [])
            added = any(e["change_type"] == "ADDED" for e in edges)
            revised = any(e["change_type"] == "REVISED" and e.get("listed_in_change_summary") for e in edges)
            if not (added or revised):
                continue
            olds = sorted({e["old_item"] for e in edges if e.get("old_item")})
            sel.append(
                {
                    "target_item": it["id"],
                    "number": str(it["number"]),
                    "item_type": "ADDED" if added else "REVISED",
                    "text": it["text"],
                    "section": it.get("section"),
                    "topic": it.get("topic"),
                    "old_items": [
                        {"id": o, "number": str(old[o]["number"]) if o in old else None,
                         "text": old[o]["text"] if o in old else None}
                        for o in olds
                    ],
                    "edges": [
                        {"id": e["id"], "change_type": e["change_type"], "enforcement_mode": e["enforcement_mode"],
                         "old_item": e.get("old_item")}
                        for e in edges
                    ],
                    "elements": elements.get(it["id"], []),
                    "elements_source": {"source_id": src_id, "title": src_title, "license": "CC-BY-4.0",
                                        "locator": f"row for item {it['number']}"},
                }
            )
        missing = [s["target_item"] for s in sel if not s["elements"]]
        result["pairs"][pair] = {
            "items": sel,
            "n_added": sum(1 for s in sel if s["item_type"] == "ADDED"),
            "n_revised": sum(1 for s in sel if s["item_type"] == "REVISED"),
            "elements_missing_for": missing,
            "crosswalk_sha256": sha256_file(GUIDELINES / pair / "crosswalk.yaml"),
            "items_new_sha256": sha256_file(GUIDELINES / pair / "items_new.yaml"),
        }
        _ = by_id
    return result


def main() -> None:
    res = build()
    write_json(ANNOT / "tier_h_items.json", res)
    for pair, d in res["pairs"].items():
        print(pair, f"added={d['n_added']} revised={d['n_revised']}", "elements missing:", d["elements_missing_for"])
        for s in d["items"]:
            print(f"   {s['target_item']:16} {s['item_type']:8} old={[o['id'] for o in s['old_items']]} elements={len(s['elements'])}")


if __name__ == "__main__":
    main()

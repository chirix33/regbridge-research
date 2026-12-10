"""Build Tier H annotation packets (.xlsx), one per document plus one pre-named copy per assigned annotator.

  python scripts/rg_corpus/build_packets.py

Inputs: splits.json (tier_h), annotation/assignment.json, annotation/tier_h_items.json, documents/, old_labels.jsonl.
Outputs (data/rg-corpus/annotation/packets/):
  <doc_id>.xlsx                     master packet (annotator cell blank)
  <A#>/<A#>__<doc_id>.xlsx          copy for each assigned annotator
  packets_manifest.json             packet digests + the exact pre-highlight per document

Sheets
  1 "Sentences": sid | section | text | highlighted-for. Sentences that the SPIRIT-CONSORT-TM experts labelled
    with the OLD item behind a REVISED target item are filled yellow and name that target item. Highlights come
    only from corpus gold (old_labels.jsonl), never from any system output.
  2 "Items": one row per target item; annotator fills evidence sids, adequacy (drop-down), confidence, note.
  3 "Item guide": 2025 item text and the expanded-checklist elements to look for (CC BY 4.0).
Hidden sheet "_meta" carries doc_id, packet version and the item order for import validation.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ANNOT, CORPUS, DOCS, read_json, read_jsonl, sha256_bytes, sha256_file, write_json  # noqa: E402

PACKETS = ANNOT / "packets"
PACKET_VERSION = "tierh-v1"
ADEQUACY = ["adequate", "partial", "absent", "unclear"]
CONFIDENCE = ["high", "medium", "low"]
YELLOW = PatternFill("solid", fgColor="FFF2A8")
GREY = PatternFill("solid", fgColor="E8E8E8")
INPUT = PatternFill("solid", fgColor="DDEBF7")
WRAP = Alignment(wrap_text=True, vertical="top")


def pair_items(tier_items: dict, pair_id: str) -> list[dict]:
    return tier_items["pairs"][pair_id]["items"]


def highlights_for(doc_id: str, items: list[dict], old_labels: dict) -> dict[str, list[str]]:
    """target_item -> expert-labelled sids of its old item(s); only for REVISED items."""
    out: dict[str, list[str]] = {}
    for it in items:
        if it["item_type"] != "REVISED":
            continue
        sids = sorted({s for o in it["old_items"] for s in old_labels.get(doc_id, {}).get(o["id"], [])})
        out[it["target_item"]] = sids
    return out


def build_workbook(doc: dict, items: list[dict], hl: dict[str, list[str]], annotator: str | None) -> Workbook:
    wb = Workbook()
    by_sid: dict[str, list[str]] = defaultdict(list)
    for t, sids in hl.items():
        for s in sids:
            by_sid[s].append(t)

    ws = wb.active
    ws.title = "Sentences"
    ws.append(["sid", "section", "text", "pre-highlighted for (REVISED item: expert-labelled old-item sentence)"])
    for c in ws[1]:
        c.font = Font(bold=True)
    for s in doc["sentences"]:
        ws.append([s["sid"], s.get("section", ""), s["text"], ", ".join(by_sid.get(s["sid"], []))])
        row = ws.max_row
        if s.get("is_header"):
            for c in ws[row]:
                c.font = Font(bold=True)
                c.fill = GREY
        if s["sid"] in by_sid:
            for c in ws[row]:
                c.fill = YELLOW
        ws.cell(row=row, column=3).alignment = WRAP
    ws.column_dimensions["A"].width = 8
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 110
    ws.column_dimensions["D"].width = 28
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:D{ws.max_row}"

    wi = wb.create_sheet("Items")
    wi.append(["Document", doc["doc_id"], "", "Annotator ID", annotator or "", "", "Packet", PACKET_VERSION])
    wi["E1"].fill = INPUT
    wi.append([])
    header = [
        "target_item", "item_type", "2025 item (short)", "old item(s) behind it", "pre-highlighted sids",
        "EVIDENCE sids (comma-separated)", "ADEQUACY under 2025 wording", "CONFIDENCE", "NOTE (required if unclear)",
    ]
    wi.append(header)
    for c in wi[3]:
        c.font = Font(bold=True)
    dv_adeq = DataValidation(type="list", formula1='"' + ",".join(ADEQUACY) + '"', allow_blank=True)
    dv_conf = DataValidation(type="list", formula1='"' + ",".join(CONFIDENCE) + '"', allow_blank=True)
    wi.add_data_validation(dv_adeq)
    wi.add_data_validation(dv_conf)
    for it in items:
        pre = hl.get(it["target_item"], [])
        olds = "; ".join(f"{o['id']}: {o['text'] or ''}" for o in it["old_items"]) or "(none: new item)"
        wi.append([
            it["target_item"], it["item_type"], it["text"], olds, ", ".join(pre),
            ", ".join(pre) if it["item_type"] == "REVISED" else "", None, None, None,
        ])
        r = wi.max_row
        for col in (6, 7, 8, 9):
            wi.cell(row=r, column=col).fill = INPUT
        dv_adeq.add(f"G{r}")
        dv_conf.add(f"H{r}")
        for col in (3, 4, 5, 6, 9):
            wi.cell(row=r, column=col).alignment = WRAP
    for col, w in zip("ABCDEFGHI", (17, 10, 45, 40, 18, 22, 16, 12, 30), strict=True):
        wi.column_dimensions[col].width = w
    wi.freeze_panes = "B4"

    wg = wb.create_sheet("Item guide")
    wg.append(["target_item", "item_type", "2025 item text", "elements to look for (2025 expanded checklist, CC BY 4.0)"])
    for c in wg[1]:
        c.font = Font(bold=True)
    for it in items:
        wg.append([it["target_item"], it["item_type"], it["text"], "\n".join(f"- {e}" for e in it["elements"])])
        for col in (3, 4):
            wg.cell(row=wg.max_row, column=col).alignment = WRAP
    src = items[0]["elements_source"]["title"] if items else ""
    wg.append([])
    wg.append(["Source", f"{src}, PLoS Medicine 2025, CC BY 4.0. Shown verbatim for annotation only."])
    for col, w in zip("ABCD", (17, 10, 50, 100), strict=True):
        wg.column_dimensions[col].width = w

    wm = wb.create_sheet("_meta")
    wm.append(["doc_id", doc["doc_id"]])
    wm.append(["pair_id", doc["pair_id"]])
    wm.append(["packet_version", PACKET_VERSION])
    wm.append(["items", ",".join(i["target_item"] for i in items)])
    wm.sheet_state = "hidden"
    wb.active = 1
    return wb


def main() -> None:
    splits = read_json(CORPUS / "splits.json")
    assign = read_json(ANNOT / "assignment.json")
    tier_items = read_json(ANNOT / "tier_h_items.json")
    old_labels: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for r in read_jsonl(CORPUS / "old_labels.jsonl"):
        old_labels[r["doc_id"]][r["old_item"]].append(r["sid"])
    PACKETS.mkdir(parents=True, exist_ok=True)
    manifest = {"packet_version": PACKET_VERSION, "tier_h_items_sha256": sha256_file(ANNOT / "tier_h_items.json"),
                "documents": {}}
    for doc_id in splits["tier_h"]:
        doc = read_json(DOCS / f"{doc_id}.json")
        items = pair_items(tier_items, doc["pair_id"])
        hl = highlights_for(doc_id, items, old_labels)
        files = {}
        targets = [(None, PACKETS / f"{doc_id}.xlsx")] + [
            (a, PACKETS / a / f"{a}__{doc_id}.xlsx") for a in assign["per_document"].get(doc_id, [])
        ]
        for annotator, path in targets:
            path.parent.mkdir(parents=True, exist_ok=True)
            build_workbook(doc, items, hl, annotator).save(path)
            files[path.relative_to(PACKETS).as_posix()] = sha256_file(path)
        manifest["documents"][doc_id] = {
            "pair_id": doc["pair_id"],
            "annotators": assign["per_document"].get(doc_id, []),
            "double": doc_id in splits["tier_h_double"],
            "n_sentences": len(doc["sentences"]),
            "n_items": len(items),
            "highlights": hl,
            "files_sha256": files,
        }
    manifest["highlights_digest"] = sha256_bytes(repr(sorted((d, v["highlights"]) for d, v in manifest["documents"].items())).encode())
    write_json(PACKETS / "packets_manifest.json", manifest)
    n = sum(len(v["files_sha256"]) for v in manifest["documents"].values())
    print(f"packets: {len(manifest['documents'])} documents, {n} files -> {PACKETS}")


if __name__ == "__main__":
    main()

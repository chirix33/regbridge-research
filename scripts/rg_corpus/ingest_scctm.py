"""Ingest SPIRIT-CONSORT-TM (cached) into the contract §2 corpus format.

Outputs (data/rg-corpus/):
- documents/scctm-prot-NNNN.json  (pair spirit-2013-2025, 100 protocols)
- documents/scctm-res-NNNN.json   (pair consort-2010-2025, 100 results reports)
- old_labels.jsonl                (sentence -> official old item; GOLD CONSTRUCTION / TAGGING EVAL ONLY)
- scctm_sentence_labels.jsonl     (lossless raw harmonised labels per sentence; also gold-only)
- old_article_labels.jsonl        (article-level reported 0/1 per official old item)
- label_mapping.csv               (83 harmonised labels -> SPIRIT 2013 / CONSORT 2010 item ids)
- old_item_coverage.json          (which official old items the corpus annotation scheme covers)

Label mapping source: SPIRIT-CONSORT-TM/src_sentence_level/mapping.csv (published by the dataset authors).
A harmonised label maps to an official item only for the guideline matching the document type
(protocol -> SPIRIT 2013, results -> CONSORT 2010). Labels with no official item for that guideline are dropped
from old_labels.jsonl and reported in label_mapping_gaps.
"""

from __future__ import annotations

import ast
import csv
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    CACHE,
    CORPUS,
    DOCS,
    PAIR_CONSORT,
    PAIR_SPIRIT,
    read_json,
    sha256_file,
    write_json,
    write_jsonl,
)

csv.field_size_limit(10**8)
BASE = CACHE / "scctm" / "SPIRIT-CONSORT-TM"

# Official item lists (numbers only; text lives in W1's items_old.yaml).
SPIRIT_2013_ITEMS = (
    "1 2a 2b 3 4 5a 5b 5c 5d 6a 6b 7 8 9 10 11a 11b 11c 11d 12 13 14 15 16a 16b 16c 17a 17b 18a 18b 19 "
    "20a 20b 20c 21a 21b 22 23 24 25 26a 26b 27 28 29 30 31a 31b 31c 32 33"
).split()
CONSORT_2010_ITEMS = (
    "1a 1b 2a 2b 3a 3b 4a 4b 5 6a 6b 7a 7b 8a 8b 9 10 11a 11b 12a 12b 13a 13b 14a 14b 15 16 17a 17b 18 19 "
    "20 21 22 23 24 25"
).split()

DOC_TYPES = {
    "Protocol": ("protocol", "prot", PAIR_SPIRIT, "SPIRIT", "SPIRIT-2013"),
    "Results": ("results_report", "res", PAIR_CONSORT, "CONSORT", "CONSORT-2010"),
}


def doc_id(kind: str, pair_index: int) -> str:
    return f"scctm-{DOC_TYPES[kind][1]}-{pair_index:04d}"


def load_mapping() -> dict[str, dict[str, str | None]]:
    out: dict[str, dict[str, str | None]] = {}
    with (BASE / "src_sentence_level" / "mapping.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            out[r["SPIRIT CONSORT Item"]] = {
                "SPIRIT": r["SPIRIT"].strip() or None,
                "CONSORT": r["CONSORT"].strip() or None,
            }
    return out


def official_id(label: str, kind: str, mapping: dict) -> str | None:
    _, _, _, col, prefix = DOC_TYPES[kind]
    num = mapping.get(label, {}).get(col)
    return f"{prefix}:{num}" if num else None


def main() -> None:
    mapping = load_mapping()
    fetch = read_json(CACHE / "fetch_manifest.json")
    art_lic = (fetch.get("scctm_article_licences") or {}).get("records", {})

    # ---- sentences -------------------------------------------------------------------------------
    docs: dict[tuple[str, int], dict] = {}
    old_rows: list[dict] = []
    raw_rows: list[dict] = []
    gaps: dict[str, int] = defaultdict(int)
    unknown: dict[str, int] = defaultdict(int)
    with (BASE / "data" / "sentences.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            kind, idx = r["Protocol/Results"], int(r["PairID"])
            key = (kind, idx)
            if key not in docs:
                dtype, _, pair_id, _, _ = DOC_TYPES[kind]
                other = "Results" if kind == "Protocol" else "Protocol"
                docs[key] = {
                    "doc_id": doc_id(kind, idx),
                    "pair_id": pair_id,
                    "doc_type": dtype,
                    "source": {
                        "dataset": "SPIRIT-CONSORT-TM",
                        "pmcid": r["PMCID"],
                        "license": "CC-BY-4.0",
                        "dataset_license": "CC-BY-4.0",
                        "article_license": (art_lic.get(r["PMCID"]) or {}).get("license"),
                        "redistributable_text": (art_lic.get(r["PMCID"]) or {}).get("license") in ("cc by", "cc0"),
                        "scctm_pair_id": idx,
                        "scctm_split": r["Split"],
                        "paired_doc_id": doc_id(other, idx),
                    },
                    "sentences": [],
                }
            sid = f"s{int(r['SentenceID']):04d}"
            headers = ast.literal_eval(r["SectionHeaders"]) if r["SectionHeaders"] else []
            docs[key]["sentences"].append(
                {
                    "sid": sid,
                    "section": headers[0] if headers else "",
                    "section_path": headers,
                    "text": r["SentenceNoMarkers"],
                    "is_header": r["IsSectionHeader"] == "1",
                    "start": int(r["SentenceStartOffset"]),
                    "end": int(r["SentenceEndOffset"]),
                }
            )
            labels = ast.literal_eval(r["ChecklistItem"]) if r["ChecklistItem"] else []
            if labels:
                raw_rows.append({"doc_id": docs[key]["doc_id"], "sid": sid, "scctm_labels": sorted(labels)})
            per_item: dict[str, list[str]] = defaultdict(list)
            for lab in labels:
                if lab not in mapping:
                    unknown[lab] += 1
                    continue
                oid = official_id(lab, kind, mapping)
                if oid is None:
                    gaps[f"{kind}:{lab}"] += 1
                    continue
                per_item[oid].append(lab)
            for oid, labs in sorted(per_item.items()):
                old_rows.append(
                    {"doc_id": docs[key]["doc_id"], "sid": sid, "old_item": oid, "source_labels": sorted(labs)}
                )

    # ---- documents ---------------------------------------------------------------------------------
    DOCS.mkdir(parents=True, exist_ok=True)
    for (kind, idx), d in sorted(docs.items()):
        d["sentences"].sort(key=lambda s: s["sid"])
        txt_dir = BASE / "data" / "documents" / kind
        txt = next(txt_dir.glob(f"{idx:03d}_*.txt"), None)
        if txt is not None:
            d["source"]["text_file"] = f"SPIRIT-CONSORT-TM/data/documents/{kind}/{txt.name}"
            d["source"]["text_sha256"] = sha256_file(txt)
        title = next((s["text"] for s in d["sentences"] if not s["is_header"]), "")
        d["title"] = title[:300]
        write_json(DOCS / f"{d['doc_id']}.json", d)

    old_rows.sort(key=lambda r: (r["doc_id"], r["sid"], r["old_item"]))
    n_old = write_jsonl(CORPUS / "old_labels.jsonl", old_rows)
    raw_rows.sort(key=lambda r: (r["doc_id"], r["sid"]))
    write_jsonl(CORPUS / "scctm_sentence_labels.jsonl", raw_rows)

    # ---- article-level labels -------------------------------------------------------------------
    art: dict[tuple[str, str], int] = {}
    with (BASE / "data" / "articles.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            kind = r["Protocol/Results"]
            oid = official_id(r["ChecklistItem"], kind, mapping)
            if oid is None:
                continue
            k = (doc_id(kind, int(r["PairID"])), oid)
            art[k] = max(art.get(k, 0), int(r["Reported"]))
    write_jsonl(
        CORPUS / "old_article_labels.jsonl",
        ({"doc_id": d, "old_item": o, "reported": v} for (d, o), v in sorted(art.items())),
    )

    # ---- mapping table + coverage ---------------------------------------------------------------
    with (CORPUS / "label_mapping.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["scctm_label", "spirit_2013", "consort_2010", "spirit_item_id", "consort_item_id", "source"])
        for lab, m in mapping.items():
            w.writerow(
                [
                    lab,
                    m["SPIRIT"] or "",
                    m["CONSORT"] or "",
                    f"SPIRIT-2013:{m['SPIRIT']}" if m["SPIRIT"] else "",
                    f"CONSORT-2010:{m['CONSORT']}" if m["CONSORT"] else "",
                    "SPIRIT-CONSORT-TM src_sentence_level/mapping.csv",
                ]
            )
    sentence_level_labels = {lab for lab in mapping if lab != "2_Abstract_structured"}
    coverage = {}
    for prefix, col, items in (
        ("SPIRIT-2013", "SPIRIT", SPIRIT_2013_ITEMS),
        ("CONSORT-2010", "CONSORT", CONSORT_2010_ITEMS),
    ):
        cov: dict[str, list[str]] = {f"{prefix}:{i}": [] for i in items}
        for lab, m in mapping.items():
            if m[col] and lab in sentence_level_labels:
                cov.setdefault(f"{prefix}:{m[col]}", []).append(lab)
        coverage[prefix] = {
            "sentence_level_covered": {k: sorted(v) for k, v in cov.items() if v},
            "not_covered": sorted(k for k, v in cov.items() if not v),
        }
    coverage["note"] = (
        "An official old item counts as 'annotated' only if at least one harmonised sentence-level label maps to it. "
        "Absence of labelled sentences is evidence of absence only for covered items. Coverage may still be partial "
        "(e.g. SPIRIT-2013:1 title is covered only by the title sub-labels)."
    )
    write_json(CORPUS / "old_item_coverage.json", coverage)

    n_prot = sum(1 for k in docs if k[0] == "Protocol")
    n_res = sum(1 for k in docs if k[0] == "Results")
    print(f"documents: {n_prot} protocols, {n_res} results; old_labels rows: {n_old}")
    print("labels without an official item for the doc's guideline (dropped):")
    for k, v in sorted(gaps.items()):
        print(f"  {k}: {v} sentences")
    if unknown:
        print("UNKNOWN labels (not in mapping.csv):", dict(unknown))
    for p in ("SPIRIT-2013", "CONSORT-2010"):
        print(f"{p} items not covered by sentence labels: {coverage[p]['not_covered']}")


if __name__ == "__main__":
    main()

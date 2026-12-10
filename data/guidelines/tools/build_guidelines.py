"""Build the reporting-guideline standards data (W1) from pinned snapshots.

Run from the repository root (stdlib + PyYAML only; isolated mode recommended):

    python -I data/guidelines/tools/build_guidelines.py

What is mechanical and what is hand-encoded:

* Item text (items_old.yaml / items_new.yaml) is parsed from the CC BY checklist tables in the
  pinned PLOS Medicine XML/DOCX snapshots. SPIRIT 2013 text comes from the SPIRIT 2025 S2
  Appendix comparison table, because no CC BY publication of the SPIRIT 2013 statement was found.
* SPIRIT and CONSORT crosswalk edges are derived mechanically from the official comparison tables
  (SPIRIT 2025 S2 Appendix; CONSORT 2025 S1 Appendix): every table row pairs a new item with an old
  item (or with nothing). Change types follow from row cardinality and text comparison. A small,
  explicit OVERRIDES list records where the statement's Box 1 conflicts with the table; those
  edges are downgraded to author_interpretation / advisory.
* PRISMA edges are hand-encoded (PRISMA_EDGES below) from Box 2 of the PRISMA 2020 statement
  (CC BY) and supplements 7 and 8 of Page et al. J Clin Epidemiol 2021 (licence not verified as
  CC BY; the PDF is kept out of git under snapshots/restricted/).

Everything is written with review_status: candidate and expert_validated: false. Only the user
may promote review status.
"""

from __future__ import annotations

import csv
import hashlib
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]  # data/guidelines
SNAP = ROOT / "snapshots"

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ITEM_NO = re.compile(r"^\d{1,2}[a-f]?$")

# ---------------------------------------------------------------------------------------------
# Source registry
# ---------------------------------------------------------------------------------------------

RETRIEVED = "2026-12-06T23:52:00Z"

SOURCES: dict[str, dict] = {
    "spirit2025-plosmed": {
        "title": "SPIRIT 2025 statement: Updated guideline for protocols of randomised trials",
        "issuer": "SPIRIT-CONSORT Executive Group (Chan, Boutron, Hopewell, et al.); PLOS Medicine",
        "version": "SPIRIT-2025",
        "citation": "PLoS Med 2025;22(4):e1004589. doi:10.1371/journal.pmed.1004589. PMID 40294521; PMC12037212",
        "url": "https://journals.plos.org/plosmedicine/article/file?id=10.1371/journal.pmed.1004589&type=manuscript",
        "local_path": "spirit2025_plosmed.xml",
        "license": "CC-BY-4.0",
        "pairs": ["spirit-2013-2025"],
        "role": "SPIRIT 2025 item text (Table 1); Box 1 change summary; supersession statement",
    },
    "spirit2025-plosmed-s2": {
        "title": "S2 Appendix. Comparison of SPIRIT 2025 and SPIRIT 2013 checklists",
        "issuer": "SPIRIT-CONSORT Executive Group; PLOS Medicine",
        "version": "SPIRIT-2025 vs SPIRIT-2013",
        "citation": "Supporting information to PLoS Med 2025;22(4):e1004589 (doi:10.1371/journal.pmed.1004589.s002). Co-publication of the BMJ version (doi:10.1136/bmj-2024-081477), whose web appendix 2 is the same comparison per the sprint plan; the BMJ file was not fetched",
        "url": "https://journals.plos.org/plosmedicine/article/file?type=supplementary&id=10.1371/journal.pmed.1004589.s002",
        "local_path": "spirit2025_plosmed_S2.docx",
        "license": "CC-BY-4.0",
        "pairs": ["spirit-2013-2025"],
        "role": "Official SPIRIT 2013 -> 2025 alignment table; SPIRIT 2013 item text",
    },
    "spirit2025-plosmed-s1": {
        "title": "S1 Appendix. SPIRIT 2025 expanded checklist",
        "issuer": "SPIRIT-CONSORT Executive Group; PLOS Medicine",
        "version": "SPIRIT-2025",
        "citation": "Supporting information to PLoS Med 2025;22(4):e1004589 (doi:10.1371/journal.pmed.1004589.s001)",
        "url": "https://journals.plos.org/plosmedicine/article/file?type=supplementary&id=10.1371/journal.pmed.1004589.s001",
        "local_path": "spirit2025_plosmed_S1.docx",
        "license": "CC-BY-4.0",
        "pairs": ["spirit-2013-2025"],
        "role": "Expanded checklist (reference for annotation guideline; not parsed)",
    },
    "consort2025-plosmed": {
        "title": "CONSORT 2025 statement: Updated guideline for reporting randomised trials",
        "issuer": "SPIRIT-CONSORT Executive Group (Hopewell, Chan, Collins, et al.); PLOS Medicine",
        "version": "CONSORT-2025",
        "citation": "PLoS Med 2025;22(4):e1004587. doi:10.1371/journal.pmed.1004587. PMC11996237",
        "url": "https://journals.plos.org/plosmedicine/article/file?id=10.1371/journal.pmed.1004587&type=manuscript",
        "local_path": "consort2025_plosmed.xml",
        "license": "CC-BY-4.0",
        "pairs": ["consort-2010-2025"],
        "role": "CONSORT 2025 item text (Table 1); Box 1 change summary; supersession statement",
    },
    "consort2025-plosmed-s1": {
        "title": "S1 Appendix. Comparison of CONSORT 2025 and CONSORT 2010 checklists",
        "issuer": "SPIRIT-CONSORT Executive Group; PLOS Medicine",
        "version": "CONSORT-2025 vs CONSORT-2010",
        "citation": "Supporting information to PLoS Med 2025;22(4):e1004587 (doi:10.1371/journal.pmed.1004587.s001)",
        "url": "https://journals.plos.org/plosmedicine/article/file?type=supplementary&id=10.1371/journal.pmed.1004587.s001",
        "local_path": "consort2025_plosmed_S1.docx",
        "license": "CC-BY-4.0",
        "pairs": ["consort-2010-2025"],
        "role": "Official CONSORT 2010 -> 2025 alignment table",
    },
    "consort2025-plosmed-s2": {
        "title": "S2 Appendix. CONSORT 2025 expanded checklist",
        "issuer": "SPIRIT-CONSORT Executive Group; PLOS Medicine",
        "version": "CONSORT-2025",
        "citation": "Supporting information to PLoS Med 2025;22(4):e1004587 (doi:10.1371/journal.pmed.1004587.s002)",
        "url": "https://journals.plos.org/plosmedicine/article/file?type=supplementary&id=10.1371/journal.pmed.1004587.s002",
        "local_path": "consort2025_plosmed_S2.docx",
        "license": "CC-BY-4.0",
        "pairs": ["consort-2010-2025"],
        "role": "Expanded checklist (reference for annotation guideline; not parsed)",
    },
    "consort2010-plosmed": {
        "title": "CONSORT 2010 Statement: Updated guidelines for reporting parallel group randomised trials",
        "issuer": "CONSORT Group (Schulz, Altman, Moher); PLOS Medicine",
        "version": "CONSORT-2010",
        "citation": "PLoS Med 2010;7(3):e1000251. doi:10.1371/journal.pmed.1000251",
        "url": "https://journals.plos.org/plosmedicine/article/file?id=10.1371/journal.pmed.1000251&type=manuscript",
        "local_path": "consort2010_plosmed.xml",
        "license": "CC-BY (Creative Commons Attribution License, unversioned, per article licence statement)",
        "pairs": ["consort-2010-2025"],
        "role": "CONSORT 2010 item text (Table 1)",
    },
    "prisma2020-plosmed": {
        "title": "The PRISMA 2020 statement: An updated guideline for reporting systematic reviews",
        "issuer": "PRISMA Group (Page, McKenzie, Bossuyt, et al.); PLOS Medicine",
        "version": "PRISMA-2020",
        "citation": "PLoS Med 2021;18(3):e1003583. doi:10.1371/journal.pmed.1003583. Co-published as BMJ 2021;372:n71",
        "url": "https://journals.plos.org/plosmedicine/article/file?id=10.1371/journal.pmed.1003583&type=manuscript",
        "local_path": "prisma2020_plosmed.xml",
        "license": "CC-BY-4.0",
        "pairs": ["prisma-2009-2020"],
        "role": "PRISMA 2020 item text (Table 1); Box 2 change summary; supersession statement",
    },
    "prisma2020-plosmed-s1": {
        "title": "S1 PRISMA 2020 checklist (PDF)",
        "issuer": "PRISMA Group; PLOS Medicine",
        "version": "PRISMA-2020",
        "citation": "Supporting information to PLoS Med 2021;18(3):e1003583 (doi:10.1371/journal.pmed.1003583.s001)",
        "url": "https://journals.plos.org/plosmedicine/article/file?type=supplementary&id=10.1371/journal.pmed.1003583.s001",
        "local_path": "prisma2020_plosmed_S1.pdf",
        "license": "CC-BY-4.0",
        "pairs": ["prisma-2009-2020"],
        "role": "Checklist PDF (cross-check only; not parsed)",
    },
    "prisma2009-plosmed": {
        "title": "Preferred Reporting Items for Systematic Reviews and Meta-Analyses: The PRISMA Statement",
        "issuer": "PRISMA Group (Moher, Liberati, Tetzlaff, Altman); PLOS Medicine",
        "version": "PRISMA-2009",
        "citation": "PLoS Med 2009;6(7):e1000097. doi:10.1371/journal.pmed.1000097",
        "url": "https://journals.plos.org/plosmedicine/article/file?id=10.1371/journal.pmed.1000097&type=manuscript",
        "local_path": "prisma2009_plosmed.xml",
        "license": "CC-BY (Creative Commons Attribution License, unversioned, per article licence statement)",
        "pairs": ["prisma-2009-2020"],
        "role": "PRISMA 2009 item text (Table 1)",
    },
    "prisma2020-jce-dev-supp": {
        "title": "Supplementary material to: Updating guidance for reporting systematic reviews: development of the PRISMA 2020 statement (supplements 1-8)",
        "issuer": "Page MJ, McKenzie JE, Bossuyt PM, et al.; Journal of Clinical Epidemiology (Elsevier)",
        "version": "PRISMA-2020 vs PRISMA-2009",
        "citation": "J Clin Epidemiol 2021;134:103-112. doi:10.1016/j.jclinepi.2021.02.003 (PII S0895435621000408), appendix mmc1.pdf. Supplement 7 (pp. 76-82): changes with rationale; supplement 8 (pp. 83-88): PRISMA 2020 alignment with PRISMA 2009",
        "url": "https://ars.els-cdn.com/content/image/1-s2.0-S0895435621000408-mmc1.pdf",
        "local_path": "restricted/jce2021_page_prisma2020_development_supplementary_mmc1.pdf",
        "license": "UNVERIFIED (Elsevier; Crossref lists only Elsevier TDM licence, no CC licence). Not redistributed: kept out of git; only item-number mappings and short quotes are used",
        "redistributable": False,
        "pairs": ["prisma-2009-2020"],
        "role": "Official PRISMA 2009 -> 2020 alignment (supplement 8) and per-item change rationale (supplement 7)",
    },
    "scctm-mapping": {
        "title": "SPIRIT-CONSORT-TM sentence-level label mapping (src_sentence_level/mapping.csv)",
        "issuer": "ScienceNLP-Lab (Jiang et al., Sci Data 2025;12:355)",
        "version": "main branch",
        "citation": "https://github.com/ScienceNLP-Lab/RCT-Transparency/tree/main/SPIRIT-CONSORT-TM",
        "url": "https://raw.githubusercontent.com/ScienceNLP-Lab/RCT-Transparency/main/SPIRIT-CONSORT-TM/src_sentence_level/mapping.csv",
        "local_path": "scctm_src_sentence_level_mapping.csv",
        "license": "MIT (code directory); dataset CC-BY-4.0",
        "retrieved_at": "2026-12-06T23:59:00Z",
        "pairs": ["spirit-2013-2025", "consort-2010-2025"],
        "bindingness": "informative",
        "role": "Maps the corpus's 83 fine-grained label strings to SPIRIT 2013 / CONSORT 2010 item numbers (aliases)",
    },
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def source_entries(pair_id: str) -> list[dict]:
    out = []
    for sid, s in SOURCES.items():
        if pair_id not in s["pairs"]:
            continue
        p = SNAP / s["local_path"]
        out.append(
            {
                "id": sid,
                "title": s["title"],
                "issuer": s["issuer"],
                "version": s["version"],
                "citation": s["citation"],
                "url": s["url"],
                "retrieved_at": s.get("retrieved_at", RETRIEVED),
                "local_path": s["local_path"],
                "sha256": sha256(p),
                "license": s["license"],
                "redistributable": s.get("redistributable", True),
                "bindingness": s.get("bindingness", "recommendation"),
                "role": s["role"],
                "review_status": "candidate",
                "expert_validated": False,
            }
        )
    return out


# ---------------------------------------------------------------------------------------------
# Parsers (snapshots are untrusted input: no DTD/entity resolution, stdlib only)
# ---------------------------------------------------------------------------------------------


def _clean(s: str) -> str:
    return " ".join(s.replace(" ", " ").replace(" ", " ").split())


def _strip_refs(s: str) -> str:
    # remove citation markers such as " [21],[31]" or " [28]" left in JATS table text
    s = re.sub(r"\s*\[\d+\](?:\s*,\s*\[\d+\])*", "", s)
    return _clean(s)


def jats_rows(path: Path, table_label: str) -> list[list[str]]:
    raw = path.read_text(encoding="utf-8")
    raw = re.sub(r"<!DOCTYPE[^>]*>", "", raw)
    if "<!ENTITY" in raw:
        raise ValueError(f"{path}: entity declarations are not allowed")
    # keep a word boundary between list items / line breaks inside table cells
    raw = re.sub(r"<(list-item|break)\b", r" <\1", raw)
    raw = re.sub(r"</list-item>", "</list-item> ", raw)
    root = ET.fromstring(raw)
    for tw in root.iter("table-wrap"):
        lab = tw.find("label")
        if lab is not None and _clean("".join(lab.itertext())) == table_label:
            rows = []
            for tr in tw.iter("tr"):
                rows.append([_clean("".join(c.itertext())) for c in tr if c.tag in ("td", "th")])
            return rows
    raise KeyError(f"{path}: {table_label} not found")


def docx_rows(path: Path) -> list[list[str]]:
    with zipfile.ZipFile(path) as z:
        info = z.getinfo("word/document.xml")
        if info.file_size > 20_000_000:
            raise ValueError("document.xml too large")
        raw = z.read("word/document.xml").decode("utf-8")
    if "<!DOCTYPE" in raw or "<!ENTITY" in raw:
        raise ValueError(f"{path}: DTD/entity declarations are not allowed")
    root = ET.fromstring(raw)
    rows = []
    tbl = root.find(f"{W}body/{W}tbl")
    for tr in tbl.iter(W + "tr"):
        cells = []
        for tc in tr.findall(W + "tc"):
            parts = []
            for p in tc.iter(W + "p"):
                parts.append("".join((t.text or "") for t in p.iter(W + "t")))
            text = _clean(" ".join(parts))
            vm = tc.find(f"{W}tcPr/{W}vMerge")
            if vm is not None and vm.get(W + "val") is None and not text:
                text = "^"  # continuation of a vertically merged cell
            cells.append(text)
        rows.append(cells)
    return rows


def docx_paragraphs(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as z:
        raw = z.read("word/document.xml").decode("utf-8")
    root = ET.fromstring(raw)
    body = root.find(W + "body")
    out = []
    for p in body.findall(W + "p"):
        t = _clean("".join((x.text or "") for x in p.iter(W + "t")))
        if t:
            out.append(t)
    return out


def xml_plain(path: Path) -> str:
    raw = path.read_text(encoding="utf-8")
    return _clean(re.sub(r"<[^>]+>", " ", raw))


# ---------------------------------------------------------------------------------------------
# Checklist item extraction
# ---------------------------------------------------------------------------------------------


def items_from_jats(prefix: str, source_id: str, table_label: str, subheaders=()) -> list[dict]:
    rows = jats_rows(SNAP / SOURCES[source_id]["local_path"], table_label)
    items, section, topic = [], None, None
    for ri, cells in enumerate(rows):
        if ri == 0:
            continue  # column headers
        nums = [i for i, c in enumerate(cells) if ITEM_NO.match(c)]
        if not nums:
            label = cells[0] if cells else ""
            if label and label not in subheaders and not label.endswith(":"):
                section, topic = label, None
            continue
        ni = nums[0]
        if ni >= 1 and cells[ni - 1]:
            topic = cells[ni - 1]
        number = cells[ni]
        text = _strip_refs(cells[ni + 1])
        items.append(
            {
                "id": f"{prefix}:{number}",
                "number": number,
                "section": section.title() if section and section.isupper() else section,
                "topic": topic or section,
                "text": text,
                "evidence": {
                    "source_id": source_id,
                    "locator": f"{table_label} (checklist), item {number}",
                },
            }
        )
    return items


SPIRIT2013_SECTIONS = [
    ("Administrative information", ["1", "2a", "2b", "3", "4", "5a", "5b", "5c", "5d"]),
    ("Introduction", ["6a", "6b", "7", "8"]),
    ("Methods: Participants, interventions, and outcomes", ["9", "10", "11a", "11b", "11c", "11d", "12", "13", "14", "15"]),
    ("Methods: Assignment of interventions (for controlled trials)", ["16a", "16b", "16c", "17a", "17b"]),
    ("Methods: Data collection, management, and analysis", ["18a", "18b", "19", "20a", "20b", "20c"]),
    ("Methods: Monitoring", ["21a", "21b", "22", "23"]),
    ("Ethics and dissemination", ["24", "25", "26a", "26b", "27", "28", "29", "30", "31a", "31b", "31c"]),
    ("Appendices", ["32", "33"]),
]


def comparison_rows(source_id: str) -> list[dict]:
    """Normalise an official comparison table (6 columns: new topic/no/text, old topic/no/text)."""
    rows = docx_rows(SNAP / SOURCES[source_id]["local_path"])
    out = []
    prev = [None] * 6
    for ri, cells in enumerate(rows):
        if len(cells) != 6:
            continue  # section header rows (2 cells)
        if cells[1] == "No" or cells[0].endswith(":"):
            continue
        cur = []
        for ci, c in enumerate(cells):
            if c == "^":
                c = prev[ci]
            cur.append(c)
        # topic cells left blank continue the previous topic within a merged block
        if not cur[0] and cur[1]:
            cur[0] = prev[0]
        if not cur[3] and cur[4]:
            cur[3] = prev[3]
        prev = cur
        new_no = cur[1].rstrip("*") if cur[1] else None
        old_no = cur[4].rstrip("*") if cur[4] else None
        if not new_no and not old_no:
            continue
        out.append(
            {
                "row": ri,
                "new_topic": cur[0] or None,
                "new_no": new_no,
                "new_text": cur[2] or None,
                "old_topic": cur[3] or None,
                "old_no": old_no,
                "old_text": cur[5] or None,
                "raw_old_no": cells[4],
            }
        )
    return out


def spirit2013_items(rows: list[dict]) -> list[dict]:
    texts: dict[str, list[str]] = {}
    topics: dict[str, str] = {}
    for r in rows:
        if r["old_no"]:
            texts.setdefault(r["old_no"], [])
            if r["old_text"] and r["old_text"] not in texts[r["old_no"]]:
                texts[r["old_no"]].append(r["old_text"])
            if r["old_topic"]:
                topics.setdefault(r["old_no"], r["old_topic"])
    items = []
    for section, nums in SPIRIT2013_SECTIONS:
        for n in nums:
            variants = texts[n]
            note = None
            if n == "16c":
                # The table prints 16c twice with complementary bracketed parts:
                # "Who will generate the allocation sequence[, who will enrol ...]" and
                # "[Who will generate the allocation sequence], who will enrol ...".
                text = re.sub(r"[\[\]]", "", variants[0])
                note = "Reconstructed by removing the editorial brackets the S2 table uses to show how 16c was split; both table rows carry the same full sentence once brackets are removed."
            elif n == "20a":
                # The table prints the two sentences of 20a in two different rows (items 5 and 27a).
                first = next(v for v in variants if v.startswith("Statistical methods"))
                second = next(v for v in variants if v.startswith("Reference to where"))
                text = f"{first} {second}"
                note = "Reconstructed by joining the two sentences the S2 table prints in separate rows (beside 2025 items 27a and 5); sentence order follows the table's 27a row first."
            else:
                if len(variants) != 1:
                    raise ValueError(f"SPIRIT 2013 {n}: expected one text, got {variants}")
                text = variants[0]
            it = {
                "id": f"SPIRIT-2013:{n}",
                "number": n,
                "section": section,
                "topic": topics.get(n),
                "text": text,
                "evidence": {
                    "source_id": "spirit2025-plosmed-s2",
                    "locator": f"S2 Appendix table, SPIRIT 2013 columns, item {n}",
                },
            }
            if note:
                it["text_note"] = note
            items.append(it)
    return items


# ---------------------------------------------------------------------------------------------
# Corpus aliases (SPIRIT-CONSORT-TM)
# ---------------------------------------------------------------------------------------------


def scctm_map() -> list[dict]:
    with open(SNAP / SOURCES["scctm-mapping"]["local_path"], encoding="utf-8", newline="") as f:
        return [
            {"label": r["SPIRIT CONSORT Item"].strip(), "spirit_2013": (r["SPIRIT"] or "").strip() or None,
             "consort_2010": (r["CONSORT"] or "").strip() or None}
            for r in csv.DictReader(f)
        ]


def attach_aliases(items: list[dict], key: str, mapping: list[dict]) -> None:
    by_no: dict[str, list[str]] = {}
    for m in mapping:
        if m[key]:
            by_no.setdefault(m[key], []).append(m["label"])
    known = {it["number"] for it in items}
    unknown = set(by_no) - known
    if unknown:
        raise ValueError(f"corpus mapping refers to unknown {key} items: {unknown}")
    for it in items:
        it["aliases"] = by_no.get(it["number"], [])


# ---------------------------------------------------------------------------------------------
# Crosswalk derivation
# ---------------------------------------------------------------------------------------------


def norm(s: str) -> str:
    s = s.lower().replace("-", "")
    s = s.replace("randomiz", "randomis").replace("enroll", "enrol").replace("analyz", "analys")
    s = s.replace("(see fig 1)", "(see figure)").replace("authorized", "authorised")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def short(s: str, n: int = 160) -> str:
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def derive_table_edges(rows, old_items, new_items, prefix_old, prefix_new, source_id, table_name):
    old_by = {i["number"]: i for i in old_items}
    new_by = {i["number"]: i for i in new_items}
    pairs = []
    for r in rows:
        if r["new_no"] and r["new_no"] not in new_by:
            raise ValueError(f"{table_name}: unknown new item {r['new_no']}")
        if r["old_no"] and r["old_no"] not in old_by:
            raise ValueError(f"{table_name}: unknown old item {r['old_no']}")
        key = (r["old_no"], r["new_no"])
        if key not in [(p["old_no"], p["new_no"]) for p in pairs]:
            pairs.append(r)
    targets: dict[str, list[str]] = {}
    sources_: dict[str, list[str]] = {}
    for p in pairs:
        if p["old_no"] and p["new_no"]:
            targets.setdefault(p["old_no"], []).append(p["new_no"])
            sources_.setdefault(p["new_no"], []).append(p["old_no"])
    edges = []
    for p in pairs:
        o, n = p["old_no"], p["new_no"]
        if o and n:
            if len(targets[o]) > 1:
                ct = "SPLIT_INTO"
            elif len(sources_[n]) > 1:
                ct = "MERGED_INTO"
            elif norm(old_by[o]["text"]) == norm(new_by[n]["text"]):
                ct = "UNCHANGED" if o == n else "RENUMBERED"
            else:
                ct = "REVISED"
            locator = (f"{table_name}, row '{p['new_topic']}': {prefix_new} item {n} | {prefix_old} item {p['raw_old_no'] if p['raw_old_no'] != '^' else o}")
            quote = f"{n} {short(new_by[n]['text'], 110)} || {o} {short(old_by[o]['text'], 110)}"
        elif n:
            if n in sources_:
                continue  # blank old cell inside a merged block of an item that already has a source
            ct = "ADDED"
            locator = f"{table_name}, row '{p['new_topic']}': {prefix_new} item {n} | {prefix_old} columns blank"
            quote = f"{n} {short(new_by[n]['text'], 160)} || (no {prefix_old} item)"
        else:
            if o in targets:
                continue
            ct = "REMOVED"
            locator = f"{table_name}, row '{p['old_topic']}': {prefix_new} columns blank | {prefix_old} item {o}"
            quote = f"(no {prefix_new} item) || {o} {short(old_by[o]['text'], 160)}"
        edges.append(
            {
                "old_item": f"{prefix_old}:{o}" if o else None,
                "new_item": f"{prefix_new}:{n}" if n else None,
                "change_type": ct,
                "evidence": {"source_id": source_id, "locator": locator, "quote": quote},
                "verification_basis": "direct_standard_encoding",
                "enforcement_mode": "hard",
                "review_status": "candidate",
                "note": "",
            }
        )
    return edges


def order_edges(edges, old_items, new_items):
    old_pos = {i["id"]: k for k, i in enumerate(old_items)}
    new_pos = {i["id"]: k for k, i in enumerate(new_items)}

    def key(e):
        if e["new_item"]:
            return (0, new_pos[e["new_item"]], old_pos.get(e["old_item"], -1))
        return (1, old_pos[e["old_item"]], 0)

    return sorted(edges, key=key)


def number_edges(edges, prefix):
    out = []
    for k, e in enumerate(edges, 1):
        out.append({"id": f"xw-{prefix}-{k:04d}", **e})
    return out


def find_edge(edges, old, new):
    hits = [e for e in edges if e["old_item"] == old and e["new_item"] == new]
    if len(hits) != 1:
        raise KeyError(f"edge {old} -> {new}: {len(hits)} matches")
    return hits[0]


def downgrade(e, note):
    e["verification_basis"] = "author_interpretation"
    e["enforcement_mode"] = "advisory"
    e["note"] = note


# ---------------------------------------------------------------------------------------------
# Official change summaries (Box 1 / Box 2): verbatim lines, attached as supporting evidence
# ---------------------------------------------------------------------------------------------


def box_lines(source_id: str, start: str, end: str) -> str:
    t = xml_plain(SNAP / SOURCES[source_id]["local_path"])
    i = t.index(start)
    j = t.index(end, i)
    return t[i:j]


def require_quote(source_id: str, quote: str) -> str:
    t = xml_plain(SNAP / SOURCES[source_id]["local_path"])
    if quote not in t:
        raise ValueError(f"quote not found in {source_id}: {quote!r}")
    return quote


SPIRIT_BOX = {  # new item number -> verbatim Box 1 line (SPIRIT 2025, PLOS Med)
    "11": "Item 11: added item on how patients and the public are involved in the design, conduct, and reporting of the trial",
    "29": "Item 29: added item on trial monitoring (replaces prior item on auditing)",
    "4": "Item 4: revised item to include date of trial registration",
    "5": "Item 5: revised item to include where the statistical analysis plan can be accessed in addition to the trial protocol (previously covered under item on statistical methods)",
    "7b": "Item 7b: revised item to include financial and other conflicts of interest of steering committee members",
    "24a": "Item 24a/24b: split item into separate sub-items covering (a) who will be blinded and (b) how, and revised to include description of the similarity of interventions",
    "24b": "Item 24a/24b: split item into separate sub-items covering (a) who will be blinded and (b) how, and revised to include description of the similarity of interventions",
    "27d": "Item 27d: revised to refer to sensitivity analyses",
    "26": "Merged item on access to data for trial investigators with item on data management (item 26)",
    "8": "Merged item on authorship eligibility guidelines and use of professional writers with item on dissemination policy (item 8)",
    "10": "Revised items to emphasise reporting of harms (items 10, 17, 27a)",
    "17": "Revised items to emphasise reporting of harms (items 10, 17, 27a)",
    "27a": "Revised items to emphasise reporting of harms (items 10, 17, 27a)",
    "15a": "to call for additional details relating to interventions and comparators (item 15a)",
    "14a": "Item 14a/b: split item into separate sub-items covering eligibility criteria for (a) participants and (b) sites and personnel",
    "14b": "Item 14a/b: split item into separate sub-items covering eligibility criteria for (a) participants and (b) sites and personnel",
    "27b": "Item 27b/27c: split item into separate sub-items covering the analysis population and methods for handling missing data",
    "27c": "Item 27b/27c: split item into separate sub-items covering the analysis population and methods for handling missing data",
}
SPIRIT_BOX_REMOVED = {
    "23": "Deleted item on auditing (replaced with trial monitoring)",
    "32": "Informed consent materials",
    "33": "Biological specimens",
}

CONSORT_BOX = {
    "4": "Item 4: added item on data sharing, including where and how individual de-identified participant data, statistical code, and any other materials can be accessed.",
    "5b": "Item 5b: added item on financial and other conflicts of interest of manuscript authors.",
    "8": "Item 8: added item on how patients and/or the public were involved in the design, conduct, and/or reporting of the trial.",
    "12b": "Item 12b: added item on eligibility criteria for sites and for individuals delivering the interventions, where applicable",
    "15": "Item 15: added item on how harms and other unintended effects were assessed.",
    "21b": "Item 21: added items to define who is included in each analysis (e.g., all randomised participants) and in which group (item 21b), and how missing data were handled in the analysis (item 21c).",
    "21c": "Item 21: added items to define who is included in each analysis (e.g., all randomised participants) and in which group (item 21b), and how missing data were handled in the analysis (item 21c).",
    "24a": "Item 24: added item on intervention delivery, including how the intervention and comparator were actually administered (item 24a) and details of concomitant care received during the trial (item 24b).",
    "24b": "Item 24: added item on intervention delivery, including how the intervention and comparator were actually administered (item 24a) and details of concomitant care received during the trial (item 24b).",
    "3": "Item 3: revised item to include where the statistical analysis plan can be accessed in addition to the trial protocol.",
    "10": "Item 10: revised item to include reporting of important changes to the trial after it commenced, including any outcomes or analyses that were not prespecified.",
    "26": "Item 26: revised item to specify for each primary and secondary outcome",
    "30": "Deleted item on generalisability of trial findings, which is now incorporated under trial limitations (item 30).",
    "7": "how harms [ 24 ] were assessed and analysed (items 7, 15, 21a, 23a, 27)",
    "21a": "how harms [ 24 ] were assessed and analysed (items 7, 15, 21a, 23a, 27)",
    "23a": "how harms [ 24 ] were assessed and analysed (items 7, 15, 21a, 23a, 27)",
    "27": "how harms [ 24 ] were assessed and analysed (items 7, 15, 21a, 23a, 27)",
    "14": "how outcomes [ 25 ] were measured and analysed (items 14, 26)",
}

PRISMA_BOX = {
    "2": "Inclusion of the abstract reporting checklist within PRISMA 2020 (see item #2 and Table 2 ).",
    "24a": "Movement of the ‘Protocol and registration’ item from the start of the Methods section of the checklist to a new Other section, with addition of a sub-item recommending authors describe amendments to information provided at registration or in the protocol (see item #24a-24c).",
    "24b": "Movement of the ‘Protocol and registration’ item from the start of the Methods section of the checklist to a new Other section, with addition of a sub-item recommending authors describe amendments to information provided at registration or in the protocol (see item #24a-24c).",
    "24c": "Movement of the ‘Protocol and registration’ item from the start of the Methods section of the checklist to a new Other section, with addition of a sub-item recommending authors describe amendments to information provided at registration or in the protocol (see item #24a-24c).",
    "7": "Modification of the ‘Search’ item to recommend authors present full search strategies for all databases, registers and websites searched, not just at least one database (see item #7).",
    "8": "Modification of the ‘Study selection’ item in the Methods section to emphasise the reporting of how many reviewers screened each record and each report retrieved, whether they worked independently, and if applicable, details of automation tools used in the process (see item #8).",
    "10a": "Addition of a sub-item to the ‘Data items’ item recommending authors report how outcomes were defined, which results were sought, and methods for selecting a subset of results from included studies (see item #10a).",
    "16b": "Addition of a sub-item to the ‘Study selection’ item in the Results section recommending authors cite studies that might appear to meet the inclusion criteria, but which were excluded, and explain why they were excluded (see item #16b).",
    "15": "Addition of new items recommending authors report methods for and results of an assessment of certainty (or confidence) in the body of evidence for an outcome (see items #15 and #22).",
    "22": "Addition of new items recommending authors report methods for and results of an assessment of certainty (or confidence) in the body of evidence for an outcome (see items #15 and #22).",
    "26": "Addition of a new item recommending authors declare any competing interests (see item #26).",
    "27": "Addition of a new item recommending authors indicate whether data, analytic code and other materials used in the review are publicly available and if so, where they can be found (see item #27).",
}
for _n in ["13a", "13b", "13c", "13d", "13e", "13f"]:
    PRISMA_BOX[_n] = "Splitting of the ‘Synthesis of results’ item in the Methods section into six sub-items"
for _n in ["20a", "20b", "20c", "20d"]:
    PRISMA_BOX[_n] = "Splitting of the ‘Synthesis of results’ item in the Results section into four sub-items"


def attach_box(edges, box: dict, box_removed: dict, source_id: str, prefix_new: str, prefix_old: str, box_name: str):
    for e in edges:
        num = e["new_item"].split(":")[1] if e["new_item"] else None
        line = box.get(num) if num else box_removed.get(e["old_item"].split(":")[1])
        e["listed_in_change_summary"] = bool(line)
        if line:
            e.setdefault("supporting_evidence", []).append(
                {"source_id": source_id, "locator": box_name, "quote": require_quote(source_id, line)}
            )


# ---------------------------------------------------------------------------------------------
# PRISMA hand-encoded crosswalk
# ---------------------------------------------------------------------------------------------

S7 = "Supplement 7 (Changes between the PRISMA 2009 and PRISMA 2020 checklists with rationale)"
S8 = "Supplement 8 (PRISMA 2020 alignment with PRISMA 2009)"

# (old, new, change_type, basis, s8_page, s7_quote, note)
#   basis "D" = direct_standard_encoding / hard; "I" = author_interpretation / advisory.
PRISMA_EDGES = [
    ("1", "1", "REVISED", "D", 83, "We simplified the item by advising authors to identify the report as a systematic review", ""),
    ("2", "2", "REVISED", "D", 83, "We modified the item by referring authors to a separate PRISMA 2020 for Abstracts checklist", ""),
    ("3", "3", "REVISED", "D", 83, "We made a minor wording change to the item", ""),
    ("4", "4", "REVISED", "D", 83, "We modified the item by removing reference to \"participants, interventions, comparisons, outcomes, and study design (PICOS)\"", ""),
    ("6", "5", "REVISED", "D", 83, "We revised the item to \"Specify the inclusion and exclusion criteria for the review and how studies were grouped for the syntheses\"", "Pairing by identical topic name ('Eligibility criteria') and supplement 8 row position; supplement 7 marks the topic as present in PRISMA 2009."),
    ("7", "6", "REVISED", "D", 84, "We expanded the item by listing \"databases, registers, websites, organisations, reference lists and other sources\"", ""),
    ("8", "7", "REVISED", "D", 84, "We modified the item by recommending authors report the full search strategies for all databases, registers and websites, rather than at least one.", ""),
    ("9", "8", "REVISED", "D", 84, "We modified the item by explicitly recommending authors report how many reviewers screened each record and each report retrieved", "Supplement 7 also notes text on reporting results of the selection process was deleted from this item (now item 16a)."),
    ("10", "9", "REVISED", "D", 84, "We modified the item by recommending authors report how many reviewers collected data from each report", ""),
    ("11", "10b", "REVISED", "D", 84, "Item 10b recommends authors list and define all other variables for which data were sought, such as participant characteristics and funding source, and is similar to the original PRISMA 2009 item.", "Supplement 7 describes item 10 as split into 10a/10b; Box 2 of the statement describes 10a as an added sub-item. Encoded per Box 2: 11 -> 10b (similar to original), 10a ADDED."),
    ("12", "11", "REVISED", "D", 84, "We modified the item by recommending authors report the risk of bias tool used", "Supplement 7: text on incorporating risk-of-bias assessments in meta-analyses was removed."),
    ("13", "12", "REVISED", "D", 85, "We renamed the item from \"Summary measures\"", ""),
    ("14", "13a", "SPLIT_INTO", "D", 85, "We split the item into six sub-items", "Supplement 7 states 13e/13f replace PRISMA 2009 item 16, so 14 is encoded as splitting into 13a-13d only. Box 2 says the Methods 'Synthesis of results' item was split into six sub-items (13a-13f); see ADJUDICATION."),
    ("14", "13b", "SPLIT_INTO", "D", 85, "We split the item into six sub-items", ""),
    ("14", "13c", "SPLIT_INTO", "D", 85, "We split the item into six sub-items", ""),
    ("14", "13d", "SPLIT_INTO", "D", 85, "We split the item into six sub-items", ""),
    ("16", "13e", "SPLIT_INTO", "D", 86, "Sub-items 13e and 13f replace what was originally item \"16. Additional analyses\" in the PRISMA 2009 statement.", "Supplement 8 lists 2009 item 16 as 'See item #13e and 13f'."),
    ("16", "13f", "SPLIT_INTO", "D", 86, "Sub-items 13e and 13f replace what was originally item \"16. Additional analyses\" in the PRISMA 2009 statement.", ""),
    ("15", "14", "REVISED", "D", 85, "We renamed the item from \"risk of bias across studies\" to \"risk of bias due to missing results in a synthesis\".", ""),
    ("17", "16a", "REVISED", "D", 86, "Item 16a is largely similar to the original item in PRISMA 2009", "Supplement 7 describes the item as split into 16a/16b; Box 2 describes 16b as an added sub-item. Encoded per Box 2: 17 -> 16a REVISED, 16b ADDED. Supplement 7 also notes the flow diagram was modified."),
    ("18", "17", "REVISED", "D", 86, "We modified the item by removing the examples of study characteristics", ""),
    ("19", "18", "REVISED", "D", 86, "We modified the item by deleting text about outcome-level assessments of risk of bias.", ""),
    ("20", "19", "REVISED", "D", 86, "We modified the item by recommending authors report summary statistics for each group, where appropriate.", ""),
    ("21", "20a", "SPLIT_INTO", "D", 87, "We split the item into four sub-items", "Supplement 7 states 20c/20d replace PRISMA 2009 item 23, so 21 is encoded as splitting into 20a-20b only. Box 2 says the Results 'Synthesis of results' item was split into four sub-items; see ADJUDICATION."),
    ("21", "20b", "SPLIT_INTO", "D", 87, "We split the item into four sub-items", ""),
    ("23", "20c", "SPLIT_INTO", "D", 87, "Sub-items 20c and 20d replace what was originally item \"23. Additional analysis\" in the PRISMA 2009 statement.", "Supplement 8 lists 2009 item 23 as 'See item #20c and 20d'."),
    ("23", "20d", "SPLIT_INTO", "D", 87, "Sub-items 20c and 20d replace what was originally item \"23. Additional analysis\" in the PRISMA 2009 statement.", ""),
    ("22", "21", "REVISED", "D", 87, "We renamed this item from \"Risk of bias across studies\".", ""),
    ("24", "23a", "MERGED_INTO", "I", 87, "We converted the three Discussion section items in the PRISMA 2009 statement (items 24-26) to four sub-items and rearranged the content", "Official text gives no item-level mapping for the rearranged Discussion items. Author reading: 2009 item 24 (summary of evidence) feeds 23a; supplement 8 places 24 beside 23a. Its 'strength of evidence' clause relates to new items 15/22 (supplement 7, item 15 row)."),
    ("25", "23b", "SPLIT_INTO", "I", 87, "We converted the three Discussion section items in the PRISMA 2009 statement (items 24-26) to four sub-items and rearranged the content", "Author reading: study/outcome-level limitations -> 23b (limitations of the evidence)."),
    ("25", "23c", "SPLIT_INTO", "I", 87, "We converted the three Discussion section items in the PRISMA 2009 statement (items 24-26) to four sub-items and rearranged the content", "Author reading: review-level limitations -> 23c (limitations of the review processes)."),
    ("26", "23a", "SPLIT_INTO", "I", 87, "We converted the three Discussion section items in the PRISMA 2009 statement (items 24-26) to four sub-items and rearranged the content", "Author reading: 'general interpretation of the results in the context of other evidence' is verbatim the 23a wording, although supplement 8 places 26 beside 23d."),
    ("26", "23d", "SPLIT_INTO", "I", 87, "We converted the three Discussion section items in the PRISMA 2009 statement (items 24-26) to four sub-items and rearranged the content", "Author reading: 'implications for future research' -> 23d."),
    ("5", "24a", "SPLIT_INTO", "D", 83, "We split the original item into three sub-items", "Supplement 8 lists 2009 item 5 as 'See item #24a-c'. Box 2 describes 24c as an added sub-item; encoded 5 -> 24a/24b SPLIT_INTO and 24c ADDED. See ADJUDICATION."),
    ("5", "24b", "SPLIT_INTO", "D", 83, "We split the original item into three sub-items", ""),
    ("27", "25", "REVISED", "D", 88, "We renamed this item from \"Funding\" and expanded the item", ""),
    (None, "10a", "ADDED", "D", 84, "Item 10a recommends authors list and define outcomes for which data were sought", ""),
    (None, "15", "ADDED", "D", 86, "We added this new item requesting authors describe any methods used to assess the certainty (or confidence) in the body of evidence for an outcome", "Supplement 8 shows '- -' in the 2009 columns."),
    (None, "16b", "ADDED", "D", 86, "Item 16b asks authors to cite studies that might appear to meet the inclusion criteria, but which were excluded", ""),
    (None, "22", "ADDED", "D", 87, "We added this new item asking authors to present assessments of the certainty (or confidence) in the body of evidence for each outcome assessed.", "Supplement 8 shows '- -' in the 2009 columns."),
    (None, "24c", "ADDED", "D", 87, "with addition of a sub-item recommending authors describe amendments to information provided at registration or in the protocol", "Quote is from Box 2 of the statement; supplement 8 groups 24a-c under 2009 item 5."),
    (None, "26", "ADDED", "D", 88, "We added this new item asking review authors to declare any competing interests.", ""),
    (None, "27", "ADDED", "D", 88, "We added this new item asking authors to report whether data, analytic code and other materials used in the review are publicly available", ""),
]


def prisma_edges(old_items, new_items):
    old_ids = {i["id"] for i in old_items}
    new_ids = {i["id"] for i in new_items}
    edges = []
    for o, n, ct, basis, page, q, note in PRISMA_EDGES:
        oid = f"PRISMA-2009:{o}" if o else None
        nid = f"PRISMA-2020:{n}" if n else None
        assert oid is None or oid in old_ids, oid
        assert nid is None or nid in new_ids, nid
        if n == "24c":
            ev = {"source_id": "prisma2020-plosmed", "locator": "Box 2 (Noteworthy changes to the PRISMA 2009 statement), bullet 2", "quote": require_quote("prisma2020-plosmed", q)}
        else:
            ev = {"source_id": "prisma2020-jce-dev-supp", "locator": f"{S7}, row for PRISMA 2020 item {n}; {S8}, p. {page}", "quote": q}
        e = {
            "old_item": oid,
            "new_item": nid,
            "change_type": ct,
            "evidence": ev,
            "verification_basis": "direct_standard_encoding" if basis == "D" else "author_interpretation",
            "enforcement_mode": "hard" if basis == "D" else "advisory",
            "review_status": "candidate",
            "note": note,
        }
        edges.append(e)
    return edges


# ---------------------------------------------------------------------------------------------
# Stale-reference patterns
# ---------------------------------------------------------------------------------------------


def stale_patterns(pair_id: str) -> list[dict]:
    no_ext = r"(?![^.\n]{0,80}\bextension)"
    if pair_id == "spirit-2013-2025":
        sup = {"source_id": "spirit2025-plosmed", "locator": "Implementation section",
               "quote": require_quote("spirit2025-plosmed", "The SPIRIT 2025 statement supersedes the SPIRIT 2013 statement, which should no longer be used or cited.")}
        g, old, new = "SPIRIT", "2013", "2025"
        dois = [("10.7326/0003-4819-158-3-201302050-00583", "SPIRIT 2013 statement (Ann Intern Med)", "pmed.1004589.ref014"),
                ("10.1136/bmj.e7586", "SPIRIT 2013 explanation and elaboration (BMJ)", "pmed.1004589.ref015")]
    elif pair_id == "consort-2010-2025":
        sup = {"source_id": "consort2025-plosmed", "locator": "Implementation section",
               "quote": require_quote("consort2025-plosmed", "The CONSORT 2025 statement supersedes the CONSORT 2010 statement, which should no longer be used.")}
        g, old, new = "CONSORT", "2010", "2025"
        dois = [("10.7326/0003-4819-152-11-201006010-00232", "CONSORT 2010 statement (Ann Intern Med)", "pmed.1004587.ref009"),
                ("10.1136/bmj.c869", "CONSORT 2010 explanation and elaboration (BMJ)", "pmed.1004587.ref010"),
                ("10.1371/journal.pmed.1000251", "CONSORT 2010 statement (PLoS Med)", "consort2010-plosmed article DOI")]
    else:
        sup = {"source_id": "prisma2020-plosmed", "locator": "How to use PRISMA 2020",
               "quote": require_quote("prisma2020-plosmed", "replaces the PRISMA 2009 statement, which should no longer be used.")}
        g, old, new = "PRISMA", "2009", "2020"
        dois = [("10.1371/journal.pmed.1000097", "PRISMA 2009 statement (PLoS Med)", "pmed.1003583.ref006"),
                ("10.1136/bmj.b2535", "PRISMA 2009 statement (BMJ)", "pmed.1003583.ref005"),
                ("10.7326/0003-4819-151-4-200908180-00135", "PRISMA 2009 statement (Ann Intern Med)", "pmed.1003583.ref004"),
                ("10.1016/j.jclinepi.2009.06.005", "PRISMA 2009 statement (J Clin Epidemiol)", "pmed.1003583.ref007"),
                ("10.1371/journal.pmed.1000100", "PRISMA 2009 explanation and elaboration (PLoS Med)", "pmed.1003583.ref015"),
                ("10.1136/bmj.b2700", "PRISMA 2009 explanation and elaboration (BMJ)", "pmed.1003583.ref013")]
    p = g.lower()
    pats = [
        {
            "id": f"stale-{p}-version-name",
            "regex": rf"\b{g}(?:[\s\-]+(?:statement|checklist|guidelines?|recommendations|flow[\s\-]*(?:diagram|chart)))?[\s\-]*\(?\s*{old}\b{no_ext}",
            "flags": "IGNORECASE",
            "description": f"Explicit reference to the superseded {g} {old} version (e.g. '{g} {old} checklist', '{g} {old} flow diagram'). Excludes mentions followed within the sentence by 'extension', because official extensions have not yet been aligned to {g} {new}.",
            "repair": f"Replace the version reference with {g} {new} and re-check the cited item numbers.",
            "evidence": sup,
            "verification_basis": "direct_standard_encoding",
            "enforcement_mode": "hard",
            "review_status": "candidate",
        },
        {
            "id": f"stale-{p}-old-statement-doi",
            "regex": "(?:" + "|".join(re.escape(d) for d, _, _ in dois) + r")\b",
            "flags": "IGNORECASE",
            "description": f"Citation (by DOI) of the superseded {g} {old} statement or its explanation and elaboration paper: " + "; ".join(f"{d} = {lab}" for d, lab, _ in dois) + ".",
            "repair": f"Cite the {g} {new} statement instead.",
            "evidence": sup,
            "supporting_evidence": [{"source_id": sup["source_id"] if not r.startswith("consort2010") else "consort2010-plosmed", "locator": f"reference list entry {r}", "quote": d} for d, _, r in dois],
            "verification_basis": "direct_standard_encoding",
            "enforcement_mode": "hard",
            "review_status": "candidate",
        },
        {
            "id": f"stale-{p}-item-number-reference",
            "regex": rf"\b{g}(?:[\s\-]+{old})?(?:[\s\-]+checklist)?[\s\-]+items?\s*(?:no\.?\s*|#\s*)?\d{{1,2}}[a-f]?\b",
            "flags": "IGNORECASE",
            "description": f"Reference to a {g} checklist item by number. Item numbering changed between {old} and {new} for most items, so the number may now point to a different item. Advisory: an unversioned number may already use {new} numbering.",
            "repair": f"Look up the item in the crosswalk and update the number to the {g} {new} numbering.",
            "evidence": sup,
            "verification_basis": "author_interpretation",
            "enforcement_mode": "advisory",
            "review_status": "candidate",
        },
        {
            "id": f"stale-{p}-unversioned-reference",
            "regex": rf"\b{g}\b(?![\s\-]*(?:{new}|{old}))(?:[\s\-]+(?:statement|checklist|guidelines?|recommendations|flow[\s\-]*(?:diagram|chart)))\b{no_ext}",
            "flags": "IGNORECASE",
            "description": f"Reference to the {g} statement, checklist or flow diagram without a version. In a legacy document this usually means the {old} version; it needs a version check.",
            "repair": f"State the version explicitly ({g} {new}) and confirm the content matches it.",
            "evidence": sup,
            "verification_basis": "author_interpretation",
            "enforcement_mode": "advisory",
            "review_status": "candidate",
        },
    ]
    if pair_id == "prisma-2009-2020":
        s7_flow = {"source_id": "prisma2020-jce-dev-supp", "locator": f"{S7}, row for PRISMA 2020 item 16",
                   "quote": "We modified the flow diagram by including the option to specify"}
        pats += [
            {
                "id": "stale-prisma-2009-flow-diagram-wording",
                "regex": r"\b(?:records after duplicates removed|full[\s\-]*text articles (?:assessed for eligibility|excluded, with reasons)|studies included in (?:qualitative|quantitative) synthesis)\b",
                "flags": "IGNORECASE",
                "description": "Box labels characteristic of the PRISMA 2009 flow diagram. The PRISMA 2020 flow diagram was revised (records vs reports, reports sought/not retrieved, flow by source). The 2009 labels are taken from the 2009 flow-diagram figure (an image; transcription must be verified).",
                "repair": "Redraw the flow diagram with the PRISMA 2020 template and its box labels.",
                "evidence": s7_flow,
                "verification_basis": "author_interpretation",
                "enforcement_mode": "advisory",
                "review_status": "candidate",
            },
            {
                "id": "stale-prisma-picos-objective",
                "regex": r"\bPICOS\b",
                "flags": "",
                "description": "PRISMA 2009 items 4, 6, 11 and 18 referred to PICOS; PRISMA 2020 removed these references so that other question frameworks fit. A PICOS mention is a weak signal of 2009-era framing (relevant to new items 4, 5, 10b, 17), not an error.",
                "repair": "No repair required by itself; check the objective and eligibility wording against PRISMA 2020 items 4 and 5.",
                "evidence": {"source_id": "prisma2020-jce-dev-supp", "locator": f"{S7}, row for PRISMA 2020 item 4",
                             "quote": "We modified the item by removing reference to \"participants, interventions, comparisons, outcomes, and study design (PICOS)\""},
                "verification_basis": "author_interpretation",
                "enforcement_mode": "advisory",
                "review_status": "candidate",
            },
            {
                "id": "stale-prisma-quorom",
                "regex": r"\bQUOROM\b",
                "flags": "",
                "description": "Reference to QUOROM, the predecessor of PRISMA 2009 (PRISMA 2009, Table 2). A reference to it signals an outdated guideline.",
                "repair": "Cite PRISMA 2020.",
                "evidence": {"source_id": "prisma2009-plosmed", "locator": "Table 2 caption",
                             "quote": require_quote("prisma2009-plosmed", "Substantive specific changes between the QUOROM checklist and the PRISMA checklist")},
                "verification_basis": "author_interpretation",
                "enforcement_mode": "advisory",
                "review_status": "candidate",
            },
        ]
    for pt in pats:
        pt["flags"] = pt.get("flags") or ""
        re.compile(pt["regex"], re.IGNORECASE if "IGNORECASE" in pt["flags"] else 0)
    return pats


# ---------------------------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------------------------


class _NoAliasDumper(yaml.SafeDumper):
    def ignore_aliases(self, data):  # write repeated evidence blocks in full, no &anchors
        return True


def dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "# Generated by data/guidelines/tools/build_guidelines.py from pinned snapshots.\n"
        "# Do not hand-edit; change the builder (or adjudication_log.yaml) and re-run.\n"
        "# review_status values other than candidate come only from the user's adjudication_log.yaml.\n"
    )
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(header)
        yaml.dump(data, f, Dumper=_NoAliasDumper, sort_keys=False, allow_unicode=True, width=1000, default_flow_style=False)


# ---------------------------------------------------------------------------------------------
# User adjudication overlay (data/guidelines/adjudication_log.yaml, written by the user only)
# ---------------------------------------------------------------------------------------------

OVERRIDABLE = ("review_status", "change_type", "enforcement_mode", "verification_basis")


def edge_key(e: dict) -> str:
    return f"{e['old_item'] or 'null'} -> {e['new_item'] or 'null'}"


def apply_adjudication(pair_id: str, edges: list[dict], patterns: list[dict]) -> int:
    path = ROOT / "adjudication_log.yaml"
    if not path.exists():
        return 0
    log = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    applied = 0
    for kind, objs, keyf in (("edges", edges, edge_key), ("patterns", patterns, lambda p: p["id"])):
        by = {keyf(o): o for o in objs}
        for dec in log.get(kind, []) or []:
            if dec.get("pair_id") != pair_id:
                continue
            key = dec.get("edge") if kind == "edges" else dec.get("pattern")
            if key not in by:
                raise KeyError(f"adjudication_log.yaml: {pair_id} {kind} key {key!r} not found")
            for k in ("review_status", "reviewer", "date", "rationale"):
                if not dec.get(k):
                    raise ValueError(f"adjudication_log.yaml: {key}: {k} is required")
            obj = by[key]
            for k in OVERRIDABLE:
                if dec.get(k):
                    obj[k] = dec[k]
            obj["review_event"] = {k: dec[k] for k in ("reviewer", "date", "rationale") if dec.get(k)}
            applied += 1
    return applied


# ---------------------------------------------------------------------------------------------
# Ledger
# ---------------------------------------------------------------------------------------------


def write_ledger() -> None:
    lines = [
        "# Standards source ledger (W1)",
        "",
        "Generated by `data/guidelines/tools/build_guidelines.py`; regenerate rather than edit. Every source below is",
        "pinned in `data/guidelines/snapshots/` with the SHA-256 shown. `validate.py` re-checks every digest.",
        "All entries are `review_status: candidate` and `expert_validated: false` until the user verifies them.",
        "",
        "| id | what it is | used for | licence | retrieved (UTC) | snapshot | SHA-256 |",
        "|---|---|---|---|---|---|---|",
    ]
    for sid, s in SOURCES.items():
        p = SNAP / s["local_path"]
        digest = sha256(p) if p.exists() else "(not present)"
        lines.append(
            f"| `{sid}` | {s['title']}. {s['citation']}. <{s['url']}> | {s['role']} | {s['license']} | "
            f"{s.get('retrieved_at', RETRIEVED)} | `{s['local_path']}` | `{digest}` |"
        )
    lines += [
        "",
        "**Restricted-source policy (user decision D9, 6 Dec 2026):** sources without a verified redistributable licence "
        "(currently only `prisma2020-jce-dev-supp`) stay out of the public repository in git-ignored `snapshots/restricted/`; "
        "data cite them by page/row locator with short quotes, plus URL and SHA-256.",
        "",
        "## Sources considered and not used",
        "",
        "- **consort-spirit.org checklist files.** Not used: their terms forbid modifying the material or taking it out of",
        "  context (AGENTS.md §3). All item text comes from the CC BY PLOS Medicine publications above.",
        "- **BMJ 2025;389:e081477 web appendix (PMC12035670, `chaa081477.ww.pdf`).** Not fetched. The PLOS Medicine",
        "  co-publication's S2 Appendix is the same SPIRIT 2013 vs 2025 comparison table under an unambiguous CC BY 4.0",
        "  licence, which avoids the BMJ/PMC licence-wording conflict noted in the sprint plan.",
        "- **A CC BY publication of the SPIRIT 2013 checklist.** None found (the statement is in Ann Intern Med 2013;",
        "  the explanation and elaboration paper is in BMJ). SPIRIT 2013 item text is therefore taken from the SPIRIT 2013",
        "  columns of the CC BY S2 Appendix. Two items are split across rows there and were reconstructed (16c, 20a);",
        "  see `text_note` in `spirit-2013-2025/items_old.yaml`.",
        "- **Page et al. J Clin Epidemiol 2021 supplements (PRISMA 2020 alignment).** Obtained (Elsevier CDN, `mmc1.pdf`,",
        "  supplements 1-8 in one PDF; supplement 8 = alignment table, supplement 7 = changes with rationale), but no CC",
        "  licence could be verified. The PDF is stored under `snapshots/restricted/`, which is git-ignored. Only item-number",
        "  mappings and short quotes from it are used. Anyone re-running validation on a fresh clone sees a warning, not",
        "  an error, until they download it again from the URL above and the digest matches.",
        "",
        "## Encoding policy",
        "",
        "- `hard` + `direct_standard_encoding`: the edge is an exact row of an official comparison table (SPIRIT S2,",
        "  CONSORT S1) or an explicit statement in the official change documents (PRISMA Box 2, supplements 7/8).",
        "  The change type is derived mechanically: one old item to several new items = `SPLIT_INTO`; several old items",
        "  to one new item = `MERGED_INTO`; one-to-one with identical normalised text = `UNCHANGED`/`RENUMBERED`;",
        "  otherwise `REVISED`. Text normalisation ignores case, punctuation and British/American spelling only.",
        "- `advisory` + `author_interpretation`: the official sources conflict, or they give no item-level mapping and",
        "  the pairing is the author's reading. Every such edge says why in `note`; conflicting alternatives share a",
        "  `conflict_group`.",
        "- `listed_in_change_summary: true` marks edges whose new item (or removed old item) is named in the",
        "  statement's own change box (SPIRIT/CONSORT Box 1, PRISMA Box 2); the verbatim line is in `supporting_evidence`.",
        "  `REVISED` edges not listed there are mostly wording alignment (\"Clarified and simplified wording of some items\").",
        "",
    ]
    (ROOT / "ledger.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


def items_doc(version, items):
    for it in items:
        it.setdefault("aliases", [])
        it["review_status"] = "candidate"
    return {"version": version, "items": items}


def check_new_text_against_table(new_items, rows, label):
    """Report wording differences between the statement's Table 1 and the comparison table."""
    diffs = []
    by = {i["number"]: i for i in new_items}
    for r in rows:
        if r["new_no"] and r["new_text"]:
            a, b = norm(by[r["new_no"]]["text"]), norm(r["new_text"])
            if a != b:
                diffs.append(f"{label} {r['new_no']}: Table 1 vs comparison table differ")
    return sorted(set(diffs))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    report: list[str] = []
    mapping = scctm_map()

    # ---------------- SPIRIT ----------------
    sp_rows = comparison_rows("spirit2025-plosmed-s2")
    sp_old = spirit2013_items(sp_rows)
    sp_new = items_from_jats("SPIRIT-2025", "spirit2025-plosmed", "Table 1")
    attach_aliases(sp_old, "spirit_2013", mapping)
    report += check_new_text_against_table(sp_new, sp_rows, "SPIRIT-2025")
    sp_edges = derive_table_edges(sp_rows, sp_old, sp_new, "SPIRIT-2013", "SPIRIT-2025", "spirit2025-plosmed-s2",
                                  "S2 Appendix table (Comparison of SPIRIT 2025 and SPIRIT 2013 checklists)")
    s2_paras = docx_paragraphs(SNAP / SOURCES["spirit2025-plosmed-s2"]["local_path"])
    foot20a = next(p for p in s2_paras if p.startswith("* Item 20a"))
    foot16 = next(p for p in s2_paras if p.startswith("** Item 16"))
    for e in sp_edges:
        if e["old_item"] == "SPIRIT-2013:20a":
            e["supporting_evidence"] = [{"source_id": "spirit2025-plosmed-s2", "locator": "S2 Appendix table footnote *", "quote": foot20a}]
            e["note"] = ("Table rows pair 2013 item 20a with 2025 items 5 and 27a, and Box 1 (item 5, 'previously covered under item on statistical methods') agrees. "
                         "The table footnote instead says 'partly in item 6 and partly in item 27a'. Treated as a footnote error; flagged in ADJUDICATION.")
        if e["old_item"] == "SPIRIT-2013:16c":
            e["supporting_evidence"] = [{"source_id": "spirit2025-plosmed-s2", "locator": "S2 Appendix table footnote **", "quote": foot16}]
    # Conflict 1: auditing (2013:23) vs trial monitoring (2025:29)
    e = find_edge(sp_edges, "SPIRIT-2013:23", "SPIRIT-2025:29")
    downgrade(e, "Conflict between official sources: the S2 table pairs 2013 item 23 (Auditing) with 2025 item 29 (Trial monitoring) in one row, "
                 "but Box 1 lists item 29 as an added item that 'replaces prior item on auditing' and lists the auditing item as deleted. "
                 "Encoded as an advisory REVISED edge (closest predecessor); the alternative reading is REMOVED (23) + ADDED (29). User decides in ADJUDICATION.")
    e["conflict_group"] = "spirit-auditing-monitoring"
    # Conflict 2: access to data (2013:29): table -> 6 ; Box 1 -> 26
    e = find_edge(sp_edges, "SPIRIT-2013:29", "SPIRIT-2025:6")
    downgrade(e, "Conflict between official sources: the S2 table places 2013 item 29 (Access to data) beside 2025 item 6 (Data sharing), "
                 "but Box 1 says the item on access to data for trial investigators was merged with data management (item 26). Both edges are advisory.")
    e["conflict_group"] = "spirit-access-to-data"
    sp_edges.append({
        "old_item": "SPIRIT-2013:29", "new_item": "SPIRIT-2025:26", "change_type": "MERGED_INTO",
        "evidence": {"source_id": "spirit2025-plosmed", "locator": "Box 1 (Summary of main changes in SPIRIT 2025), 'Deletion/merger of checklist items'",
                     "quote": require_quote("spirit2025-plosmed", SPIRIT_BOX["26"])},
        "verification_basis": "author_interpretation", "enforcement_mode": "advisory", "review_status": "candidate",
        "note": "Box 1 reading of the access-to-data merger; conflicts with the S2 table row (see edge 29 -> 6).",
        "conflict_group": "spirit-access-to-data",
    })
    attach_box(sp_edges, SPIRIT_BOX, SPIRIT_BOX_REMOVED, "spirit2025-plosmed", "SPIRIT-2025", "SPIRIT-2013",
               "Box 1 (Summary of main changes in SPIRIT 2025)")
    sp_edges = number_edges(order_edges(sp_edges, sp_old, sp_new), "spirit")

    # ---------------- CONSORT ----------------
    co_rows = comparison_rows("consort2025-plosmed-s1")
    co_old = items_from_jats("CONSORT-2010", "consort2010-plosmed", "Table 1")
    co_new = items_from_jats("CONSORT-2025", "consort2025-plosmed", "Table 1")
    attach_aliases(co_old, "consort_2010", mapping)
    report += check_new_text_against_table(co_new, co_rows, "CONSORT-2025")
    co_edges = derive_table_edges(co_rows, co_old, co_new, "CONSORT-2010", "CONSORT-2025", "consort2025-plosmed-s1",
                                  "S1 Appendix table (Comparison of CONSORT 2025 and CONSORT 2010 checklists)")
    s1_paras = docx_paragraphs(SNAP / SOURCES["consort2025-plosmed-s1"]["local_path"])
    foot10 = next(p for p in s1_paras if p.startswith("*Item 10"))
    for e in co_edges:
        if e["old_item"] == "CONSORT-2010:10":
            e["supporting_evidence"] = [{"source_id": "consort2025-plosmed-s1", "locator": "S1 Appendix table footnote *", "quote": foot10}]
            e["note"] = "Footnote says 'CONSORT 2024' (typo for 2025)."
    attach_box(co_edges, CONSORT_BOX, {}, "consort2025-plosmed", "CONSORT-2025", "CONSORT-2010",
               "Box 1 (Summary of main changes in CONSORT 2025)")
    co_edges = number_edges(order_edges(co_edges, co_old, co_new), "consort")

    # ---------------- PRISMA ----------------
    pr_old = items_from_jats("PRISMA-2009", "prisma2009-plosmed", "Table 1")
    pr_new = items_from_jats("PRISMA-2020", "prisma2020-plosmed", "Table 1")
    for it in pr_new:
        it["aliases"] = [it["number"]]  # PRISMA-AI canonical checklist item key
    pr_edges = prisma_edges(pr_old, pr_new)
    attach_box(pr_edges, PRISMA_BOX, {}, "prisma2020-plosmed", "PRISMA-2020", "PRISMA-2009",
               "Box 2 (Noteworthy changes to the PRISMA 2009 statement)")
    pr_edges = number_edges(order_edges(pr_edges, pr_old, pr_new), "prisma")

    # ---------------- write ----------------
    out = {
        "spirit-2013-2025": ("SPIRIT-2013", sp_old, "SPIRIT-2025", sp_new, sp_edges),
        "consort-2010-2025": ("CONSORT-2010", co_old, "CONSORT-2025", co_new, co_edges),
        "prisma-2009-2020": ("PRISMA-2009", pr_old, "PRISMA-2020", pr_new, pr_edges),
    }
    for pair_id, (vo, io, vn, inew, edges) in out.items():
        d = ROOT / pair_id
        dump(d / "sources.yaml", {"pair_id": pair_id, "sources": source_entries(pair_id)})
        dump(d / "items_old.yaml", items_doc(vo, io))
        dump(d / "items_new.yaml", items_doc(vn, inew))
        for e in edges:
            e.setdefault("listed_in_change_summary", False)
        pats = stale_patterns(pair_id)
        n_adj = apply_adjudication(pair_id, edges, pats)
        dump(d / "crosswalk.yaml", {"pair_id": pair_id, "old_version": vo, "new_version": vn, "edges": edges})
        dump(d / "stale_patterns.yaml", {"pair_id": pair_id, "patterns": pats})
        report.append(f"{pair_id}: adjudication decisions applied = {n_adj}")
        counts: dict[str, int] = {}
        for e in edges:
            counts[e["change_type"]] = counts.get(e["change_type"], 0) + 1
        adv = sum(e["enforcement_mode"] == "advisory" for e in edges)
        report.append(f"{pair_id}: {len(io)} old items, {len(inew)} new items, {len(edges)} edges {counts}, advisory={adv}")

    # corpus label map (shared by SPIRIT and CONSORT)
    dump(ROOT / "scctm_label_map.yaml", {
        "source_id": "scctm-mapping",
        "description": "SPIRIT-CONSORT-TM fine-grained sentence label -> SPIRIT 2013 / CONSORT 2010 item, verbatim from the corpus's mapping.csv. Labels with no item for a guideline map to null.",
        "labels": [
            {"label": m["label"],
             "spirit_2013": f"SPIRIT-2013:{m['spirit_2013']}" if m["spirit_2013"] else None,
             "consort_2010": f"CONSORT-2010:{m['consort_2010']}" if m["consort_2010"] else None}
            for m in mapping
        ],
    })
    report.append(f"scctm labels: {len(mapping)}")
    write_ledger()
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

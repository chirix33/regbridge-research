"""Ingest PRISMA-AI (cached share repo + Europe PMC full texts) into the contract §2 corpus format.

Outputs (data/rg-corpus/):
- documents/prisma-<id>.json      one per CC-licensed review whose OA full text was retrieved
- prisma_ai_judgements.jsonl      human PRISMA 2020 item judgements (Yes/No), CC BY-SA 4.0, gold-only
- prisma_era.json                 per-review PRISMA-2009-era evidence and classification + summary counts

PRISMA 2009-era rule (documented in docs/annotation/tier_p_rules.md):
  era = "2009" if the review cites/mentions PRISMA 2009 and never cites/mentions PRISMA 2020;
  era = "2009" if it cites neither but was first published before 2021-01-01 (PRISMA 2020 appeared March 2021);
  era = "2020" if it cites or mentions PRISMA 2020;
  otherwise "unclear". PRISMA-AI's own "Usage of PRISMA 2009" field (Tsuge cohort only) is recorded and used as
  a tie-breaker for "unclear" (Yes -> 2009).
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CACHE, CORPUS, DOCS, PAIR_PRISMA, read_json, write_json, write_jsonl  # noqa: E402
from sentences import split_sentences  # noqa: E402

PAI = CACHE / "prisma-ai-share" / "results" / "license_filter" / "enriched"

RE_2020_REF = re.compile(
    r"PRISMA 2020 statement|updated guideline for reporting systematic reviews|PRISMA 2020 explanation",
    re.I,
)
RE_2009_REF = re.compile(
    r"Preferred reporting items for systematic reviews and meta-analyses:\s*the PRISMA statement"
    r"|PRISMA statement for reporting systematic reviews and meta-analyses of studies that evaluate",
    re.I,
)
RE_2020_TXT = re.compile(r"PRISMA[\s-]*2020", re.I)
RE_2009_TXT = re.compile(r"PRISMA[\s-]*2009", re.I)


RELEASE = {
    "suda": ("zenodo-17547700", "PRISMA-AI Zenodo release (108 reviews: 40 Suda + 68 Tsuge PRISMA2020)",
             "CC-BY-SA-4.0"),
    "prisma2020": ("zenodo-17547700", "PRISMA-AI Zenodo release (108 reviews: 40 Suda + 68 Tsuge PRISMA2020)",
                   "CC-BY-SA-4.0"),
    "others": ("prisma-ai-share-others", "PRISMA-AI-Share repository only (Tsuge 'others' cohort; not in the "
               "Zenodo release)", "MIT (repository licence)"),
}
SHARE_FILE = {"suda2025": "results/license_filter/enriched/suda2025_merged_with_cc.json",
              "tsuge2025": "results/license_filter/enriched/tsuge2025_merged_with_cc.json"}


def provenance(sub: str, cohort: str) -> dict:
    rel, desc, src_lic = RELEASE[sub]
    return {
        "prisma_ai_release": rel,
        "prisma_ai_release_note": desc,
        "label_file": f"youkiti/PRISMA-AI-Share@ba62ca8e:{SHARE_FILE[cohort]}",
        "label_source_license": src_lic,
        "label_license": "CC-BY-SA-4.0",
        "label_origin": "two-rater consensus PRISMA 2020 codings from " + ("Suda et al. 2025" if cohort == "suda2025" else "Tsuge et al. 2025"),
    }


def doc_id_for(pai_id: str) -> str:
    return "prisma-" + re.sub(r"[^a-z0-9]+", "-", pai_id.lower()).strip("-")


def _text(el: ET.Element) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_jats(data: bytes) -> tuple[list[tuple[str, str]], str, str]:
    """Return ([(section, paragraph_text)], reference_text, title). Rejects DTD entity declarations."""
    if b"<!ENTITY" in data:
        raise ValueError("entity declarations are not allowed")
    root = ET.fromstring(data)
    article = root if _local(root.tag) == "article" else next(e for e in root.iter() if _local(e.tag) == "article")
    paras: list[tuple[str, str]] = []
    title_el = next((e for e in article.iter() if _local(e.tag) == "article-title"), None)
    title = _text(title_el) if title_el is not None else ""
    if title:
        paras.append(("Title", title))
    front = next((e for e in article if _local(e.tag) == "front"), None)
    if front is not None:
        for ab in front.iter():
            if _local(ab.tag) == "abstract" and not ab.get("abstract-type"):
                for p in ab.iter():
                    if _local(p.tag) in ("p", "title") and _text(p):
                        paras.append(("Abstract", _text(p)))
                break

    def walk(el: ET.Element, section: str) -> None:
        for child in el:
            t = _local(child.tag)
            if t in ("ref-list", "table-wrap-foot", "graphic", "inline-formula", "disp-formula"):
                continue
            if t == "sec":
                st = next((c for c in child if _local(c.tag) == "title"), None)
                name = section or (_text(st) if st is not None else "")
                if st is not None and _text(st):
                    paras.append((name or _text(st), _text(st)))
                walk(child, name)
            elif t in ("p", "caption"):
                txt = _text(child)
                if txt:
                    paras.append((section or "Body", txt))
            elif t == "table":
                continue  # table bodies are not sentence text; captions are kept
            else:
                walk(child, section)

    for part in article:
        t = _local(part.tag)
        if t == "body":
            walk(part, "")
        elif t == "back":
            for child in part:
                ct = _local(child.tag)
                if ct == "ref-list":
                    continue
                title_c = next((c for c in child if _local(c.tag) == "title"), None)
                walk(child, _text(title_c) if title_c is not None else {"ack": "Acknowledgements"}.get(ct, "Back matter"))
    refs = " \n ".join(_text(r) for r in article.iter() if _local(r.tag) == "ref")
    return paras, refs, title


def main() -> None:
    fetch = read_json(CACHE / "fetch_manifest.json")
    texts = fetch["prisma_text"]["records"]
    entries = []
    for name, cohort in (("suda2025_merged_with_cc.json", "suda2025"), ("tsuge2025_merged_with_cc.json", "tsuge2025")):
        for e in read_json(PAI / name):
            e["_cohort"] = cohort
            entries.append(e)

    judgements: list[dict] = []
    era_rows: dict[str, dict] = {}
    stats = Counter()
    for e in entries:
        m = e["metadata"]
        pai_id = m["ID"]
        did = doc_id_for(pai_id)
        cc = m.get("creative_commons_license") or ""
        doi = (m.get("doi") or "").lower()
        stats["entries"] += 1
        # Judgements are recorded for every CC-licensed entry (the released PRISMA-AI subset).
        if not cc:
            stats["non_cc_skipped"] += 1
            continue
        stats["cc"] += 1
        sub = "prisma2020" if "PRISMA2020" in pai_id else ("others" if "others" in pai_id else "suda")
        stats[f"cc_{sub}"] += 1
        prov = provenance(sub, e["_cohort"])
        ev = e.get("prisma_evaluation") or {}
        for item, val in sorted((ev.get("checklist") or {}).items()):
            judgements.append(
                {"doc_id": did, "prisma_ai_id": pai_id, "checklist": "main", "item": f"PRISMA-2020:{item}",
                 "judgement": val, "license": "CC-BY-SA-4.0", "prisma_ai_release": prov["prisma_ai_release"]}
            )
        for item, val in sorted((ev.get("abstract_checklist") or {}).items()):
            judgements.append(
                {"doc_id": did, "prisma_ai_id": pai_id, "checklist": "abstract", "item": f"PRISMA-2020-A:{item}",
                 "judgement": val, "license": "CC-BY-SA-4.0", "prisma_ai_release": prov["prisma_ai_release"]}
            )
        rec = texts.get(doi) or {}
        epmc = rec.get("epmc") or {}
        row = {
            "doc_id": did,
            "prisma_ai_id": pai_id,
            "cohort": e["_cohort"],
            "subset": sub,
            "doi": doi,
            "pmcid": rec.get("pmcid"),
            "article_license": cc,
            "epmc_license": epmc.get("license"),
            "first_publication_date": epmc.get("firstPublicationDate"),
            "pub_year": int(epmc["pubYear"]) if epmc.get("pubYear") else None,
            "usage_of_prisma_2009_field": m.get("Usage of PRISMA 2009"),
            "has_fulltext": bool(rec.get("xml_path")),
            **prov,
        }
        if rec.get("xml_path"):
            data = (CACHE / rec["xml_path"]).read_bytes()
            paras, refs, title = parse_jats(data)
            body = " ".join(t for _, t in paras)
            row.update(
                cites_2020=bool(RE_2020_REF.search(refs)),
                cites_2009=bool(RE_2009_REF.search(refs)),
                mentions_2020=bool(RE_2020_TXT.search(body)),
                mentions_2009=bool(RE_2009_TXT.search(body)),
            )
            sents = []
            n = 0
            for section, para in paras:
                for s in split_sentences(para):
                    sents.append({"sid": f"s{n:04d}", "section": section, "text": s})
                    n += 1
            doc = {
                "doc_id": did,
                "pair_id": PAIR_PRISMA,
                "doc_type": "systematic_review",
                "title": title[:300],
                "source": {
                    "dataset": "PRISMA-AI",
                    "prisma_ai_id": pai_id,
                    "cohort": e["_cohort"],
                    "pmcid": rec.get("pmcid"),
                    "doi": doi,
                    "license": cc or None,  # as recorded by PRISMA-AI
                    "fulltext_source": "Europe PMC fullTextXML",
                    "fulltext_sha256": rec.get("sha256"),
                    **prov,
                    "epmc_license": epmc.get("license"),
                    # both licence sources must allow redistribution of modified text (BY or BY-SA only)
                    "redistributable_text": cc in ("cc-by", "cc-by-sa")
                    and (epmc.get("license") or "").lower() in ("cc by", "cc by-sa"),
                },
                "sentences": sents,
            }
            stats["fulltext"] += 1
        else:
            doc = None
        # era classification
        s2020 = row.get("cites_2020") or row.get("mentions_2020")
        s2009 = row.get("cites_2009") or row.get("mentions_2009")
        pre2021 = bool(row["first_publication_date"] and row["first_publication_date"] < "2021-01-01") or (
            row["pub_year"] is not None and row["pub_year"] < 2021
        )
        if not row["has_fulltext"]:
            era, basis = ("2009", "published before 2021 (no full text)") if pre2021 else ("unclear", "no full text")
        elif s2020:
            era, basis = "2020", "cites or mentions PRISMA 2020"
        elif s2009:
            era, basis = "2009", "cites or mentions PRISMA 2009 and not PRISMA 2020"
        elif pre2021:
            era, basis = "2009", "cites neither; first published before 2021"
        elif row["usage_of_prisma_2009_field"] == "Yes":
            era, basis = "2009", "cites neither; PRISMA-AI 'Usage of PRISMA 2009' = Yes"
        else:
            era, basis = "unclear", "cites neither; published 2021 or later"
        row["era"], row["era_basis"] = era, basis
        era_rows[did] = row
        if doc is not None:
            doc["source"]["prisma_era"] = era
            doc["source"]["prisma_era_basis"] = basis
            write_json(DOCS / f"{did}.json", doc)

    write_jsonl(CORPUS / "prisma_ai_judgements.jsonl", judgements)
    era_counts = Counter((r["era"], r["has_fulltext"]) for r in era_rows.values())
    summary = {
        "entries_total": stats["entries"],
        "cc_entries": stats["cc"],
        "cc_by_subset": {k[3:]: v for k, v in stats.items() if k.startswith("cc_")},
        "with_fulltext": stats["fulltext"],
        "era_counts": {f"{era}|fulltext={ft}": n for (era, ft), n in sorted(era_counts.items())},
        "tier_p_eligible": sorted(d for d, r in era_rows.items() if r["era"] == "2009" and r["has_fulltext"]),
    }
    summary["tier_p_eligible_count"] = len(summary["tier_p_eligible"])
    write_json(CORPUS / "prisma_era.json", {"summary": summary, "reviews": era_rows})
    print({k: v for k, v in summary.items() if k != "tier_p_eligible"})


if __name__ == "__main__":
    main()

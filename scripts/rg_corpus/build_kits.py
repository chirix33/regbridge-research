"""Annotator hand-out kits for the SPIRIT & CONSORT human judgements (one zip per pseudonym).

  python scripts/rg_corpus/build_kits.py   -> data/rg-corpus/annotation/kits/A1.zip ... A4.zip (git-ignored)

Each kit holds:
  README.html                  one-page instructions: pseudonym, work order, time, how to return, no discussion
  rubric.html                  docs/annotation/guideline.md rendered as a self-contained page (wording unchanged)
  NN_<doc_id>/<doc_id>.html    the paper laid out readably, sentence IDs in the margin, link to PubMed Central
  NN_<doc_id>/<A#>__<doc_id>.xlsx   the EXISTING packet, byte-for-byte, same filename (import_packets.py reads it)
Order: the annotator's shared (double-labelled) documents first, then the solo ones, each group in the order of
assignment.json. Nothing here contains system output, results, rating material or the demo link.
Kits contain article text (some CC BY-NC): direct hand-out only, never publish.
"""

from __future__ import annotations

import html
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ANNOT, CORPUS, DOCS, ROOT, read_json, sha256_file  # noqa: E402

KITS = ANNOT / "kits"
PACKETS = ANNOT / "packets"
GUIDELINE = ROOT / "docs" / "annotation" / "guideline.md"
MIN_PER_DOC = 22

CSS = """
:root{color-scheme:light}
body{font-family:Georgia,'Times New Roman',serif;color:#1a1a1a;background:#fff;line-height:1.6;margin:0}
main{max-width:46rem;margin:0 auto;padding:2rem 1.25rem 4rem}
h1{font-size:2rem;line-height:1.3;margin:0 0 .5rem}
h2{font-size:1.3rem;margin:2rem 0 .6rem;border-bottom:1px solid #d0d0d0;padding-bottom:.2rem}
h3{font-size:1.1rem;margin:1.5rem 0 .5rem}
h4{font-size:1rem;margin:1.2rem 0 .4rem;font-style:italic}
p{margin:0 0 1rem}
a{color:#0b4f9c}
a:focus,summary:focus{outline:3px solid #f2b705;outline-offset:2px}
code{font-family:Consolas,Menlo,monospace;font-size:.9em;background:#f1f1f1;padding:0 .2em;border-radius:3px}
table{border-collapse:collapse;width:100%;margin:0 0 1.2rem;font-size:.95rem}
th,td{border:1px solid #c8c8c8;padding:.4rem .5rem;text-align:left;vertical-align:top}
th{background:#f0f0f0}
blockquote{margin:0 0 1rem;padding:.3rem 1rem;border-left:4px solid #9a9a9a;background:#f7f7f7}
.meta{font-family:system-ui,Segoe UI,Arial,sans-serif;font-size:.92rem;color:#3d3d3d;margin:0 0 1.5rem}
.meta span{display:inline-block;margin-right:1rem}
.s{position:relative}
.sid{font-family:Consolas,Menlo,monospace;font-size:.72rem;color:#5f5f5f;vertical-align:super;margin:0 .15em 0 .1em;
 user-select:all}
.hid{font-family:Consolas,Menlo,monospace;font-size:.72rem;color:#5f5f5f;font-weight:normal;margin-left:.4rem}
.note{font-family:system-ui,Segoe UI,Arial,sans-serif;font-size:.9rem;background:#eef4fb;border:1px solid #c5d7ee;
 padding:.6rem .8rem;border-radius:4px;margin:0 0 1.5rem}
ol li,ul li{margin:.2rem 0}
@media print{.note{display:none}}
"""


def page(title: str, body: str) -> str:
    return (f"<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            f"<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>{html.escape(title)}</title><style>{CSS}</style></head>"
            f"<body><main>{body}</main></body></html>\n")


# ---------- minimal Markdown renderer (enough for guideline.md; wording is not changed) ----------

def inline(t: str) -> str:
    t = html.escape(t, quote=False)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![*\w])\*([^*]+)\*(?![*\w])", r"<em>\1</em>", t)
    return t


def md_to_html(md: str) -> str:
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            i += 1
            continue
        m = re.match(r"(#{1,4})\s+(.*)", ln)
        if m:
            lvl = len(m.group(1))
            out.append(f"<h{lvl}>{inline(m.group(2))}</h{lvl}>")
            i += 1
            continue
        if ln.strip() == "---":
            out.append("<hr>")
            i += 1
            continue
        if ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            head, body = rows[0], [r for r in rows[1:] if not all(re.fullmatch(r":?-+:?", c) for c in r)]
            out.append("<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body)
                       + "</tbody></table>")
            continue
        if ln.startswith(">"):
            paras, cur = [], []
            while i < len(lines) and lines[i].startswith(">"):
                t = lines[i][1:].strip()
                if t:
                    cur.append(t)
                elif cur:
                    paras.append(" ".join(cur))
                    cur = []
                i += 1
            if cur:
                paras.append(" ".join(cur))
            out.append("<blockquote>" + "".join(f"<p>{inline(p)}</p>" for p in paras) + "</blockquote>")
            continue
        lm = re.match(r"(\s*)(-|\d+\.)\s+(.*)", ln)
        if lm:
            ordered = lm.group(2) != "-"
            items: list[str] = []
            while i < len(lines):
                m2 = re.match(r"(-|\d+\.)\s+(.*)", lines[i])
                if m2 and (m2.group(1) != "-") == ordered:
                    items.append(m2.group(2))
                elif lines[i].startswith("  ") and lines[i].strip() and items:
                    items[-1] += " " + lines[i].strip()
                else:
                    break
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>")
            continue
        para = []
        while i < len(lines) and lines[i].strip() and not re.match(r"(#{1,4}\s|\||>|-\s|\d+\.\s|---$)", lines[i]):
            para.append(lines[i].strip())
            i += 1
        out.append(f"<p>{inline(' '.join(para))}</p>")
    return "\n".join(out)


# ---------- readable paper page ----------

ANNOT_NOTE = ("Small grey numbers are sentence IDs (<code>sid</code>). Copy them into the "
              "EVIDENCE column of the Excel packet. Use your browser's Find (Ctrl+F) to search. Pre-highlighted "
              "sentences are marked only in the Excel Sentences sheet.")


def _is_label(s: dict) -> bool:
    """PRISMA-AI sentences carry no header flag: a short line without final punctuation is a sub-heading."""
    t = s["text"].strip()
    return len(t.split()) <= 8 and not t.endswith((".", "?", "!", ";", ")")) and not t[:1].islower()


def doc_page(doc: dict, note: str = ANNOT_NOTE) -> str:
    src = doc["source"]
    pmcid = src.get("pmcid") or ""
    dtype = {"protocol": "Trial protocol (judge against SPIRIT 2025)",
             "results_report": "Trial results report (judge against CONSORT 2025)",
             "systematic_review": "Systematic review (written for PRISMA 2009; judged against PRISMA 2020)"}.get(doc["doc_type"], doc["doc_type"])
    sents = doc["sentences"]
    title_s = sents[0] if sents and (sents[0].get("section_path") or [sents[0].get("section")]) == ["Title"] else None
    parts = [f"<h1>{html.escape(title_s['text'] if title_s else doc.get('title', doc['doc_id']))}"
             + (f"<span class=\"hid\">{title_s['sid']}</span>" if title_s else "") + "</h1>",
             "<p class=\"meta\">"
             f"<span><strong>Document:</strong> <code>{doc['doc_id']}</code></span>"
             f"<span><strong>Type:</strong> {html.escape(dtype)}</span>"
             + (f"<span><strong>Original:</strong> <a href=\"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/\">"
                f"PubMed Central {pmcid}</a></span>" if pmcid else "") + "</p>",
             f"<p class=\"note\">{note}</p>"]
    para: list[str] = []
    prev = None

    def flush() -> None:
        if para:
            parts.append("<p>" + " ".join(para) + "</p>")
            para.clear()

    flat = not any("is_header" in s for s in sents)  # PRISMA-AI layout: section per sentence, no offsets
    for s in sents:
        if flat and s is not title_s:
            if s.get("section") != (prev or {}).get("section"):
                flush()
                head = s["text"].strip() == s.get("section")
                parts.append(f"<h2>{html.escape(s.get('section') or '')}"
                             + (f"<span class=\"hid\">{s['sid']}</span>" if head else "") + "</h2>")
                prev = s
                if head:
                    continue
            if _is_label(s):
                flush()
                parts.append(f"<h3>{html.escape(s['text'])}<span class=\"hid\">{s['sid']}</span></h3>")
                prev = s
                continue
            para.append(f"<span class=\"s\" id=\"{s['sid']}\"><span class=\"sid\">{s['sid']}</span>"
                        f"{html.escape(s['text'])}</span>")
            prev = s
            continue
        if s is title_s:
            prev = s
            continue
        if s.get("is_header"):
            flush()
            lvl = min(1 + len(s.get("section_path") or [s.get("section", "")]), 4)
            parts.append(f"<h{lvl}>{html.escape(s['text'])}<span class=\"hid\">{s['sid']}</span></h{lvl}>")
            prev = s
            continue
        if prev is not None and not prev.get("is_header") and s.get("start", 0) - prev.get("end", 0) > 1:
            flush()
        para.append(f"<span class=\"s\" id=\"{s['sid']}\"><span class=\"sid\">{s['sid']}</span>"
                    f"{html.escape(s['text'])}</span>")
        prev = s
    flush()
    return page(f"{doc['doc_id']}: {doc.get('title', '')[:80]}", "\n".join(parts))


def readme_page(annot: str, order: list[tuple[str, bool]]) -> str:
    n = len(order)
    total_h = round(n * MIN_PER_DOC / 60, 1)
    rows = "".join(
        f"<tr><td>{k:02d}</td><td><code>{d}</code></td><td>{'Trial protocol' if '-prot-' in d else 'Results report'}"
        f"</td><td>{'shared' if dbl else 'solo'}</td><td><code>{annot}__{d}.xlsx</code></td></tr>"
        for k, (d, dbl) in enumerate(order, 1))
    body = f"""
<h1>Annotator kit {annot}</h1>
<p class="meta"><span><strong>Your annotator ID:</strong> <code>{annot}</code></span>
<span><strong>Documents:</strong> {n}</span><span><strong>Time:</strong> about {MIN_PER_DOC} minutes per document,
about {total_h} hours in total</span></p>
<h2>What to do</h2>
<ol>
<li>Read <code>rubric.html</code> first (about 10 minutes). It is the annotation guideline with two worked examples.</li>
<li>Work through the folders <strong>in the numbered order below</strong>. The first ones are <strong>shared</strong>
documents that another annotator also labels; finish all shared documents before the solo ones.</li>
<li>In each folder, open the paper (<code>.html</code>) to read it comfortably, and fill in the Excel file
(<code>.xlsx</code>): <em>Items</em> sheet, the four columns EVIDENCE, ADEQUACY, CONFIDENCE and NOTE. Your ID <code>{annot}</code> is already in cell E1.</li>
<li>Save the Excel file under the same name. Do not rename it, and do not add, delete or reorder rows.</li>
</ol>
<h2>Work order</h2>
<table><thead><tr><th>#</th><th>Document</th><th>Type</th><th>Shared / solo</th><th>Excel file to fill</th></tr></thead>
<tbody>{rows}</tbody></table>
<h2>Returning your work</h2>
<p>Send back the {n} filled Excel files exactly as named above (for example <code>{annot}__{order[0][0]}.xlsx</code>),
unrenamed, to the person who gave you this kit. You do not need to return the HTML pages.</p>
<h2>Please do not</h2>
<ul>
<li>discuss specific papers or items with the other annotators until everyone's labels are in;</li>
<li>share, post or upload this kit; some articles are licensed for non-commercial use only;</li>
<li>put your name in the files: use only <code>{annot}</code>.</li>
</ul>
"""
    return page(f"Annotator kit {annot}", body)


def main() -> None:
    assign = read_json(ANNOT / "assignment.json")
    splits = read_json(CORPUS / "splits.json")
    double = set(splits["tier_h_double"])
    KITS.mkdir(parents=True, exist_ok=True)
    (KITS / ".gitignore").write_text("# annotator hand-out kits contain article text: never commit\n*\n!.gitignore\n",
                                     encoding="utf-8", newline="\n")
    rubric = page("Annotation guideline: SPIRIT & CONSORT human judgements",
                  md_to_html(GUIDELINE.read_text(encoding="utf-8")))
    for annot in assign["annotators"]:
        docs = assign["per_annotator"][annot]
        order = [(d, True) for d in docs if d in double] + [(d, False) for d in docs if d not in double]
        zpath = KITS / f"{annot}.zip"
        with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("README.html", readme_page(annot, order))
            z.writestr("rubric.html", rubric)
            for k, (d, _) in enumerate(order, 1):
                folder = f"{k:02d}_{d}"
                z.writestr(f"{folder}/{d}.html", doc_page(read_json(DOCS / f"{d}.json")))
                xl = PACKETS / annot / f"{annot}__{d}.xlsx"
                z.write(xl, f"{folder}/{xl.name}")
        # also leave unpacked sample pages for checking
        print(f"{zpath.relative_to(ROOT).as_posix()}  {zpath.stat().st_size / 1024:.0f} KiB  sha256={sha256_file(zpath)[:12]}")
        for k, (d, dbl) in enumerate(order, 1):
            print(f"   {k:02d}_{d}/  {d}.html  {annot}__{d}.xlsx  ({'shared' if dbl else 'solo'})")


if __name__ == "__main__":
    main()

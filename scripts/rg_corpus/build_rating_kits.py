"""Hand-out kits for the blinded output rating (one zip per rater).

  python scripts/rg_corpus/build_rating_packet.py ... --pair prisma-2009-2020   (writes rating/rating_A#.xlsx first)
  python scripts/rg_corpus/build_rating_kits.py [--deadline "14:30 US Central, Thursday 10 December"]
      -> data/rg-corpus/annotation/rating/kits/A1.zip ... A4.zip (git-ignored)

Each kit holds README.html (one page), rubric.html (one page), the rater's rating_A#.xlsx byte-for-byte, and a
readable page for every review that appears in the rater's rows (reviews/<doc_id>.html). rating_key.json and
blinding_log.json name the systems and are never put in a kit; nothing in a kit names a system, model or run.
Kits contain article text: direct hand-out only, never publish.
"""

from __future__ import annotations

import argparse
import html
import sys
import zipfile
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_kits import doc_page, page  # noqa: E402
from common import ANNOT, DOCS, ROOT, read_json, sha256_file  # noqa: E402

RATING = ANNOT / "rating"
KITS = RATING / "kits"
RATERS = ["A1", "A2", "A3", "A4"]
NEVER = {"rating_key.json", "blinding_log.json"}

# paper Table 1 (paper/naacl2027/sections/task.tex), worded for raters
DECISIONS = [
    ("Reuse as is", "The item is unchanged in substance and the old text is adequate."),
    ("Reuse in new location", "The text is adequate but belongs under a new item number or a new item."),
    ("Reuse after repair", "The text is adequate but names the old version, item numbers or diagrams."),
    ("Restructure", "The item was split or merged, so the old text must be divided or combined."),
    ("Add required content", "The item is new or asks for more, and the old text does not supply it."),
    ("Do not reuse", "An official change removes or contradicts the content."),
    ("Human review", "The evidence is missing, conflicting or too uncertain."),
]

RUBRIC = """
<h1>Rating rubric</h1>
<p>Each row of your Excel file is one automated answer to this question: <em>this systematic review was written for
PRISMA 2009; can its text be reused for the PRISMA 2020 item shown, and what must change?</em> Read the item text,
the decision, the cited sentences, the rationale and the repair, check the review page where needed, then answer the
four questions. Judge each row on its own.</p>
<h2>The seven decisions</h2>
<table><thead><tr><th>Decision</th><th>Applies when</th></tr></thead><tbody>{dec}</tbody></table>
<h2>The four questions</h2>
<table><thead><tr><th>Question</th><th>Answers</th></tr></thead><tbody>
<tr><td><strong>Q1 Decision correct?</strong> Is the decision the right one for this item and this review?</td>
<td><strong>yes</strong>: you would give the same decision.<br><strong>no</strong>: another decision fits clearly better.
<br><strong>unsure</strong>: you cannot tell from the review and the item, even after checking.</td></tr>
<tr><td><strong>Q2 Evidence sufficient?</strong> Do the cited sentences support the decision?</td>
<td><strong>yes</strong>: they are the right sentences and enough of them.<br><strong>partial</strong>: relevant, but
key sentences are missing or some cited ones are off-topic.<br><strong>no</strong>: they do not support the decision,
or nothing is cited where something should be.</td></tr>
<tr><td><strong>Q3 Repair useful?</strong> Would the repair help an author bring the text up to PRISMA 2020?</td>
<td><strong>yes</strong>: specific and correct enough to act on.<br><strong>no</strong>: wrong, vague or
unhelpful.<br><strong>n.a.</strong>: no repair is needed (the text can be reused as it is) and none is suggested.</td></tr>
<tr><td><strong>Q4 Abstention warranted?</strong> Only for rows whose decision is <em>Human review</em> or whose last
column says human review or abstained: was it right to hand this item to a person?</td>
<td><strong>yes</strong>: the evidence really is missing, conflicting or too uncertain.<br><strong>no</strong>: a
confident decision was possible.<br><strong>n.a.</strong>: the row does not hand the item to a person.</td></tr>
</tbody></table>
<h2>Terms you may see in the explanations</h2>
<ul>
<li><strong>Legacy text:</strong> the text written for the old checklist.</li>
<li><strong>Hard basis:</strong> an official, confirmed statement about how an item changed. Without one, the system sends the item to a person.</li>
<li><strong>Model check:</strong> an automated reading of whether the text meets the new item.</li>
</ul>
<p>Use the <strong>comment</strong> column for anything that explains a <em>no</em> or <em>unsure</em> (one short
sentence is enough). Sentence IDs (s0001 and so on) match the grey numbers on the review pages.</p>
"""


def readme(rater: str, n_rows: int, docs: list[str], deadline: str) -> str:
    items = "".join(f"<li><code>reviews/{d}.html</code></li>" for d in docs)
    return page(f"Rating kit {rater}", f"""
<h1>Rating kit {rater}</h1>
<p class="meta"><span><strong>Your rater ID:</strong> <code>{rater}</code></span>
<span><strong>Outputs to rate:</strong> {n_rows}</span><span><strong>Time:</strong> about 45 to 60 minutes</span></p>
<h2>What to do</h2>
<ol>
<li>Read <code>rubric.html</code> (about 5 minutes).</li>
<li>Open <code>rating_{rater}.xlsx</code>. Your ID is already in cell B1. Rate the rows <strong>in the order they are
listed</strong>, answering Q1 to Q4 from the drop-downs, and add a comment where useful.</li>
<li>Judge each output on its own. The outputs come from different automated systems; which system produced which
row is deliberately not shown, and rows from the same review are mixed on purpose.</li>
<li>To check whether content is really in a review, open its page in <code>reviews/</code>: the grey numbers are
the sentence IDs the outputs cite, and each page links to the original article.</li>
</ol>
<h2>Returning your work</h2>
<p>Save the Excel file under the same name (<code>rating_{rater}.xlsx</code>), without renaming it or changing the
rows, and send it back to the person who gave you this kit by <strong>{html.escape(deadline)}</strong>.</p>
<h2>Please do not</h2>
<ul>
<li>discuss ratings with the other raters until all files are returned;</li>
<li>share, post or upload this kit; some articles have licence restrictions;</li>
<li>put your name in the file: use only <code>{rater}</code>.</li>
</ul>
<h2>Reviews in this kit ({len(docs)})</h2>
<ul>{items}</ul>
""")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--deadline", default="14:30 US Central time, Thursday 10 December 2026")
    args = ap.parse_args()
    KITS.mkdir(parents=True, exist_ok=True)
    (KITS / ".gitignore").write_text("# rating kits contain article text: never commit\n*\n!.gitignore\n",
                                     encoding="utf-8", newline="\n")
    dec = "".join(f"<tr><td><strong>{a}</strong></td><td>{b}</td></tr>" for a, b in DECISIONS)
    rubric = page("Rating rubric", RUBRIC.replace("{dec}", dec))
    note = ("Small grey numbers are sentence IDs (<code>sid</code>); the outputs you rate cite them. "
            "Use your browser's Find (Ctrl+F) to jump to one.")
    for rater in RATERS:
        xl = RATING / f"rating_{rater}.xlsx"
        ws = load_workbook(xl, read_only=True)["Rate"]
        rows = [r for r in ws.iter_rows(min_row=4, values_only=True) if r and r[0]]
        docs = list(dict.fromkeys(r[1] for r in rows))
        zpath = KITS / f"{rater}.zip"
        with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("README.html", readme(rater, len(rows), docs, args.deadline))
            z.writestr("rubric.html", rubric)
            z.write(xl, xl.name)
            for d in docs:
                z.writestr(f"reviews/{d}.html", doc_page(read_json(DOCS / f"{d}.json"), note=note))
            assert not NEVER & {Path(n).name for n in z.namelist()}
        print(f"{zpath.relative_to(ROOT).as_posix()}  {zpath.stat().st_size / 1024:.0f} KiB  rows={len(rows)}  "
              f"reviews={len(docs)}  sha256={sha256_file(zpath)[:12]}")


if __name__ == "__main__":
    main()

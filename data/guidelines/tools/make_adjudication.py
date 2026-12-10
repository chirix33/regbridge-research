"""Write data/guidelines/ADJUDICATION.md from the current YAML files.

    python -I data/guidelines/tools/make_adjudication.py [--force]

Refuses to overwrite an existing ADJUDICATION.md (the user ticks boxes in it) unless --force is given.
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PAIRS = ["spirit-2013-2025", "consort-2010-2025", "prisma-2009-2020"]

DECISIONS = [
    ("D1", "spirit-2013-2025", "Auditing vs trial monitoring",
     "`SPIRIT-2013:23 -> SPIRIT-2025:29` (xw-spirit-0052). The S2 table puts them in one row; Box 1 says item 29 is *added* "
     "and 'replaces prior item on auditing', and lists auditing as *deleted*. Encoded: advisory `REVISED`. "
     "Choose: (a) keep advisory REVISED; (b) promote to hard REVISED (table wins); (c) re-encode as REMOVED(23) + ADDED(29) (Box 1 wins; tell W1)."),
    ("D2", "spirit-2013-2025", "Access to data (2013 item 29)",
     "The S2 table places 2013 item 29 beside 2025 item 6 (data sharing), with 31c also feeding item 6; Box 1 says access to data was "
     "merged with data management (2025 item 26). Encoded: two advisory `MERGED_INTO` edges in `conflict_group: spirit-access-to-data` "
     "(xw-spirit-0011 -> 6, xw-spirit-0045 -> 26). Choose one, reject the other, or keep both advisory."),
    ("D3", "spirit-2013-2025", "Footnote on 2013 item 20a",
     "S2 footnote *: 20a is 'partly in item 6 and partly in item 27a'. The table rows and Box 1 (item 5 'previously covered under item on "
     "statistical methods') say items 5 and 27a. Encoded hard per the table: 20a -> 5 and 20a -> 27a (xw-spirit-0009, xw-spirit-0046). "
     "Confirm the footnote is the error."),
    ("D4", "prisma-2009-2020", "Methods synthesis split (2009 item 14)",
     "Box 2: the Methods 'Synthesis of results' item was split into six sub-items (13a-13f). Supplement 7: 13e/13f replace 2009 item 16 "
     "(supplement 8: 'See item #13e and 13f' beside item 16). Encoded hard: 14 -> 13a-13d, 16 -> 13e-13f. Decide whether to also add "
     "advisory 14 -> 13e/13f (2009 item 14 mentions I2 consistency)."),
    ("D5", "prisma-2009-2020", "Results synthesis split (2009 item 21)",
     "Same pattern: Box 2 says four sub-items (20a-20d); supplement 7 says 20c/20d replace 2009 item 23. Encoded hard: 21 -> 20a-20b, 23 -> 20c-20d."),
    ("D6", "prisma-2009-2020", "Added sub-items vs splits (10a, 16b, 24c)",
     "Box 2 calls 10a, 16b and 24c *added* sub-items; supplement 7 describes items 11, 17 and 5 as *split*. Encoded per Box 2: "
     "11 -> 10b REVISED + 10a ADDED; 17 -> 16a REVISED + 16b ADDED; 5 -> 24a/24b SPLIT_INTO + 24c ADDED. Confirm."),
    ("D7", "prisma-2009-2020", "Discussion items 24-26 -> 23a-23d",
     "Supplement 7: 'converted the three Discussion section items ... to four sub-items and rearranged the content' with no item-level "
     "mapping. Encoded advisory author readings (xw-prisma-0033..0037): 24 -> 23a; 25 -> 23b, 23c; 26 -> 23a, 23d. "
     "Note supplement 8's page layout puts 26 beside 23d, but 26's wording is verbatim 23a."),
    ("D8", "prisma-2009-2020", "Topic-name pairings",
     "One-to-one PRISMA edges such as 6 -> 5 (eligibility), 7 -> 6, 10 -> 9, 12 -> 11, 18 -> 17, 19 -> 18, 20 -> 19 rest on supplement 8's "
     "side-by-side layout plus supplement 7's 'Topic in PRISMA 2009: Yes' and matching topic names. Encoded hard/direct. Downgrade any you "
     "consider interpretive."),
    ("D9", "prisma-2009-2020", "Licence of the J Clin Epidemiol supplements",
     "No CC licence verified for Page et al. 2021 (Elsevier). The PDF is git-ignored; edges cite it by locator with short quotes only. "
     "Decide whether that is acceptable for the public repo, or whether PRISMA edges must rest on Box 2 of the CC BY statement alone "
     "(that would leave most one-to-one PRISMA edges as advisory)."),
    ("D10", "all", "REVISED granularity",
     "Every one-to-one row whose wording differs is `REVISED` (73 edges). Only those with `listed_in_change_summary: true` are named in the "
     "statement's change box; the rest are mostly wording alignment. W3 may treat unlisted REVISED as near-renumbered. Confirm that use, "
     "or ask W1 for an explicit `revision_scope` field."),
]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    out = ROOT / "ADJUDICATION.md"
    if out.exists() and "--force" not in sys.argv:
        print(f"{out} exists; use --force to overwrite (this discards ticks)")
        return 1
    L = [
        "# Crosswalk adjudication checklist (Sun 7 Dec 2026)",
        "",
        "For the user only. Coding agents and models must not tick boxes or promote review status.",
        "",
        "**How to work.** Two passes, one line per edge.",
        "",
        "- **Pass 1 - source fidelity (P1).** Open the source named by the locator (files are in `data/guidelines/snapshots/`; see",
        "  `ledger.md`). Confirm the row or sentence exists and pairs exactly these item numbers, and that the quote is faithful.",
        "  For SPIRIT and CONSORT the locator names the comparison-table row by its 2025 topic.",
        "- **Pass 2 - encoding (P2).** Confirm `change_type` and `hard`/`advisory`. Settle the decisions in section 0 first.",
        "- **Record** each decision in `adjudication_log.yaml` (`source_verified`, `author_adjudicated_for_demo`, or `rejected`), then run",
        "  `python -I data/guidelines/tools/build_guidelines.py` and `python -I data/guidelines/validate.py`.",
        "",
        "Rule recap: `hard` only for an exact official row or explicit official statement (`direct_standard_encoding`); anything",
        "interpreted is `advisory` (`author_interpretation`). `expert_validated` stays false.",
        "",
        "## 0. Decisions needed before pass 2",
        "",
    ]
    for did, pair, title, text in DECISIONS:
        L.append(f"- [ ] **{did} ({pair}) {title}.** {text}")
    L += ["", "## 1. Sources (pass 1)", ""]
    seen = set()
    for pair in PAIRS:
        for s in yaml.safe_load((ROOT / pair / "sources.yaml").read_text(encoding="utf-8"))["sources"]:
            if s["id"] in seen:
                continue
            seen.add(s["id"])
            L.append(f"- [ ] `{s['id']}`: URL, licence ({s['license'].split(' (')[0]}), version, digest `{s['sha256'][:12]}...` -> `{s['local_path']}`")
    L += ["- [ ] Spot-check item text: SPIRIT 2013 16c and 20a were reconstructed from split rows (`text_note`); CONSORT 2010 / PRISMA citation markers like '[21]' were stripped.", ""]
    for k, pair in enumerate(PAIRS, 2):
        xw = yaml.safe_load((ROOT / pair / "crosswalk.yaml").read_text(encoding="utf-8"))
        L += [f"## {k}. {pair} edges ({len(xw['edges'])})", "",
              "Format: P1 / P2 boxes, edge id, old -> new, change type, mode, locator.", ""]
        for e in xw["edges"]:
            flag = " **[advisory]**" if e["enforcement_mode"] != "hard" else ""
            cg = f" (conflict group `{e['conflict_group']}`)" if e.get("conflict_group") else ""
            L.append(f"- [ ] P1 [ ] P2 `{e['id']}` {e['old_item'] or 'null'} -> {e['new_item'] or 'null'} | {e['change_type']} | "
                     f"{e['enforcement_mode']}{flag}{cg} | {e['evidence']['locator']}")
        L.append("")
    k = len(PAIRS) + 2
    L += [f"## {k}. Stale-reference patterns", ""]
    for pair in PAIRS:
        for p in yaml.safe_load((ROOT / pair / "stale_patterns.yaml").read_text(encoding="utf-8"))["patterns"]:
            L.append(f"- [ ] P1 [ ] P2 `{p['id']}` ({pair}) | {p['enforcement_mode']} | {p['evidence']['locator']}")
    L.append("")
    out.write_text("\n".join(L), encoding="utf-8", newline="\n")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

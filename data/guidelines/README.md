# data/guidelines: standards and crosswalks (W1)

Versioned checklist items and official old-to-new crosswalks for the three reporting-guideline pairs, built from
pinned CC BY sources. Contract: `docs/pivot/06-interface-contracts.md` §1. Source ledger: [ledger.md](ledger.md).
Adjudication checklist for the user: [ADJUDICATION.md](ADJUDICATION.md).

```
data/guidelines/
  <pair_id>/sources.yaml  items_old.yaml  items_new.yaml  crosswalk.yaml  stale_patterns.yaml
  scctm_label_map.yaml        SPIRIT-CONSORT-TM label -> SPIRIT 2013 / CONSORT 2010 item
  adjudication_log.yaml       user decisions (user-only); applied by the builder
  snapshots/                  pinned source files (SHA-256 in sources.yaml and ledger.md)
  snapshots/restricted/       non-redistributable files, git-ignored
  tools/build_guidelines.py   regenerates every YAML and ledger.md from the snapshots
  tools/make_adjudication.py  writes ADJUDICATION.md (refuses to overwrite without --force)
  validate.py                 integrity, governance and digest checks
```

Commands (from the repository root; no network needed):

```
python -I data/guidelines/tools/build_guidelines.py
python -I data/guidelines/validate.py
```

The YAML files are generated. Change the builder or `adjudication_log.yaml`, then re-run; do not hand-edit.

## Fields beyond the contract

All extra fields are optional for consumers; contract fields are unchanged.

| File | Field | Meaning |
|---|---|---|
| items | `topic` | Checklist topic label (e.g. "Sequence generation"); `section` is the checklist section |
| items_old | `aliases` | SPIRIT-CONSORT-TM label strings that map to this item, verbatim from the corpus's `mapping.csv` |
| items_new (PRISMA) | `aliases` | PRISMA-AI canonical item key (the bare item number, e.g. `"10a"`) |
| items | `text_note` | Present when item text had to be reconstructed (SPIRIT 2013 16c and 20a) |
| crosswalk | `supporting_evidence` | Further `{source_id, locator, quote}` entries (change-box line, table footnote) |
| crosswalk | `listed_in_change_summary` | `true` if the new item (or removed old item) is named in the statement's own change box (SPIRIT/CONSORT Box 1, PRISMA Box 2) |
| crosswalk | `conflict_group` | Shared by alternative edges when official sources disagree. Always advisory |
| crosswalk, patterns | `review_event` | Added by the builder from `adjudication_log.yaml` once the user decides |
| stale_patterns | `flags` | `IGNORECASE` or empty; regexes are Python `re` syntax |
| stale_patterns | `repair`, `verification_basis`, `supporting_evidence` | Repair text; basis of the rule; extra evidence |
| sources | `citation`, `role`, `redistributable` | Bibliographic citation; what the source is used for; `false` = kept out of git |

## Notes for consumers

- **Cardinality.** An old item has either one edge (`UNCHANGED`, `RENUMBERED`, `REVISED`, `MERGED_INTO`, `REMOVED`) or
  several `SPLIT_INTO` edges. The only exceptions are advisory edges sharing a `conflict_group`
  (SPIRIT 2013 item 29). An `ADDED` new item has no other incoming edge. `validate.py` enforces this.
- **Hard vs advisory.** Only `hard` edges come from an exact official row or statement. Tier M projection (W2) and hard
  rules (W3) should use hard edges only; advisory edges should route to semantic analysis or human review.
- **REVISED is broad.** Any one-to-one row whose wording differs is `REVISED` (73 edges in total). Those with
  `listed_in_change_summary: true` (17) are the substantive revisions the statements name. The rest are mostly
  wording alignment and can be treated as low-risk revisions.
- **Corpus coverage gaps (W2).** SPIRIT 2013 items 2b, 3, 5c, 6a, 6b and CONSORT 2010 items 2a, 13b, 20, 22 have no
  SPIRIT-CONSORT-TM label. Labels `1c_Title_Framework` and `1d_Title_Centers` map to neither checklist. Several
  labels map to items under another checklist's numbering in ways worth knowing, e.g. `10b_Center_interventionist_inclusion`
  maps to CONSORT 2010 4b, yet its content now belongs to the **ADDED** CONSORT 2025 item 12b. So an ADDED item can
  still have relevant legacy sentences.
- **Stale patterns.** Only `*-version-name` and `*-old-statement-doi` are hard (backed by each new statement's explicit
  supersession sentence). The `*-version-name` regex skips mentions followed in the same sentence by "extension",
  because the official extensions are still versioned against the old statements.

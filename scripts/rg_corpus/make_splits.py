"""Create data/rg-corpus/splits.json (fixed seed) and the Tier H annotator assignment plan.

SPIRIT-CONSORT-TM: splitting is by protocol/results PAIR so a pair is never split across dev and held-out.
- dev:      10 pairs (10 protocols + 10 results): pairs 1-3 (used by W3 for development) + 7 random with SEED
- heldout:  remaining 90 pairs
- tier_h:   16 held-out pairs -> 16 protocols + 16 results, stratified by pair length tercile
- tier_h_double: 12 of the 32 (6 protocols + 6 results), spread over the strata
PRISMA-AI: only Tier-P-eligible reviews (2009-era, full text) enter dev/heldout; ~10 go to dev (or a third, if
fewer than 30 are eligible). Other ingested reviews are listed under "prisma_excluded".

Re-running is deterministic. Refuses to overwrite an existing splits.json with different content unless --force
(splits freeze once Tier H packets go out).
"""

from __future__ import annotations

import argparse
import json
import sys
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ANNOT, CORPUS, DOCS, SEED, now_utc, read_json, rng, sha256_bytes, write_json  # noqa: E402

N_DEV_PAIRS = 10
# Pairs W3 used for live pipeline/prompt development (message of 2026-12-06); they must not be held out.
FORCED_DEV_PAIRS = [1, 2, 3]
N_TIER_H_PAIRS = 16
N_DOUBLE_PER_TYPE = 6
# User decision 2026-12-06 (via coordinator): Tier H shrinks from 32 to 24 documents (12 protocols + 12 results),
# keeping all 12 double-labelled documents; 6 single protocols + 6 single results are kept from the 32.
N_SINGLE_PER_TYPE = 6
SPLIT_CHANGES = [
    {"date": "2026-12-06", "change": "initial splits; tier_h = 32 (16 prot + 16 res), tier_h_double = 12",
     "content_sha256": "73c239417aaf29d051dcfb118fc459c8d9f418e7df882a2ad6a26c82bac4b2f0"},
    {"date": "2026-12-06", "change": "tier_h shrunk 32 -> 24 (12 prot + 12 res) per user decision; all 12 "
     "tier_h_double kept; dev/heldout/tier_p unchanged; assignment rebalanced to 9 documents per annotator"},
]
ANNOTATORS = ["A1", "A2", "A3", "A4"]


def prot(i: int) -> str:
    return f"scctm-prot-{i:04d}"


def res(i: int) -> str:
    return f"scctm-res-{i:04d}"


def doc_len(doc_id: str) -> int:
    return len(read_json(DOCS / f"{doc_id}.json")["sentences"])


def build() -> tuple[dict, dict]:
    pairs = sorted(int(p.stem.split("-")[-1]) for p in DOCS.glob("scctm-prot-*.json"))
    r = rng("splits")
    rest = [p for p in pairs if p not in FORCED_DEV_PAIRS]
    r.shuffle(rest)
    n_random = N_DEV_PAIRS - len(FORCED_DEV_PAIRS)
    dev_pairs = sorted(FORCED_DEV_PAIRS + rest[:n_random])
    held_pairs = sorted(rest[n_random:])

    # Tier H: stratify held-out pairs by total sentence count tercile; sample proportionally.
    lengths = {i: doc_len(prot(i)) + doc_len(res(i)) for i in held_pairs}
    ordered = sorted(held_pairs, key=lambda i: (lengths[i], i))
    k = len(ordered)
    strata = [ordered[: k // 3], ordered[k // 3 : 2 * k // 3], ordered[2 * k // 3 :]]
    quota = [5, 5, 6]  # 16 pairs
    rh = rng("tier_h")
    tier_h_pairs: list[int] = []
    for s, q in zip(strata, quota, strict=True):
        tier_h_pairs += rh.sample(s, q)
    tier_h_pairs.sort()
    # Doubles: 6 protocols from 6 pairs and 6 results from 6 *other* pairs, 2 per stratum each.
    rd = rng("tier_h_double")
    strat_of = {i: si for si, s in enumerate(strata) for i in s}
    by_stratum = [[i for i in tier_h_pairs if strat_of[i] == si] for si in range(3)]
    double_prot, double_res = [], []
    for s in by_stratum:
        pick = rd.sample(s, 4)
        double_prot += pick[:2]
        double_res += pick[2:]
    tier_h_32 = sorted([prot(i) for i in tier_h_pairs] + [res(i) for i in tier_h_pairs])
    tier_h_double = sorted([prot(i) for i in double_prot] + [res(i) for i in double_res])
    # Shrink (user decision 2026-12-06): keep the doubles + 6 single protocols + 6 single results.
    rs = rng("tier_h_shrink")
    singles_p = sorted(d for d in tier_h_32 if "-prot-" in d and d not in tier_h_double)
    singles_r = sorted(d for d in tier_h_32 if "-res-" in d and d not in tier_h_double)
    tier_h = sorted(tier_h_double + rs.sample(singles_p, N_SINGLE_PER_TYPE) + rs.sample(singles_r, N_SINGLE_PER_TYPE))

    # PRISMA
    era = read_json(CORPUS / "prisma_era.json")
    eligible = sorted(era["summary"]["tier_p_eligible"])
    ingested = sorted(p.stem for p in DOCS.glob("prisma-*.json"))
    rp = rng("prisma")
    el = eligible[:]
    rp.shuffle(el)
    n_dev_p = 10 if len(el) >= 30 else max(1, len(el) // 3)
    prisma_dev, prisma_held = sorted(el[:n_dev_p]), sorted(el[n_dev_p:])

    splits = {
        "dev": sorted([prot(i) for i in dev_pairs] + [res(i) for i in dev_pairs]) + prisma_dev,
        "heldout": sorted([prot(i) for i in held_pairs] + [res(i) for i in held_pairs]) + prisma_held,
        "tier_h": tier_h,
        "tier_h_double": tier_h_double,
        "tier_p": eligible,
        "prisma_excluded": sorted(set(ingested) - set(eligible)),
        "meta": {
            "seed": SEED,
            "unit": "SPIRIT-CONSORT-TM protocol/results pair (never split across dev/heldout)",
            "dev_pairs": dev_pairs,
            "forced_dev_pairs": FORCED_DEV_PAIRS,
            "tier_h_pairs": tier_h_pairs,
            "tier_h_strata": "held-out pairs ordered by protocol+results sentence count, cut into terciles; 5/5/6 "
            "pairs sampled (32 docs); doubles 2 prot + 2 res per stratum; then 6 single prot + 6 single res kept",
            "tier_h_dropped": sorted(set(tier_h_32) - set(tier_h)),
            "changes": SPLIT_CHANGES,
            "tier_p_rule": "PRISMA-AI CC-licensed reviews with full text and era == 2009 (see prisma_era.json)",
            "prisma_dev_rule": "10 of the eligible reviews if >= 30 are eligible, else one third",
            "script": "scripts/rg_corpus/make_splits.py",
        },
    }
    return splits, {"strata": strata, "double_prot": double_prot, "double_res": double_res}


def assignment(splits: dict) -> dict:
    """4 annotators; 12 double docs = 2 per annotator pair (1 protocol + 1 results); 12 single docs = 3 each."""
    double = splits["tier_h_double"]
    d_prot = [d for d in double if "-prot-" in d]
    d_res = [d for d in double if "-res-" in d]
    single = [d for d in splits["tier_h"] if d not in double]
    s_prot = [d for d in single if "-prot-" in d]
    s_res = [d for d in single if "-res-" in d]
    plan: dict[str, list[str]] = {a: [] for a in ANNOTATORS}
    double_map: dict[str, list[str]] = {}
    for (a, b), dp, dr in zip(combinations(ANNOTATORS, 2), d_prot, d_res, strict=True):
        for d in (dp, dr):
            plan[a].append(d)
            plan[b].append(d)
            double_map[d] = [a, b]
    # singles: protocols round-robin from A1, results round-robin from A3, so everyone gets a mix (3 each)
    single_map = {}
    for offset, docs in ((0, s_prot), (2, s_res)):
        for j, d in enumerate(docs):
            a = ANNOTATORS[(j + offset) % len(ANNOTATORS)]
            plan[a].append(d)
            single_map[d] = [a]
    r = rng("assignment-order")
    for a in plan:
        r.shuffle(plan[a])  # randomised work order per annotator
    return {
        "annotators": ANNOTATORS,
        "per_annotator": plan,
        "per_document": {**double_map, **single_map},
        "counts": {a: len(v) for a, v in plan.items()},
        "note": "Annotator IDs are pseudonyms; the user keeps the mapping to people outside the repository.",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    splits, _ = build()
    out = CORPUS / "splits.json"
    body = {k: v for k, v in splits.items()}
    if out.exists() and not args.force:
        old = read_json(out)
        old_cmp = {k: v for k, v in old.items() if k != "meta"}
        new_cmp = {k: v for k, v in body.items() if k != "meta"}
        if old_cmp != new_cmp:
            sys.exit("splits.json exists with different content; pass --force only if packets have not gone out")
    body["meta"]["generated_at"] = (read_json(out)["meta"].get("generated_at") if out.exists() else None) or now_utc()
    digest_src = json.dumps({k: v for k, v in body.items() if k != "meta"}, sort_keys=True).encode()
    body["meta"]["content_sha256"] = sha256_bytes(digest_src)
    if out.exists():
        prev = read_json(out)["meta"].get("content_sha256")
        if prev and prev != body["meta"]["content_sha256"]:
            body["meta"]["previous_content_sha256"] = prev
    write_json(out, body)
    plan = assignment(body)
    write_json(ANNOT / "assignment.json", plan)
    lines = ["# Tier H assignment plan (generated by make_splits.py)", "",
             "Pseudonymous annotators A1-A4; the user keeps the name mapping outside the repository.",
             "Each annotator does 9 documents: 6 shared (double-labelled, for kappa) and 3 single.",
             "Work in the listed order. Packets: `data/rg-corpus/annotation/packets/<A#>/`.", ""]
    for a, docs in plan["per_annotator"].items():
        lines.append(f"## {a}")
        lines += [f"{i}. `{d}`{'  (double)' if d in body['tier_h_double'] else ''}" for i, d in enumerate(docs, 1)]
        lines.append("")
    (ANNOT / "assignment.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    for k in ("dev", "heldout", "tier_h", "tier_h_double", "tier_p", "prisma_excluded"):
        print(f"{k}: {len(body[k])}")
    print("assignment:", plan["counts"])


if __name__ == "__main__":
    main()

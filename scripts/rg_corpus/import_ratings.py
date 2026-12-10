"""Import returned blinded output ratings -> per-system results, rater agreement and a paired per-slot comparison.

  python scripts/rg_corpus/import_ratings.py --returned data/rg-corpus/annotation/rating/returned \
      [--key data/rg-corpus/annotation/rating/rating_key.json] [--out data/rg-corpus/annotation/rating/rating_results.json]

- Reads every rating_A#.xlsx under --returned (any sub-folder layout). Validates: rater ID in B1 matches the file,
  rating_ids are exactly the ones assigned to that rater in the key, answers are drop-down values. Errors are
  listed, never fixed.
- Per system and question: answer counts, share of yes / partial / no (over substantive answers, i.e. excluding
  unsure, n.a. and blanks) and mean score (yes 1, partial 0.5, no 0), with 95% bootstrap intervals that resample
  DOCUMENTS (clusters), seed fixed.
- Agreement per question: Cohen's kappa per rater pair on the decisions both rated, and Krippendorff's alpha
  (nominal) across all raters; unsure / n.a. count as categories, blanks are missing.
- Paired comparison per (document, item) slot: each system's score = mean over its raters; per question the
  number of slots where A > B, A = B, A < B, mean difference with a document-clustered bootstrap interval and an
  exact two-sided sign test.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ANNOT, read_json, rng, sha256_file, write_json  # noqa: E402

RATING = ANNOT / "rating"
QUESTIONS = {"Q1": ["yes", "no", "unsure"], "Q2": ["yes", "partial", "no"], "Q3": ["yes", "no", "n.a."],
             "Q4": ["yes", "no", "n.a."]}
SCORE = {"yes": 1.0, "partial": 0.5, "no": 0.0}
B = 2000


def cohen_kappa(a: list[str], b: list[str]) -> float | None:
    n = len(a)
    if n == 0:
        return None
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return None if pe == 1 else round((po - pe) / (1 - pe), 4)


def kripp_alpha_nominal(units: list[list[str]]) -> float | None:
    """units: per rated decision, the list of non-missing values (units with < 2 values are dropped)."""
    units = [u for u in units if len(u) >= 2]
    coinc: Counter = Counter()
    for u in units:
        m = len(u)
        for i, j in ((i, j) for i in range(m) for j in range(m) if i != j):
            coinc[(u[i], u[j])] += 1 / (m - 1)
    n = sum(coinc.values())
    if n <= 1:
        return None
    nc: Counter = Counter()
    for (c, _), v in coinc.items():
        nc[c] += v
    do = sum(v for (c, k), v in coinc.items() if c != k)
    de = sum(nc[c] * nc[k] for c in nc for k in nc if c != k) / (n - 1)
    return None if de == 0 else round(1 - do / de, 4)


def sign_test(wins: int, losses: int) -> float | None:
    n = wins + losses
    if n == 0:
        return None
    k = min(wins, losses)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return round(min(1.0, 2 * p), 4)


def cluster_boot(by_doc: dict[str, list[float]], salt: str) -> tuple[float | None, list[float] | None]:
    docs = [d for d, v in by_doc.items() if v]
    vals = [x for d in docs for x in by_doc[d]]
    if not vals:
        return None, None
    r = rng(f"rating-boot-{salt}")
    stats = []
    for _ in range(B):
        s = [x for d in (r.choice(docs) for _ in docs) for x in by_doc[d]]
        stats.append(sum(s) / len(s))
    stats.sort()
    return round(sum(vals) / len(vals), 4), [round(stats[int(0.025 * B)], 4), round(stats[int(0.975 * B) - 1], 4)]


def read_returned(path: Path) -> tuple[str, dict[str, dict], str | None]:
    ws = load_workbook(path, data_only=True)["Rate"]
    rater = str(ws["B1"].value or "").strip()
    hdr = [c.value for c in ws[3]]
    qcol = {q: next(i for i, h in enumerate(hdr) if h and str(h).startswith(q)) for q in QUESTIONS}
    ccol = hdr.index("comment")
    out = {}
    for r in ws.iter_rows(min_row=4, values_only=True):
        if not r or not r[0]:
            continue
        out[str(r[0])] = {"answers": {q: (str(r[i]).strip().lower() if r[i] not in (None, "") else None)
                                      for q, i in qcol.items()}, "comment": r[ccol]}
    m = re.search(r"rating_(A\d)", path.name)
    return rater, out, (m.group(1) if m else None)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--returned", type=Path, default=RATING / "returned")
    ap.add_argument("--key", type=Path, default=RATING / "rating_key.json")
    ap.add_argument("--out", type=Path, default=RATING / "rating_results.json")
    args = ap.parse_args()
    keyf = read_json(args.key)
    key, assign = keyf["key"], keyf["rater_assignment"]
    names = keyf.get("names") or {"a": "a", "b": "b"}
    errors: list[str] = []
    ratings: dict[str, dict[str, dict]] = defaultdict(dict)  # rid -> rater -> answers
    files = sorted(f for f in args.returned.rglob("rating_A*.xlsx") if not f.name.startswith("~$"))
    for f in files:
        rater, rows, fname_rater = read_returned(f)
        if rater != fname_rater:
            errors.append(f"{f.name}: rater ID in B1 is {rater!r}, file name says {fname_rater!r}")
        rater = fname_rater or rater
        expected = {rid for rid, pr in assign.items() if rater in pr}
        if set(rows) != expected:
            errors.append(f"{f.name}: rating_ids differ from the assignment "
                          f"(missing {sorted(expected - set(rows))[:5]}, extra {sorted(set(rows) - expected)[:5]})")
        for rid, row in rows.items():
            if rid not in key:
                continue
            for q, v in row["answers"].items():
                if v is None:
                    errors.append(f"{f.name}:{rid}: {q} blank")
                elif v not in QUESTIONS[q]:
                    errors.append(f"{f.name}:{rid}: {q} invalid {v!r}")
            ratings[rid][rater] = {q: (v if v in QUESTIONS[q] else None) for q, v in row["answers"].items()}

    # per system
    per_system = {}
    for sys_name in sorted({k["system"] for k in key.values()}):
        res = {}
        for q, opts in QUESTIONS.items():
            cnt: Counter = Counter()
            by_doc: dict[str, list[float]] = defaultdict(list)
            yes_by_doc: dict[str, list[float]] = defaultdict(list)
            for rid, by_r in ratings.items():
                if key[rid]["system"] != sys_name:
                    continue
                for ans in by_r.values():
                    v = ans[q]
                    cnt[v or "blank"] += 1
                    if v in SCORE:
                        by_doc[key[rid]["doc_id"]].append(SCORE[v])
                        yes_by_doc[key[rid]["doc_id"]].append(1.0 if v == "yes" else 0.0)
            subst = sum(cnt[k] for k in SCORE)
            mean, ci = cluster_boot(by_doc, f"{sys_name}-{q}-score")
            yes, yci = cluster_boot(yes_by_doc, f"{sys_name}-{q}-yes")
            res[q] = {"counts": {o: cnt[o] for o in opts + ["blank"] if cnt[o] or o in opts},
                      "n_substantive": subst,
                      "share": {k: (round(cnt[k] / subst, 4) if subst else None) for k in SCORE if k in opts},
                      "share_yes_ci95_doc_bootstrap": yci, "share_yes": yes,
                      "mean_score": mean, "mean_score_ci95_doc_bootstrap": ci}
        per_system[sys_name] = res

    # agreement
    agreement = {}
    raters = sorted({r for by_r in ratings.values() for r in by_r})
    for q in QUESTIONS:
        pairs = {}
        for ra, rb in combinations(raters, 2):
            xs = [(by_r[ra][q], by_r[rb][q]) for by_r in ratings.values()
                  if ra in by_r and rb in by_r and by_r[ra][q] and by_r[rb][q]]
            if xs:
                pairs[f"{ra}-{rb}"] = {"n": len(xs), "kappa": cohen_kappa([x for x, _ in xs], [y for _, y in xs]),
                                       "raw_agreement": round(sum(x == y for x, y in xs) / len(xs), 4)}
        units = [[a[q] for a in by_r.values() if a[q]] for by_r in ratings.values()]
        agreement[q] = {"krippendorff_alpha_nominal": kripp_alpha_nominal(units), "cohen_kappa_by_pair": pairs,
                        "n_decisions_with_2_ratings": sum(len(u) >= 2 for u in units)}

    # paired per slot
    slot_scores: dict[tuple[str, str], dict[str, dict[str, list[float]]]] = defaultdict(lambda: defaultdict(dict))
    for rid, by_r in ratings.items():
        k = key[rid]
        for q in QUESTIONS:
            vals = [SCORE[a[q]] for a in by_r.values() if a[q] in SCORE]
            slot_scores[(k["doc_id"], k["item"])][k["system"]][q] = vals
    a_name, b_name = names["a"], names["b"]
    paired = {}
    for q in QUESTIONS:
        w = t = loss = 0
        diffs_by_doc: dict[str, list[float]] = defaultdict(list)
        for (doc, _), by_sys in slot_scores.items():
            va, vb = by_sys.get(a_name, {}).get(q), by_sys.get(b_name, {}).get(q)
            if not va or not vb:
                continue
            d = sum(va) / len(va) - sum(vb) / len(vb)
            diffs_by_doc[doc].append(d)
            w, t, loss = w + (d > 0), t + (d == 0), loss + (d < 0)
        mean, ci = cluster_boot(diffs_by_doc, f"paired-{q}")
        paired[q] = {"n_slots": w + t + loss, f"{a_name}_better": w, "tie": t, f"{b_name}_better": loss,
                     "mean_difference_a_minus_b": mean, "ci95_doc_bootstrap": ci, "sign_test_p": sign_test(w, loss)}

    report = {
        "returned_files": {f.name: sha256_file(f) for f in files}, "errors": errors,
        "systems": names, "pair": keyf.get("pair"), "n_decisions_rated": len(ratings),
        "n_ratings": sum(len(v) for v in ratings.values()), "bootstrap": {"resamples": B, "cluster": "document"},
        "per_system": per_system, "agreement": agreement, "paired_by_slot": paired,
        "note": "trained graduate raters, blinded to system identity; ratings are judgements, not expert validation",
    }
    write_json(args.out, report)
    print(f"{len(files)} files, {report['n_ratings']} ratings of {len(ratings)} decisions; {len(errors)} errors")
    for q in QUESTIONS:
        line = "  ".join(f"{s}: yes {per_system[s][q]['share_yes']} score {per_system[s][q]['mean_score']}"
                         for s in per_system)
        print(f"{q}  {line}  | alpha {agreement[q]['krippendorff_alpha_nominal']}  | paired {paired[q]}")
    for e in errors[:15]:
        print("  ", e)
    print(f"-> {args.out}")


if __name__ == "__main__":
    main()

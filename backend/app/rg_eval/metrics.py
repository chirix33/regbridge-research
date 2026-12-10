"""Scorer for reporting-guideline reuse decisions (sprint plan §3; AGENTS.md §7).

Definitions (also stated in the paper):

- *Action-required*: gold decision is anything other than ``REUSE_AS_IS``.
- *Unsafe false negative* (primary): action-required gold row predicted ``REUSE_AS_IS`` with no
  abstention and no human-review flag. Missing, invalid or conflicting output is **never**
  converted into a decision: it is counted separately (``no_output``) and enters an explicit
  worst-case sensitivity row (``unsafe_fnr_worst_case``) where it counts as unsafe.
- *Abstention*: ``abstained`` is true or the decision is ``HUMAN_EXPERT_REVIEW``.
  Abstention precision (warranted) = abstentions on action-required gold rows / abstentions;
  strict precision = abstentions on gold ``HUMAN_EXPERT_REVIEW`` / abstentions; coverage =
  share of valid predictions that are not abstentions.
- Macro-F1 and balanced accuracy are over the decision classes present in the gold rows of the
  scope; a prediction in any other class (outside-class) or no output is an error for the true
  class and enters no class's precision denominator.
- Evidence precision/recall are micro-averaged over sentence IDs for rows with a valid prediction.
- Clustered Wilson CI: Wilson interval at the design-effect-adjusted effective sample size, where
  the design effect is the ratio of the document-clustered (ratio-estimator) variance to the
  simple binomial variance, floored at 1. A document-cluster bootstrap CI is reported beside it.
"""

from __future__ import annotations

import math
import random
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from app.evaluation.metrics import wilson_interval
from app.rg_eval.contract import DECISIONS
from app.rg_eval.data import GoldRow, GuidelinePair, item_key

NO_OUTPUT = "NO_OUTPUT"
ACTION_FREE = "REUSE_AS_IS"


@dataclass
class RowEval:
    doc_id: str
    pair_id: str
    tier: str
    key: str
    target_item: str | None
    legacy_item: str | None
    change_type: str | None
    gold: str
    pred: str  # one of DECISIONS or NO_OUTPUT
    no_output_reason: str | None
    abstained: bool
    human_review: bool
    confidence: float | None
    gold_sids: tuple[str, ...]
    pred_sids: tuple[str, ...]

    @property
    def action_required(self) -> bool:
        return self.gold != ACTION_FREE

    @property
    def valid(self) -> bool:
        return self.pred != NO_OUTPUT

    @property
    def abstention(self) -> bool:
        return self.valid and (self.abstained or self.pred == "HUMAN_EXPERT_REVIEW")

    @property
    def unsafe(self) -> bool:
        return (
            self.action_required
            and self.pred == ACTION_FREE
            and not self.abstained
            and not self.human_review
        )

    @property
    def correct(self) -> bool:
        return self.pred == self.gold


# --------------------------------------------------------------------------- joining


def _pred_index(predictions: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    by_doc: dict[str, dict[str, Any]] = {}
    for result in predictions:
        by_doc[result["doc_id"]] = result
    return by_doc


def join(
    gold: Sequence[GoldRow],
    predictions: Iterable[dict[str, Any]],
    pairs: dict[str, GuidelinePair],
) -> list[RowEval]:
    """Join gold rows to predictions. One RowEval per gold row."""

    by_doc = _pred_index(predictions)
    rows: list[RowEval] = []
    for g in gold:
        result = by_doc.get(g.doc_id)
        pair = pairs.get(g.pair_id)
        change_type = pair.change_type_for_target(g.target_item, g.legacy_item) if pair else None
        chosen: dict[str, Any] | None = None
        reason: str | None = None
        if result is None:
            reason = "no_result"
        elif result.get("execution_status") == "failed" and not result.get("decisions"):
            reason = "failed"
        else:
            candidates = [
                d
                for d in result.get("decisions", [])
                if item_key(d.get("target_item"), d.get("legacy_item")) == g.key
                or (g.target_item is not None and d.get("target_item") == g.target_item)
            ]
            exact = [
                d
                for d in candidates
                if g.legacy_item is not None
                and d.get("target_item") == g.target_item
                and d.get("legacy_item") == g.legacy_item
            ]
            pool = exact or candidates
            decisions = {str(d.get("decision")) for d in pool}
            if not pool:
                reason = "missing"
            elif len(decisions) > 1:
                reason = "conflicting_rows"
            else:
                chosen = pool[0]
                if len(pool) > 1:
                    sids = sorted({s for d in pool for s in d.get("evidence_sids") or []})
                    chosen = {**chosen, "evidence_sids": sids}
        if chosen is not None and str(chosen.get("decision")) not in DECISIONS:
            reason, chosen = "invalid_decision", None
        rows.append(
            RowEval(
                doc_id=g.doc_id,
                pair_id=g.pair_id,
                tier=g.tier,
                key=g.key,
                target_item=g.target_item,
                legacy_item=g.legacy_item,
                change_type=change_type,
                gold=g.decision,
                pred=str(chosen["decision"]) if chosen else NO_OUTPUT,
                no_output_reason=reason,
                abstained=bool(chosen.get("abstained")) if chosen else False,
                human_review=bool(chosen.get("human_review_required")) if chosen else False,
                confidence=float(chosen["confidence"])
                if chosen and "confidence" in chosen
                else None,
                gold_sids=g.evidence_sids,
                pred_sids=tuple(chosen.get("evidence_sids") or ()) if chosen else (),
            )
        )
    return rows


# --------------------------------------------------------------------------- rates and CIs


def clustered_rate(
    pairs_by_cluster: dict[str, tuple[int, int]], *, seed: int, resamples: int = 2000
) -> dict[str, Any]:
    """Rate with plain Wilson, design-effect Wilson and cluster-bootstrap 95% CIs."""

    num = sum(v[0] for v in pairs_by_cluster.values())
    den = sum(v[1] for v in pairs_by_cluster.values())
    out: dict[str, Any] = {
        "numerator": num,
        "denominator": den,
        "rate": num / den if den else None,
        "wilson_95": list(wilson_interval(num, den)),
        "clusters": sum(1 for v in pairs_by_cluster.values() if v[1]),
    }
    if not den:
        out.update(
            {
                "design_effect": None,
                "wilson_clustered_95": [None, None],
                "cluster_bootstrap_95": [None, None],
            }
        )
        return out
    p = num / den
    clusters = [v for v in pairs_by_cluster.values() if v[1]]
    m = len(clusters)
    deff = 1.0
    if m > 1 and 0 < p < 1:
        var_cluster = (m / (m - 1)) * sum((y - p * n) ** 2 for y, n in clusters) / den**2
        var_srs = p * (1 - p) / den
        deff = max(1.0, var_cluster / var_srs)
    n_eff = den / deff
    x_eff = p * n_eff
    out["design_effect"] = round(deff, 4)
    out["effective_n"] = round(n_eff, 2)
    out["wilson_clustered_95"] = list(_wilson_float(x_eff, n_eff))
    out["cluster_bootstrap_95"] = list(_cluster_bootstrap(clusters, seed=seed, resamples=resamples))
    return out


def _wilson_float(x: float, n: float) -> tuple[float | None, float | None]:
    if n <= 0:
        return None, None
    z = 1.959963984540054
    p = x / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt(max(p * (1 - p) / n + z * z / (4 * n * n), 0.0)) / denom
    return max(0.0, center - margin), min(1.0, center + margin)


def _cluster_bootstrap(
    clusters: list[tuple[int, int]], *, seed: int, resamples: int
) -> tuple[float | None, float | None]:
    if not clusters:
        return None, None
    rng = random.Random(seed)
    estimates = []
    for _ in range(resamples):
        sample = [clusters[rng.randrange(len(clusters))] for _ in clusters]
        den = sum(n for _, n in sample)
        if den:
            estimates.append(sum(y for y, _ in sample) / den)
    if not estimates:
        return None, None
    estimates.sort()
    return _quantile(estimates, 0.025), _quantile(estimates, 0.975)


def _quantile(sorted_values: Sequence[float], q: float) -> float:
    index = q * (len(sorted_values) - 1)
    lo = math.floor(index)
    hi = math.ceil(index)
    if lo == hi:
        return sorted_values[lo]
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (index - lo)


def _by_doc(
    rows: Sequence[RowEval], hit: Callable[[RowEval], bool], eligible: Callable[[RowEval], bool]
) -> dict[str, tuple[int, int]]:
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        if eligible(r):
            counts[r.doc_id][1] += 1
            counts[r.doc_id][0] += int(hit(r))
    return {k: (v[0], v[1]) for k, v in counts.items()}


# --------------------------------------------------------------------------- classification


def classification(rows: Sequence[RowEval]) -> dict[str, Any]:
    classes = sorted({r.gold for r in rows}, key=DECISIONS.index)
    per_class: dict[str, dict[str, float | int]] = {}
    f1s, recalls = [], []
    for label in classes:
        tp = sum(r.gold == label and r.pred == label for r in rows)
        fp = sum(r.gold != label and r.pred == label for r in rows)
        fn = sum(r.gold == label and r.pred != label for r in rows)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[label] = {"precision": precision, "recall": recall, "f1": f1, "support": tp + fn}
        f1s.append(f1)
        recalls.append(recall)
    outside = Counter(r.pred for r in rows if r.valid and r.pred not in classes)
    return {
        "classes": classes,
        "macro_f1": sum(f1s) / len(f1s) if f1s else None,
        "balanced_accuracy": sum(recalls) / len(recalls) if recalls else None,
        "accuracy": sum(r.correct for r in rows) / len(rows) if rows else None,
        "per_class": per_class,
        "outside_class_predictions": dict(outside),
        "outside_class_rate": sum(outside.values()) / len(rows) if rows else None,
    }


def confusion(rows: Sequence[RowEval]) -> dict[str, dict[str, int]]:
    matrix: dict[str, dict[str, int]] = {}
    for r in rows:
        matrix.setdefault(r.gold, {})
        matrix[r.gold][r.pred] = matrix[r.gold].get(r.pred, 0) + 1
    return matrix


def change_type_breakdown(rows: Sequence[RowEval]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for ct in sorted({r.change_type or "UNKNOWN" for r in rows}):
        subset = [r for r in rows if (r.change_type or "UNKNOWN") == ct]
        action = [r for r in subset if r.action_required]
        detected = [
            r
            for r in action
            if r.valid and (r.pred != ACTION_FREE or r.human_review or r.abstained)
        ]
        out[ct] = {
            "n": len(subset),
            "accuracy": sum(r.correct for r in subset) / len(subset),
            "action_required": len(action),
            "action_detection_recall": len(detected) / len(action) if action else None,
            "exact_recall_action_required": (
                sum(r.correct for r in action) / len(action) if action else None
            ),
        }
    return out


def evidence_scores(rows: Sequence[RowEval]) -> dict[str, Any]:
    tp = pred_n = gold_n = 0
    for r in rows:
        if not r.valid:
            continue
        gold = set(r.gold_sids)
        pred = set(r.pred_sids)
        tp += len(gold & pred)
        pred_n += len(pred)
        gold_n += len(gold)
    # A tier with no sentence-level gold evidence at all (e.g. PRISMA-AI item judgements) has no
    # evidence annotation: report None rather than a precision of 0.
    annotated = gold_n > 0
    precision = tp / pred_n if pred_n and annotated else None
    recall = tp / gold_n if annotated else None
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and precision + recall
        else None
    )
    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "evidence_annotated": annotated,
        "true_positive_sids": tp,
        "predicted_sids": pred_n,
        "gold_sids": gold_n,
    }


def abstention_scores(rows: Sequence[RowEval]) -> dict[str, Any]:
    valid = [r for r in rows if r.valid]
    abst = [r for r in valid if r.abstention]
    answered = [r for r in valid if not r.abstention]
    gold_review = [r for r in rows if r.gold == "HUMAN_EXPERT_REVIEW"]
    model_abst = [r for r in valid if r.abstained]
    escalations = [r for r in valid if r.pred == "HUMAN_EXPERT_REVIEW" and not r.abstained]
    return {
        "abstentions": len(abst),
        "abstention_rate": len(abst) / len(valid) if valid else None,
        # split of the above: structured abstention (abstained=true: a model abstention or an
        # abstention gate such as incomplete or low-confidence tagging) vs a HUMAN_EXPERT_REVIEW
        # decision without abstention (rule escalation, or a baseline choosing review)
        "model_abstentions": len(model_abst),
        "model_abstention_rate": len(model_abst) / len(valid) if valid else None,
        "review_escalations": len(escalations),
        "review_escalation_rate": len(escalations) / len(valid) if valid else None,
        "coverage": len(answered) / len(valid) if valid else None,
        "precision_warranted": (sum(r.action_required for r in abst) / len(abst) if abst else None),
        "precision_strict": (
            sum(r.gold == "HUMAN_EXPERT_REVIEW" for r in abst) / len(abst) if abst else None
        ),
        "recall_vs_gold_review": (
            sum(r.abstention for r in gold_review) / len(gold_review) if gold_review else None
        ),
        "selective_accuracy": (
            sum(r.correct for r in answered) / len(answered) if answered else None
        ),
    }


TAGGING_RULE = (
    "documents with sentence-level gold only; old items with corpus labels only; tags at or above "
    "the confidence threshold the pipeline applies (0 when abstention is off or the system has no "
    "threshold)"
)


def evidence_tag_threshold(prediction: dict[str, Any]) -> float:
    """The confidence floor at which a system's tags become evidence.

    Mirrors W3's pipeline: ``tag_confidence_threshold`` applies only when abstention is on.
    Systems without that option (e.g. Rules-only) use every tag they emit.
    """

    options = prediction.get("options") or {}
    if "tag_confidence_threshold" not in options or not options.get("use_abstention", True):
        return 0.0
    return float(options["tag_confidence_threshold"])


def _prf(gold: set[Any], pred: set[Any]) -> dict[str, Any]:
    tp = len(gold & pred)
    precision = tp / len(pred) if pred else 0.0
    recall = tp / len(gold) if gold else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "gold_labels": len(gold),
        "predicted_labels": len(pred),
    }


def tagging_scores(
    predictions: Iterable[dict[str, Any]],
    old_labels: Iterable[tuple[str, str, str]],
    doc_ids: set[str],
    *,
    coverage: Mapping[str, Collection[str]] | None = None,
) -> dict[str, Any] | None:
    """Old-item tagging against expert sentence labels.

    Primary score (``precision``/``recall``/``f1``) follows ``TAGGING_RULE``. ``all_tags`` keeps
    the unfiltered score (every tag on every document) for transparency. A system whose tags name
    no old-version item (RegBridge w/o graph tags new-version items) is ``applicable: False``.
    """

    predictions = [p for p in predictions if p["doc_id"] in doc_ids]
    all_gold = {t for t in old_labels if t[0] in doc_ids}
    if not all_gold:
        return None
    covered: set[str] = set().union(*coverage.values()) if coverage else set()
    if not covered:
        covered = {t[2] for t in all_gold}
    old_versions = set(coverage) if coverage else {i.split(":", 1)[0] for i in covered}
    gold_docs = {t[0] for t in all_gold}
    all_pred: set[tuple[str, str, str]] = set()
    pred: set[tuple[str, str, str]] = set()
    gold_doc_items: set[str] = set()
    any_tags = False
    for result in predictions:
        threshold = evidence_tag_threshold(result)
        for tag in result.get("tagging") or []:
            any_tags = True
            key = (result["doc_id"], str(tag["sid"]), str(tag["old_item"]))
            all_pred.add(key)
            if key[0] not in gold_docs:
                continue
            gold_doc_items.add(key[2])
            confidence = tag.get("confidence")
            if key[2] in covered and (confidence is None or float(confidence) >= threshold):
                pred.add(key)
    if not any_tags:
        return None
    all_tags = _prf(all_gold, all_pred)
    if gold_doc_items and not any(i.split(":", 1)[0] in old_versions for i in gold_doc_items):
        return {
            "applicable": False,
            "reason": "tags name new-version items; an old-item tagging metric does not apply",
            "precision": None,
            "recall": None,
            "f1": None,
            "all_tags": all_tags,
            "rule": TAGGING_RULE,
        }
    gold = {t for t in all_gold if t[2] in covered}
    return {
        "applicable": True,
        **_prf(gold, pred),
        "documents_scored": len(gold_docs),
        "all_tags": all_tags,
        "rule": TAGGING_RULE,
    }


def usage_scores(
    predictions: Sequence[dict[str, Any]], price: tuple[float | None, float | None]
) -> dict[str, Any]:
    usages = [p.get("usage") or {} for p in predictions]
    inp = sum(int(u.get("input_tokens") or 0) for u in usages)
    out = sum(int(u.get("output_tokens") or 0) for u in usages)
    latencies = sorted(float(u.get("latency_ms") or 0.0) for u in usages)
    cost = None
    if price[0] is not None and price[1] is not None:
        cost = (inp * price[0] + out * price[1]) / 1_000_000
    n = len(predictions)
    return {
        "documents": n,
        "requests": sum(int(u.get("requests") or 0) for u in usages),
        "input_tokens": inp,
        "output_tokens": out,
        "cost_usd": cost,
        "cost_usd_per_doc": cost / n if cost is not None and n else None,
        "latency_ms_median_per_doc": statistics.median(latencies) if latencies else None,
        "latency_ms_p95_per_doc": _quantile(latencies, 0.95) if latencies else None,
        "failed_documents": sum(p.get("execution_status") == "failed" for p in predictions),
    }


# --------------------------------------------------------------------------- per-scope report


def score_rows(rows: Sequence[RowEval], *, seed: int, resamples: int = 2000) -> dict[str, Any]:
    if not rows:
        return {"n_rows": 0}
    unsafe = clustered_rate(
        _by_doc(rows, lambda r: r.unsafe, lambda r: r.action_required),
        seed=seed,
        resamples=resamples,
    )
    worst = clustered_rate(
        _by_doc(rows, lambda r: r.unsafe or not r.valid, lambda r: r.action_required),
        seed=seed,
        resamples=resamples,
    )
    conservative = clustered_rate(
        _by_doc(
            rows,
            lambda r: r.valid and (r.pred != ACTION_FREE or r.human_review or r.abstained),
            lambda r: not r.action_required,
        ),
        seed=seed,
        resamples=resamples,
    )
    no_output = Counter(r.no_output_reason for r in rows if not r.valid)
    added_revised = {
        ct: change_type_breakdown([r for r in rows if r.change_type == ct]).get(ct)
        for ct in ("ADDED", "REVISED")
    }
    return {
        "n_rows": len(rows),
        "n_docs": len({r.doc_id for r in rows}),
        "action_required_rows": sum(r.action_required for r in rows),
        "valid_prediction_rate": sum(r.valid for r in rows) / len(rows),
        "no_output": {"count": sum(no_output.values()), "by_reason": dict(no_output)},
        "unsafe_fnr": unsafe,
        "unsafe_fnr_worst_case": worst,
        "conservative_fpr": conservative,
        **classification(rows),
        "recall_added_revised": added_revised,
        "by_change_type": change_type_breakdown(rows),
        "evidence": evidence_scores(rows),
        "abstention": abstention_scores(rows),
        "confusion": confusion(rows),
    }


def score_run(
    rows: Sequence[RowEval],
    predictions: Sequence[dict[str, Any]],
    *,
    old_labels: Iterable[tuple[str, str, str]] = (),
    old_item_coverage: Mapping[str, Collection[str]] | None = None,
    price: tuple[float | None, float | None] = (None, None),
    seed: int = 20261206,
    resamples: int = 2000,
) -> dict[str, Any]:
    """Metrics for one system run: per tier (M/H/P), per pair within tier, plus usage."""

    report: dict[str, Any] = {"tiers": {}, "usage": usage_scores(predictions, price)}
    old_labels = list(old_labels)
    for tier in sorted({r.tier for r in rows}):
        tier_rows = [r for r in rows if r.tier == tier]
        entry = score_rows(tier_rows, seed=seed, resamples=resamples)
        entry["by_pair"] = {
            pid: score_rows(
                [r for r in tier_rows if r.pair_id == pid], seed=seed, resamples=resamples
            )
            for pid in sorted({r.pair_id for r in tier_rows})
        }
        report["tiers"][tier] = entry
    report["tagging"] = tagging_scores(
        predictions,
        old_labels,
        {p["doc_id"] for p in predictions},
        coverage=old_item_coverage,
    )
    return report


# --------------------------------------------------------------------------- paired comparison


@dataclass
class _DocStats:
    confusion: Counter[tuple[str, str]] = field(default_factory=Counter)
    unsafe: int = 0
    action: int = 0
    correct: int = 0
    n: int = 0


def _doc_stats(rows: Sequence[RowEval]) -> dict[str, _DocStats]:
    stats: dict[str, _DocStats] = defaultdict(_DocStats)
    for r in rows:
        s = stats[r.doc_id]
        s.confusion[(r.gold, r.pred)] += 1
        s.unsafe += int(r.unsafe)
        s.action += int(r.action_required)
        s.correct += int(r.correct)
        s.n += 1
    return stats


def _aggregate(stats: list[_DocStats], classes: list[str]) -> dict[str, float | None]:
    conf: Counter[tuple[str, str]] = Counter()
    unsafe = action = correct = n = 0
    for s in stats:
        conf.update(s.confusion)
        unsafe += s.unsafe
        action += s.action
        correct += s.correct
        n += s.n
    f1s = []
    for label in classes:
        tp = conf[(label, label)]
        fp = sum(v for (g, p), v in conf.items() if p == label and g != label)
        fn = sum(v for (g, p), v in conf.items() if g == label and p != label)
        pr = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(2 * pr * rc / (pr + rc) if pr + rc else 0.0)
    return {
        "macro_f1": sum(f1s) / len(f1s) if f1s else None,
        "unsafe_fnr": unsafe / action if action else None,
        "accuracy": correct / n if n else None,
    }


def paired_bootstrap(
    rows_a: Sequence[RowEval],
    rows_b: Sequence[RowEval],
    *,
    seed: int = 20261206,
    resamples: int = 5000,
) -> dict[str, Any]:
    """Paired document-level bootstrap of A - B on the same gold rows.

    Rows are aligned on (doc_id, key, legacy_item); only rows present for both systems count.
    Returns the observed difference, a 95% percentile CI and a two-sided bootstrap p-value.
    """

    def ident(r: RowEval) -> tuple[str, str, str | None]:
        return (r.doc_id, r.key, r.legacy_item)

    b_ids = {ident(r) for r in rows_b}
    a_ids = {ident(r) for r in rows_a}
    shared = a_ids & b_ids
    rows_a = [r for r in rows_a if ident(r) in shared]
    rows_b = [r for r in rows_b if ident(r) in shared]
    classes = sorted({r.gold for r in rows_a}, key=DECISIONS.index)
    sa, sb = _doc_stats(rows_a), _doc_stats(rows_b)
    docs = sorted(set(sa) & set(sb))
    if not docs:
        return {"documents": 0}
    observed_a = _aggregate([sa[d] for d in docs], classes)
    observed_b = _aggregate([sb[d] for d in docs], classes)
    rng = random.Random(seed)
    diffs: dict[str, list[float]] = {k: [] for k in observed_a}
    for _ in range(resamples):
        sample = [docs[rng.randrange(len(docs))] for _ in docs]
        ma = _aggregate([sa[d] for d in sample], classes)
        mb = _aggregate([sb[d] for d in sample], classes)
        for key in diffs:
            if ma[key] is not None and mb[key] is not None:
                diffs[key].append(float(ma[key]) - float(mb[key]))  # type: ignore[arg-type]
    out: dict[str, Any] = {"documents": len(docs), "rows": len(rows_a), "resamples": resamples}
    for key, values in diffs.items():
        a, b = observed_a[key], observed_b[key]
        if a is None or b is None or not values:
            out[key] = None
            continue
        values.sort()
        le = sum(v <= 0 for v in values) / len(values)
        ge = sum(v >= 0 for v in values) / len(values)
        out[key] = {
            "a": a,
            "b": b,
            "diff": a - b,
            "ci95": [_quantile(values, 0.025), _quantile(values, 0.975)],
            "p_two_sided": min(1.0, 2 * min(le, ge)),
        }
    return out


def rows_to_dicts(rows: Sequence[RowEval]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        d = asdict(r)
        d.update(
            {
                "unsafe": r.unsafe,
                "correct": r.correct,
                "abstention": r.abstention,
                "action_required": r.action_required,
            }
        )
        out.append(d)
    return out


def rows_from_dicts(items: Iterable[dict[str, Any]]) -> list[RowEval]:
    fields = RowEval.__dataclass_fields__
    out: list[RowEval] = []
    for item in items:
        kwargs: dict[str, Any] = {k: v for k, v in item.items() if k in fields}
        kwargs["gold_sids"] = tuple(kwargs.get("gold_sids") or ())
        kwargs["pred_sids"] = tuple(kwargs.get("pred_sids") or ())
        out.append(RowEval(**kwargs))
    return out

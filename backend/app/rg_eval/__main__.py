"""CLI: ``python -m app.rg_eval <command>`` (run from ``backend/``).

Commands: run, showcase, pilot, pilot-summary, score, report, failures, blinded, freeze,
check-freeze, systems.
See backend/app/rg_eval/README.md for the full workflow.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from app.rg_eval.data import RESULTS_DIR


def _extra(pairs: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for item in pairs:
        key, _, value = item.partition("=")
        try:
            out[key] = json.loads(value)
        except json.JSONDecodeError:
            out[key] = value
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.rg_eval")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run systems on a split and score them")
    run.add_argument("--system", action="append", required=True)
    run.add_argument("--model", default=None, help="model profile: frontier, open, fixture, ...")
    run.add_argument("--split", default="dev")
    run.add_argument("--pair", action="append", default=None)
    run.add_argument("--doc", action="append", default=None)
    run.add_argument("--max-docs", type=int, default=None)
    run.add_argument(
        "--subset-size", type=int, default=None, help="seeded subset stratified across pairs"
    )
    run.add_argument("--subset-seed", type=int, default=None, help="default: --seed")
    run.add_argument(
        "--declared-subset",
        default=None,
        help="pre-declared held-out subset (headline, itemwise, tier-m-only); reportable",
    )
    run.add_argument("--run-id", default=None)
    run.add_argument("--seed", type=int, default=20261206)
    run.add_argument("--alignment-mode", default="mapping", choices=["mapping", "typed", "none"])
    run.add_argument("--retrieval-backend", default="local", choices=["local", "hashing"])
    run.add_argument("--approved-budget-usd", type=float, default=None)
    run.add_argument("--doc-concurrency", type=int, default=2)
    run.add_argument("--resume", action="store_true")
    run.add_argument("--extra", action="append", default=[], help="system option key=value")

    pilot = sub.add_parser("pilot", help="3-document cost pilot with projected dev/held-out cost")
    pilot.add_argument("--system", action="append", required=True)
    pilot.add_argument(
        "--model",
        action="append",
        default=None,
        help="repeat per profile; default: the evaluation profiles (gpt-oss-120b, beam)",
    )
    pilot.add_argument("--docs", type=int, default=3)
    pilot.add_argument("--alignment-mode", default="mapping")
    pilot.add_argument("--retrieval-backend", default="local", choices=["local", "hashing"])

    showcase = sub.add_parser(
        "showcase",
        help="post-freeze stored runs on the CC BY showcase documents for the public demo",
    )
    showcase.add_argument("--model", required=True, help="model profile (fixture for a dry run)")
    showcase.add_argument(
        "--system", action="append", default=None, help="default: regbridge and every baseline"
    )
    showcase.add_argument("--approved-budget-usd", type=float, default=None)
    showcase.add_argument("--retrieval-backend", default="local", choices=["local", "hashing"])
    showcase.add_argument("--resume", action="store_true")

    psum = sub.add_parser("pilot-summary", help="per-system pilot summary with projections")
    psum.add_argument("run_dirs", nargs="+", type=Path)
    psum.add_argument("--out", type=Path, default=None, help="write JSON here as well")

    score = sub.add_parser("score", help="re-score run directories")
    score.add_argument("run_dirs", nargs="+", type=Path)

    report = sub.add_parser("report", help="paper tables and figures from the latest runs")
    report.add_argument("--split", default="dev")
    report.add_argument("--model", default=None)
    report.add_argument("--tag", default=None)
    report.add_argument("--allow-nonreportable", action="store_true")
    report.add_argument(
        "--subset",
        default=None,
        help="declared subset; 'headline' also loads ItemWise from the 'itemwise' subset",
    )
    report.add_argument("--out-tables", type=Path, default=None)
    report.add_argument("--out-figures", type=Path, default=None)

    failures = sub.add_parser("failures", help="failure-analysis sample to CSV")
    failures.add_argument("--split", default="dev")
    failures.add_argument("--model", default=None)
    failures.add_argument("--others", type=int, default=50)

    blinded = sub.add_parser(
        "blinded", help="blinded-rating packet input (RegBridge vs best baseline)"
    )
    blinded.add_argument("--split", default="heldout")
    blinded.add_argument("--model", default=None)
    blinded.add_argument("--tier", default="H")
    blinded.add_argument("--items", type=int, default=30)
    blinded.add_argument("--baseline", default=None)

    freeze = sub.add_parser(
        "freeze", help="USER STEP: record prompt/rule digests for held-out runs"
    )
    freeze.add_argument("--confirm", action="store_true", required=True)
    freeze.add_argument("--note", default="")

    sub.add_parser("check-freeze", help="verify FREEZE.json against the working tree")
    sub.add_parser("systems", help="list systems")

    args = parser.parse_args(argv)

    if args.command == "systems":
        from app.rg_eval.systems import ALL_SYSTEMS

        print("\n".join(ALL_SYSTEMS))
        return 0
    if args.command == "freeze":
        from app.rg_eval.freeze import write_freeze

        print(json.dumps(write_freeze(args.note), indent=2))
        return 0
    if args.command == "check-freeze":
        from app.rg_eval.freeze import FreezeError, check_freeze

        try:
            record = check_freeze()
        except FreezeError as error:
            print(error, file=sys.stderr)
            return 1
        print("FREEZE.json matches the working tree")
        if record.get("layout_amendment"):
            print(f"  scoring_code: logged layout-only change {record['layout_amendment']['path']}")
        return 0
    if args.command == "run":
        from app.rg_eval.runner import RunRequest, run_system

        for system_id in args.system:
            request = RunRequest(
                system_id=system_id,
                split=args.split,
                model_profile=args.model,
                pairs=tuple(args.pair) if args.pair else None,
                doc_ids=tuple(args.doc) if args.doc else None,
                max_docs=args.max_docs,
                subset_size=args.subset_size,
                subset_seed=args.subset_seed,
                declared_subset=args.declared_subset,
                run_id=(
                    f"{args.run_id}-{system_id}"
                    if args.run_id and len(args.system) > 1
                    else args.run_id
                ),
                seed=args.seed,
                alignment_mode=args.alignment_mode,
                retrieval_backend=args.retrieval_backend,
                approved_budget_usd=args.approved_budget_usd,
                doc_concurrency=args.doc_concurrency,
                resume=args.resume,
                extra=_extra(args.extra),
            )
            run_dir = asyncio.run(run_system(request))
            metrics = json.loads((run_dir / "metrics.json").read_text("utf-8"))
            print(f"{system_id}: {run_dir}")
            for tier, m in metrics["tiers"].items():
                fnr = (m.get("unsafe_fnr") or {}).get("rate")
                print(
                    f"  tier {tier}: rows={m.get('n_rows')} macroF1={m.get('macro_f1')} "
                    f"unsafeFNR={fnr} valid={m.get('valid_prediction_rate')}"
                )
            usage = metrics.get("usage", {})
            print(
                f"  usage: {usage.get('input_tokens')} in / {usage.get('output_tokens')} out, "
                f"cost_usd={usage.get('cost_usd')}"
            )
        return 0
    if args.command == "showcase":
        from app.rg_eval.systems import BASELINES

        systems = args.system or ["regbridge", *BASELINES]
        for system_id in systems:
            argv_run = [
                "run",
                "--split",
                "showcase",
                "--system",
                system_id,
                "--model",
                args.model,
                "--run-id",
                f"showcase-{system_id}-{args.model}",
                "--retrieval-backend",
                args.retrieval_backend,
            ]
            if args.approved_budget_usd is not None:
                argv_run += ["--approved-budget-usd", str(args.approved_budget_usd)]
            if args.resume:
                argv_run.append("--resume")
            code = main(argv_run)
            if code:
                return code
        return 0
    if args.command == "pilot":
        from app.rg_eval.llm import EVAL_PROFILES
        from app.rg_eval.runner import cost_pilot

        for profile in args.model or list(EVAL_PROFILES):
            projection = asyncio.run(
                cost_pilot(
                    args.system,
                    profile,
                    docs=args.docs,
                    alignment_mode=args.alignment_mode,
                    retrieval_backend=args.retrieval_backend,
                )
            )
            print(f"== profile {profile} ==")
            print(json.dumps({k: v for k, v in projection.items() if k != "systems"}, indent=2))
            for sid, entry in projection["systems"].items():
                print(f"{sid}: dev {entry['projected_dev']}  heldout {entry['projected_heldout']}")
        return 0
    if args.command == "pilot-summary":
        from app.rg_eval.runner import pilot_summary

        summary = pilot_summary(args.run_dirs)
        text = json.dumps(summary, indent=2)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
        print(text)
        return 0
    if args.command == "score":
        from app.rg_eval.runner import score_run_dir

        for run_dir in args.run_dirs:
            score_run_dir(run_dir)
            print(f"scored {run_dir}")
        return 0
    if args.command in ("report", "failures", "blinded"):
        from app.rg_eval import reports as R

        subset = getattr(args, "subset", None)
        found = R.discover_runs(
            RESULTS_DIR, split=args.split, model_profile=args.model, declared_subset=subset
        )
        if subset == "headline" and "b-itemwise" not in found:
            found.update(
                R.discover_runs(
                    RESULTS_DIR,
                    split=args.split,
                    model_profile=args.model,
                    declared_subset="itemwise",
                )
            )
        if not found:
            print("no scored runs found", file=sys.stderr)
            return 1
        runs = {sid: R.load_run(path) for sid, path in found.items()}
        if args.command == "report":
            tag = args.tag or f"{args.split}{'_' + args.model if args.model else ''}"
            extra = None
            if subset == "headline":
                found_m = R.discover_runs(
                    RESULTS_DIR,
                    split=args.split,
                    model_profile=args.model,
                    declared_subset="tier-m-only",
                )
                extra = {sid: R.load_run(path) for sid, path in found_m.items()} or None
            tables = R.generate_tables(
                runs,
                tag=tag,
                allow_nonreportable=args.allow_nonreportable,
                out_dir=args.out_tables or R.TABLES_DIR,
                tier_m_extra=extra,
            )
            figures = R.generate_figures(runs, tag=tag, out_dir=args.out_figures or R.FIGURES_DIR)
            print(f"tables: {len(tables)}  figures: {len(figures)}")
            return 0
        if args.command == "failures":
            print(R.failure_sample(runs, others=args.others))
            return 0
        paths = R.blinded_sample(runs, tier=args.tier, items=args.items, baseline=args.baseline)
        print(json.dumps({k: str(v) for k, v in paths.items()}, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

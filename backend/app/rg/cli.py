"""Command-line runner for the RG pipeline.

Examples (from ``backend/``)::

    python -m app.rg.cli --pair spirit-2013-2025 --docs <doc_id> --out ../tmp/rg-run
    python -m app.rg.cli --pair consort-2010-2025 --docs <doc_id> --out <dir> --live \
        --env-file ../.env   # profile gpt-oss-120b by default

Fixture mode (the default) needs no key and is never reported as model performance.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections import Counter
from pathlib import Path

from app.rg.config import CUSTOM_PROFILE, DEFAULT_PROFILE, MODEL_PROFILES
from app.rg.corpus import load_document
from app.rg.llm import model_from_env
from app.rg.pipeline import analyze
from app.rg.schemas import AnalyzeOptions

LIVE_KEYS = ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "OPENAI_API_KEY", "OLLAMA_API_KEY")


def _load_env_file(path: Path) -> None:
    """Import only LLM_* settings from a dotenv file; never echo values."""
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key in LIVE_KEYS or key.startswith("LLM_PRICE_"):
            os.environ.setdefault(key, value.strip().strip('"').strip("'"))


async def _main(args: argparse.Namespace) -> int:
    if args.env_file:
        _load_env_file(Path(args.env_file))
    if args.live:
        os.environ["LLM_MODE"] = "live"
    if args.profile:
        os.environ["RG_MODEL_PROFILE"] = args.profile
    model = model_from_env()
    options = AnalyzeOptions(
        use_graph=not args.no_graph,
        use_rules=not args.no_rules,
        use_semantic=not args.no_semantic,
        use_abstention=not args.no_abstention,
        tagging_prompt=args.tagging_prompt,
        system_id=args.system_id,
    )
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    totals: Counter[str] = Counter()
    cost: float | None = None
    with (out / "predictions.jsonl").open("a", encoding="utf-8") as handle:
        for doc_id in args.docs:
            document = load_document(doc_id)
            pair = args.pair or document.pair_id
            result = await analyze(document, pair, model, options)
            handle.write(result.model_dump_json() + "\n")
            handle.flush()
            decisions = Counter(d.decision.value for d in result.decisions)
            totals.update(decisions)
            if result.usage.estimated_cost_usd is not None:
                cost = (cost or 0.0) + result.usage.estimated_cost_usd
            failed_calls = sum(c.status.value == "failed" for c in result.model_calls)
            print(
                json.dumps(
                    {
                        "doc_id": doc_id,
                        "status": result.execution_status.value,
                        "sentences": len(document.sentences),
                        "decisions": dict(decisions),
                        "failed_items": len(result.failed_items),
                        "failed_calls": failed_calls,
                        "requests": result.usage.requests,
                        "input_tokens": result.usage.input_tokens,
                        "output_tokens": result.usage.output_tokens,
                        "latency_s": round(result.usage.latency_ms / 1000, 1),
                        "estimated_cost_usd": result.usage.estimated_cost_usd,
                    }
                ),
                flush=True,
            )
    print(
        json.dumps(
            {
                "model_settings": model.config(),
                "model_mode": model.mode,
                "model": model.name,
                "totals": dict(totals),
                "estimated_cost_usd": None if cost is None else round(cost, 4),
            }
        )
    )
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--pair", help="default: each document's pair_id")
    parser.add_argument("--docs", nargs="+", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--live", action="store_true", help="use LLM_MODE=live")
    parser.add_argument("--env-file", help="read LLM_* and provider keys from this dotenv file")
    parser.add_argument(
        "--profile",
        choices=sorted([*MODEL_PROFILES, CUSTOM_PROFILE]),
        help=f"model profile (default {DEFAULT_PROFILE}; custom = raw LLM_* settings)",
    )
    parser.add_argument(
        "--tagging-prompt", default="tagging.v2.md", choices=["tagging.v1.md", "tagging.v2.md"]
    )
    parser.add_argument("--system-id", default="regbridge")
    for flag in ("no-graph", "no-rules", "no-semantic", "no-abstention"):
        parser.add_argument(f"--{flag}", action="store_true")
    sys.exit(asyncio.run(_main(parser.parse_args())))


if __name__ == "__main__":
    main()

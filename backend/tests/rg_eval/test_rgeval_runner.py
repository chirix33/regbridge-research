from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from app.rg_eval import reports as R
from app.rg_eval.__main__ import main as cli_main
from app.rg_eval.freeze import FreezeError, write_freeze
from app.rg_eval.llm import (
    FixtureChat,
    ModelConfigError,
    ModelProfile,
    ModelTransportError,
    OpenAICompatibleChat,
    extract_json,
    load_profile,
)
from app.rg_eval.runner import RunRequest, SpendGuardError, cost_pilot, run_system


def fixture_model(prices: bool = False) -> FixtureChat:
    from app.rg_eval.fixtures import heuristic_responder

    profile = ModelProfile(
        "fixture",
        "fixture",
        None,
        1.0 if prices else None,
        2.0 if prices else None,
        is_fixture=True,
    )
    return FixtureChat(heuristic_responder, profile)


async def test_run_writes_manifest_predictions_metrics(
    world: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RG_EVAL_FRONTIER_API_KEY", "sk-SECRET-should-not-appear")
    request = RunRequest(
        system_id="b-lc",
        split="dev",
        model_profile="fixture",
        results_dir=world["results"],
        run_id="t1",
    )
    run_dir = await run_system(request, fixture_model())
    manifest = json.loads((run_dir / "manifest.json").read_text())
    for key in (
        "config_digest",
        "prompt_digests",
        "corpus_digests",
        "guideline_digests",
        "seed",
        "git",
        "started_at",
        "finished_at",
        "contract_source",
    ):
        assert manifest[key] is not None, key
    assert manifest["reportable"] is False
    assert manifest["doc_ids"] == ["doc-a", "doc-b"]
    assert "SECRET" not in (run_dir / "manifest.json").read_text()
    preds = [json.loads(x) for x in (run_dir / "predictions.jsonl").read_text().splitlines()]
    assert {p["doc_id"] for p in preds} == {"doc-a", "doc-b"}
    assert all(p["system_id"] == "b-lc" for p in preds)
    metrics = json.loads((run_dir / "metrics.json").read_text())
    assert metrics["tiers"]["M"]["n_rows"] == 8
    assert metrics["invalid_output"]["coerced_free_text_rows"] == 0
    assert metrics["invalid_output"]["requested_rows"] >= 8
    assert (run_dir / "rows.jsonl").is_file()


async def test_heldout_refused_without_matching_freeze(world: dict[str, Path]) -> None:
    request = RunRequest(
        system_id="b-rules",
        split="heldout",
        model_profile=None,
        results_dir=world["results"],
        run_id="h1",
    )
    with pytest.raises(FreezeError, match="does not exist"):
        await run_system(request)
    write_freeze("test", world["results"] / "FREEZE.json")
    run_dir = await run_system(request)
    assert json.loads((run_dir / "manifest.json").read_text())["freeze"]["note"] == "test"
    # any change to a frozen component blocks held-out runs again
    crosswalk = world["guidelines"] / "spirit-2013-2025" / "crosswalk.yaml"
    crosswalk.write_text(crosswalk.read_text() + "\n# edited\n")
    with pytest.raises(FreezeError, match="guidelines:spirit-2013-2025"):
        await run_system(
            RunRequest(
                system_id="b-rules",
                split="heldout",
                model_profile=None,
                results_dir=world["results"],
                run_id="h2",
            )
        )
    # an explicit doc list containing held-out docs is guarded too
    with pytest.raises(FreezeError):
        await run_system(
            RunRequest(
                system_id="b-rules",
                split="dev",
                doc_ids=("doc-c",),
                model_profile=None,
                results_dir=world["results"],
            )
        )


async def test_paid_run_beyond_pilot_needs_budget(
    world: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    for k, v in {"BASE_URL": "https://example.invalid/v1", "API_KEY": "k", "MODEL": "m"}.items():
        monkeypatch.setenv(f"RG_EVAL_PAID_{k}", v)
    corpus = world["corpus"]
    splits = json.loads((corpus / "splits.json").read_text())
    splits["dev"] = ["doc-a", "doc-b", "doc-a", "doc-b"]
    (corpus / "splits.json").write_text(json.dumps(splits))
    request = RunRequest(
        system_id="b-lc", split="dev", model_profile="paid", results_dir=world["results"]
    )
    with pytest.raises(SpendGuardError):
        await run_system(request)


async def test_cost_pilot_projects_dev_and_heldout(world: dict[str, Path]) -> None:
    projection = await cost_pilot(
        ["b-lc", "b-itemwise"],
        "fixture",
        docs=1,
        results_dir=world["results"],
        model=fixture_model(prices=True),
    )
    entry = projection["systems"]["b-itemwise"]
    assert entry["pilot_docs"] == 1
    assert entry["projected_dev"]["cost_usd"] > 0
    assert entry["projected_heldout"]["input_tokens"] > 0
    assert projection["total_projected_heldout_usd"] >= entry["projected_heldout"]["cost_usd"]


async def test_reports_and_samplers(world: dict[str, Path], tmp_path: Path) -> None:
    write_freeze("t", world["results"] / "FREEZE.json")
    for sid in ("b-lc", "b-itemwise", "b-rules"):
        await run_system(
            RunRequest(
                system_id=sid,
                split="heldout",
                model_profile=None if sid == "b-rules" else "fixture",
                results_dir=world["results"],
                run_id=f"ho-{sid}",
            ),
            None if sid == "b-rules" else fixture_model(),
        )
    # stand in for RegBridge with the rules baseline's output under another system id
    rb = world["results"] / "ho-regbridge"
    rb.mkdir()
    src = world["results"] / "ho-b-rules"
    manifest = json.loads((src / "manifest.json").read_text())
    manifest.update({"system_id": "regbridge", "run_id": "ho-regbridge"})
    (rb / "manifest.json").write_text(json.dumps(manifest))
    for name in ("predictions.jsonl", "metrics.json", "rows.jsonl"):
        (rb / name).write_text((src / name).read_text())
    found = R.discover_runs(world["results"], split="heldout")
    assert set(found) == {"b-lc", "b-itemwise", "b-rules", "regbridge"}
    runs = {s: R.load_run(p) for s, p in found.items()}
    with pytest.raises(R.NonReportableRunError):
        R.generate_tables(runs, out_dir=tmp_path / "tables")
    tables = R.generate_tables(
        runs, out_dir=tmp_path / "tables", tag="t", allow_nonreportable=True, resamples=200
    )
    # headline tables are Tier H and P only; Tier M has its own consistency-check table
    assert "main_H" in tables and "paired_H" in tables
    assert "main_M" not in tables and "paired_M" not in tables
    main_md = (tmp_path / "tables" / "t_main_tierH.md").read_text()
    assert "(fixture)" in main_md and "Rules-only" in main_md and "B-" not in main_md
    assert R.ESCALATION_HEADER in main_md
    assert (tmp_path / "tables" / "t_main_tierH.tex").read_text().startswith("% generated")
    compliance_md = (tmp_path / "tables" / "t_format_compliance.md").read_text()
    assert "Coerced free text n (%)" in compliance_md and "Invalid rows n (%)" in compliance_md
    mech_md = (tmp_path / "tables" / "t_mechanical_tierM.md").read_text()
    assert R.CROSSWALK_ONLY_LABEL in mech_md and "Presence acc." in mech_md
    figures = R.generate_figures(runs, out_dir=tmp_path / "figures", tag="t")
    assert (tmp_path / "figures" / "t_overlap_flagged_tierH.csv").is_file()
    assert not (tmp_path / "figures" / "t_overlap_flagged_tierM.csv").exists()
    assert figures
    failures = R.failure_sample(runs, others=3, out_path=tmp_path / "f.csv")
    rows = list(csv.DictReader(failures.open()))
    assert rows and set(R.FAILURE_FIELDS) == set(rows[0])
    paths = R.blinded_sample(
        runs,
        tier="M",
        items=4,
        baseline="b-itemwise",
        out_dir=tmp_path / "packet",
        key_dir=tmp_path / "key",
    )
    packet = json.loads((tmp_path / "packet" / "packet_input.json").read_text())
    key = json.loads(paths["key"].read_text())["key"]
    assert len(packet) == 8 and set(key) == {p["decision_id"] for p in packet}
    blob = (tmp_path / "packet" / "packet_input.csv").read_text()
    for marker in ("regbridge", "b-itemwise", "GOLDCANARY", "system_id"):
        assert marker not in blob
    assert {v["system_id"] for v in key.values()} == {"regbridge", "b-itemwise"}
    assert paths["key"].parent != paths["packet_csv"].parent


def test_cli_systems_and_check_freeze(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_main(["systems"]) == 0
    assert "b-agent" in capsys.readouterr().out


def test_profile_from_env_is_provider_neutral(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ModelConfigError):
        load_profile("open")
    monkeypatch.setenv("RG_EVAL_OPEN_BASE_URL", "http://localhost:8000/v1/")
    monkeypatch.setenv("RG_EVAL_OPEN_API_KEY", "secret-key")
    monkeypatch.setenv("RG_EVAL_OPEN_MODEL", "some-open-model")
    monkeypatch.setenv("RG_EVAL_OPEN_INPUT_USD_PER_MTOK", "0.2")
    monkeypatch.setenv("RG_EVAL_OPEN_OUTPUT_USD_PER_MTOK", "0.6")
    profile = load_profile("open")
    public = json.dumps(profile.public())
    assert "secret-key" not in public and "localhost:8000" in public
    assert profile.base_url == "http://localhost:8000/v1"


async def test_openai_compatible_retries_and_redacts() -> None:
    calls: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content))
        if len(calls) == 1:
            return httpx.Response(429, json={"error": "slow down"})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": '```json\n{"decisions": []}\n```'},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 11, "completion_tokens": 3},
            },
        )

    profile = ModelProfile("x", "m", "https://api.example/v1", 1.0, 1.0, json_mode="json_schema")
    model = OpenAICompatibleChat(
        profile, api_key="TOPSECRET", transport=httpx.MockTransport(handler)
    )

    async def no_sleep(_: float) -> None:
        return None

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.rg_eval.llm.asyncio.sleep", no_sleep)
        response = await model.chat(
            [{"role": "user", "content": "hi"}], json_schema={"type": "object"}
        )
    assert extract_json(response.content) == {"decisions": []}
    assert response.usage.input_tokens == 11
    assert calls[1]["response_format"]["type"] == "json_schema"
    assert calls[1]["temperature"] == 0

    failing = OpenAICompatibleChat(
        profile,
        api_key="TOPSECRET",
        transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"error": "TOPSECRET"})),
    )
    with pytest.raises(ModelTransportError) as info:
        await failing.chat([{"role": "user", "content": "hi"}])
    assert "TOPSECRET" not in str(info.value) and "401" in str(info.value)
    # 4xx provider messages are kept (short, key-like strings removed) for diagnosis
    bad_request = OpenAICompatibleChat(
        profile,
        api_key="TOPSECRET",
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                400,
                json={"error": {"message": "tools unsupported here; key sk-abcdefghijklmnop"}},
            )
        ),
    )
    with pytest.raises(ModelTransportError) as info:
        await bad_request.chat([{"role": "user", "content": "hi"}])
    assert "tools unsupported here" in str(info.value)
    assert "sk-abcdefghijklmnop" not in str(info.value)


def test_presets_schema_in_prompt_and_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.rg_eval.llm as llm

    for var in ("OLLAMA_API_KEY", "OPENAI_API_KEY", "LLM_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(llm, "_DOTENV_LOADED", True)  # never read the real .env in tests
    with pytest.raises(ModelConfigError):
        load_profile("beam")
    monkeypatch.setenv("OLLAMA_API_KEY", "ollama-secret")
    monkeypatch.setenv("LLM_API_KEY", "openai-secret")
    beam = load_profile("beam")
    assert (beam.model, beam.base_url, beam.json_mode) == (
        "beam:cloud",
        "https://ollama.com/v1",
        "prompt",
    )
    assert beam.input_usd_per_mtok == 0.125 and beam.reasoning_effort == "medium"
    gpt = load_profile("gpt-5.5")
    assert gpt.api_key() == "openai-secret" and gpt.temperature is None
    assert gpt.token_param == "max_completion_tokens"
    monkeypatch.setenv("RG_EVAL_GPT_5_5_INPUT_USD_PER_MTOK", "1.5")
    assert load_profile("gpt-5.5").input_usd_per_mtok == 1.5
    assert "secret" not in json.dumps([beam.public(), gpt.public()])
    oss = load_profile("gpt-oss-120b")
    assert oss.model == "gpt-oss:120b-cloud"


async def test_prompt_mode_sends_no_response_format() -> None:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    profile = ModelProfile(
        "p",
        "m",
        "https://x/v1",
        None,
        None,
        temperature=None,
        token_param="max_completion_tokens",
        reasoning_effort="medium",
    )
    chat = OpenAICompatibleChat(profile, api_key="k", transport=httpx.MockTransport(handler))
    await chat.chat([{"role": "user", "content": "go"}], json_schema={"type": "object"})
    body = seen[0]
    assert "response_format" not in body and "temperature" not in body
    assert body["max_completion_tokens"] == 8192 and body["reasoning_effort"] == "medium"
    assert body["messages"][-1]["content"].endswith('{"type":"object"}')


async def test_only_frozen_complete_heldout_runs_are_reportable(world: dict[str, Path]) -> None:
    async def manifest(**kw: Any) -> dict[str, Any]:
        request = RunRequest(model_profile=None, results_dir=world["results"], **kw)
        run_dir = await run_system(request)
        return dict(json.loads((run_dir / "manifest.json").read_text()))

    # deterministic dev / checkpoint runs are never reportable
    dev = await manifest(system_id="b-rules", split="dev", run_id="r-dev")
    assert dev["reportable"] is False and "not reportable" in dev["reportable_note"]
    write_freeze("test", world["results"] / "FREEZE.json")
    full = await manifest(system_id="b-rules", split="heldout", run_id="r-ho")
    assert full["reportable"] is True and full["reportable_note"] is None
    partial = await manifest(system_id="b-rules", split="heldout", max_docs=1, run_id="r-part")
    assert partial["reportable"] is False
    fixture_run = await run_system(
        RunRequest(
            system_id="b-lc",
            split="heldout",
            model_profile="fixture",
            results_dir=world["results"],
            run_id="r-fx",
        ),
        fixture_model(),
    )
    assert json.loads((fixture_run / "manifest.json").read_text())["reportable"] is False


def _write_licences(corpus: Path) -> None:
    rows = [
        ("doc-a", "dev", "cc by", "yes"),
        ("doc-b", "dev", "cc-by (PRISMA-AI) / cc by-nc (Europe PMC)", "no (stub + rebuild)"),
        ("doc-c", "heldout", "cc by", "yes"),
        ("doc-x", "dev", "cc-by (PRISMA-AI) / cc by (Europe PMC)", "yes"),
        ("doc-y", "dev", "cc0", "yes"),
    ]
    with (corpus / "licences.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["doc_id", "pair_id", "split", "article_licence", "full_text_in_repo"])
        for doc_id, split, lic, in_repo in rows:
            writer.writerow([doc_id, "p", split, lic, in_repo])


async def test_showcase_target_uses_cc_by_dev_documents(
    world: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.rg_eval.data import load_showcase_doc_ids

    _write_licences(world["corpus"])
    assert load_showcase_doc_ids() == ["doc-a", "doc-x"]
    (world["corpus"] / "licences.csv").write_text(
        (world["corpus"] / "licences.csv")
        .read_text()
        .replace("doc-x", "doc-z-missing")
        .replace("doc-z-missing,p,dev", "doc-z-missing,p,heldout")
    )
    run_dir = await run_system(
        RunRequest(
            system_id="b-rules",
            split="showcase",
            model_profile=None,
            results_dir=world["results"],
            run_id="sc",
        )
    )
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["doc_ids"] == ["doc-a"]
    assert manifest["reportable"] is False
    # live showcase runs are a post-freeze step
    for k, v in {"BASE_URL": "https://example.invalid/v1", "API_KEY": "k", "MODEL": "m"}.items():
        monkeypatch.setenv(f"RG_EVAL_PAID_{k}", v)
    with pytest.raises(FreezeError):
        await run_system(
            RunRequest(
                system_id="b-lc",
                split="showcase",
                model_profile="paid",
                results_dir=world["results"],
            )
        )


async def test_app_live_env_never_triggers_paid_calls(
    world: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """LLM_MODE=live and provider keys in the env do nothing without an explicit --model."""
    for key, value in {
        "LLM_MODE": "live",
        "LLM_API_KEY": "sk-live-looking",
        "OPENAI_API_KEY": "sk-live-looking",
        "OLLAMA_API_KEY": "ollama-live-looking",
        "RG_MODEL_PROFILE": "gpt-5.5",
    }.items():
        monkeypatch.setenv(key, value)
    # a model-based baseline without a profile is refused, not run live
    with pytest.raises(ValueError, match="needs a model profile"):
        await run_system(
            RunRequest(
                system_id="b-lc", split="dev", model_profile=None, results_dir=world["results"]
            )
        )
    # RegBridge with the fixture profile stays on W3's offline model despite LLM_MODE=live
    pytest.importorskip("app.rg.pipeline")
    run_dir = await run_system(
        RunRequest(
            system_id="regbridge",
            split="dev",
            model_profile="fixture",
            results_dir=world["results"],
            run_id="env-live",
        )
    )
    preds = [json.loads(x) for x in (run_dir / "predictions.jsonl").read_text().splitlines()]
    assert preds and all(p["model_mode"] == "fixture" for p in preds)
    assert json.loads((run_dir / "manifest.json").read_text())["model"]["is_fixture"] is True


def test_display_names_are_plain() -> None:
    from app.rg_eval.reports import DISPLAY
    from app.rg_eval.systems import ALL_SYSTEMS, display_name

    assert DISPLAY["b-lc"] == "Long-Context" and DISPLAY["b-rules"] == "Rules-only"
    assert display_name("regbridge-no-semantic") == "RegBridge w/o semantic check"
    for sid in ALL_SYSTEMS:
        assert sid in DISPLAY and not display_name(sid).startswith("B-")


async def test_manifest_and_pilot_summary_record_model_profile(world: dict[str, Path]) -> None:
    from app.rg_eval.runner import pilot_summary

    run_dir = await run_system(
        RunRequest(
            system_id="b-lc",
            split="dev",
            model_profile="fixture",
            results_dir=world["results"],
            run_id="mp",
        ),
        fixture_model(),
    )
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["model_profile"] == "fixture"
    assert manifest["model"]["profile"] == "fixture"
    rules_dir = await run_system(
        RunRequest(
            system_id="b-rules", split="dev", model_profile=None, results_dir=world["results"]
        )
    )
    summary = pilot_summary([run_dir, rules_dir])
    assert summary["systems"]["b-lc"]["model_profile"] == "fixture"
    assert summary["systems"]["b-rules"]["model_profile"] is None
    assert all(e["reportable"] is False for e in summary["systems"].values())


def test_mechanical_tier_m_presence_crosswalk_and_escalation(world: dict[str, Path]) -> None:
    from app.rg_eval import metrics as M

    def r(gold: str, pred: str, ct: str, target: str = "SPIRIT-2025:5") -> M.RowEval:
        return M.RowEval(
            doc_id="doc-a",
            pair_id="spirit-2013-2025",
            tier="M",
            key=target,
            target_item=target,
            legacy_item=None,
            change_type=ct,
            gold=gold,
            pred=pred,
            no_output_reason=None,
            abstained=False,
            human_review=pred == "HUMAN_EXPERT_REVIEW",
            confidence=None,
            gold_sids=(),
            pred_sids=(),
        )

    rows = [
        r("BREAK_LINEAGE_AND_REAUTHOR", "HUMAN_EXPERT_REVIEW", "SPLIT_INTO"),
        r("BREAK_LINEAGE_AND_REAUTHOR", "BREAK_LINEAGE_AND_REAUTHOR", "SPLIT_INTO"),
        r("ADD_REQUIRED_CONTENT", "ADD_REQUIRED_CONTENT", "RENUMBERED"),
        r("REUSE_WITH_NEW_CONTEXT", "ADD_REQUIRED_CONTENT", "RENUMBERED"),
    ]
    row = R.mechanical_row("X", rows)
    assert row is not None
    header = dict(zip(R.MECHANICAL_HEADER, row, strict=True))
    assert header["Overall acc. %"] == "50.0"
    assert header["Presence acc. % (missing vs present)"] == "75.0"
    assert header["Crosswalk-appl. acc. % [n]"] == "50.0 [2]"
    # the synthetic crosswalk edges are all review_status: candidate
    assert header[R.ESCALATION_HEADER] == "1 (25.0)"
    ref = R.crosswalk_only_rows(rows)
    assert [x.pred for x in ref] == [
        "BREAK_LINEAGE_AND_REAUTHOR",
        "BREAK_LINEAGE_AND_REAUTHOR",
        "REUSE_WITH_NEW_CONTEXT",
        "REUSE_WITH_NEW_CONTEXT",
    ]
    assert R.crosswalk_only_prediction("MERGED_INTO+SPLIT_INTO") == "BREAK_LINEAGE_AND_REAUTHOR"


async def test_retired_gpt55_profile_is_refused_and_kept_out_of_paper_output(
    world: dict[str, Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from app.rg_eval.llm import EVAL_PROFILES, RetiredProfileError

    assert EVAL_PROFILES == ("gpt-oss-120b", "beam")
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    with pytest.raises(RetiredProfileError):
        await run_system(
            RunRequest(
                system_id="b-lc",
                split="dev",
                model_profile="gpt-5.5",
                results_dir=world["results"],
            )
        )
    # an existing (pilot) run of the retired profile is skipped by discovery and refused by tables
    run_dir = await run_system(
        RunRequest(
            system_id="b-lc",
            split="dev",
            model_profile="fixture",
            results_dir=world["results"],
            run_id="old-gpt55",
        ),
        fixture_model(),
    )
    manifest = json.loads((run_dir / "manifest.json").read_text())
    manifest["model_profile"] = "gpt-5.5"
    manifest["config"]["model_profile"] = "gpt-5.5"
    (run_dir / "manifest.json").write_text(json.dumps(manifest))
    assert "b-lc" not in R.discover_runs(world["results"], split="dev")
    with pytest.raises(RetiredProfileError):
        R.generate_tables(
            {"b-lc": R.load_run(run_dir)}, out_dir=tmp_path / "t", allow_nonreportable=True
        )


async def test_rate_limits_are_waited_out_with_their_own_budget() -> None:
    calls: list[int] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) <= 6:
            return httpx.Response(429, json={"error": "too many concurrent requests"})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    profile = ModelProfile("x", "m", "https://api.example/v1", 1.0, 1.0)
    model = OpenAICompatibleChat(
        profile, api_key="k", transport_retries=1, transport=httpx.MockTransport(handler)
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.rg_eval.llm.asyncio.sleep", fake_sleep)
        response = await model.chat([{"role": "user", "content": "hi"}])
    assert response.content == "{}" and len(calls) == 7 and len(sleeps) == 6
    assert max(sleeps) <= 60.0


def test_stratified_subset_is_seeded_balanced_and_nested(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from app.rg_eval import runner

    monkeypatch.setattr(runner, "load_document", lambda d: SimpleNamespace(pair_id=d.split("-")[0]))
    docs = [f"{p}-{i:02d}" for p in ("spirit", "consort", "prisma") for i in range(10)]
    ten = runner.stratified_subset(docs, 10, 7)
    assert ten == runner.stratified_subset(list(reversed(docs)), 10, 7)  # order-independent
    counts = {p: sum(d.startswith(p) for d in ten) for p in ("spirit", "consort", "prisma")}
    assert sorted(counts.values()) == [3, 3, 4]
    four = runner.stratified_subset(docs, 4, 7)
    assert set(four) <= set(ten)  # ItemWise subset nests in the dev subset
    assert {d.split("-")[0] for d in four} == {"spirit", "consort", "prisma"}
    assert runner.stratified_subset(docs, 10, 8) != ten
    with pytest.raises(ValueError):
        runner.stratified_subset(docs, 31, 7)

    request = RunRequest(system_id="b-lc", split="dev", model_profile=None, subset_size=4)
    record = runner.subset_record(request, four)
    assert record is not None
    assert record["seed"] == request.seed and record["doc_ids"] == four
    assert sum(record["strata"].values()) == 4
    held = RunRequest(system_id="b-rules", split="heldout", model_profile=None, subset_size=4)
    assert runner.reportability(held, None, {"x": 1})[0] is False


def test_main_table_reports_calls_and_tokens_per_doc() -> None:
    assert {"Calls/doc", "Tok. in/doc", "Tok. out/doc"} <= set(R.MAIN_HEADER)
    usage = {"documents": 4, "requests": 10, "input_tokens": 1000, "output_tokens": 0}
    assert R.per_doc(usage, "requests") == 2.5
    assert R.per_doc(usage, "output_tokens") == 0.0
    assert R.per_doc({"documents": 0, "requests": 3}, "requests") is None


def test_declared_heldout_subsets_are_seeded_fixed_and_reportable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from app.rg_eval import runner, subsets

    monkeypatch.setattr(runner, "load_document", lambda d: SimpleNamespace(pair_id=d.split("-")[0]))
    tier_h = [f"spirit-h{i}" for i in range(4)] + [f"consort-h{i}" for i in range(4)]
    tier_p = [f"prisma-p{i:02d}" for i in range(20)]
    rest = [f"spirit-m{i}" for i in range(5)]
    splits = {
        "dev": ["prisma-dev"],
        "heldout": tier_h + tier_p + rest,
        "tier_h": tier_h,
        "tier_p": [*tier_p, "prisma-dev"],  # dev Tier P docs never enter a held-out subset
    }
    headline = subsets.declared_doc_ids("headline", splits)
    assert headline == tier_h + tier_p
    itemwise = subsets.declared_doc_ids("itemwise", splits)
    assert itemwise[: len(tier_h)] == tier_h and len(itemwise) == len(tier_h) + 12
    assert set(itemwise) <= set(headline)
    assert itemwise == subsets.declared_doc_ids("itemwise", splits)  # fixed
    assert subsets.declared_doc_ids("tier-m-only", splits) == rest
    record = subsets.declared_record("itemwise", itemwise)
    assert record["seed"] == subsets.DECLARED_SEED and record["size"] == 20
    assert record["doc_ids_sha256"] == subsets.doc_ids_digest(list(reversed(itemwise)))

    profile = SimpleNamespace(is_fixture=False)
    declared = RunRequest(
        system_id="b-itemwise", split="heldout", model_profile="m", declared_subset="itemwise"
    )
    assert runner.reportability(declared, profile, {"freeze": 1}) == (True, None)  # type: ignore[arg-type]
    adhoc = RunRequest(system_id="b-itemwise", split="heldout", model_profile="m", subset_size=12)
    assert runner.reportability(adhoc, profile, {"freeze": 1})[0] is False  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        runner.select_documents(
            RunRequest(
                system_id="b-lc", split="dev", model_profile=None, declared_subset="headline"
            )
        )
    with pytest.raises(KeyError):
        subsets.declared_subset("nope")


async def test_itemwise_subset_comparison_table(world: dict[str, Path], tmp_path: Path) -> None:
    write_freeze("t", world["results"] / "FREEZE.json")
    for sid, kwargs in (
        ("b-lc", {"declared_subset": "headline"}),
        ("b-rules", {"declared_subset": "headline"}),
        ("b-itemwise", {"doc_ids": ("doc-c",)}),
    ):
        await run_system(
            RunRequest(
                system_id=sid,
                split="heldout",
                model_profile=None if sid == "b-rules" else "fixture",
                results_dir=world["results"],
                run_id=f"iw-{sid}",
                **kwargs,  # type: ignore[arg-type]
            ),
            None if sid == "b-rules" else fixture_model(),
        )
    head = R.discover_runs(world["results"], split="heldout", declared_subset="headline")
    assert set(head) == {"b-lc", "b-rules"}
    manifest = json.loads((head["b-lc"] / "manifest.json").read_text())
    assert manifest["subset"]["declared"] == "headline"
    assert manifest["subset"]["doc_ids"] == ["doc-c", "doc-d"]
    runs = {s: R.load_run(p) for s, p in R.discover_runs(world["results"], split="heldout").items()}
    tables = R.generate_tables(
        runs, out_dir=tmp_path / "t", tag="ho", allow_nonreportable=True, resamples=100
    )
    assert "itemwise_subset_H" in tables
    md = (tmp_path / "t" / "ho_itemwise_subset_tierH.md").read_text()
    assert "ItemWise" in md and "Long-Context" in md and "Rules-only" in md
    restricted = R.restrict_run(runs["b-lc"], {"doc-c"}, resamples=100)
    assert R.run_doc_ids(restricted) == {"doc-c"}
    assert restricted["metrics"]["usage"]["documents"] == 1


def test_freeze_pins_scoring_code_and_retry_parity() -> None:
    from app.rg_eval.freeze import SCORING_FILES, current_components

    components = current_components()
    assert components["scoring_code"] and components["baseline_inference_code"]
    assert {"metrics.py", "subsets.py"} <= set(SCORING_FILES)
    assert "declared_subsets" in components


async def test_tier_m_table_merges_tier_m_only_runs(world: dict[str, Path], tmp_path: Path) -> None:
    write_freeze("t", world["results"] / "FREEZE.json")
    runs: dict[str, dict[str, Any]] = {}
    extra: dict[str, dict[str, Any]] = {}
    for sid in ("b-rules", "b-lc"):
        model = None if sid == "b-rules" else fixture_model()
        profile = None if sid == "b-rules" else "fixture"
        for doc, target in (("doc-c", runs), ("doc-d", extra)):
            run_dir = await run_system(
                RunRequest(
                    system_id=sid,
                    split="heldout",
                    model_profile=profile,
                    results_dir=world["results"],
                    run_id=f"m-{sid}-{doc}",
                    doc_ids=(doc,),
                ),
                model,
            )
            target[sid] = R.load_run(run_dir)
    del extra["b-lc"]  # only Rules-only has the wider run: Long-Context leaves the Tier M table
    R.generate_tables(
        runs,
        out_dir=tmp_path / "t",
        tag="m",
        allow_nonreportable=True,
        resamples=100,
        tier_m_extra=extra,
    )
    md = (tmp_path / "t" / "m_mechanical_tierM.md").read_text()
    assert "Rules-only" in md and "Long-Context" not in md
    with pytest.raises(R.NonReportableRunError):
        R.generate_tables(runs, out_dir=tmp_path / "u", tag="m", tier_m_extra=extra)
    with pytest.raises(ValueError):
        R.generate_tables(
            runs,
            out_dir=tmp_path / "v",
            allow_nonreportable=True,
            tier_m_extra={"b-rules": runs["b-rules"]},
        )


def test_partial_runs_stay_out_of_full_set_tables() -> None:
    def fake(docs: list[str]) -> dict[str, Any]:
        return {"predictions": [{"doc_id": d} for d in docs]}

    runs = {
        "regbridge": fake(["a", "b", "c"]),
        "b-lc": fake(["a", "b", "c"]),
        "b-itemwise": fake(["a"]),
    }
    assert R.partial_systems(runs) == {"b-itemwise"}
    assert R.partial_systems({"regbridge": fake(["a"]), "b-lc": fake(["b"])}) == set()


def test_check_freeze_accepts_only_a_logged_scoring_layout_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.rg_eval import freeze as F

    base = {
        "baseline_prompts": "p",
        "baseline_inference_code": "i",
        "scoring_code": "old",
        "regbridge_pipeline": "r",
        "splits": "s",
        "declared_subsets": "d",
        "guidelines:x": "g",
    }
    path = tmp_path / "FREEZE.json"
    path.write_text(json.dumps({"components": base}))
    log = tmp_path / F.LAYOUT_CHANGE_RELPATH
    log.parent.mkdir()

    def now(**changes: str) -> None:
        monkeypatch.setattr(F, "current_components", lambda: {**base, **changes})

    now(scoring_code="new")
    with pytest.raises(FreezeError):  # no log yet
        F.check_freeze(path)
    log.write_text(
        json.dumps({"scoring_code_digest_frozen": "old", "scoring_code_digest_new": "new"})
    )
    assert F.check_freeze(path)["layout_amendment"]["scoring_code"] == "new"
    now(scoring_code="other")  # not the logged digest
    with pytest.raises(FreezeError):
        F.check_freeze(path)
    for key in (
        "regbridge_pipeline",
        "baseline_prompts",
        "baseline_inference_code",
        "splits",
        "declared_subsets",
        "guidelines:x",
    ):
        now(scoring_code="new", **{key: "changed"})  # inference digests must still match
        with pytest.raises(FreezeError):
            F.check_freeze(path)
    now()
    assert "layout_amendment" not in F.check_freeze(path)

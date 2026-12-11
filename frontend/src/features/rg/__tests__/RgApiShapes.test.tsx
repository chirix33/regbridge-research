/** UI behaviour against the shapes W3's /api/v2/rg actually returns (checked on 6 Dec 2026). */
import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { normaliseComparison, setRgDataSource, systemLabel } from "../api";
import { setAnalysisProgressInstant } from "../components/analyze/replay";
import { MOCK_SPIRIT_DOC, MOCK_SPIRIT_RESULT } from "../mocks/data";
import type { AnalysisResult, RGDocumentSummary } from "../types";
import { renderRg } from "./renderRg";

const DOC = MOCK_SPIRIT_DOC.doc_id;

/** A RegBridge-style result: prefixed node ids, effective_mode on edges, a compound change type. */
function apiResult(): AnalysisResult {
  const decisions = MOCK_SPIRIT_RESULT.decisions.map((decision) =>
    decision.target_item === "SPIRIT-2025:28" ? { ...decision, change_type: "MERGED_INTO+SPLIT_INTO" } : decision,
  );
  return {
    ...MOCK_SPIRIT_RESULT,
    model_mode: "fixture",
    decisions,
    graph: {
      nodes: [
        { id: "old:SPIRIT-2013:21a", kind: "item_old", label: "SPIRIT-2013:21a" },
        { id: "new:SPIRIT-2025:28", kind: "item_new", label: "SPIRIT-2025:28" },
        { id: "sent:s017", kind: "sentence", label: "s017" },
      ],
      edges: [
        {
          id: "xw-spirit-mock-11",
          source: "old:SPIRIT-2013:21a",
          target: "new:SPIRIT-2025:28",
          kind: "MERGED_INTO",
          data: { effective_mode: "advisory", declared_mode: "hard", pending_adjudication: true, review_status: "candidate" },
        },
        { id: "tag:s017", source: "sent:s017", target: "old:SPIRIT-2013:21a", kind: "TAGGED_AS" },
      ],
    },
  };
}

function stubApi(routes: Record<string, () => Response>) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      const key = Object.keys(routes).find((path) => url.includes(path));
      return Promise.resolve(key ? routes[key]!() : new Response("{}", { status: 404 }));
    }),
  );
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

// These tests check result pages, not the Analyze replay; hand over as soon as a result exists.
beforeEach(() => {
  setRgDataSource("api");
  setAnalysisProgressInstant(true);
});
afterEach(() => {
  setRgDataSource(null);
  setAnalysisProgressInstant(false);
  vi.unstubAllGlobals();
});

it("labels a stored fixture run as not reportable and reads prefixed graph ids", async () => {
  stubApi({
    [`/comparison/${DOC}`]: () =>
      json({
        doc_id: DOC,
        systems: [
          { run_id: "checkpoint-fixture-regbridge", system_id: "regbridge", label: "regbridge", reportable: false, model_mode: "fixture", result: apiResult() },
          { run_id: "checkpoint-fixture-b-rules", system_id: "b-rules", label: "b-rules", reportable: true, model_mode: "none", result: { ...apiResult(), system_id: "b-rules" } },
          { run_id: "checkpoint-fixture-regbridge-no-graph", system_id: "regbridge-no-graph", label: "regbridge-no-graph", reportable: false, result: { ...apiResult(), system_id: "regbridge-no-graph" } },
        ],
      }),
    [`/documents/${DOC}`]: () => json(MOCK_SPIRIT_DOC),
  });
  renderRg(`/rg/spirit-2013-2025/doc/${DOC}?item=SPIRIT-2025:28`);

  expect(await screen.findByRole("note", { name: "Result status" })).toHaveTextContent(/Not a reportable result/);
  expect(screen.getByRole("list", { name: "Analysis details" })).toHaveTextContent(/Saved analysis/);

  const panel = await screen.findByRole("complementary", { name: "Item 28" });
  const path = within(panel).getByRole("list", { name: "Mapping as text" });
  expect(path).toHaveTextContent(/Merged \+ Split/);
  expect(path).toHaveTextContent(/until the research team reviews this mapping/);
  expect(within(panel).getByText("Other links to these items (1)")).toBeInTheDocument();
  fireEvent.click(within(panel).getByRole("button", { name: "Close item details" }));

  fireEvent.click(screen.getByRole("tab", { name: "Compare systems" }));
  const table = await screen.findByRole("table");
  expect(within(table).getByRole("columnheader", { name: /RegBridge.*not reportable/ })).toBeVisible();
  expect(within(table).getByRole("columnheader", { name: "Rules-only" })).toBeVisible();
  expect(within(table).queryByRole("columnheader", { name: /w\/o graph/ })).toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: "Show RegBridge ablations (1)" }));
  expect(within(table).getByRole("columnheader", { name: /RegBridge w\/o graph/ })).toBeVisible();
});

it("shows a readable empty state when no system runs are stored, and still analyses the document", async () => {
  stubApi({
    [`/comparison/${DOC}`]: () => json({ detail: "no precomputed results for this document" }, 404),
    "/analyze": () => json({ ...apiResult(), analysis_id: "rga-1" }),
    [`/documents/${DOC}`]: () => json(MOCK_SPIRIT_DOC),
  });
  renderRg(`/rg/spirit-2013-2025/doc/${DOC}?tab=compare`);
  expect(await screen.findByRole("heading", { name: "No stored system runs for this document yet" })).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText(/Analysed on request/)).toBeVisible();
});

it("explains when a document has no stored run and the deployment runs no model", async () => {
  stubApi({
    [`/comparison/${DOC}`]: () => json({ detail: "none" }, 404),
    "/analyze": () => json({ detail: "live analysis is unavailable on this deployment" }, 503),
  });
  renderRg(`/rg/spirit-2013-2025/doc/${DOC}`);
  expect(await screen.findByRole("alert")).toHaveTextContent(/No precomputed RegBridge analysis is stored for this document yet/);
});

it("shows showcase documents as cards and hides the rest behind a quiet toggle", async () => {
  const docs: RGDocumentSummary[] = [
    { doc_id: "scctm-prot-0001", pair_id: "spirit-2013-2025", doc_type: "protocol", title: "Showcase one", showcase: true, split: "dev" },
    { doc_id: "scctm-prot-0004", pair_id: "spirit-2013-2025", doc_type: "protocol", title: "Held-out four", showcase: false, split: "heldout" },
  ];
  stubApi({
    "/pairs": () => json({ pairs: [{ pair_id: "spirit-2013-2025", available: true, license: ["CC-BY-4.0"] }, { pair_id: "consort-2010-2025", available: false }, { pair_id: "prisma-2009-2020", available: true }] }),
    "/documents?pair_id=spirit-2013-2025": () => json({ documents: docs }),
  });
  renderRg("/rg/start");
  expect(await screen.findByRole("radio", { name: /Showcase one/ })).toBeChecked();
  expect(screen.queryByRole("radio", { name: /Held-out four/ })).toBeNull();
  expect(screen.getByRole("radio", { name: /CONSORT 2010 → 2025/ })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Show all 2 benchmark documents" }));
  expect(screen.getByRole("radio", { name: /Held-out four/ })).toBeInTheDocument();
});

it("uses plain system names and never shows the internal b- ids", () => {
  expect(
    ["regbridge", "b-lc", "b-itemwise", "b-rag", "b-agent", "b-rules", "regbridge-no-graph", "regbridge-no-rules", "regbridge-no-semantic", "regbridge-no-abstention"].map(systemLabel),
  ).toEqual([
    "RegBridge",
    "Long-Context",
    "ItemWise",
    "RAG",
    "Agent",
    "Rules-only",
    "RegBridge w/o graph",
    "RegBridge w/o rules",
    "RegBridge w/o semantic check",
    "RegBridge w/o abstention",
  ]);
  expect(systemLabel("b-new-thing")).toBe("new-thing");
  const normalised = normaliseComparison("d", { systems: [{ system_id: "b-lc", label: "B-LC", result: MOCK_SPIRIT_RESULT }] });
  expect(normalised.systems[0]?.label).toBe("Long-Context");
});

it("hides GPT-5.5 runs and shows the open-weight model of each run", () => {
  const run = (runId: string, systemId: string, model: unknown) => ({
    run_id: runId,
    system_id: systemId,
    model,
    model_mode: "live",
    result: { ...MOCK_SPIRIT_RESULT, system_id: systemId, model_mode: "live" as const },
  });
  const normalised = normaliseComparison("d", {
    systems: [
      run("pilot-20261207T004633Z/regbridge-gpt-5.5", "regbridge", { profile: "gpt-5.5", base_url_host: "api.openai.com" }),
      run("pilot-20261207T004633Z/b-lc-gpt-5.5", "b-lc", { profile: "gpt-5.5" }),
      run("pilot-20261207T005148Z/regbridge-gpt-oss-120b", "regbridge", { profile: "gpt-oss-120b", base_url_host: "ollama.com" }),
      run("pilot-20261207T002511Z/b-lc-beam", "b-lc", { profile: "beam", base_url_host: "ollama.com" }),
    ],
  });
  expect(normalised.systems.map((system) => [system.label, system.model_profile])).toEqual([
    ["RegBridge", "gpt-oss-120b"],
    ["Long-Context", "beam"],
  ]);
  expect(JSON.stringify(normalised)).not.toMatch(/gpt-5/);
});

it("defaults to gpt-oss-120b although the API lists Beam and DeepSeek runs first, and switches model on request", async () => {
  const live = (runId: string, systemId: string, profile: string, decision: AnalysisResult["decisions"][number]["decision"]) => ({
    run_id: runId,
    system_id: systemId,
    reportable: true,
    model_mode: "live",
    model: { profile, base_url_host: "ollama.com" },
    result: {
      ...apiResult(),
      system_id: systemId,
      model_mode: "live" as const,
      model_name: { beam: "beam:cloud", "deepseek-v4.1-flash": "deepseek-v4.1-flash:1017-cloud" }[profile] ?? "gpt-oss:120b-cloud",
      decisions: apiResult().decisions.map((item) => ({ ...item, decision })),
    },
  });
  const payload = {
    doc_id: DOC,
    systems: [
      live("heldout-headline-b-lc-beam", "b-lc", "beam", "REUSE_AS_IS"),
      live("heldout-headline-b-lc-deepseek-v4.1-flash", "b-lc", "deepseek-v4.1-flash", "REUSE_AS_IS"),
      live("heldout-headline-b-lc-gpt-oss-120b", "b-lc", "gpt-oss-120b", "REUSE_AS_IS"),
      live("heldout-headline-regbridge-beam", "regbridge", "beam", "HUMAN_EXPERT_REVIEW"),
      live("heldout-headline-regbridge-deepseek-v4.1-flash", "regbridge", "deepseek-v4.1-flash", "DO_NOT_REUSE"),
      live("heldout-headline-regbridge-gpt-oss-120b", "regbridge", "gpt-oss-120b", "ADD_REQUIRED_CONTENT"),
    ],
  };
  const normalised = normaliseComparison(DOC, payload);
  expect(normalised.models).toEqual(["gpt-oss-120b", "beam", "deepseek-v4.1-flash"]);
  expect(normalised.systems.map((system) => system.run_id)).toEqual([
    "heldout-headline-regbridge-gpt-oss-120b",
    "heldout-headline-b-lc-gpt-oss-120b",
  ]);
  expect(normaliseComparison(DOC, payload, "beam").systems.map((system) => system.model_profile)).toEqual(["beam", "beam"]);
  expect(normaliseComparison(DOC, payload, "deepseek-v4.1-flash").systems.map((system) => system.run_id)).toEqual([
    "heldout-headline-regbridge-deepseek-v4.1-flash",
    "heldout-headline-b-lc-deepseek-v4.1-flash",
  ]);

  stubApi({ [`/comparison/${DOC}`]: () => json(payload), [`/documents/${DOC}`]: () => json(MOCK_SPIRIT_DOC) });
  renderRg(`/rg/spirit-2013-2025/doc/${DOC}`);
  const select = await screen.findByRole("combobox", { name: "Model" });
  expect(select).toHaveValue("gpt-oss-120b");
  // Plain model names in the switch, never the raw model ids.
  expect(within(select).getAllByRole("option").map((option) => option.textContent)).toEqual([
    "gpt-oss-120b",
    "Beam",
    "DeepSeek-V4.1-Flash",
  ]);
  fireEvent.change(select, { target: { value: "beam" } });
  expect(await screen.findByText(/made with Beam/)).toBeVisible();
  // The page re-renders its header after a switch, so look the select up again.
  fireEvent.change(screen.getByRole("combobox", { name: "Model" }), {
    target: { value: "deepseek-v4.1-flash" },
  });
  expect(await screen.findByText(/made with DeepSeek-V4\.1-Flash/)).toBeVisible();
  expect(document.body.textContent).not.toMatch(/1017-cloud|beam:cloud/);
});

it("shows only open-weight, fixture or model-free runs", () => {
  const result = (systemId: string, modelName: string | null) => ({ ...MOCK_SPIRIT_RESULT, system_id: systemId, model_name: modelName });
  const normalised = normaliseComparison("d", {
    systems: [
      { run_id: "r1", system_id: "regbridge", model: { profile: "some-closed-model" }, result: result("regbridge", null) },
      { run_id: "r2", system_id: "regbridge", result: result("regbridge", "fixture:lexical-v1") },
      { run_id: "r3", system_id: "b-rules", result: result("b-rules", null) },
      { run_id: "r4", system_id: "b-rag", model: { profile: "beam" }, result: result("b-rag", "beam:cloud") },
      { run_id: "r5", system_id: "b-agent", model: { profile: "deepseek-v4.1-flash" }, result: result("b-agent", "deepseek-v4.1-flash:1017-cloud") },
      { run_id: "r6", system_id: "b-lc", model: { profile: "gpt-5.5" }, result: result("b-lc", "gpt-5.5") },
    ],
  });
  expect(normalised.systems.map((system) => system.run_id)).toEqual(["r2", "r5", "r4", "r3"]);
});

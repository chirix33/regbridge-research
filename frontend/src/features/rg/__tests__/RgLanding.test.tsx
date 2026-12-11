/// <reference types="node" />
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setRgDataSource } from "../api";
import { PAIR_FACTS, SKETCH_EDGES } from "../components/landing/guidelineFacts";
import { FIXTURE_INDEX, fixtureBundle } from "../evaluation/__tests__/fixture";
import { renderRg } from "./renderRg";

// ------------------------------------------------------------------------------------------------
// Helpers
// ------------------------------------------------------------------------------------------------

/** Answers the evaluation routes with the bundle fixture (same shape as the real API), or fails them. */
function stubEvaluationApi(mode: "ok" | "offline" = "ok") {
  const fetchMock = vi.fn((url: string) => {
    if (mode === "offline" && url.includes("/api/v2/rg/evaluation")) return Promise.reject(new Error("offline"));
    let body: unknown = null;
    if (url.endsWith("/api/v2/rg/evaluation")) body = FIXTURE_INDEX;
    else if (url.endsWith("/api/v2/rg/evaluation/gpt-oss-120b")) body = fixtureBundle("gpt-oss-120b");
    else if (url.endsWith("/api/v2/rg/evaluation/beam")) body = fixtureBundle("beam");
    return Promise.resolve(
      new Response(JSON.stringify(body ?? { detail: "not found" }), {
        status: body ? 200 : 404,
        headers: { "Content-Type": "application/json" },
      }),
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function stubReducedMotion(reduce: boolean) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      matches: reduce && query.includes("prefers-reduced-motion: reduce"),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  );
}

async function evaluationSection() {
  return screen.findByRole("region", { name: /Measured against the baselines/ });
}

// ------------------------------------------------------------------------------------------------
// Page
// ------------------------------------------------------------------------------------------------

describe("Landing page", () => {
  beforeEach(() => {
    setRgDataSource("mock");
    stubReducedMotion(true);
  });
  afterEach(() => {
    setRgDataSource(null);
    vi.unstubAllGlobals();
  });

  it("leads with the question, both calls to action and the disclaimer", () => {
    stubEvaluationApi();
    renderRg("/rg");

    expect(
      screen.getByRole("heading", { level: 1, name: /When a reporting guideline changes version, what in your old document still holds\?/ }),
    ).toBeVisible();
    const starts = screen.getAllByRole("link", { name: /Start an analysis/ });
    expect(starts.length).toBeGreaterThanOrEqual(2);
    for (const link of starts) expect(link).toHaveAttribute("href", "/rg/start");
    expect(screen.getByRole("link", { name: "See the evaluation" })).toHaveAttribute("href", "/rg/evaluation");
    expect(screen.getByText(/Research prototype for decision support/)).toBeVisible();

    const banner = screen.getByRole("complementary", { name: "Research prototype disclaimer" });
    expect(banner).toHaveTextContent(/does not certify reporting adequacy, predict journal acceptance, or replace expert review/);

    // Brand and navigation stay where every page has them.
    expect(screen.getByRole("link", { name: "RegBridge home" })).toHaveAttribute("href", "/rg");
    const nav = screen.getByRole("navigation", { name: "RegBridge navigation" });
    expect(within(nav).getByRole("link", { name: "Analyze" })).toHaveAttribute("href", "/rg/start");
    expect(within(nav).getByRole("link", { name: "Evaluation" })).toHaveAttribute("href", "/rg/evaluation");
    expect(within(nav).getByRole("link", { name: "About" })).toHaveAttribute("href", "/rg/about");
    // The home page needs no Home link; every other page has one.
    expect(within(nav).queryByRole("link", { name: "Home" })).toBeNull();
  });

  it("tells the story in labelled sections, ending with what the tool does not do", () => {
    stubEvaluationApi();
    renderRg("/rg");

    for (const name of [/The checklist moved on/, /Three layers/, /A decision for every new item/, /Measured against the baselines/, /See what your old protocol/]) {
      expect(screen.getByRole("region", { name })).toBeInTheDocument();
    }
    const problem = screen.getByRole("region", { name: /The checklist moved on/ });
    expect(within(problem).getByRole("heading", { name: /SPIRIT 2013 → 2025/ })).toBeVisible();
    expect(within(problem).getByRole("heading", { name: /CONSORT 2010 → 2025/ })).toBeVisible();
    expect(within(problem).getByRole("heading", { name: /PRISMA 2009 → 2020/ })).toBeVisible();
    expect(within(problem).getByText("Participant timeline").closest("li")).toHaveTextContent(/Renumbered\s*13\s*becomes\s*18/);

    const sketch = screen.getByRole("figure", { name: /Item 4a is renumbered to 12a/ });
    expect(sketch).toHaveTextContent(/Items 16, 17a and 17b merge into item 26/);

    const limits = screen.getByRole("region", { name: "What it does not do" });
    expect(within(limits).getAllByRole("listitem")).toHaveLength(5);
    expect(limits).toHaveTextContent(/does not predict journal acceptance/);
    expect(limits).toHaveTextContent(/not expert-validated/);

    // Plain system and label names only.
    expect(document.body.textContent).not.toMatch(/\bTier [MHP]\b|\bB-[A-Z]/);
  });

  it("previews one decision with its evidence and labels mock data as mock", async () => {
    stubEvaluationApi();
    renderRg("/rg");

    const card = await screen.findByRole("article", { name: "Example decision" });
    await within(card).findByRole("heading", { name: "Cited legacy text" });
    expect(within(card).getByRole("heading", { name: "Official evidence" })).toBeVisible();
    expect(within(card).getByRole("heading", { name: "Smallest repair" })).toBeVisible();
    const open = within(card).getByRole("link", { name: /Open this analysis/ });
    expect(open.getAttribute("href")).toMatch(/^\/rg\/spirit-2013-2025\/doc\/mock-spirit-prot-0001\?item=/);
  });
});

// ------------------------------------------------------------------------------------------------
// Evaluation numbers
// ------------------------------------------------------------------------------------------------

describe("Landing evaluation highlights", () => {
  beforeEach(() => setRgDataSource("mock"));
  afterEach(() => {
    setRgDataSource(null);
    vi.unstubAllGlobals();
  });

  it("ranks systems by unsafe false-negative rate from the frozen bundle, with scope and model", async () => {
    stubReducedMotion(true);
    stubEvaluationApi();
    renderRg("/rg");

    const section = await evaluationSection();
    const chart = await within(section).findByRole("figure", { name: /Unsafe false-negative rate/ });
    const bars = within(chart).getAllByRole("listitem");
    expect(bars.map((b) => b.querySelector(".rl-bar-name")?.textContent)).toEqual(["Rules-only", "RegBridge", "RAG", "Long-Context"]);
    expect(bars[1]).toHaveTextContent("0.3");
    expect(bars[1]).toHaveTextContent("[0.1, 0.9]");
    expect(bars[0]).toHaveTextContent("[0.0, 0.3]");
    expect(bars[2]).not.toHaveTextContent("to review");
    expect(bars[0]).toHaveTextContent("48.7% to review");

    expect(section).toHaveTextContent("Test set");
    expect(section).toHaveTextContent("31 documents, 1,267 items");
    expect(section).toHaveTextContent("gpt-oss-120b, open-weight");
    expect(section).toHaveTextContent("frozen 2026-12-07");

    const tiles = within(section).getByRole("list", { name: "Other headline metrics for RegBridge" });
    const macro = within(tiles).getByText("Macro-F1").closest("li") as HTMLElement;
    expect(macro).toHaveTextContent("0.741");
    expect(macro).toHaveTextContent(/Best baseline: 0\.282 \(Long-Context\)/);
    // Evidence precision is "—" in this bundle, so no tile is invented for it.
    expect(within(tiles).queryByText("Evidence precision")).toBeNull();

    expect(within(section).getByRole("link", { name: /See the full evaluation/ })).toHaveAttribute("href", "/rg/evaluation");
  });

  it("switches model through a radio group and reads the other bundle", async () => {
    stubReducedMotion(true);
    const fetchMock = stubEvaluationApi();
    renderRg("/rg");

    const section = await evaluationSection();
    const group = await within(section).findByRole("group", { name: "Model" });
    fireEvent.click(within(group).getByRole("radio", { name: "Beam" }));
    await waitFor(() => expect(section).toHaveTextContent("Beam, open-weight"));
    expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith("/api/v2/rg/evaluation/beam"))).toBe(true);
    // The SPIRIT & CONSORT benchmark is pending in this bundle, so no benchmark toggle is offered.
    expect(within(section).queryByRole("group", { name: "Benchmark" })).toBeNull();
  });

  it("counts up and settles on the exact frozen text", async () => {
    stubReducedMotion(false);
    stubEvaluationApi();
    renderRg("/rg");

    const section = await evaluationSection();
    const chart = await within(section).findByRole("figure", { name: /Unsafe false-negative rate/ });
    const longContext = within(chart).getByText("Long-Context").closest("li") as HTMLElement;
    await waitFor(() => expect(longContext.querySelector("[aria-hidden='true']:not(.rl-bar-track)")).toHaveTextContent(/^54\.1$/), {
      timeout: 3000,
    });
    // Screen readers always get the exact text, never the moving figure.
    expect(within(longContext).getByText("54.1", { selector: ".rg-sr-only" })).toBeInTheDocument();
  });

  it("shows an honest unavailable state, with no numbers, when the evaluation API is down", async () => {
    stubReducedMotion(true);
    stubEvaluationApi("offline");
    renderRg("/rg");

    const section = await evaluationSection();
    expect(await within(section).findByText(/Results load from the evaluation service,/)).toBeVisible();
    expect(within(section).getByRole("link", { name: /Go to the evaluation page/ })).toHaveAttribute("href", "/rg/evaluation");
    expect(within(section).queryByRole("figure")).toBeNull();
    expect(section.textContent).not.toMatch(/\d+\.\d/);
  });
});

// ------------------------------------------------------------------------------------------------
// Shell
// ------------------------------------------------------------------------------------------------

describe("Landing shell", () => {
  beforeEach(() => {
    setRgDataSource("mock");
    stubReducedMotion(true);
    stubEvaluationApi();
  });
  afterEach(() => {
    setRgDataSource(null);
    vi.unstubAllGlobals();
  });

  it("is full-bleed with the disclaimer in the footer and a header start button only on the landing route", () => {
    const { container, unmount } = renderRg("/rg");
    expect(container.querySelector(".rg-shell")).toHaveAttribute("data-landing", "true");
    expect(within(screen.getByRole("contentinfo", { name: "Sources and licences" })).getByRole("complementary", { name: "Research prototype disclaimer" })).toBeInTheDocument();
    expect(within(screen.getByRole("banner")).getByRole("link", { name: "Start an analysis" })).toHaveAttribute("href", "/rg/start");
    unmount();

    const other = renderRg("/rg/about");
    expect(other.container.querySelector(".rg-shell")).not.toHaveAttribute("data-landing");
    expect(within(screen.getByRole("contentinfo", { name: "Sources and licences" })).getByRole("complementary", { name: "Research prototype disclaimer" })).toBeInTheDocument();
    expect(within(screen.getByRole("banner")).queryByRole("link", { name: "Start an analysis" })).toBeNull();
  });
});

// ------------------------------------------------------------------------------------------------
// Crosswalk examples are real
// ------------------------------------------------------------------------------------------------

// Vitest runs from frontend/; the guideline data lives at the repository root.
const GUIDELINES = resolve(process.cwd(), "..", "data", "guidelines");
const read = (pair: string, file: string) => readFileSync(resolve(GUIDELINES, pair, file), "utf8").replace(/\r\n/g, "\n");
const pairData = (pair: string, old: string, next: string) => ({
  crosswalk: read(pair, "crosswalk.yaml"),
  oldItems: read(pair, "items_old.yaml"),
  newItems: read(pair, "items_new.yaml"),
  old,
  new: next,
});
const DATA = {
  "spirit-2013-2025": pairData("spirit-2013-2025", "SPIRIT-2013", "SPIRIT-2025"),
  "consort-2010-2025": pairData("consort-2010-2025", "CONSORT-2010", "CONSORT-2025"),
  "prisma-2009-2020": pairData("prisma-2009-2020", "PRISMA-2009", "PRISMA-2020"),
};
const consortCrosswalk = DATA["consort-2010-2025"].crosswalk;

/** The YAML block of one list entry (`- id: <id>` up to the next top-level entry). */
function block(yaml: string, id: string): string {
  const start = yaml.indexOf(`- id: ${id}\n`);
  expect(start, `${id} is in the YAML`).toBeGreaterThanOrEqual(0);
  const next = yaml.indexOf("\n- id: ", start + 1);
  return yaml.slice(start, next === -1 ? undefined : next);
}

function field(text: string, name: string): string {
  const match = new RegExp(`^  ${name}: (.*)$`, "m").exec(text);
  return (match?.[1] ?? "").trim().replace(/^'(.*)'$/, "$1").replace(/''/g, "'");
}

describe("Landing crosswalk examples match data/guidelines", () => {
  it.each(PAIR_FACTS.map((p) => [p.pairId, p] as const))("%s", (pairId, pair) => {
    const data = DATA[pairId];
    expect(data.crosswalk.match(/^- id: /gm)).toHaveLength(
      Object.values(pair.changes).reduce((a, b) => a + (b ?? 0), 0),
    );
    for (const [type, count] of Object.entries(pair.changes)) {
      expect(data.crosswalk.match(new RegExp(`^  change_type: ${type}$`, "gm")) ?? [], `${pairId} ${type}`).toHaveLength(count);
    }
    expect(data.oldItems.match(/^- id: /gm)).toHaveLength(pair.itemsOld);
    expect(data.newItems.match(/^- id: /gm)).toHaveLength(pair.itemsNew);

    for (const example of pair.examples) {
      const edges = example.edges.map((id) => block(data.crosswalk, id));
      for (const edge of edges) expect(field(edge, "change_type")).toBe(example.change);
      const olds = new Set(edges.map((e) => field(e, "old_item")));
      const news = new Set(edges.map((e) => field(e, "new_item")));
      expect([...olds].sort()).toEqual(example.from.length ? example.from.map((n) => `${data.old}:${n}`).sort() : ["null"]);
      expect([...news].sort()).toEqual(example.to.map((n) => `${data.new}:${n}`).sort());
      for (const n of example.to) expect(field(block(data.newItems, `${data.new}:${n}`), "topic")).toBe(example.topic);
    }
  });

  it("the how-it-works sketch draws hard, source-verified CONSORT edges only", () => {
    for (const edge of SKETCH_EDGES) {
      const text = block(consortCrosswalk, edge.id);
      expect(field(text, "old_item")).toBe(edge.from ? `CONSORT-2010:${edge.from}` : "null");
      expect(field(text, "new_item")).toBe(`CONSORT-2025:${edge.to}`);
      expect(field(text, "change_type")).toBe(edge.change);
      expect(field(text, "enforcement_mode")).toBe("hard");
      expect(field(text, "review_status")).toBe("source_verified");
    }
  });
});

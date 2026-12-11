import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation, useSearchParams } from "react-router-dom";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { setRgDataSource } from "../api";
import { GraphExplorer } from "../components/graph/GraphExplorer";
import {
  READABLE_ZOOM,
  applyFilters,
  buildIndex,
  layoutGraph,
  pathForKey,
  searchGraph,
  startViewport,
  viewportFor,
} from "../components/graph/model";
import { makeNames, sentenceNumber } from "../components/graph/names";
import graphCss from "../graph.css?raw";
import { buildCatalogue } from "../items";
import type { AnalysisResult, GraphView, ItemDecision, PairDetail, RGDocument } from "../types";

// React Flow measures with ResizeObserver and reads transforms with DOMMatrixReadOnly; jsdom has neither.
beforeAll(() => {
  if (typeof globalThis.ResizeObserver === "undefined") {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as unknown as typeof ResizeObserver;
  }
  if (typeof globalThis.DOMMatrixReadOnly === "undefined") {
    globalThis.DOMMatrixReadOnly = class {
      m22 = 1;
      constructor(transform?: string) {
        const scale = transform?.match(/scale\(([0-9.]+)\)/)?.[1];
        this.m22 = scale ? Number(scale) : 1;
      }
    } as unknown as typeof DOMMatrixReadOnly;
  }
});

const GRAPH: GraphView = {
  nodes: [
    { id: "old:SPIRIT-2013:1", kind: "item_old", label: "SPIRIT-2013 1", data: { item_id: "SPIRIT-2013:1", number: "1", section: "Administrative information", version: "SPIRIT-2013" } },
    { id: "old:SPIRIT-2013:2", kind: "item_old", label: "SPIRIT-2013 2", data: { item_id: "SPIRIT-2013:2", number: "2", section: "Administrative information", version: "SPIRIT-2013" } },
    { id: "old:SPIRIT-2013:9", kind: "item_old", label: "SPIRIT-2013 9", data: { item_id: "SPIRIT-2013:9", number: "9", section: "Methods", version: "SPIRIT-2013" } },
    { id: "new:SPIRIT-2025:1", kind: "item_new", label: "SPIRIT-2025 1", data: { item_id: "SPIRIT-2025:1", number: "1", section: "Administrative information", version: "SPIRIT-2025" } },
    { id: "new:SPIRIT-2025:3", kind: "item_new", label: "SPIRIT-2025 3", data: { item_id: "SPIRIT-2025:3", number: "3", section: "Administrative information", version: "SPIRIT-2025" } },
    { id: "new:SPIRIT-2025:5", kind: "item_new", label: "SPIRIT-2025 5", data: { item_id: "SPIRIT-2025:5", number: "5", section: "Open science", version: "SPIRIT-2025" } },
    { id: "void", kind: "void", label: "(none)", data: {} },
    { id: "sent:s0001", kind: "sentence", label: "s0001", data: { sid: "s0001", section: "Title" } },
    { id: "sent:s0002", kind: "sentence", label: "s0002", data: { sid: "s0002", section: "Methods" } },
    { id: "sent:s0003", kind: "sentence", label: "s0003", data: { sid: "s0003", section: "Methods" } },
    {
      id: "ev:xw-1",
      kind: "evidence",
      label: "Appendix 2, row 1",
      data: { source_id: "spirit2025-bmj", locator: "Appendix 2, row 1", quote: "Title item reworded" },
    },
    { id: "pat:stale-unversioned", kind: "stale_pattern", label: "Checklist named without a version", data: { pattern_id: "stale-unversioned", effective_mode: "advisory" } },
  ],
  edges: [
    {
      id: "xw-1",
      source: "old:SPIRIT-2013:1",
      target: "new:SPIRIT-2025:1",
      kind: "REVISED",
      data: {
        edge_id: "xw-1",
        effective_mode: "advisory",
        declared_mode: "hard",
        pending_adjudication: true,
        review_status: "candidate",
        verification_basis: "direct_standard_encoding",
        enforcement_mode: "advisory",
      },
    },
    {
      id: "xw-2",
      source: "old:SPIRIT-2013:2",
      target: "new:SPIRIT-2025:3",
      kind: "RENUMBERED",
      data: { edge_id: "xw-2", effective_mode: "hard", declared_mode: "hard", pending_adjudication: false, review_status: "source_verified" },
    },
    { id: "xw-3", source: "void", target: "new:SPIRIT-2025:5", kind: "ADDED", data: { edge_id: "xw-3", review_status: "candidate" } },
    { id: "xw-4", source: "old:SPIRIT-2013:9", target: "void", kind: "REMOVED", data: { edge_id: "xw-4", review_status: "candidate" } },
    { id: "tag:s0001:SPIRIT-2013:1", source: "sent:s0001", target: "old:SPIRIT-2013:1", kind: "TAGGED_AS", data: { confidence: 0.8, review_status: "candidate" } },
    { id: "tag:s0002:SPIRIT-2013:2", source: "sent:s0002", target: "old:SPIRIT-2013:2", kind: "TAGGED_AS", data: { confidence: 0.7, review_status: "candidate" } },
    { id: "tag:s0003:SPIRIT-2013:2", source: "sent:s0003", target: "old:SPIRIT-2013:2", kind: "TAGGED_AS", data: { confidence: 0.6, review_status: "candidate" } },
    { id: "sup:s0003:SPIRIT-2025:5", source: "sent:s0003", target: "new:SPIRIT-2025:5", kind: "SUPPORTS", data: { verdict: "partial", review_status: "candidate" } },
    { id: "pat:s0002:stale-unversioned", source: "sent:s0002", target: "pat:stale-unversioned", kind: "MATCHES_PATTERN", data: { match: "the SPIRIT checklist" } },
  ],
};

function decision(partial: Partial<ItemDecision> & Pick<ItemDecision, "decision">): ItemDecision {
  return {
    pair_id: "spirit-2013-2025",
    doc_id: "doc-1",
    target_item: null,
    legacy_item: null,
    change_type: null,
    severity: "informational",
    evidence_sids: [],
    standard_evidence: [],
    rule_ids: [],
    rationale: "",
    repair: { action_code: "NO_CHANGE", description: "" },
    confidence: 0.9,
    abstained: false,
    abstain_reason: null,
    human_review_required: false,
    trace: [],
    crosswalk_edge_ids: [],
    ...partial,
  };
}

const DECISIONS: ItemDecision[] = [
  decision({ target_item: "SPIRIT-2025:1", legacy_item: "SPIRIT-2013:1", change_type: "REVISED", decision: "REUSE_AS_IS", evidence_sids: ["s0001"], rule_ids: ["RG-XW-REVISED"], crosswalk_edge_ids: ["xw-1"] }),
  decision({ target_item: "SPIRIT-2025:3", legacy_item: "SPIRIT-2013:2", change_type: "RENUMBERED", decision: "REUSE_WITH_NEW_CONTEXT", evidence_sids: ["s0002", "s0003"], crosswalk_edge_ids: ["xw-2"] }),
  decision({ target_item: "SPIRIT-2025:5", change_type: "ADDED", decision: "ADD_REQUIRED_CONTENT", severity: "high", crosswalk_edge_ids: ["xw-3"] }),
  decision({ legacy_item: "SPIRIT-2013:9", change_type: "REMOVED", decision: "DO_NOT_REUSE", crosswalk_edge_ids: ["xw-4"] }),
];

const RESULT: AnalysisResult = {
  analysis_id: "a-1",
  system_id: "regbridge",
  doc_id: "doc-1",
  pair_id: "spirit-2013-2025",
  decisions: DECISIONS,
  tagging: [],
  graph: GRAPH,
  usage: { requests: 0, input_tokens: 0, output_tokens: 0, latency_ms: 0 },
  config_digest: "x",
  execution_status: "completed",
};

const item = (id: string, number: string, topic: string) => ({ id, number, topic, text: `${topic} requirement text.` });
const PAIR = {
  pair_id: "spirit-2013-2025",
  items_old: [item("SPIRIT-2013:1", "1", "Title"), item("SPIRIT-2013:2", "2", "Trial registration"), item("SPIRIT-2013:9", "9", "Study settings")],
  items_new: [
    item("SPIRIT-2025:1", "1", "Title and structured summary"),
    item("SPIRIT-2025:3", "3", "Trial registration"),
    item("SPIRIT-2025:5", "5", "Data sharing"),
  ],
  crosswalk: [],
} as unknown as PairDetail;

const DOC: RGDocument = {
  doc_id: "doc-1",
  pair_id: "spirit-2013-2025",
  doc_type: "protocol",
  source: {},
  sentences: [1, 2, 3, 4, 5].map((n) => ({ sid: `s000${n}`, section: n === 1 ? "Title" : "Methods", text: `Sentence text number ${n}.` })),
};

beforeEach(() => {
  setRgDataSource("api");
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      if (url.endsWith("/pairs/spirit-2013-2025")) return Promise.resolve(new Response(JSON.stringify(PAIR), { status: 200 }));
      if (url.endsWith("/documents/doc-1")) return Promise.resolve(new Response(JSON.stringify(DOC), { status: 200 }));
      return Promise.resolve(new Response("{}", { status: 404 }));
    }),
  );
});
afterEach(() => {
  setRgDataSource(null);
  vi.unstubAllGlobals();
});

/** The page's contract: `?item=` holds the selected decision; onSelectItem sets it. */
function Harness({ result, onSelectItem }: { result: AnalysisResult; onSelectItem: (key: string) => void }) {
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  return (
    <>
      <GraphExplorer
        result={result}
        selectedItemKey={params.get("item")}
        onSelectItem={(key) => {
          onSelectItem(key);
          setParams(
            (current) => {
              const next = new URLSearchParams(current);
              next.set("item", key);
              return next;
            },
            { replace: true },
          );
        }}
      />
      <output data-testid="url">{location.search}</output>
    </>
  );
}

function renderExplorer(selectedItemKey: string | null = null, result: AnalysisResult = RESULT) {
  const onSelectItem = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const search = `?tab=graph${selectedItemKey ? `&item=${encodeURIComponent(selectedItemKey)}` : ""}`;
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/g${search}`]}>
        <Routes>
          <Route path="/g" element={<Harness result={result} onSelectItem={onSelectItem} />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...view, onSelectItem };
}

function url(): URLSearchParams {
  return new URLSearchParams(screen.getByTestId("url").textContent ?? "");
}

function canvasNode(id: string): HTMLElement {
  const element = document.querySelector<HTMLElement>(`.react-flow__node[data-id="${id}"]`);
  if (!element) throw new Error(`node ${id} not rendered`);
  return element;
}

/** Waits until the checklist names from GET /pairs have reached the canvas. */
async function namesLoaded() {
  await waitFor(() => expect(canvasNode("new:SPIRIT-2025:3")).toHaveAccessibleName(/SPIRIT 2025 item 3, Trial registration/));
}

describe("graph model", () => {
  it("lays out document sections, old items and new items in three columns and splits the void node", () => {
    const index = buildIndex(RESULT);
    const layout = layoutGraph(index, new Set());
    const column = (id: string) => layout.nodeById.get(id)?.column;
    expect(column("section:0")).toBe(0);
    expect(column("old:SPIRIT-2013:1")).toBe(1);
    expect(column("new:SPIRIT-2025:3")).toBe(2);
    expect(column("void:added")).toBe(1);
    expect(column("void:removed")).toBe(2);
    expect(index.oldVersion).toBe("SPIRIT 2013");
    expect(index.sections.map((section) => section.name)).toEqual(["Title", "Methods"]);
    // Evidence is attached to its change edge, not drawn as a floating node.
    expect(layout.nodeById.has("ev:xw-1")).toBe(false);
    expect(index.evidenceByEdge.get("xw-1")?.data.quote).toBe("Title item reworded");
  });

  it("groups sentence links by section until the section is expanded", () => {
    const index = buildIndex(RESULT);
    const grouped = layoutGraph(index, new Set());
    const methodsTags = grouped.edges.find((edge) => edge.source === "section:1" && edge.kind === "TAGGED_AS");
    expect(methodsTags?.members).toHaveLength(2);
    const expanded = layoutGraph(index, new Set(["section:1"]));
    expect(expanded.nodeById.has("sent:s0002")).toBe(true);
    expect(expanded.edges.filter((edge) => edge.kind === "TAGGED_AS" && edge.target === "old:SPIRIT-2013:2")).toHaveLength(2);
  });

  it("traces a decision path from its evidence sentences through the change edge", () => {
    const index = buildIndex(RESULT);
    const path = pathForKey(index, "SPIRIT-2025:3");
    expect(path && [...path.nodes].sort()).toEqual(["new:SPIRIT-2025:3", "old:SPIRIT-2013:2", "sent:s0002", "sent:s0003"]);
    expect(path?.edges.has("xw-2")).toBe(true);
    expect(path?.edges.has("tag:s0002:SPIRIT-2013:2")).toBe(true);
    const removed = pathForKey(index, "removed:SPIRIT-2013:9");
    expect(removed?.nodes.has("void:removed")).toBe(true);
  });

  it("handles minimal payloads with bare ids and dangling ADDED/REMOVED endpoints", () => {
    const index = buildIndex({
      pair_id: "consort-2010-2025",
      decisions: [],
      graph: {
        nodes: [{ id: "CONSORT-2025:2", kind: "item_new", label: "CONSORT-2025:2" }],
        edges: [{ id: "e1", source: "ADDED:CONSORT-2025:2", target: "CONSORT-2025:2", kind: "ADDED" }],
      },
    });
    expect(index.nodes.get("void:added")?.label).toBe("Not in CONSORT 2010");
    expect(index.edges[0]?.source).toBe("void:added");
    // Bare baseline ids still get item names.
    const names = makeNames(index, buildCatalogue({ items_old: [], items_new: [{ id: "CONSORT-2025:2", number: "2", topic: "Abstract", text: "" }] }));
    expect(names.short("CONSORT-2025:2")).toBe("2 · Abstract");
  });

  it("filters change types and mutes the items they leave unconnected", () => {
    const index = buildIndex(RESULT);
    const layout = layoutGraph(index, new Set());
    const visible = applyFilters(layout, { hiddenNodes: new Set(), hiddenLinks: new Set(["RENUMBERED"]) });
    expect(visible.edges.some((edge) => edge.id === "xw-2")).toBe(false);
    expect(visible.muted.has("new:SPIRIT-2025:3")).toBe(true);
    expect(visible.muted.has("new:SPIRIT-2025:1")).toBe(false);
  });

  it("searches items by number or name, sentences and mapping ids", () => {
    const index = buildIndex(RESULT);
    const names = makeNames(index, buildCatalogue(PAIR));
    expect(searchGraph(index, "s0002")[0]?.id).toBe("sent:s0002");
    expect(searchGraph(index, "SPIRIT-2025 5")[0]?.id).toBe("new:SPIRIT-2025:5");
    expect(searchGraph(index, "xw-2").some((hit) => hit.type === "edge" && hit.id === "xw-2")).toBe(true);
    const byName = searchGraph(index, "data sharing", 8, names);
    expect(byName[0]).toMatchObject({ id: "new:SPIRIT-2025:5", label: "5 · Data sharing" });
  });

  it("names items by number and checklist name, and sentences by number", () => {
    const index = buildIndex(RESULT);
    const names = makeNames(index, buildCatalogue(PAIR), new Map([["s0002", "Some text."]]));
    expect(names.short("new:SPIRIT-2025:3")).toBe("3 · Trial registration");
    expect(names.withYear("old:SPIRIT-2013:9")).toBe("2013 item 9 · Study settings");
    expect(names.accessible("new:SPIRIT-2025:1")).toBe("SPIRIT 2025 item 1, Title and structured summary");
    expect(names.short("sent:s0002")).toBe("Sentence 2");
    expect(names.sentenceText("sent:s0002")).toBe("Some text.");
    expect(sentenceNumber("s0188")).toBe("188");
    // Without the catalogue (still loading), items fall back to their number.
    expect(makeNames(index, buildCatalogue(null)).short("new:SPIRIT-2025:3")).toBe("3");
  });

  it("never zooms below a readable level to fit a tall path, and centres it instead", () => {
    const box = { width: 900, height: 600 };
    const tall = viewportFor({ x: 0, y: 0, width: 1070, height: 4000 }, box);
    expect(tall.zoom).toBe(READABLE_ZOOM);
    expect(tall.fits).toBe(false);
    // The bounds' centre sits in the middle of the canvas.
    expect(tall.x + 535 * tall.zoom).toBeCloseTo(450);
    expect(tall.y + 2000 * tall.zoom).toBeCloseTo(300);
    const small = viewportFor({ x: 330, y: 0, width: 740, height: 60 }, box);
    expect(small.fits).toBe(true);
    expect(small.zoom).toBeGreaterThanOrEqual(READABLE_ZOOM);
    expect(small.zoom).toBeLessThanOrEqual(1.1);
    const start = startViewport(1070, { width: 600, height: 500 }, 76);
    expect(start.zoom).toBe(READABLE_ZOOM);
    expect(start.x).toBe(24);
    expect(READABLE_ZOOM * 13).toBeGreaterThanOrEqual(10);
  });
});

describe("GraphExplorer", () => {
  it("shows item numbers and checklist names on nodes, with full names for screen readers", async () => {
    renderExplorer();
    expect(screen.getByText("Legacy document")).toBeInTheDocument();
    expect(screen.getByText("SPIRIT 2013 checklist")).toBeInTheDocument();
    expect(screen.getByText("SPIRIT 2025 checklist")).toBeInTheDocument();
    await namesLoaded();
    expect(within(canvasNode("new:SPIRIT-2025:3")).getByText("Trial registration")).toBeInTheDocument();
    expect(within(canvasNode("new:SPIRIT-2025:3")).getByText("3")).toBeInTheDocument();
    expect(canvasNode("new:SPIRIT-2025:3").querySelector("[title]")).toHaveAttribute("title", "2025 item 3 · Trial registration");
    expect(canvasNode("new:SPIRIT-2025:5")).toHaveAccessibleName(/Decision: Add required content/);
    // Removed items read in plain words, not "Do not reuse".
    expect(canvasNode("old:SPIRIT-2013:9")).toHaveAccessibleName(/Decision: No matching 2025 item/);
  });

  it("says how many of the document's sentences the graph draws", async () => {
    renderExplorer();
    expect(await screen.findByText(/out of 5 in the document/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show the 3 linked sentences" })).toBeInTheDocument();
    expect(screen.getByText("2 sections · 3 of 5 sentences linked")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Document\s*3 of 5 sentences linked/ })).toBeInTheDocument();
  });

  it("explains the mapping lines in plain words, without internal status codes", () => {
    renderExplorer();
    const summary = screen.getByText(/join old items to new items/);
    expect(summary).toHaveTextContent("4 mapping lines join old items to new items, from the official alignment table: 3 proposed, 1 checked against the official source; 1 waiting for team review");
    expect(summary).not.toHaveTextContent(/candidate|adjudicat|source_verified/);
  });

  it("opens a mapping line's details with plain status, official evidence and technical details", async () => {
    const { onSelectItem } = renderExplorer();
    await namesLoaded();
    fireEvent.click(screen.getByRole("button", { name: "List" }));
    fireEvent.click(screen.getByRole("button", { name: /^Revised: 2013 item 1 · Title to 2025 item 1/ }));
    const panel = screen.getByTestId("graph-panel");
    expect(within(panel).getByRole("heading", { name: "Revised" })).toHaveFocus();
    expect(within(panel).getByText("Proposed")).toBeInTheDocument();
    expect(within(panel).getByText(/Recorded as official alignment; used as team interpretation until the research/)).toBeInTheDocument();
    expect(within(panel).getByText("Copied directly from the official alignment table")).toBeInTheDocument();
    expect(within(panel).getByText("Appendix 2, row 1")).toBeInTheDocument();
    expect(within(panel).getByText("Title item reworded")).toBeInTheDocument();
    // Internal ids sit behind a closed "Technical details" disclosure.
    const technical = within(panel).getByText("Technical details").closest("details") as HTMLDetailsElement;
    expect(technical.open).toBe(false);
    expect(within(technical).getByText("RG-XW-REVISED")).toBeInTheDocument();
    expect(within(technical).getByText("spirit2025-bmj")).toBeInTheDocument();

    fireEvent.click(within(panel).getByRole("button", { name: /^Highlight the path for SPIRIT 2025 item 1/ }));
    expect(onSelectItem).toHaveBeenCalledWith("SPIRIT-2025:1");
    expect(url().get("item")).toBe("SPIRIT-2025:1");
    fireEvent.click(within(panel).getByRole("button", { name: /^Open the decision for SPIRIT 2025 item 1.* in the Decisions tab$/ }));
    expect(url().get("item")).toBe("SPIRIT-2025:1");
    expect(url().get("tab")).toBeNull();
  });

  it("opens a node with Enter, moves focus to the panel heading, and closes with Escape", async () => {
    renderExplorer();
    await namesLoaded();
    const node = canvasNode("new:SPIRIT-2025:3");
    node.focus();
    fireEvent.keyDown(node, { key: "Enter" });
    const panel = screen.getByRole("complementary", { name: "2025 item 3 · Trial registration" });
    expect(within(panel).getByRole("heading", { name: "2025 item 3 · Trial registration" })).toHaveFocus();
    expect(screen.getByTestId("graph-selection-status")).toHaveTextContent("Details open: 3 · Trial registration");
    expect(within(panel).getByText("Trial registration requirement text.")).toBeInTheDocument();
    expect(within(panel).getByText("Reuse in new location")).toBeInTheDocument();
    expect(canvasNode("new:SPIRIT-2025:3")).toHaveAttribute("aria-current", "true");
    fireEvent.keyDown(panel, { key: "Escape" });
    expect(screen.queryByTestId("graph-panel")).not.toBeInTheDocument();
  });

  it("returns focus to the node on close without scrolling the page", () => {
    renderExplorer();
    const node = canvasNode("new:SPIRIT-2025:3");
    node.focus();
    fireEvent.keyDown(node, { key: "Enter" });
    const focus = vi.spyOn(HTMLElement.prototype, "focus");
    try {
      fireEvent.keyDown(screen.getByTestId("graph-panel"), { key: "Escape" });
      const calls = focus.mock.calls;
      expect(calls.length).toBeGreaterThan(0);
      expect(calls.every(([options]) => options?.preventScroll === true)).toBe(true);
      expect(canvasNode("new:SPIRIT-2025:3")).toHaveFocus();
    } finally {
      focus.mockRestore();
    }
  });

  it("moves focus to the panel heading when a node is clicked", async () => {
    renderExplorer();
    fireEvent.click(canvasNode("old:SPIRIT-2013:2"));
    const panel = await screen.findByTestId("graph-panel");
    expect(within(panel).getByRole("heading", { level: 3 })).toHaveFocus();
  });

  it("moves focus along the graph with arrow keys", () => {
    renderExplorer();
    const first = canvasNode("old:SPIRIT-2013:1");
    first.focus();
    fireEvent.keyDown(first, { key: "ArrowDown" });
    expect(canvasNode("old:SPIRIT-2013:2")).toHaveFocus();
    fireEvent.keyDown(canvasNode("old:SPIRIT-2013:2"), { key: "ArrowLeft" });
    expect(canvasNode("section:1")).toHaveFocus();
  });

  it("highlights the selected decision's path, explains the grey, and clears it with a button", async () => {
    renderExplorer("SPIRIT-2025:3");
    await namesLoaded();
    expect(canvasNode("new:SPIRIT-2025:3")).toHaveAccessibleName(/On the highlighted path/);
    expect(canvasNode("old:SPIRIT-2013:2").querySelector("[data-state='path']")).not.toBeNull();
    expect(canvasNode("new:SPIRIT-2025:1").querySelector("[data-state='dim']")).not.toBeNull();
    const bar = screen.getByRole("region", { name: "Highlighted path" });
    expect(bar).toHaveTextContent("Path for 3 · Trial registration · Reuse in new location");
    expect(bar).toHaveTextContent("Grey: not on this item’s path.");
    expect(screen.getByTestId("graph-path-status")).toHaveTextContent("Highlighting the path for SPIRIT 2025 item 3, Trial registration");

    fireEvent.click(within(bar).getByRole("button", { name: "Clear highlight" }));
    expect(url().get("item")).toBeNull();
    expect(url().get("tab")).toBe("graph");
    expect(screen.queryByRole("region", { name: "Highlighted path" })).toBeNull();
    expect(document.querySelector(".rg-gx-node[data-state='dim']")).toBeNull();
    expect(screen.getByTestId("graph-path-status")).toHaveTextContent("Highlight cleared");
  });

  it("clears the highlight with Escape once no panel is open", () => {
    renderExplorer("SPIRIT-2025:3");
    const node = canvasNode("new:SPIRIT-2025:3");
    node.focus();
    fireEvent.keyDown(node, { key: "Enter" });
    fireEvent.keyDown(screen.getByTestId("graph-panel"), { key: "Escape" });
    // The first Escape closed the panel; the path is still highlighted.
    expect(url().get("item")).toBe("SPIRIT-2025:3");
    fireEvent.keyDown(canvasNode("new:SPIRIT-2025:1"), { key: "Escape" });
    expect(url().get("item")).toBeNull();
  });

  it("keeps dimmed nodes legible: grey at half strength, not faded out", () => {
    expect(graphCss).toMatch(/\.rg-gx-node\[data-state="dim"\] \{ opacity: 0\.5; \}/);
    expect(graphCss).toMatch(/focus-visible \.rg-gx-node\[data-state="dim"\],[\s\S]*?\{ opacity: 1; \}/);
  });

  it("leaves the plain mouse wheel to the page and zooms only with Ctrl", () => {
    renderExplorer();
    const pane = document.querySelector<HTMLElement>(".react-flow__renderer");
    expect(pane).not.toBeNull();
    // fireEvent returns false when a listener called preventDefault (the wheel was captured).
    expect(fireEvent.wheel(pane as HTMLElement, { deltaY: 120 })).toBe(true);
    expect(fireEvent.wheel(pane as HTMLElement, { deltaY: -120, ctrlKey: true })).toBe(false);
    expect(screen.getByText(/scroll or pinch to zoom/)).toBeInTheDocument();
  });

  it("shows the same graph as tables in the List view, with names and the path marked", async () => {
    renderExplorer("SPIRIT-2025:3");
    await namesLoaded();
    fireEvent.click(screen.getByRole("button", { name: "List" }));
    const list = screen.getByTestId("graph-list");
    expect(within(list).getByRole("heading", { name: "Old → new checklist mapping (4)" })).toBeInTheDocument();
    const row = within(list).getByRole("button", { name: /^Renumbered: 2013 item 2 · Trial registration to 2025 item 3 · Trial registration$/ }).closest("tr");
    expect(row).toHaveAttribute("data-path", "true");
    expect(within(row as HTMLElement).getByText("On path")).toBeInTheDocument();
    expect(within(list).getByText("Checklist items and wording checks (9)")).toBeInTheDocument();
    expect(within(list).getByText("Linked sentences (5 links)")).toBeInTheDocument();
    const itemButton = within(list).getByRole("button", { name: "SPIRIT 2025 item 5, Data sharing" });
    expect(itemButton).toHaveTextContent("5 · Data sharing");
    fireEvent.click(itemButton);
    expect(itemButton).toHaveAttribute("aria-current", "true");
  });

  it("opens the List view by default on a narrow window", () => {
    const original = window.matchMedia;
    window.matchMedia = vi.fn((query: string) => ({
      matches: query.includes("max-width"),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })) as unknown as typeof window.matchMedia;
    try {
      renderExplorer();
      expect(screen.getByRole("button", { name: "List" })).toHaveAttribute("aria-pressed", "true");
      expect(screen.getByTestId("graph-list")).toBeInTheDocument();
    } finally {
      window.matchMedia = original;
    }
  });

  it("uses legend chips as a 'show only' filter, with a Show all reset", () => {
    renderExplorer();
    const only = screen.getByRole("group", { name: "Show only these mapping types" });
    const renumbered = within(only).getByRole("button", { name: /Renumbered\s*1/ });
    expect(renumbered).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(renumbered);
    expect(renumbered).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText(/Showing only: Renumbered\. Other lines are hidden\./)).toHaveAttribute("role", "status");
    fireEvent.click(screen.getByRole("button", { name: "List" }));
    const list = screen.getByTestId("graph-list");
    expect(within(list).getByRole("heading", { name: "Old → new checklist mapping (1)" })).toBeInTheDocument();
    expect(within(list).getByText("Linked sentences (0 links)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(within(list).getByRole("heading", { name: "Old → new checklist mapping (4)" })).toBeInTheDocument();
  });

  it("hides and shows a column with its chip", () => {
    renderExplorer();
    const columns = screen.getByRole("group", { name: "Columns" });
    const documentChip = within(columns).getByRole("button", { name: /Document/ });
    expect(documentChip).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(documentChip);
    expect(documentChip).toHaveAttribute("aria-pressed", "false");
    expect(document.querySelector('.react-flow__node[data-id="section:0"]')).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(document.querySelector('.react-flow__node[data-id="section:0"]')).not.toBeNull();
  });

  it("finds a sentence by search, shows its section's sentences and opens it with its text", async () => {
    renderExplorer();
    await screen.findByText(/out of 5 in the document/);
    const input = screen.getByRole("combobox", { name: "Find in graph" });
    fireEvent.change(input, { target: { value: "s0002" } });
    expect(screen.getByRole("option", { name: /Sentence 2/ })).toBeInTheDocument();
    fireEvent.keyDown(input, { key: "Enter" });
    const panel = screen.getByTestId("graph-panel");
    expect(within(panel).getByRole("heading", { name: "Sentence 2" })).toBeInTheDocument();
    expect(within(panel).getByText("Sentence text number 2.")).toBeInTheDocument();
    expect(document.querySelector('.react-flow__node[data-id="sent:s0002"]')).not.toBeNull();
  });

  it("explains an empty graph instead of drawing a blank canvas", () => {
    renderExplorer(null, { ...RESULT, analysis_id: "empty", graph: { nodes: [], edges: [] } });
    expect(screen.getByText("This result carries no version graph.")).toBeInTheDocument();
  });

  it("drops the travelling pulse and entry animation under reduced motion", () => {
    const matchMedia = vi.fn((query: string) => ({
      matches: query.includes("reduce"),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    const original = window.matchMedia;
    window.matchMedia = matchMedia as unknown as typeof window.matchMedia;
    try {
      renderExplorer("SPIRIT-2025:3");
      expect(document.querySelector(".rg-gx-edge-pulse")).toBeNull();
      expect(document.querySelector("[data-entering]")).toBeNull();
    } finally {
      window.matchMedia = original;
    }
  });

  it("stops the entry choreography after it has played", () => {
    vi.useFakeTimers();
    try {
      renderExplorer();
      expect(document.querySelector(".rg-gx-node[data-entering]")).not.toBeNull();
      act(() => {
        vi.advanceTimersByTime(2000);
      });
      expect(document.querySelector(".rg-gx-node[data-entering]")).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { normaliseComparison, setRgDataSource } from "../api";
import { setAnalysisProgressInstant } from "../components/analyze/replay";
import { MOCK_SPIRIT_COMPARISON, MOCK_SPIRIT_DOC, MOCK_SPIRIT_RESULT } from "../mocks/data";
import { renderRg } from "./renderRg";

const SPIRIT_DOC = "/rg/spirit-2013-2025/doc/mock-spirit-prot-0001";

// The graph session owns GraphExplorer; these page tests exercise only its props contract.
vi.mock("../components/graph/GraphExplorer", () => ({
  GraphExplorer: ({ selectedItemKey, onSelectItem }: { selectedItemKey: string | null; onSelectItem: (key: string) => void }) => (
    <div>
      <p>Graph stub, selected {selectedItemKey ?? "none"}</p>
      <button type="button" onClick={() => onSelectItem("SPIRIT-2025:28")}>Select merged edge</button>
    </div>
  ),
}));

/** The cards section, where every decision card lives. */
async function findCards() {
  return screen.findByRole("region", { name: "Decisions per item" });
}

/** The item panel's own Technical details (the mapping figure has a smaller one of its own). */
function techDetails(panel: HTMLElement) {
  return panel.querySelector<HTMLDetailsElement>("details.rgr-tech") as HTMLDetailsElement;
}

function cardButtons(cards: HTMLElement) {
  return within(cards).queryAllByRole("button").filter((button) => button.hasAttribute("data-item-open"));
}

describe("RG demo with mock data", () => {
  beforeEach(() => {
    setRgDataSource("mock");
    setAnalysisProgressInstant(true);
  });
  afterEach(() => {
    setRgDataSource(null);
    setAnalysisProgressInstant(false);
  });

  it("walks the critical journey: pair, document, decisions, evidence, citation, and back", async () => {
    renderRg("/rg/start");

    expect(await screen.findByRole("heading", { name: /Can this legacy text be reused/ })).toBeVisible();
    expect(screen.getByRole("complementary", { name: "Research prototype disclaimer" })).toBeVisible();
    expect(screen.getByRole("contentinfo", { name: "Sources and licences" })).toHaveTextContent("CC BY-SA 4.0");

    fireEvent.click(screen.getByRole("radio", { name: /SPIRIT 2013 → 2025/ }));
    fireEvent.click(await screen.findByRole("radio", { name: /Home exercise after hip fracture/ }));
    fireEvent.click(screen.getByRole("button", { name: /Open analysis/ }));

    expect(await screen.findByRole("heading", { level: 1, name: /Home exercise after hip fracture/ })).toBeVisible();
    expect(screen.getByRole("list", { name: "Analysis details" })).toHaveTextContent("Saved analysis · made with the offline test model");
    expect(
      await screen.findByRole("heading", { level: 2, name: "3 to write or change, 2 to decide, 2 to report under a new number" }),
    ).toBeVisible();
    expect(screen.getByText("13 rows: 12 SPIRIT 2025 items, plus 1 old item with no new counterpart.")).toBeVisible();
    expect(screen.getByText(/the model could not decide on 1 item/)).toBeVisible();

    const cards = await findCards();
    // "No change expected" and old items with no new counterpart start collapsed.
    expect(cardButtons(cards)).toHaveLength(7);

    // Open the abstained item from its card.
    const opener = within(cards).getByRole("button", { name: "SPIRIT 2025 item 11" });
    opener.focus();
    fireEvent.click(opener);
    const panel = await screen.findByRole("complementary", { name: "Item 11" });
    expect(within(panel).getByRole("heading", { level: 2, name: "Item 11" })).toHaveFocus();
    expect(within(panel).getByRole("heading", { name: "The model could not decide" })).toBeVisible();
    expect(within(panel).getByText(/below the 0.60 threshold/)).toBeVisible();
    expect(within(panel).getByText(/not counted as a detected risk/)).toBeVisible();
    expect(within(panel).getByText("Needed before acting on this decision")).toBeVisible();
    expect(within(panel).getByText(/Patients were consulted informally/)).toBeVisible();
    expect(within(panel).getByRole("list", { name: "Mapping as text" })).toHaveTextContent("None (new item)");
    // Internal ids and the raw trace sit under the panel's Technical details.
    expect(techDetails(panel).querySelector("summary")).toBeVisible();
    expect(techDetails(panel)).not.toHaveAttribute("open");

    // A citation chip opens the Document tab on the cited sentence and pulses it.
    fireEvent.click(within(panel).getAllByRole("button", { name: "Show sentence 19 in the document" })[0] as HTMLElement);
    expect(screen.getByRole("tab", { name: "Document" })).toHaveAttribute("aria-selected", "true");
    const sentence = document.querySelector<HTMLElement>('[data-sid="s019"]');
    expect(sentence?.dataset.focus).toBe("true");
    expect(sentence?.dataset.pulse).toBeDefined();
    await waitFor(() => expect(sentence).toHaveFocus());
    expect(screen.getByRole("complementary", { name: "Item 11" })).toBeVisible();

    // Back to Decisions; Escape closes the panel and focus returns to the card.
    fireEvent.click(screen.getByRole("tab", { name: "Decisions" }));
    const again = await screen.findByRole("complementary", { name: "Item 11" });
    fireEvent.keyDown(within(again).getByRole("button", { name: "Close item details" }), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("complementary", { name: "Item 11" })).toBeNull());
    expect(within(await findCards()).getByRole("button", { name: "SPIRIT 2025 item 11" })).toHaveFocus();

    expect(screen.getByRole("link", { name: /Choose another document/ })).toHaveAttribute(
      "href",
      "/rg/start?pair=spirit-2013-2025",
    );
  });

  it("shows official evidence for a structural decision and keeps rule ids under technical details", async () => {
    renderRg(`${SPIRIT_DOC}?item=SPIRIT-2025:31`);
    const panel = await screen.findByRole("complementary", { name: "Item 31" });
    expect(within(panel).getByText("Fix stale references")).toBeVisible();
    expect(within(panel).getByText(/Appendix 2, row 31/)).toBeVisible();
    const path = within(panel).getByRole("list", { name: "Mapping as text" });
    expect(path).toHaveTextContent("2013 item 20a");
    expect(path).toHaveTextContent("Renumbered");
    expect(path).toHaveTextContent("2025 item 31");
    fireEvent.click(techDetails(panel).querySelector("summary") as HTMLElement);
    expect(within(techDetails(panel)).getByText("xw-spirit-mock-10")).toBeVisible();

    const rules = within(panel).getByRole("heading", { name: "Rules that fired" }).parentElement as HTMLElement;
    expect(within(rules).getByText("rg.stale.old_item_number")).toBeVisible();
    expect(within(panel).queryByRole("heading", { name: "The model could not decide" })).toBeNull();
    // The rationale and the repair cite sentences as chips.
    expect(within(panel).getAllByRole("button", { name: "Show sentence 15 in the document" }).length).toBeGreaterThan(0);
  });

  it("labels an advisory finding as the team's interpretation, not an official alignment", async () => {
    renderRg(`${SPIRIT_DOC}?item=SPIRIT-2025:29`);
    const panel = await screen.findByRole("complementary", { name: "Item 29" });
    const basis = within(panel).getByRole("heading", { name: "What the decision rests on" }).parentElement as HTMLElement;
    expect(within(basis).getByText("Team interpretation")).toBeVisible();
    expect(within(basis).getByText(/cannot block reuse alone/)).toBeVisible();
    expect(within(basis).queryByText("Official alignment")).toBeNull();
    fireEvent.click(techDetails(panel).querySelector("summary") as HTMLElement);
    const rules = within(panel).getByRole("heading", { name: "Rules that fired" }).parentElement as HTMLElement;
    expect(within(rules).getByText("rg.revised.semantic_gap")).toBeVisible();
    expect(within(rules).getByText("Advisory")).toBeVisible();
  });

  it("shows a clean negative from the collapsed no-change group", async () => {
    renderRg(SPIRIT_DOC);
    const cards = await findCards();
    const toggle = within(cards).getByRole("button", { name: /Show 5 items/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(within(cards).queryByRole("button", { name: "SPIRIT 2025 item 1" })).toBeNull();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(within(cards).getByRole("button", { name: "SPIRIT 2025 item 1" }));
    const panel = await screen.findByRole("complementary", { name: "Item 1" });
    expect(within(panel).getByText("Reuse as is")).toBeVisible();
    expect(within(panel).getByText("Not required by the analysis")).toBeVisible();
    expect(within(panel).queryByRole("heading", { name: "The model could not decide" })).toBeNull();
  });

  it("expands a collapsed group when the URL selects one of its items", async () => {
    renderRg(`${SPIRIT_DOC}?item=SPIRIT-2025:18`);
    await screen.findByRole("complementary", { name: "Item 18" });
    const cards = await findCards();
    expect(within(cards).getByRole("button", { name: /^SPIRIT 2025 item 18 \(was 2013 item 10\)$/ })).toHaveAttribute("aria-current", "true");
  });

  it("filters the cards by what they need, severity, decision and change, and sorts them", async () => {
    renderRg(SPIRIT_DOC);
    const cards = await findCards();
    const triage = screen.getByRole("group", { name: "Show items by what they need" });
    const write = within(triage).getByRole("button", { name: "Write or change text: 3" });
    fireEvent.click(write);
    expect(write).toHaveAttribute("aria-pressed", "true");
    expect(cardButtons(cards)).toHaveLength(3);
    fireEvent.click(write);
    expect(write).toHaveAttribute("aria-pressed", "false");

    const severity = screen.getByRole("list", { name: "Severity" });
    const high = within(severity).getByRole("button", { name: /High/ });
    fireEvent.click(high);
    expect(high).toHaveAttribute("aria-pressed", "true");
    expect(cardButtons(cards).map((button) => button.dataset.itemOpen)).toEqual(["SPIRIT-2025:6", "SPIRIT-2025:28"]);
    fireEvent.click(within(cards).getByRole("button", { name: "Clear filters" }));
    expect(high).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(within(within(cards).getByRole("toolbar", { name: "Change" })).getByRole("button", { name: "Renumbered" }));
    expect(cardButtons(cards)).toHaveLength(3);
    fireEvent.click(within(cards).getByRole("button", { name: "Clear filters" }));

    const legend = screen.getByRole("list", { name: "Decision" });
    const restructure = within(legend).getByRole("button", { name: /Restructure/ });
    fireEvent.click(restructure);
    expect(restructure).toHaveAttribute("aria-pressed", "true");
    expect(cardButtons(cards)).toHaveLength(1);
    expect(within(cards).getByRole("button", { name: /^SPIRIT 2025 item 28 / })).toBeVisible();
    fireEvent.click(within(cards).getByRole("button", { name: "Clear filters" }));

    // Checklist order: one list, every item, old items with no new counterpart last.
    fireEvent.change(within(cards).getByRole("combobox", { name: "Order" }), { target: { value: "item" } });
    expect(cardButtons(cards).map((button) => button.dataset.itemOpen)).toEqual([
      "SPIRIT-2025:1",
      "SPIRIT-2025:4",
      "SPIRIT-2025:6",
      "SPIRIT-2025:11",
      "SPIRIT-2025:12",
      "SPIRIT-2025:17",
      "SPIRIT-2025:18",
      "SPIRIT-2025:22",
      "SPIRIT-2025:24",
      "SPIRIT-2025:28",
      "SPIRIT-2025:29",
      "SPIRIT-2025:31",
      "removed:SPIRIT-2013:2b",
    ]);
  });

  it("gives the ring chart a text equivalent", async () => {
    renderRg(SPIRIT_DOC);
    const ring = await screen.findByRole("figure");
    expect(ring).toHaveAccessibleName(/No matching 2025 item 1, Restructure 1, Add required content 1, Human review 2/);
    expect(ring).toHaveAccessibleName(/Reuse as is 5/);
  });

  it("compares systems, flags a baseline miss, and supports arrow-key tabs", async () => {
    renderRg(SPIRIT_DOC);
    const decisionsTab = await screen.findByRole("tab", { name: "Decisions" });
    expect(decisionsTab).toHaveAttribute("aria-selected", "true");
    decisionsTab.focus();
    fireEvent.keyDown(decisionsTab, { key: "ArrowRight" });
    const documentTab = screen.getByRole("tab", { name: "Document" });
    await waitFor(() => expect(documentTab).toHaveAttribute("aria-selected", "true"));
    expect(documentTab).toHaveFocus();
    fireEvent.keyDown(documentTab, { key: "End" });
    const compareTab = screen.getByRole("tab", { name: "Compare systems" });
    await waitFor(() => expect(compareTab).toHaveAttribute("aria-selected", "true"));
    expect(compareTab).toHaveFocus();

    const table = await screen.findByRole("table");
    expect(within(table).getByRole("columnheader", { name: "ItemWise" })).toBeVisible();
    const row = within(table).getByRole("button", { name: /SPIRIT-2025:6|item 6/ }).closest("tr");
    expect(row).not.toBeNull();
    expect(within(row as HTMLElement).getByText("possible unsafe reuse")).toBeVisible();
    expect(screen.getByRole("list", { name: /Unconditional reuse/ })).toHaveTextContent("ItemWise: 2 items");

    fireEvent.click(screen.getByRole("checkbox", { name: "Disagreements only" }));
    expect(within(table).queryByRole("button", { name: /^SPIRIT-2025:1$|item 1\b/ })).toBeNull();

    // Opening an item from the comparison shows its evidence on the Decisions tab.
    fireEvent.click(within(table).getByRole("button", { name: /SPIRIT-2025:6|item 6/ }));
    expect(await screen.findByRole("complementary", { name: "Item 6" })).toBeVisible();
    expect(screen.getByRole("tab", { name: "Decisions" })).toHaveAttribute("aria-selected", "true");
  });

  it("shares the ?item= selection between the graph and the decisions", async () => {
    renderRg(`${SPIRIT_DOC}?tab=graph&item=SPIRIT-2025:6`);
    expect(await screen.findByRole("tab", { name: "Graph" })).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByText("Graph stub, selected SPIRIT-2025:6")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Select merged edge" }));
    expect(await screen.findByText("Graph stub, selected SPIRIT-2025:28")).toBeVisible();
    fireEvent.click(screen.getByRole("tab", { name: "Decisions" }));
    expect(await screen.findByRole("complementary", { name: "Item 28" })).toBeVisible();
  });

  it("opens the evidence as a modal sheet on small screens", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: false,
      media: query,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    try {
      renderRg(SPIRIT_DOC);
      const cards = await findCards();
      fireEvent.click(within(cards).getByRole("button", { name: "SPIRIT 2025 item 6" }));
      const sheet = await screen.findByRole("dialog", { name: "Item 6" });
      expect(sheet.tagName).toBe("DIALOG");
      expect(sheet).toHaveAttribute("open");
      fireEvent(sheet, new Event("cancel", { cancelable: true }));
      await waitFor(() => expect(sheet).not.toHaveAttribute("open"));

      // A citation from the sheet closes it and shows the sentence on the Document tab.
      fireEvent.click(within(cards).getByRole("button", { name: /^SPIRIT 2025 item 31 / }));
      const again = await screen.findByRole("dialog", { name: "Item 31" });
      fireEvent.click(within(again).getAllByRole("button", { name: "Show sentence 15 in the document" })[0] as HTMLElement);
      expect(screen.getByRole("tab", { name: "Document" })).toHaveAttribute("aria-selected", "true");
      expect(screen.queryByRole("dialog")).toBeNull();
      await waitFor(() => expect(document.querySelector('[data-sid="s015"]')).toHaveFocus());
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("refuses live analysis of pasted text without the API, with a clear message", async () => {
    renderRg("/rg/start");
    fireEvent.click(await screen.findByRole("radio", { name: /Paste text/ }));
    fireEvent.change(screen.getByLabelText("Legacy document text"), {
      target: { value: "This protocol follows SPIRIT 2013. Participants are adults aged 18 or over." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Run analysis/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/needs the RegBridge API/);
  });

  it("keeps the disclaimer and licences on the About page", async () => {
    renderRg("/rg/about");
    expect(await screen.findByRole("heading", { name: "About this demo" })).toBeVisible();
    expect(screen.getByRole("complementary", { name: "Research prototype disclaimer" })).toHaveTextContent(
      /does not certify reporting adequacy/,
    );
    expect(screen.getByRole("contentinfo", { name: "Sources and licences" })).toHaveTextContent("CC BY 4.0");
  });

  it("folds the About sections into accordions and links to the repository", async () => {
    renderRg("/rg/about");
    const how = await screen.findByRole("button", { name: /How a decision is made/ });
    expect(how).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("button", { name: /^Limits/ })).toHaveAttribute("aria-expanded", "false");
    const panel = document.getElementById(how.getAttribute("aria-controls") ?? "");
    expect(panel).toHaveAttribute("inert");
    fireEvent.click(how);
    expect(how).toHaveAttribute("aria-expanded", "true");
    expect(panel).not.toHaveAttribute("inert");
    expect(screen.getByRole("region", { name: /How a decision is made/ })).toHaveTextContent(/fixed precedence policy/);
    fireEvent.click(screen.getByRole("button", { name: "Expand all" }));
    expect(screen.getByRole("button", { name: /^Limits/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: "Collapse all" })).toBeVisible();
    expect(screen.getByRole("link", { name: /Source code on GitHub/ })).toHaveAttribute("href", "https://github.com/chirix33/regbridge-research");
    // Every page but the home page has a Home link in the header.
    const nav = screen.getByRole("navigation", { name: "RegBridge navigation" });
    expect(within(nav).getByRole("link", { name: "Home" })).toHaveAttribute("href", "/rg");
  });
});

describe("RG results loading", () => {
  beforeEach(() => setRgDataSource("mock"));
  afterEach(() => setRgDataSource(null));

  it("hands over from the analysis progress view to the decisions through onDone", async () => {
    // No instant flag: the page must wait for AnalysisProgress to call onDone, then show the results once.
    renderRg(SPIRIT_DOC);
    expect(await findCards()).toBeVisible();
    expect(
      screen.getByRole("heading", { level: 2, name: "3 to write or change, 2 to decide, 2 to report under a new number" }),
    ).toBeVisible();
  });
});

describe("RG demo against the API", () => {
  beforeEach(() => {
    setRgDataSource("api");
    setAnalysisProgressInstant(true);
  });
  afterEach(() => {
    setRgDataSource(null);
    setAnalysisProgressInstant(false);
    vi.unstubAllGlobals();
  });

  it("serves a showcase document from the precomputed comparison without calling /analyze", async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? "GET"} ${url}`);
        const body = url.includes("/comparison/")
          ? { doc_id: MOCK_SPIRIT_DOC.doc_id, systems: MOCK_SPIRIT_COMPARISON.systems }
          : url.includes("/documents/")
            ? MOCK_SPIRIT_DOC
            : {};
        return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
      }),
    );
    renderRg(SPIRIT_DOC);
    expect(await findCards()).toBeVisible();
    expect(screen.queryByRole("status", { name: "Mock data notice" })).toBeNull();
    expect(calls.some((call) => call.startsWith("POST"))).toBe(false);
    expect(calls).toContain("GET /api/v2/rg/comparison/mock-spirit-prot-0001");
  });

  it("explains a 503 when live analysis is disabled on the deployment", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.endsWith("/analyze")) return Promise.resolve(new Response("{}", { status: 503 }));
        return Promise.resolve(new Response("[]", { status: 200 }));
      }),
    );
    renderRg("/rg/start");
    fireEvent.click(await screen.findByRole("radio", { name: /Paste text/ }));
    fireEvent.change(screen.getByLabelText("Legacy document text"), {
      target: { value: "This protocol follows SPIRIT 2013. Participants are adults aged 18 or over." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Run analysis/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Live analysis is unavailable on this deployment/);
  });
});

describe("normaliseComparison", () => {
  const result = MOCK_SPIRIT_RESULT;
  it.each([
    ["system list", { systems: [{ system_id: "b-lc", result }, { system_id: "regbridge", result }] }],
    ["system map", { systems: { "b-lc": result, regbridge: result } }],
    ["results list", { results: [{ ...result, system_id: "b-lc" }, result] }],
    ["bare list", [{ ...result, system_id: "b-lc" }, result]],
  ])("accepts a %s and puts RegBridge first", (_name, payload) => {
    const normalised = normaliseComparison("d1", payload);
    expect(normalised.systems.map((system) => system.system_id)).toEqual(["regbridge", "b-lc"]);
    expect(normalised.systems[1]?.label).toBe("Long-Context");
  });

  it("ignores malformed entries", () => {
    expect(normaliseComparison("d1", { systems: [{ system_id: "x", result: { nope: 1 } }] }).systems).toEqual([]);
    expect(normaliseComparison("d1", null).systems).toEqual([]);
  });
});

/** The results page for a first-time reader: item names, triage, honest basis, working through items, history. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useEffect } from "react";
import { MemoryRouter, Route, Routes, useLocation, useNavigate, type NavigateFunction } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { RgResultPage } from "..";
import { setRgDataSource } from "../api";
import { setAnalysisProgressInstant } from "../components/analyze/replay";
import { doneStorageKey } from "../components/results/done";
import { exportRows, toCsv, toMarkdown } from "../components/results/exportList";
import { orderDecisions } from "../components/results/filters";
import { buildCatalogue } from "../items";
import { NO_UNCERTAINTY_NOTE } from "../plain";
import type { AnalysisResult, ItemDecision, PairDetail, RGDocument } from "../types";

const DOC = "scctm-prot-9001";
const PAIR = "spirit-2013-2025";

const pair: PairDetail = {
  pair_id: PAIR,
  items_old: [
    { id: "SPIRIT-2013:1", number: "1", topic: "Title", text: "Descriptive title" },
    { id: "SPIRIT-2013:7", number: "7", topic: "Objectives", text: "Specific objectives or hypotheses" },
    { id: "SPIRIT-2013:8", number: "8", topic: "Study setting", text: "Description of study settings" },
    { id: "SPIRIT-2013:10", number: "10", topic: "Eligibility criteria", text: "Inclusion and exclusion criteria" },
    { id: "SPIRIT-2013:29", number: "29", topic: "Access to data", text: "Statement of who will have access" },
    { id: "SPIRIT-2013:32", number: "32", topic: "Informed consent materials", text: "Model consent form" },
  ],
  items_new: [
    { id: "SPIRIT-2025:1", number: "1", topic: "Title", text: "Descriptive title" },
    { id: "SPIRIT-2025:6", number: "6", topic: "Data sharing", text: "Where and how data will be shared" },
    { id: "SPIRIT-2025:10", number: "10", topic: "Objectives", text: "Specific objectives related to benefits and harms" },
    { id: "SPIRIT-2025:14a", number: "14a", topic: "Eligibility criteria", text: "Inclusion and exclusion criteria for participants" },
    { id: "SPIRIT-2025:17", number: "17", topic: "Study setting", text: "Settings and locations" },
    { id: "SPIRIT-2025:26", number: "26", topic: "Data management", text: "Plans for data entry" },
  ],
  crosswalk: [
    { id: "xw-1", old_item: "SPIRIT-2013:29", new_item: "SPIRIT-2025:6", change_type: "MERGED_INTO", conflict_group: "access", evidence: { source_id: "s2", locator: "S2 Appendix table, row 'Data sharing'", quote: "6 Where and how" } },
    { id: "xw-2", old_item: "SPIRIT-2013:29", new_item: "SPIRIT-2025:26", change_type: "MERGED_INTO", conflict_group: "access", evidence: { source_id: "main", locator: "Box 1 (Summary of main changes)", quote: null } },
  ],
};

const doc: RGDocument = {
  doc_id: DOC,
  pair_id: PAIR,
  doc_type: "protocol",
  title: "A trial protocol",
  source: { dataset: "test", license: "cc by" },
  sentences: [
    { sid: "s0001", section: "Title", text: "A randomised trial of exercise: protocol." },
    { sid: "s0002", section: "Methods/design", text: "Methods/design", is_header: true },
    { sid: "s0003", section: "Methods/design", text: "Adults aged 65 or over are eligible." },
    { sid: "s0004", section: "Setting", text: "Participants are recruited from three hospitals." },
  ],
};

function decision(patch: Partial<ItemDecision>): ItemDecision {
  return {
    pair_id: PAIR,
    doc_id: DOC,
    target_item: "SPIRIT-2025:10",
    legacy_item: "SPIRIT-2013:7",
    change_type: "REVISED",
    decision: "ADD_REQUIRED_CONTENT",
    severity: "high",
    evidence_sids: [],
    standard_evidence: [{ source_id: "spirit2025-plosmed-s2", locator: "S2 Appendix table, row 'Objectives'", quote: "10 Specific objectives related to benefits and harms" }],
    rule_ids: ["RG-XW-REVISED-NO-TEXT"],
    rationale: "SPIRIT-2025 10 revises SPIRIT-2013 7, and no legacy sentence was tagged to the old item.",
    repair: { action_code: "AUTHOR_MISSING_CONTENT", description: "Write content that answers the revised wording of SPIRIT-2025 10." },
    confidence: 0.75,
    abstained: false,
    abstain_reason: null,
    human_review_required: false,
    basis: "hard",
    uncertainty: null,
    crosswalk_edge_ids: ["xw-spirit-0019"],
    trace: [
      { step: "crosswalk", kind: "deterministic", detail: "xw-spirit-0019 REVISED (hard)" },
      { step: "tagging", kind: "model", detail: "0 sentence(s) tagged at or above 0.50", data: { sids: [], complete: true } },
      { step: "semantic_check", kind: "model", detail: "status not_run", data: { status: "not_run" } },
      { step: "rules", kind: "deterministic", detail: "RG-XW-REVISED-NO-TEXT [hard]" },
    ],
    ...patch,
  };
}

const decisions: ItemDecision[] = [
  decision({ target_item: "SPIRIT-2025:1", legacy_item: "SPIRIT-2013:1", change_type: "UNCHANGED", decision: "REUSE_AS_IS", severity: "informational", evidence_sids: ["s0001"], rule_ids: [], rationale: "Unchanged item with an adequate title.", repair: { action_code: "NONE", description: "No change needed." }, confidence: 0.8 }),
  decision({}),
  decision({
    target_item: "SPIRIT-2025:14a",
    legacy_item: "SPIRIT-2013:10",
    severity: "medium",
    evidence_sids: ["s0002", "s0003"],
    rule_ids: ["RG-SEM-REVISED-INADEQUATE"],
    basis: "semantic_signal",
    confidence: 0.648,
    rationale: "SPIRIT-2025 14a revises SPIRIT-2013 10; the model check judged s0003 partial.",
    repair: { action_code: "EXTEND_FOR_REVISED_ITEM", description: "Extend the legacy text so it covers SPIRIT-2025 14a." },
    uncertainty: "Tag confidence near threshold; Wording of the criteria is ambiguous",
    trace: [
      { step: "crosswalk", kind: "deterministic", detail: "xw-spirit-0022 REVISED (hard)" },
      { step: "tagging", kind: "model", detail: "2 sentence(s) tagged at or above 0.50", data: { sids: ["s0002", "s0003"], complete: true } },
      { step: "semantic_check", kind: "model", detail: "status partial, confidence 0.90: Exclusion criteria are missing.", data: { status: "partial" } },
      { step: "rules", kind: "deterministic", detail: "RG-SEM-REVISED-INADEQUATE [semantic_signal]" },
    ],
  }),
  decision({
    target_item: "SPIRIT-2025:6",
    legacy_item: "SPIRIT-2013:29",
    change_type: "MERGED_INTO",
    decision: "HUMAN_EXPERT_REVIEW",
    severity: "unresolved",
    rule_ids: ["RG-GATE-CONFLICTING-ALIGNMENT"],
    crosswalk_edge_ids: ["xw-1"],
    confidence: 0.3,
    human_review_required: true,
    basis: "advisory",
    rationale: "Official alignment sources disagree about where SPIRIT-2013 29 goes.",
    repair: { action_code: "ESCALATE", description: "A person should decide where the access statement belongs." },
  }),
  decision({ target_item: "SPIRIT-2025:17", legacy_item: "SPIRIT-2013:8", change_type: "RENUMBERED", decision: "REUSE_WITH_NEW_CONTEXT", severity: "low", evidence_sids: ["s0004"], rule_ids: ["RG-XW-RENUMBERED"], repair: { action_code: "UPDATE_CHECKLIST_LOCATION", description: "Report s0004 against SPIRIT-2025 17." }, rationale: "Renumbered from SPIRIT-2013 8." }),
  decision({ target_item: null, legacy_item: "SPIRIT-2013:32", change_type: "REMOVED", decision: "DO_NOT_REUSE", severity: "informational", rule_ids: ["RG-XW-REMOVED"], rationale: "SPIRIT-2013 32 was removed.", repair: { action_code: "NONE", description: "Nothing to carry over." } }),
];

const result: AnalysisResult = {
  analysis_id: "rga-test",
  system_id: "regbridge",
  doc_id: DOC,
  pair_id: PAIR,
  decisions,
  tagging: [],
  graph: { nodes: [], edges: [] },
  usage: { requests: 0, input_tokens: 0, output_tokens: 0, latency_ms: 0 },
  config_digest: "x",
  execution_status: "completed",
  model_mode: "live",
  model_name: "gpt-oss:120b-cloud",
};

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

function stubApi() {
  const routes: Record<string, () => Response> = {
    [`/pairs/${PAIR}`]: () => json(pair),
    [`/comparison/${DOC}`]: () =>
      json({
        doc_id: DOC,
        systems: [
          { run_id: "heldout-headline-regbridge-gpt-oss-120b", system_id: "regbridge", reportable: true, model_mode: "live", model: { profile: "gpt-oss-120b" }, result },
        ],
      }),
    [`/documents/${DOC}`]: () => json(doc),
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      const key = Object.keys(routes).find((path) => url.includes(path));
      return Promise.resolve(key ? routes[key]!() : new Response("{}", { status: 404 }));
    }),
  );
}

/** The result page in a router with a probe, so tests can press browser Back. */
function renderPage(search = "") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const probe: { navigate: NavigateFunction | null; search: string } = { navigate: null, search: "" };
  function Probe() {
    const navigate = useNavigate();
    const { search } = useLocation();
    useEffect(() => {
      probe.navigate = navigate;
      probe.search = search;
    }, [navigate, search]);
    return null;
  }
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/rg/start", `/rg/${PAIR}/doc/${DOC}${search}`]} initialIndex={1}>
        <Routes>
          <Route path="/rg/start" element={<p>Start page</p>} />
          <Route
            path="/rg/:pairId/doc/:docId"
            element={
              <>
                <Probe />
                <RgResultPage />
              </>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const back = () => act(() => void probe.navigate?.(-1));
  return { ...view, probe, back };
}

async function findCards() {
  return screen.findByRole("region", { name: "Decisions per item" });
}

/** Waits until the pair's item names have loaded into the cards. */
async function cardsWithNames() {
  const cards = await findCards();
  await within(cards).findByRole("button", { name: "SPIRIT 2025 item 10, Objectives (was 2013 item 7)" });
  return cards;
}

function techDetails(panel: HTMLElement) {
  return panel.querySelector<HTMLDetailsElement>("details.rgr-tech") as HTMLDetailsElement;
}

/** The panel's text outside Technical details. */
function plainText(panel: HTMLElement) {
  const copy = panel.cloneNode(true) as HTMLElement;
  copy.querySelectorAll("details").forEach((node) => node.remove());
  return copy.textContent ?? "";
}

beforeEach(() => {
  setRgDataSource("api");
  setAnalysisProgressInstant(true);
  localStorage.clear();
  stubApi();
});
afterEach(() => {
  setRgDataSource(null);
  setAnalysisProgressInstant(false);
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("results summary and cards", () => {
  it("names items, says where the analysis came from, and groups the work most important first", async () => {
    renderPage();
    const cards = await cardsWithNames();

    const details = screen.getByRole("list", { name: "Analysis details" });
    expect(details).toHaveTextContent("Saved analysis · made with gpt-oss-120b");
    expect(details).toHaveTextContent("Article licence CC BY");
    expect(details).not.toHaveTextContent(/precomputed|model live/);

    const headline = "2 to write or change, 1 to decide, 1 to report under a new number";
    expect(screen.getByRole("heading", { level: 2, name: headline })).toBeVisible();
    // The summary is said once, not twice (no hidden duplicate).
    expect(document.body.textContent?.split(headline)).toHaveLength(2);
    expect(screen.getByText("6 rows: 5 SPIRIT 2025 items, plus 1 old item with no new counterpart.")).toBeVisible();

    const triage = screen.getByRole("group", { name: "Show items by what they need" });
    expect(within(triage).getAllByRole("button").map((button) => button.getAttribute("aria-label"))).toEqual([
      "Write or change text: 2",
      "Needs a person's decision: 1",
      "Moved or renumbered only: 1",
      "No change expected: 1",
      "Old items with no new counterpart: 1",
    ]);
    expect(within(cards).getAllByRole("heading", { level: 3 }).map((heading) => heading.textContent)).toEqual([
      "Write or change text 2",
      "Needs a person's decision 1",
      "Moved or renumbered only 1",
      "No change expected 1",
      "Old items with no new counterpart 1",
    ]);

    // Item names, not internal ids; plain decision labels; the basis explained once.
    expect(within(cards).getByText("10 · Objectives")).toBeVisible();
    expect(within(cards).getByText("Extend existing text")).toBeVisible();
    expect(within(cards).getByText("No matching 2025 item")).toBeInTheDocument();
    expect(cards.textContent).not.toMatch(/SPIRIT-20\d\d|RG-|xw-|s000\d|AUTHOR_|Hard rule|Semantic signal/);
    const legend = within(cards).getByLabelText("What the basis labels mean");
    expect(legend).toHaveTextContent(/Official alignment.*Decided by the official alignment table/);
    expect(within(cards).queryAllByText(/Decided by the official alignment table/)).toHaveLength(1);
  });
});

describe("item panel", () => {
  it("separates the official table from the automated text search and shows one explained confidence figure", async () => {
    renderPage(`?item=${encodeURIComponent("SPIRIT-2025:10")}`);
    const panel = await screen.findByRole("complementary", { name: "10 · Objectives" });
    const basis = within(panel).getByRole("heading", { name: "What the decision rests on" }).parentElement as HTMLElement;
    const lines = within(basis).getAllByRole("listitem");
    expect(lines[0]).toHaveAttribute("data-official", "true");
    expect(lines[0]).toHaveTextContent("Official alignment table");
    expect(lines[0]).toHaveTextContent("The official alignment table lists 2013 item 7 (Objectives) as revised as 2025 item 10 (Objectives).");
    expect(lines[1]).toHaveAttribute("data-official", "false");
    expect(lines[1]).toHaveAttribute("data-check", "true");
    expect(lines[1]).toHaveTextContent(/Automated text search.*No matching text was found by the model's sentence tagging\. Check the document manually/);

    // One confidence figure, labelled by what shaped it (here nothing beyond the rule), with its explanation; nothing reads as "None recorded".
    const text = plainText(panel);
    expect(text.match(/\d+%/g)).toEqual(["75%"]);
    expect(within(panel).getByText("75% (rule's base confidence; no text to weigh)")).toBeVisible();
    expect(within(panel).getByText(/A heuristic score, not a probability/)).toBeVisible();
    expect(text).not.toMatch(/None recorded/);
    expect(within(panel).getByText(NO_UNCERTAINTY_NOTE)).toBeVisible();

    // Plain instructions and prose; codes stay under Technical details.
    expect(within(panel).getByText(/Write text for item 10 \(Objectives\)\. Automated search found no matching text in the document; check it first\./)).toBeVisible();
    expect(within(panel).getByText(/2025 item 10 \(Objectives\) revises 2013 item 7 \(Objectives\)/)).toBeVisible();
    expect(text).not.toMatch(/RG-XW|AUTHOR_MISSING_CONTENT|xw-spirit|not_run|Hard rule/);
    expect(techDetails(panel)).toHaveTextContent("RG-XW-REVISED-NO-TEXT");
    expect(techDetails(panel)).toHaveTextContent("AUTHOR_MISSING_CONTENT");
  });

  it("keeps the model's own confidence under technical details, lists open questions and mutes section headings", async () => {
    renderPage(`?item=${encodeURIComponent("SPIRIT-2025:14a")}`);
    const panel = await screen.findByRole("complementary", { name: "14a · Eligibility criteria" });
    expect(within(panel).getAllByText("Extend existing text")[0]).toBeVisible();
    expect(plainText(panel).match(/\d+%/g)).toEqual(["65%"]);
    expect(plainText(panel)).not.toMatch(/0\.90/);
    expect(techDetails(panel)).toHaveTextContent("the model's own confidence in its verdict 0.90");

    const open = within(panel).getByRole("heading", { name: "Open questions" }).parentElement as HTMLElement;
    expect(within(open).getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "Tag confidence near threshold",
      "Wording of the criteria is ambiguous",
    ]);

    const cited = within(panel).getByRole("heading", { name: "Cited text from the document" }).parentElement as HTMLElement;
    const quotes = within(cited).getAllByRole("listitem");
    expect(quotes[0]).toHaveTextContent("Adults aged 65 or over are eligible.");
    expect(quotes[1]).toHaveAttribute("data-header", "true");
    expect(quotes[1]).toHaveTextContent("Section heading");
    expect(within(panel).getAllByRole("button", { name: "Show sentence 3 in the document" }).length).toBeGreaterThan(0);
  });

  it("shows conflicting official sources side by side", async () => {
    renderPage(`?item=${encodeURIComponent("SPIRIT-2025:6")}`);
    const panel = await screen.findByRole("complementary", { name: "6 · Data sharing" });
    const section = (await within(panel).findByRole("heading", { name: "Official sources disagree" })).parentElement as HTMLElement;
    const sides = within(section).getAllByRole("listitem");
    expect(sides).toHaveLength(2);
    expect(sides[0]).toHaveTextContent("Comparison table (S2 Appendix)");
    expect(sides[0]).toHaveTextContent("2013 item 29 (Access to data) → 2025 item 6 (Data sharing), merged");
    expect(sides[0]).toHaveTextContent("6 Where and how");
    expect(sides[1]).toHaveTextContent("Summary of main changes (Box 1)");
    expect(sides[1]).toHaveTextContent("2025 item 26 (Data management)");
    expect(within(panel).getByText("Needed before acting on this decision")).toBeVisible();
  });

  it("moves through items with previous and next in the current order and filter", async () => {
    renderPage();
    const cards = await cardsWithNames();
    fireEvent.click(within(cards).getByRole("button", { name: "SPIRIT 2025 item 10, Objectives (was 2013 item 7)" }));
    const panel = await screen.findByRole("complementary", { name: "10 · Objectives" });
    expect(within(panel).getByRole("heading", { level: 2 })).toHaveFocus();
    expect(within(cards).getByRole("button", { name: /item 10, Objectives/ })).toHaveAttribute("aria-current", "true");
    const nav = within(panel).getByRole("navigation", { name: "Move between items" });
    expect(nav).toHaveTextContent("1 of 6");
    expect(within(nav).getByRole("button", { name: "Previous item" })).toBeDisabled();

    const next = within(nav).getByRole("button", { name: "Next item: 14a · Eligibility criteria" });
    next.focus();
    fireEvent.click(next);
    expect(await screen.findByRole("complementary", { name: "14a · Eligibility criteria" })).toBeVisible();
    expect(nav).toHaveTextContent("2 of 6");
    // Focus stays on the button, so it can be pressed again.
    expect(within(nav).getByRole("button", { name: /^Next item: 6 · Data sharing/ })).toHaveFocus();
    expect(within(cards).getByRole("button", { name: /item 14a, Eligibility criteria/ })).toHaveAttribute("aria-current", "true");

    // With a filter, previous / next walk only the filtered cards.
    fireEvent.click(within(screen.getByRole("group", { name: "Show items by what they need" })).getByRole("button", { name: "Write or change text: 2" }));
    expect(nav).toHaveTextContent("2 of 2");
    expect(within(nav).getByRole("button", { name: "Next item" })).toBeDisabled();
    fireEvent.click(within(nav).getByRole("button", { name: "Previous item: 10 · Objectives" }));
    expect(await screen.findByRole("complementary", { name: "10 · Objectives" })).toBeVisible();
  });
});

describe("working through the list", () => {
  it("opens an item from anywhere on its card, but not from the Done box", async () => {
    renderPage();
    const cards = await cardsWithNames();
    const card = within(cards).getByRole("button", { name: /item 10, Objectives/ }).closest("li")!;
    fireEvent.click(within(card).getByRole("checkbox", { name: "Done: 10 · Objectives" }));
    expect(screen.queryByRole("complementary", { name: "10 · Objectives" })).toBeNull();
    fireEvent.click(card.querySelector(".rgr-card-why")!);
    expect(await screen.findByRole("complementary", { name: "10 · Objectives" })).toBeVisible();
  });

  it("saves done ticks in this browser per document and model", async () => {
    const first = renderPage();
    const cards = await cardsWithNames();
    expect(within(cards).getByText((_, node) => node?.tagName === "P" && /^0 of 4 to-do items done \(ticks saved in this browser only, not on the server\)$/.test(node.textContent ?? ""))).toBeVisible();
    fireEvent.click(within(cards).getByRole("checkbox", { name: "Done: 10 · Objectives" }));
    expect(within(cards).getByText((_, node) => node?.tagName === "P" && /^1 of 4 to-do items done/.test(node.textContent ?? ""))).toBeVisible();
    expect(JSON.parse(localStorage.getItem(doneStorageKey(DOC, "gpt-oss-120b")) ?? "[]")).toEqual(["SPIRIT-2025:10"]);

    // Hide done items filters the card out.
    fireEvent.click(within(cards).getByRole("button", { name: "Hide items marked done" }));
    expect(within(cards).queryByRole("button", { name: /item 10, Objectives/ })).toBeNull();
    first.unmount();

    renderPage(`?item=${encodeURIComponent("SPIRIT-2025:10")}`);
    const panel = await screen.findByRole("complementary", { name: "10 · Objectives" });
    expect(within(panel).getByRole("checkbox", { name: "Mark this item as done" })).toBeChecked();
    expect(within(await findCards()).getByRole("checkbox", { name: "Done: 10 · Objectives" })).toBeChecked();
  });

  it("exports the to-do list as CSV and Markdown with names, plain repairs and cited text", async () => {
    const catalogue = buildCatalogue(pair);
    const ordered = orderDecisions(decisions, "importance");
    const rows = exportRows(ordered, catalogue, doc, new Set(["SPIRIT-2025:10"]), "SPIRIT 2025");
    expect(rows.map((row) => row.item)).toEqual(["10", "14a", "6", "17"]); // a removed old item with no text needs no work
    const csv = toCsv(rows);
    expect(csv.split("\r\n")[0]).toBe('"Item","Name","Group","Decision","Severity","What to do","Cited text","Done"');
    expect(csv).toContain('"10","Objectives","Write or change text","Add required content","High","Write text for item 10 (Objectives). Automated search found no matching text in the document; check it first. The checklist asks for: “Specific objectives related to benefits and harms.”","","yes"');
    expect(csv).toContain('"Methods/design | Adults aged 65 or over are eligible."');
    expect(csv).not.toMatch(/Title|AUTHOR_|SPIRIT-2025/);
    const markdown = toMarkdown(rows, { title: "A trial protocol", pair: "SPIRIT 2013 → 2025", origin: "Saved analysis, made with gpt-oss-120b" });
    expect(markdown).toContain("# To-do list: A trial protocol");
    expect(markdown).toContain("## Write or change text (2)");
    expect(markdown).toContain("- [x] **10 · Objectives**: Add required content (severity: High)");
    expect(markdown).toContain("    > Adults aged 65 or over are eligible.");
    expect(markdown).toMatch(/research prototype for decision support/);

    // The buttons build the file in the browser: a Blob through an object URL, no request.
    const created: Blob[] = [];
    vi.stubGlobal("URL", Object.assign(Object.create(URL), { createObjectURL: (blob: Blob) => (created.push(blob), "blob:test"), revokeObjectURL: () => undefined }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    renderPage();
    const cards = await cardsWithNames();
    const calls = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls.length;
    fireEvent.click(within(cards).getByRole("button", { name: "Export the to-do list as CSV" }));
    fireEvent.click(within(cards).getByRole("button", { name: "Export the to-do list as Markdown" }));
    expect(click).toHaveBeenCalledTimes(2);
    expect(created.map((blob) => blob.type)).toEqual(["text/csv;charset=utf-8", "text/markdown;charset=utf-8"]);
    expect((fetch as unknown as ReturnType<typeof vi.fn>).mock.calls.length).toBe(calls);
    click.mockRestore();
  });
});

describe("history and focus", () => {
  it("records tab and item changes so browser Back walks back through them", async () => {
    const { probe, back } = renderPage();
    const cards = await cardsWithNames();
    fireEvent.click(within(cards).getByRole("button", { name: "SPIRIT 2025 item 10, Objectives (was 2013 item 7)" }));
    await screen.findByRole("complementary", { name: "10 · Objectives" });
    fireEvent.click(screen.getByRole("tab", { name: "Document" }));
    expect(screen.getByRole("tab", { name: "Document" })).toHaveAttribute("aria-selected", "true");

    back();
    await waitFor(() => expect(screen.getByRole("tab", { name: "Decisions" })).toHaveAttribute("aria-selected", "true"));
    expect(screen.getByRole("complementary", { name: "10 · Objectives" })).toBeVisible();
    back();
    await waitFor(() => expect(screen.queryByRole("complementary", { name: "10 · Objectives" })).toBeNull());
    expect(probe.search).toBe("");
    expect(screen.queryByText("Start page")).toBeNull();
  });

  it("returns focus to the card without scrolling the page to the top when the panel closes", async () => {
    const scrollTo = vi.fn();
    vi.stubGlobal("scrollTo", scrollTo);
    renderPage();
    const cards = await cardsWithNames();
    const card = within(cards).getByRole("button", { name: "SPIRIT 2025 item 10, Objectives (was 2013 item 7)" });
    fireEvent.click(card);
    const panel = await screen.findByRole("complementary", { name: "10 · Objectives" });
    fireEvent.click(within(panel).getByRole("button", { name: "Close item details" }));
    await waitFor(() => expect(card).toHaveFocus());
    expect(scrollTo).not.toHaveBeenCalled();
    expect(card).not.toHaveAttribute("aria-current");
  });
});

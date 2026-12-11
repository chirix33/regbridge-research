/** Document tab (DocumentPane) and Compare systems (ComparisonView): readable item names, headings, links, licences. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setRgDataSource } from "../api";
import { ComparisonView } from "../components/ComparisonView";
import { DocumentPane } from "../components/DocumentPane";
import { formatLicence } from "../components/start/licence";
import { buildDecision, type MockDecisionSpec } from "../mocks/builders";
import { MOCK_SPIRIT_RESULT } from "../mocks/data";
import type { ComparisonResponse, ItemDecision, PairDetail, RGDocument } from "../types";

const PAIR = "spirit-2013-2025";
const DOC = "scctm-prot-test";

const PAIR_DETAIL: PairDetail = {
  pair_id: PAIR,
  items_old: [
    { id: "SPIRIT-2013:2b", number: "2b", topic: "WHO Trial Registration Data Set", text: "All items from the WHO data set." },
    { id: "SPIRIT-2013:21a", number: "21a", topic: "Data monitoring", text: "Composition of the data monitoring committee." },
    { id: "SPIRIT-2013:21b", number: "21b", topic: "Interim analyses", text: "Interim analyses and stopping guidelines." },
  ],
  items_new: [
    { id: "SPIRIT-2025:4", number: "4", topic: "Trial registration", text: "Name of trial registry and identifier." },
    { id: "SPIRIT-2025:28", number: "28", topic: "Data monitoring", text: "Data monitoring committee and interim analyses." },
  ],
  crosswalk: [],
};

function decision(spec: Partial<MockDecisionSpec> & Pick<MockDecisionSpec, "target" | "legacy" | "decision">): ItemDecision {
  return buildDecision(PAIR, DOC, {
    change: null,
    severity: "medium",
    rationale: "Test rationale.",
    repair: ["NONE", "No change needed."],
    confidence: 0.8,
    ...spec,
  });
}

const RENUMBERED = decision({ target: "SPIRIT-2025:4", legacy: "SPIRIT-2013:2a", decision: "REUSE_WITH_NEW_CONTEXT", change: "RENUMBERED", sids: ["h1", "s1"] });
const REMOVED = decision({ target: null, legacy: "SPIRIT-2013:2b", decision: "DO_NOT_REUSE", change: "REMOVED", sids: ["s2", "h1"] });
const MERGED = {
  ...decision({ target: "SPIRIT-2025:28", legacy: "SPIRIT-2013:21a", decision: "BREAK_LINEAGE_AND_REAUTHOR", change: "MERGED_INTO", sids: ["s3", "h2"] }),
  legacy_items: ["SPIRIT-2013:21a", "SPIRIT-2013:21b"],
} as ItemDecision;
const DECISIONS = [RENUMBERED, REMOVED, MERGED];

const DOCUMENT: RGDocument = {
  doc_id: DOC,
  pair_id: PAIR,
  doc_type: "protocol",
  title: "Test protocol",
  source: { license: "cc by" },
  sentences: [
    { sid: "h1", section: "Background", text: "Background", is_header: true },
    { sid: "s1", section: "Background", text: "The trial is registered at ISRCTN." },
    { sid: "s2", section: "Background", text: "Table 1 lists the WHO data set." },
    { sid: "h2", section: "Methods", text: "Methods/design", is_header: true },
    { sid: "s3", section: "Methods", text: "An independent committee reviews safety data." },
    { sid: "s4", section: "Methods", text: "Participants are adults." },
  ],
};

function renderWith(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  setRgDataSource("api");
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(
        url.includes(`/pairs/${PAIR}`) ? new Response(JSON.stringify(PAIR_DETAIL), { status: 200 }) : new Response("{}", { status: 404 }),
      ),
    ),
  );
});
afterEach(() => {
  setRgDataSource(null);
  vi.unstubAllGlobals();
});

describe("licence labels", () => {
  it("formats every spelling the corpus uses in one way", () => {
    expect(formatLicence("cc by")).toBe("CC BY");
    expect(formatLicence("cc-by")).toBe("CC BY");
    expect(formatLicence("CC-BY-4.0")).toBe("CC BY 4.0");
    expect(formatLicence("cc by-nc-nd")).toBe("CC BY-NC-ND");
    expect(formatLicence("cc-by-sa")).toBe("CC BY-SA");
    expect(formatLicence("CC BY-SA 4.0")).toBe("CC BY-SA 4.0");
    expect(formatLicence("cc0")).toBe("CC0");
    expect(formatLicence("CC-BY (Creative Commons Attribution License, unversioned, per article licence statement)")).toBe("CC BY");
    expect(formatLicence("MIT")).toBe("MIT");
    expect(formatLicence("Apache-2.0")).toBe("Apache-2.0");
    expect(formatLicence("  ")).toBeNull();
    expect(formatLicence(null)).toBeNull();
  });
});

describe("Document tab", () => {
  it("names citing items by number and name, and gives section headings less weight", async () => {
    const onOpenItem = vi.fn();
    renderWith(
      <DocumentPane
        document={DOCUMENT}
        loading={false}
        error={null}
        decisions={DECISIONS}
        selected={RENUMBERED}
        pulse={{ sid: "s1", n: 1 }}
        onOpenItem={onOpenItem}
      />,
    );

    // Headings are not counted.
    expect(screen.getByText(/3 of 4 sentences are cited as evidence \(section headings not counted\)\./)).toBeVisible();

    // Item names arrive with the pair data; the chip shows number and name, the accessible name the full item.
    const chip = await screen.findByRole("button", { name: "Open SPIRIT 2025 item 4, Trial registration (was 2013 item 2a)" });
    expect(chip).toHaveTextContent("4 · Trial registration");
    expect(chip).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(chip);
    expect(onOpenItem).toHaveBeenCalledWith("SPIRIT-2025:4");

    const removed = screen.getByRole("button", { name: "Open SPIRIT 2013 item 2b, WHO Trial Registration Data Set (no SPIRIT 2025 item)" });
    expect(removed).toHaveTextContent("2013 item 2b · WHO Trial Registration Data Set");
    expect(screen.getByRole("button", { name: "Open SPIRIT 2025 item 28, Data monitoring (from 2013 items 21a and 21b)" })).toHaveTextContent(
      "28 · Data monitoring",
    );
    expect(document.body.textContent).not.toMatch(/SPIRIT-20\d\d:/);

    // A heading that repeats its section name is that section's heading; it is not marked, outlined or given chips.
    const background = document.querySelector<HTMLElement>('[data-sid="h1"]');
    expect(background?.tagName).toBe("H3");
    expect(background?.querySelector("mark")).toBeNull();
    expect(background?.dataset.focus).toBe("false");
    expect(background?.dataset.cited).toBe("false");
    expect(within(background as HTMLElement).queryByRole("button")).toBeNull();
    expect(background).toHaveTextContent("Section heading, cited by 2 items");
    expect(screen.getAllByRole("heading", { level: 3 }).map((node) => node.textContent)).not.toContain("Background");

    // A heading under a differently named section sits below that section's label.
    expect(screen.getByRole("heading", { level: 3, name: "Methods" })).toBeInTheDocument();
    expect(document.querySelector('[data-sid="h2"]')?.tagName).toBe("H4");

    // The sentence a citation asked to show is the current one; evidence for the open item says so.
    const s1 = document.querySelector<HTMLElement>('[data-sid="s1"]');
    expect(s1).toHaveAttribute("aria-current", "true");
    expect(s1?.dataset.focus).toBe("true");
    expect(s1).toHaveTextContent(/evidence for SPIRIT 2025 item 4, Trial registration \(was 2013 item 2a\)/);
    expect(s1?.querySelector("mark")).not.toBeNull();
    expect(document.querySelector('[data-sid="s2"]')).not.toHaveAttribute("aria-current");
  });

  it("leaves out the headings note when the document has none", () => {
    renderWith(
      <DocumentPane
        document={{ ...DOCUMENT, sentences: DOCUMENT.sentences.filter((s) => !s.is_header) }}
        loading={false}
        error={null}
        decisions={DECISIONS}
        selected={null}
        pulse={null}
        onOpenItem={() => undefined}
      />,
    );
    expect(screen.getByText(/^3 of 4 sentences are cited as evidence\. Select a decision/)).toBeVisible();
  });
});

describe("Compare systems", () => {
  const comparison: ComparisonResponse = {
    doc_id: DOC,
    pair_id: PAIR,
    systems: [
      { system_id: "regbridge", label: "RegBridge", reportable: true, result: { ...MOCK_SPIRIT_RESULT, pair_id: PAIR, decisions: DECISIONS } },
      {
        system_id: "b-rules",
        label: "Rules-only",
        reportable: true,
        result: {
          ...MOCK_SPIRIT_RESULT,
          system_id: "b-rules",
          pair_id: PAIR,
          decisions: [RENUMBERED, { ...REMOVED, decision: "REUSE_AS_IS" }, { ...MERGED, decision: "HUMAN_EXPERT_REVIEW" }],
        },
      },
    ],
  };

  it("names rows by item number and name, uses plain decision labels, and links to the Evaluation page", async () => {
    const onOpenItem = vi.fn();
    renderWith(<ComparisonView comparison={comparison} loading={false} error={null} onOpenItem={onOpenItem} />);
    const table = screen.getByRole("table");

    const row = await within(table).findByRole("button", { name: "SPIRIT 2025 item 4, Trial registration (was 2013 item 2a)" });
    expect(row).toHaveTextContent("4 · Trial registration");
    fireEvent.click(row);
    expect(onOpenItem).toHaveBeenCalledWith("SPIRIT-2025:4");

    const removedRow = within(table)
      .getByRole("button", { name: "SPIRIT 2013 item 2b, WHO Trial Registration Data Set (no SPIRIT 2025 item)" })
      .closest("tr") as HTMLElement;
    const cells = within(removedRow).getAllByRole("cell");
    expect(cells[0]).toHaveTextContent("No matching 2025 item");
    expect(cells[1]).toHaveTextContent("Reuse as is");
    expect(within(removedRow).getByText("possible unsafe reuse")).toBeVisible();

    const mergedRow = within(table)
      .getByRole("button", { name: "SPIRIT 2025 item 28, Data monitoring (from 2013 items 21a and 21b)" })
      .closest("tr") as HTMLElement;
    expect(mergedRow).toHaveTextContent("from 2013 items 21a and 21b");
    expect(table.textContent).not.toMatch(/SPIRIT-20\d\d:/);

    expect(screen.getByRole("link", { name: "Evaluation page" })).toHaveAttribute("href", "/rg/evaluation");
    expect(document.body.textContent).not.toMatch(/see the paper/);
  });
});

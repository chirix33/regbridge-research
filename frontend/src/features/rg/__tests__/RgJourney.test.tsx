import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { normaliseComparison, setRgDataSource } from "../api";
import { MOCK_SPIRIT_COMPARISON, MOCK_SPIRIT_DOC, MOCK_SPIRIT_RESULT } from "../mocks/data";
import { renderRg } from "./renderRg";

const SPIRIT_DOC = "/rg/spirit-2013-2025/doc/mock-spirit-prot-0001";

describe("RG demo with mock data", () => {
  beforeEach(() => setRgDataSource("mock"));
  afterEach(() => setRgDataSource(null));

  it("walks the critical journey: pair, document, decisions, item drawer, and back", async () => {
    renderRg("/rg");

    expect(await screen.findByRole("heading", { name: /Can this legacy text be reused/ })).toBeVisible();
    expect(screen.getByRole("complementary", { name: "Research prototype disclaimer" })).toBeVisible();
    expect(await screen.findByRole("status", { name: "Mock data notice" })).toBeVisible();
    expect(screen.getByRole("contentinfo", { name: "Sources and licences" })).toHaveTextContent("CC BY-SA 4.0");

    fireEvent.click(screen.getByRole("radio", { name: /SPIRIT 2013 → 2025/ }));
    const doc = await screen.findByRole("radio", { name: /Home exercise after hip fracture/ });
    fireEvent.click(doc);
    fireEvent.click(screen.getByRole("button", { name: /Open analysis/ }));

    expect(await screen.findByRole("heading", { level: 1, name: /Home exercise after hip fracture/ })).toBeVisible();
    expect(screen.getByText(/precomputed analysis/)).toBeVisible();
    expect(screen.getByText("Need action or review").nextElementSibling).toHaveTextContent("8");

    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(MOCK_SPIRIT_RESULT.decisions.length + 1);

    // Cited sentence is highlighted and links back to its item.
    const s019 = document.querySelector('[data-sid="s019"]');
    expect(s019?.getAttribute("data-cited")).toBe("true");

    // Open the abstained item from the table.
    const opener = within(table).getByRole("button", { name: "SPIRIT-2025:11" });
    opener.focus();
    fireEvent.click(opener);
    const dialog = await screen.findByRole("dialog", { name: "SPIRIT-2025:11" });
    expect(within(dialog).getByRole("heading", { name: "The model abstained" })).toBeVisible();
    expect(within(dialog).getByText(/below the 0.60 threshold/)).toBeVisible();
    expect(within(dialog).getByRole("list", { name: "Version-graph path as text" })).toHaveTextContent("Added");
    expect(within(dialog).getByText("Human approval required")).toBeVisible();
    expect(within(dialog).getByRole("heading", { name: /Deterministic steps/ })).toBeVisible();
    expect(within(dialog).getByRole("heading", { name: /Model-assisted steps/ })).toBeVisible();
    expect(within(dialog).getByText(/Patients were consulted informally/)).toBeVisible();
    expect(within(dialog).getByRole("button", { name: "Close item details" })).toHaveFocus();
    expect(document.querySelector('[data-sid="s019"]')?.getAttribute("data-focus")).toBe("true");

    fireEvent.click(within(dialog).getByRole("button", { name: "Close item details" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(within(screen.getByRole("table")).getByRole("button", { name: "SPIRIT-2025:11" })).toHaveFocus();
  });

  it("shows official evidence and the graph path for a hard structural decision", async () => {
    renderRg(`${SPIRIT_DOC}?item=SPIRIT-2025:31`);
    const dialog = await screen.findByRole("dialog", { name: "SPIRIT-2025:31" });
    expect(within(dialog).getByText("Fix stale references")).toBeVisible();
    expect(within(dialog).getByText(/Appendix 2, row 31/)).toBeVisible();
    const path = within(dialog).getByRole("list", { name: "Version-graph path as text" });
    expect(path).toHaveTextContent("SPIRIT-2013:20a");
    expect(path).toHaveTextContent("Renumbered (xw-spirit-mock-10)");
    expect(path).toHaveTextContent("SPIRIT-2025:31");
    expect(within(dialog).getByText("rg.stale.old_item_number")).toBeVisible();
    expect(within(dialog).queryByText("The model abstained")).toBeNull();
  });

  it("filters the decision table by decision, change type and action", async () => {
    renderRg(SPIRIT_DOC);
    const table = await screen.findByRole("table");
    fireEvent.change(screen.getByLabelText("Decision"), { target: { value: "ADD_REQUIRED_CONTENT" } });
    expect(within(table).getAllByRole("row")).toHaveLength(2);
    expect(within(table).getByRole("button", { name: "SPIRIT-2025:6" })).toBeVisible();

    fireEvent.change(screen.getByLabelText("Decision"), { target: { value: "all" } });
    fireEvent.change(screen.getByLabelText("Change"), { target: { value: "RENUMBERED" } });
    expect(within(table).getAllByRole("row")).toHaveLength(4);

    fireEvent.change(screen.getByLabelText("Change"), { target: { value: "all" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Needs action only" }));
    const reuse = MOCK_SPIRIT_RESULT.decisions.filter((d) => d.decision === "REUSE_AS_IS").length;
    expect(within(table).getAllByRole("row")).toHaveLength(MOCK_SPIRIT_RESULT.decisions.length - reuse + 1);
  });

  it("compares systems, flags a baseline miss, and supports arrow-key tabs", async () => {
    renderRg(SPIRIT_DOC);
    const decisionsTab = await screen.findByRole("tab", { name: "Decisions and evidence" });
    expect(decisionsTab).toHaveAttribute("aria-selected", "true");
    decisionsTab.focus();
    fireEvent.keyDown(decisionsTab, { key: "ArrowRight" });
    const compareTab = screen.getByRole("tab", { name: "Compare systems" });
    await waitFor(() => expect(compareTab).toHaveAttribute("aria-selected", "true"));
    expect(compareTab).toHaveFocus();

    const table = await screen.findByRole("table");
    expect(within(table).getByRole("columnheader", { name: "ItemWise" })).toBeVisible();
    const row = within(table).getByRole("button", { name: "SPIRIT-2025:6" }).closest("tr");
    expect(row).not.toBeNull();
    expect(within(row as HTMLElement).getByText("possible unsafe reuse")).toBeVisible();
    expect(screen.getByRole("list", { name: /Unconditional reuse/ })).toHaveTextContent("ItemWise: 2 items");

    fireEvent.click(screen.getByRole("checkbox", { name: "Disagreements only" }));
    expect(within(table).queryByRole("button", { name: "SPIRIT-2025:1" })).toBeNull();
  });

  it("refuses live analysis of pasted text without the API, with a clear message", async () => {
    renderRg("/rg");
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
});

describe("RG demo against the API", () => {
  beforeEach(() => setRgDataSource("api"));
  afterEach(() => {
    setRgDataSource(null);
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
    expect(await screen.findByRole("table")).toBeVisible();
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
    renderRg("/rg");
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

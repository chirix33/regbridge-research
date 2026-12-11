/** The landing page's example decision comes from a document that has a stored analysis. */
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setRgDataSource } from "../api";
import { MOCK_SPIRIT_DOC, MOCK_SPIRIT_RESULT } from "../mocks/data";
import type { RGDocumentSummary } from "../types";
import { renderRg } from "./renderRg";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const PAIR = "spirit-2013-2025";
const DOCS: RGDocumentSummary[] = [
  { doc_id: "scctm-prot-0001", pair_id: PAIR, doc_type: "protocol", title: "Development showcase", showcase: true, split: "dev" },
  { doc_id: "scctm-prot-0027", pair_id: PAIR, doc_type: "protocol", title: "Held-out with a stored run", showcase: false, split: "heldout" },
];

describe("Landing example decision", () => {
  let calls: string[] = [];

  beforeEach(() => {
    setRgDataSource("api");
    calls = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? "GET"} ${url}`);
        if (url.includes("/stored-analyses?pair_id=spirit")) {
          return Promise.resolve(json({ documents: [{ doc_id: "scctm-prot-0027", pair_id: PAIR, models: ["gpt-oss-120b", "beam"] }] }));
        }
        if (url.includes("/documents?pair_id=spirit")) return Promise.resolve(json({ documents: DOCS }));
        if (url.endsWith("/comparison/scctm-prot-0027")) {
          const result = { ...MOCK_SPIRIT_RESULT, doc_id: "scctm-prot-0027", model_mode: "live", model_name: "gpt-oss:120b-cloud" };
          return Promise.resolve(json({ systems: [{ ...result, system_id: "regbridge" }] }));
        }
        if (url.endsWith("/documents/scctm-prot-0027")) return Promise.resolve(json({ ...MOCK_SPIRIT_DOC, doc_id: "scctm-prot-0027" }));
        return Promise.resolve(json({}, 404));
      }),
    );
  });
  afterEach(() => {
    setRgDataSource(null);
    vi.unstubAllGlobals();
  });

  it("shows a decision from a document with a stored analysis, never asking for one without", async () => {
    renderRg("/rg");
    const card = await screen.findByRole("article", { name: "Example decision" });
    await within(card).findByRole("heading", { name: "Cited legacy text" });
    const open = within(card).getByRole("link", { name: /Open this analysis/ });
    expect(open.getAttribute("href")).toMatch(/^\/rg\/spirit-2013-2025\/doc\/scctm-prot-0027\?item=/);
    expect(calls.some((call) => call.includes("scctm-prot-0001"))).toBe(false);
    expect(calls.some((call) => call.startsWith("POST") && call.endsWith("/analyze"))).toBe(false);
  });
});

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setRgDataSource } from "../../api";
import { renderRg } from "../../__tests__/renderRg";
import { FIXTURE_INDEX, fixtureBundle } from "./fixture";

function stubApi(ok = true) {
  const fetchMock = vi.fn((url: string) => {
    if (!ok) return Promise.reject(new Error("offline"));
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

function bodyRows(table: HTMLElement) {
  return within(table).getAllByRole("row").slice(1);
}

async function mainTable() {
  return screen.findByRole("table", { name: /fixture main/ });
}

describe("Evaluation page", () => {
  beforeEach(() => setRgDataSource("api"));
  afterEach(() => {
    setRgDataSource(null);
    vi.unstubAllGlobals();
  });

  it("shows the frozen main results with the disclaimer and every honesty note", async () => {
    stubApi();
    renderRg("/rg/evaluation");

    expect(await screen.findByRole("heading", { level: 1, name: /frozen held-out benchmark/ })).toBeVisible();
    expect(screen.getByRole("complementary", { name: "Research prototype disclaimer" })).toBeVisible();
    expect(screen.getByRole("link", { name: "Evaluation" })).toHaveAttribute("href", "/rg/evaluation");

    const table = await mainTable();
    expect(bodyRows(table)).toHaveLength(4);
    expect(within(table).queryByText("ItemWise")).toBeNull();
    expect(screen.getByText("RegBridge macro-F1").nextElementSibling).toHaveTextContent("0.741");
    expect(screen.getByText(/Best baseline macro-F1 \(Long-Context\)/).nextElementSibling).toHaveTextContent("0.282");

    const notes = screen.getByRole("region", { name: /Read these results with/ });
    expect(notes).toHaveTextContent("Open-weight models only");
    expect(notes).toHaveTextContent(/not expert validation/i);
    expect(notes).toHaveTextContent(/pre-declared 36-document subset/);
    expect(notes).toHaveTextContent(/Tier M is a consistency check/);
    expect(notes).toHaveTextContent(/all 4 unsafe misses .* PRISMA-2020:1 \(the title\)/);
    expect(notes).toHaveTextContent(/no decision for 102 of 2,466 items \(4\.1%\)/);
    expect(notes).toHaveTextContent(/17 unsupported citations, 1 invalid output./);

    // Paired bootstrap shows baselines only in the main view (no ItemWise, no ablations).
    const pairedTable = screen.getByRole("table", { name: /fixture paired/ });
    expect(bodyRows(pairedTable).map((r) => within(r).getByRole("rowheader").textContent)).toEqual([
      "Long-Context",
      "Rules-only",
    ]);
    expect(within(pairedTable).getAllByText("<0.0002")).toHaveLength(2);

    // Format compliance and the unsafe-miss list are present.
    expect(screen.getByRole("table", { name: /fixture format/ })).toHaveTextContent("102 (4.1)");
    expect(screen.getByRole("heading", { name: /RegBridge unsafe misses/ })).toBeVisible();

    // Plain system names only: no internal ids in the visible text.
    expect(document.body.textContent).not.toMatch(/\bb-(lc|rag|agent|rules|itemwise)\b/);
  });

  it("sorts by a metric and cycles the direction from the column header", async () => {
    stubApi();
    renderRg("/rg/evaluation");
    const table = await mainTable();

    const byF1 = within(table).getByRole("button", { name: /Sort by Macro-F1/ });
    fireEvent.click(byF1);
    expect(within(bodyRows(table)[0]!).getByRole("rowheader")).toHaveTextContent("RegBridge");
    expect(byF1.closest("th")).toHaveAttribute("aria-sort", "descending");
    fireEvent.click(byF1);
    expect(within(bodyRows(table)[0]!).getByRole("rowheader")).toHaveTextContent("Rules-only");

    // Lower is better for unsafe FNR, so the first click sorts ascending.
    fireEvent.click(within(table).getByRole("button", { name: /Sort by Unsafe FNR/ }));
    expect(within(bodyRows(table)[0]!).getByRole("rowheader")).toHaveTextContent("Rules-only");
    expect(within(bodyRows(table)[3]!).getByRole("rowheader")).toHaveTextContent("Long-Context");
  });

  it("switches the confusion matrix to the selected system", async () => {
    stubApi();
    renderRg("/rg/evaluation");
    const table = await mainTable();
    const matrix = () => screen.getByRole("table", { name: /reference label \(rows\)/ });
    expect(matrix()).toHaveAccessibleName(/^RegBridge: .* 4 unsafe/);
    fireEvent.click(within(table).getByRole("button", { name: "Long-Context" }));
    expect(matrix()).toHaveAccessibleName(/^Long-Context: .* 120 unsafe/);
    expect(within(matrix()).getByText("No decision")).toBeVisible();
  });

  it("keeps Tier H pending, labels Tier M as a consistency check, and shows the ItemWise subset", async () => {
    stubApi();
    renderRg("/rg/evaluation");
    await mainTable();

    fireEvent.click(screen.getByRole("radio", { name: /Tier H/ }));
    expect(await screen.findByRole("heading", { name: /Tier H is not scored yet/ })).toBeVisible();
    expect(screen.getByText(/noon, 9 December 2026/)).toBeVisible();

    fireEvent.click(screen.getByRole("radio", { name: /Tier M/ }));
    expect(await screen.findByText("Not a headline result.")).toBeVisible();
    expect(screen.getByRole("table", { name: /fixture tierM/ })).toHaveTextContent("Crosswalk-only (reference, no text)");

    fireEvent.click(screen.getByRole("radio", { name: /Tier P/ }));
    fireEvent.click(await screen.findByRole("radio", { name: /ItemWise subset/ }));
    const subset = await screen.findByRole("table", { name: /fixture itemwise/ });
    expect(within(subset).getByText("ItemWise")).toBeVisible();
    const pairedTable = screen.getByRole("table", { name: /fixture paired/ });
    expect(bodyRows(pairedTable)).toHaveLength(1);
    expect(pairedTable).toHaveTextContent("ItemWise");
  });

  it("switches model and disables ablations where they were not run", async () => {
    const fetchMock = stubApi();
    renderRg("/rg/evaluation");
    await mainTable();

    fireEvent.click(screen.getByRole("radio", { name: /gpt-oss-120b/ }));
    fireEvent.click(screen.getByRole("radio", { name: /Ablations/ }));
    expect(await screen.findByRole("table", { name: /fixture ablations/ })).toHaveTextContent("RegBridge w/o graph");

    fireEvent.click(screen.getByRole("radio", { name: /Main systems/ }));
    fireEvent.click(screen.getByRole("radio", { name: /^Beam/ }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(expect.stringMatching(/\/evaluation\/beam$/), expect.anything()),
    );
    await waitFor(() => expect(screen.getByRole("radio", { name: /Ablations/ })).toBeDisabled());
    expect(screen.getByText(/Beam, open-weight/)).toBeVisible();
  });

  it("never shows numbers when the API is unavailable", async () => {
    stubApi(false);
    renderRg("/rg/evaluation");
    expect(await screen.findByRole("heading", { name: "Frozen results unavailable" })).toBeVisible();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByRole("complementary", { name: "Research prototype disclaimer" })).toBeVisible();
  });
});

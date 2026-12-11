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

  it("shows one results table with headline numbers, and keeps secondary analyses collapsed", async () => {
    stubApi();
    renderRg("/rg/evaluation");

    expect(await screen.findByRole("heading", { level: 1, name: /frozen test set/ })).toBeVisible();
    expect(screen.getByRole("complementary", { name: "Research prototype disclaimer" })).toBeVisible();
    expect(screen.getByRole("link", { name: "Evaluation" })).toHaveAttribute("href", "/rg/evaluation");

    const table = await mainTable();
    expect(bodyRows(table)).toHaveLength(4);
    expect(within(table).queryByText("ItemWise")).toBeNull();
    expect(screen.getByText("RegBridge macro-F1").nextElementSibling).toHaveTextContent("0.741");
    expect(screen.getByText(/Best baseline macro-F1 \(Long-Context\)/).nextElementSibling).toHaveTextContent("0.282");

    // Removed for a calmer page: the notes box, the unsafe-miss list and the provenance panel.
    expect(screen.queryByRole("region", { name: /Read these results with/ })).toBeNull();
    expect(screen.queryByRole("heading", { name: /unsafe misses/i })).toBeNull();
    expect(screen.queryByText(/Runs and provenance/)).toBeNull();

    // Secondary analyses start collapsed.
    const paired = screen.getByRole("heading", { name: "Is the difference real?" }).closest("details")!;
    expect(paired).not.toHaveAttribute("open");
    fireEvent.click(within(paired).getByText("Is the difference real?"));

    // Paired bootstrap shows baselines only in the main view (no ItemWise, no ablations).
    const pairedTable = screen.getByRole("table", { name: /fixture paired/ });
    expect(bodyRows(pairedTable).map((r) => within(r).getByRole("rowheader").textContent)).toEqual([
      "Long-Context",
      "Rules-only",
    ]);
    expect(within(pairedTable).getAllByText("<0.0002")).toHaveLength(2);

    expect(screen.getByRole("table", { name: /fixture format/ })).toHaveTextContent("102 (4.1)");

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
    expect(table).toBeVisible();
    fireEvent.click(screen.getByText("Confusion matrix"));
    const matrix = () => screen.getByRole("table", { name: /reference label \(rows\)/ });
    expect(matrix()).toHaveAccessibleName(/^RegBridge: .* 4 unsafe/);
    fireEvent.change(screen.getByRole("combobox", { name: "System" }), { target: { value: "b-lc" } });
    expect(matrix()).toHaveAccessibleName(/^Long-Context: .* 120 unsafe/);
    expect(within(matrix()).getByText("No decision")).toBeVisible();
  });

  it("hides an unscored benchmark, labels the crosswalk check, and shows the ItemWise subset", async () => {
    stubApi();
    renderRg("/rg/evaluation");
    await mainTable();

    expect(screen.queryByRole("radio", { name: /SPIRIT & CONSORT/ })).toBeNull();
    expect(document.body.textContent).not.toMatch(/Tier [PHM]\b/);

    fireEvent.click(screen.getByRole("radio", { name: /Crosswalk check/ }));
    expect(await screen.findByText(/A consistency check, not a headline result/)).toBeVisible();
    expect(screen.getByRole("table", { name: /fixture crosswalk check/ })).toHaveTextContent("Crosswalk-only (reference, no text)");

    fireEvent.click(screen.getByRole("radio", { name: /PRISMA reviews/ }));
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
    expect(screen.getByText(/Beam · PRISMA/)).toBeVisible();
  });

  it("never shows numbers when the API is unavailable", async () => {
    stubApi(false);
    renderRg("/rg/evaluation");
    expect(await screen.findByRole("heading", { name: "Frozen results unavailable" })).toBeVisible();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByRole("complementary", { name: "Research prototype disclaimer" })).toBeVisible();
  });
});

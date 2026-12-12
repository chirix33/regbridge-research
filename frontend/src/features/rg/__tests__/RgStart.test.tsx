/** Pick page (/rg/start) and the Analyze view (AnalysisProgress). */
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setRgDataSource } from "../api";
import { AnalysisProgress } from "../components/analyze/AnalysisProgress";
import { isAnalysisProgressInstant, setAnalysisProgressInstant } from "../components/analyze/replay";
import { pipelineStages } from "../components/analyze/stages";
import { MOCK_SPIRIT_RESULT } from "../mocks/data";
import type { AnalysisResult, RGDocumentSummary } from "../types";
import { renderRg } from "./renderRg";

const STAGE_TITLES = [
  "Parse and segment the document",
  "Tag sentences to SPIRIT 2013 items",
  "Build the version graph",
  "Check meaning against the new wording",
  "Apply crosswalk constraints",
  "Decide each item",
];

/** A result shaped like the backend's, with the additive fields the Analyze view reads. */
function liveResult(): AnalysisResult {
  return {
    ...MOCK_SPIRIT_RESULT,
    analysis_id: "rga-live-1",
    model_mode: "live",
    model_name: "gpt-oss:120b-cloud",
    usage: { requests: 5, input_tokens: 1000, output_tokens: 500, latency_ms: 4200 },
    ...({
      model_calls: [
        { stage: "tagging", status: "completed" },
        { stage: "tagging", status: "completed" },
        { stage: "tagging", status: "abstained" },
        { stage: "semantic", status: "completed" },
        { stage: "semantic", status: "completed" },
      ],
      stale_references: [{ sid: "s003" }, { sid: "s015" }],
      document: { sentences: Array.from({ length: 23 }, (_, i) => ({ sid: `s${i}` })) },
    } as object),
  };
}

const originalMatchMedia = window.matchMedia;
function setReducedMotion(on: boolean) {
  window.matchMedia = vi.fn((query: string) => ({
    matches: on && query.includes("reduce"),
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
}

let instantBefore = false;
beforeEach(() => {
  instantBefore = isAnalysisProgressInstant();
  setAnalysisProgressInstant(false);
});
afterEach(() => {
  window.matchMedia = originalMatchMedia;
  setAnalysisProgressInstant(instantBefore);
  vi.useRealTimers();
});

describe("pipeline stages", () => {
  it("follows the real pipeline order and reads every count from the result", () => {
    const result = liveResult();
    const stages = pipelineStages("spirit-2013-2025", result);
    expect(stages.map((stage) => stage.title)).toEqual(STAGE_TITLES);
    expect(stages.map((stage) => stage.kind)).toEqual(["deterministic", "model", "deterministic", "model", "deterministic", "deterministic"]);

    const facts = Object.fromEntries(stages.map((stage) => [stage.id, stage.facts.map((f) => `${f.value} ${f.label[1]}`)]));
    expect(facts.parse).toEqual(["23 sentences"]);
    const taggedSids = new Set(result.tagging.map((tag) => tag.sid)).size;
    expect(facts.tag).toEqual([`${taggedSids} sentences tagged`, "3 model calls"]);
    expect(stages[1]?.note).toBe("1 call abstained");
    expect(facts.graph).toEqual([`${result.graph.nodes.length} nodes`, `${result.graph.edges.length} edges`, "2 stale references"]);
    expect(facts.semantic).toContain("2 model calls");
    expect(facts.semantic).toContain(`${result.decisions.filter((d) => d.abstained).length} abstentions`);
    expect(facts.decide?.[0]).toBe(`${result.decisions.length} decisions`);
  });

  it("leaves out counts the result does not carry instead of guessing", () => {
    const stages = pipelineStages("prisma-2009-2020", { ...MOCK_SPIRIT_RESULT, model_mode: "fixture" });
    expect(stages[0]?.facts).toEqual([]);
    expect(stages[1]?.title).toBe("Tag sentences to PRISMA 2009 items");
    expect(stages[1]?.facts.map((f) => f.label[1])).toEqual(["sentences tagged"]);
    expect(stages[1]?.note).toBe("offline fixture model");
    expect(pipelineStages("spirit-2013-2025").every((stage) => stage.facts.length === 0)).toBe(true);
  });
});

describe("AnalysisProgress", () => {
  it("opens a saved analysis without pretending that any step runs", () => {
    render(<AnalysisProgress pairId="spirit-2013-2025" status="running" />);
    expect(screen.getByRole("heading", { name: "Opening the saved analysis…" })).toBeVisible();
    expect(screen.queryByRole("list", { name: "RegBridge pipeline steps" })).toBeNull();
    expect(document.body.textContent).not.toMatch(/running|Analyzing/);
    expect(screen.getByText(/Nothing is analysed now/)).toBeVisible();
    expect(screen.getByRole("status")).toHaveTextContent("Opening the saved analysis.");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("shows every stage as running while an analysis request is in flight, with no fake progress", () => {
    render(<AnalysisProgress pairId="spirit-2013-2025" status="running" inflight="analysis" />);
    expect(screen.getByRole("heading", { name: "Analyzing the document" })).toBeVisible();
    const rail = screen.getByRole("list", { name: "RegBridge pipeline steps" });
    const items = within(rail).getAllByRole("listitem");
    expect(items).toHaveLength(6);
    items.forEach((item, index) => {
      expect(item).toHaveTextContent(STAGE_TITLES[index] as string);
      expect(item).toHaveTextContent(/running/);
      expect(item).toHaveAttribute("data-state", "running");
    });
    expect(document.body.textContent).not.toMatch(/\d+\s?%/);
    expect(screen.getByRole("status")).toHaveTextContent(/counts appear when it returns/);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("labels a stored analysis as a replay, plays it with counts, and can be skipped", () => {
    setReducedMotion(false);
    vi.useFakeTimers();
    const onDone = vi.fn();
    const result = liveResult();
    render(<AnalysisProgress pairId="spirit-2013-2025" status="done" result={result} precomputed onDone={onDone} />);
    expect(screen.getByRole("heading", { name: "Replaying the recorded analysis" })).toBeVisible();
    expect(screen.getByText(/computed earlier and stored \(the recorded run took 4\.2 s\)/)).toBeVisible();
    expect(screen.getByText(/no model is called now/)).toBeVisible();

    act(() => {
      vi.advanceTimersByTime(200);
    });
    const rail = screen.getByRole("list", { name: "RegBridge pipeline steps" });
    expect(within(rail).getAllByRole("listitem")[0]).toHaveAttribute("data-state", "done");
    expect(within(rail).getAllByRole("listitem")[1]).toHaveAttribute("data-state", "active");
    expect(within(rail).getByText("23 sentences", { selector: ".rg-sr-only" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Skip replay/ }));
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(within(rail).getAllByRole("listitem").every((item) => item.getAttribute("data-state") === "done")).toBe(true);
    expect(within(rail).getByText(`${result.decisions.length} decisions`, { selector: ".rg-sr-only" })).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it("finishes the replay on its own in about three seconds", () => {
    setReducedMotion(false);
    vi.useFakeTimers();
    const onDone = vi.fn();
    render(<AnalysisProgress pairId="spirit-2013-2025" status="done" result={liveResult()} precomputed onDone={onDone} />);
    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(onDone).not.toHaveBeenCalled();
    for (let i = 0; i < 30; i += 1) act(() => {
      vi.advanceTimersByTime(200);
    });
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("heading", { name: "Analysis ready" })).toBeVisible();
    expect(screen.getByRole("status")).toHaveTextContent(`Analysis ready: ${MOCK_SPIRIT_RESULT.decisions.length} decisions.`);
  });

  it("skips straight to the counts and hands over at once under reduced motion", () => {
    setReducedMotion(true);
    const onDone = vi.fn();
    render(<AnalysisProgress pairId="spirit-2013-2025" status="done" result={liveResult()} precomputed onDone={onDone} />);
    const items = within(screen.getByRole("list", { name: "RegBridge pipeline steps" })).getAllByRole("listitem");
    expect(items.every((item) => item.getAttribute("data-state") === "done")).toBe(true);
    expect(screen.getByRole("heading", { name: "Analysis ready" })).toBeVisible();
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it("hands over at once where nothing can animate (no matchMedia, as in jsdom)", () => {
    // @ts-expect-error -- simulate an environment without matchMedia
    delete window.matchMedia;
    const onDone = vi.fn();
    const { rerender } = render(<AnalysisProgress pairId="spirit-2013-2025" status="running" onDone={onDone} />);
    expect(onDone).not.toHaveBeenCalled();
    rerender(<AnalysisProgress pairId="spirit-2013-2025" status="done" result={liveResult()} precomputed onDone={onDone} />);
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it("states the real server time of a live result", () => {
    setReducedMotion(false);
    render(<AnalysisProgress pairId="spirit-2013-2025" status="done" result={liveResult()} />);
    expect(screen.getByRole("heading", { name: "Analysis finished" })).toBeVisible();
    expect(screen.getByText(/server time 4\.2 s/)).toBeVisible();
    expect(screen.getByText(/gpt-oss-120b/)).toBeVisible();
  });

  it("hands over at once when page tests switch the replay off", () => {
    setAnalysisProgressInstant(true);
    const onDone = vi.fn();
    render(<AnalysisProgress pairId="spirit-2013-2025" status="done" result={liveResult()} precomputed onDone={onDone} />);
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("heading", { name: "Analysis ready" })).toBeVisible();
  });

  it("shows the error with a way back", () => {
    const onBack = vi.fn();
    render(<AnalysisProgress pairId="spirit-2013-2025" status="error" error="Live analysis is off." onBack={onBack} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Live analysis is off.");
    fireEvent.click(screen.getByRole("button", { name: "Back to setup" }));
    expect(onBack).toHaveBeenCalled();
  });
});

describe("pick page", () => {
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
  const docs: RGDocumentSummary[] = [
    {
      doc_id: "scctm-prot-0001",
      pair_id: "spirit-2013-2025",
      doc_type: "protocol",
      title: "Showcase one",
      showcase: true,
      split: "dev",
      n_sentences: 212,
      source: { license: "CC-BY-4.0" },
    },
    { doc_id: "scctm-prot-0002", pair_id: "spirit-2013-2025", doc_type: "protocol", title: "Showcase two", showcase: true, split: "dev" },
    { doc_id: "scctm-prot-0004", pair_id: "spirit-2013-2025", doc_type: "protocol", title: "Held-out four", showcase: false, split: "heldout" },
  ];
  let resolveAnalyze: ((response: Response) => void) | null = null;

  beforeEach(() => {
    setRgDataSource("api");
    resolveAnalyze = null;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.endsWith("/analyze")) return new Promise<Response>((resolve) => (resolveAnalyze = resolve));
        if (url.includes("/documents?pair_id=spirit")) return Promise.resolve(json({ documents: docs }));
        if (url.includes("/documents?")) return Promise.resolve(json({ documents: [] }));
        if (url.endsWith("/pairs")) return Promise.resolve(json({ pairs: [{ pair_id: "spirit-2013-2025" }, { pair_id: "consort-2010-2025" }, { pair_id: "prisma-2009-2020" }] }));
        return Promise.resolve(json({}, 404));
      }),
    );
  });
  afterEach(() => {
    setRgDataSource(null);
    vi.unstubAllGlobals();
  });

  it("offers the three guideline changes and only the showcase documents as cards", async () => {
    renderRg("/rg/start?pair=spirit-2013-2025");
    expect(await screen.findByRole("radio", { name: /SPIRIT 2013 → 2025.*Legacy trial protocol/ })).toBeChecked();
    expect(screen.getByRole("radio", { name: /CONSORT 2010 → 2025.*Legacy trial results report/ })).not.toBeChecked();
    expect(screen.getByRole("radio", { name: /PRISMA 2009 → 2020.*Legacy systematic review/ })).toBeInTheDocument();

    const first = await screen.findByRole("radio", { name: /Showcase one/ });
    expect(first).toBeChecked();
    const card = first.closest("label") as HTMLElement;
    expect(card).toHaveTextContent("Trial protocol · SPIRIT 2013 → 2025");
    expect(card).toHaveTextContent("Development split · Article licence CC BY 4.0 · 212 sentences · scctm-prot-0001");
    // The radio is named by the plain title; type, licence, size and id are its description.
    expect(first).toHaveAccessibleName("Showcase one");
    expect(first).toHaveAccessibleDescription(/Trial protocol · SPIRIT 2013 → 2025.*scctm-prot-0001/);
    // Few documents: no search box.
    expect(screen.queryByRole("searchbox", { name: "Find a document" })).toBeNull();
    expect(screen.queryByRole("radio", { name: /Held-out four/ })).toBeNull();

    fireEvent.click(screen.getByRole("radio", { name: /Showcase two/ }));
    expect(screen.getByRole("radio", { name: /Showcase two/ }).closest("label")).toHaveAttribute("data-selected", "true");
    expect(card).toHaveAttribute("data-selected", "false");

    fireEvent.click(screen.getByRole("button", { name: "Show all 3 benchmark documents" }));
    expect(screen.getByRole("radio", { name: /Held-out four/ })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Open analysis/ })).toHaveLength(1);
  });

  it("offers only documents with a stored analysis when the API lists them", async () => {
    const base = vi.mocked(fetch).getMockImplementation() as (url: string) => Promise<Response>;
    vi.mocked(fetch).mockImplementation(((url: string) =>
      url.includes("/stored-analyses?pair_id=spirit")
        ? Promise.resolve(json({ documents: [{ doc_id: "scctm-prot-0004", pair_id: "spirit-2013-2025", models: ["gpt-oss-120b", "beam"] }] }))
        : url.includes("/stored-analyses?")
          ? Promise.resolve(json({ documents: [] }))
          : base(url)) as typeof fetch);
    renderRg("/rg/start?pair=spirit-2013-2025");
    const heldOut = await screen.findByRole("radio", { name: /Held-out four/ });
    expect(heldOut).toBeChecked();
    expect(heldOut.closest("label")).toHaveTextContent("Test set");
    expect(screen.queryByRole("radio", { name: /Showcase one/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /benchmark documents/ })).toBeNull();

    fireEvent.click(screen.getByRole("radio", { name: /CONSORT 2010 → 2025/ }));
    expect(await screen.findByText(/No stored analyses are available for this guideline change here/)).toBeVisible();
  });

  it("offers a search box by title or id when a pair has many documents", async () => {
    const many: RGDocumentSummary[] = [
      ...docs,
      ...Array.from({ length: 9 }, (_, i) => ({
        doc_id: `scctm-prot-01${i}`,
        pair_id: "spirit-2013-2025",
        doc_type: "protocol",
        title: i === 4 ? "Yoga for chronic low back pain" : `Other protocol ${i}`,
        showcase: false,
        split: "heldout",
        source: { article_license: "cc by-nc-nd" },
      })),
    ];
    const base = vi.mocked(fetch).getMockImplementation() as (url: string) => Promise<Response>;
    vi.mocked(fetch).mockImplementation(((url: string) =>
      url.includes("/documents?pair_id=spirit") ? Promise.resolve(json({ documents: many })) : base(url)) as typeof fetch);
    renderRg("/rg/start?pair=spirit-2013-2025");

    const search = await screen.findByRole("searchbox", { name: "Find a document" });
    expect(screen.getByText("12 documents with a stored analysis.")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Open analysis/ })).toHaveLength(1);

    // By title: matches outside the showcase cards are listed too, and the first match is selected.
    fireEvent.change(search, { target: { value: "yoga" } });
    const yoga = screen.getByRole("radio", { name: "Yoga for chronic low back pain" });
    expect(yoga).toBeChecked();
    expect(yoga).toHaveAccessibleDescription("scctm-prot-014 · Test set · Article licence CC BY-NC-ND");
    expect(screen.queryByRole("radio", { name: /Showcase one/ })).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("1 of 12 documents match.");

    // By id.
    fireEvent.change(search, { target: { value: "PROT-0002" } });
    expect(screen.getByRole("radio", { name: "Showcase two" })).toBeChecked();
    expect(within(screen.getByRole("radiogroup", { name: "Choose the legacy document" })).getAllByRole("radio")).toHaveLength(1);

    fireEvent.change(search, { target: { value: "no such trial" } });
    expect(screen.getByRole("status")).toHaveTextContent("No documents match “no such trial”.");
    // Some sources here carry no PMCID, so the page makes no claim about where the texts came from.
    expect(screen.queryByText(/full text of a PubMed Central article/)).toBeNull();
    expect(screen.getByRole("button", { name: /Open analysis/ })).toBeDisabled();
  });

  it("names each benchmark document's source format and says they are PMC full texts", async () => {
    const sourced: RGDocumentSummary[] = [
      { doc_id: "scctm-prot-0001", pair_id: "spirit-2013-2025", doc_type: "protocol", title: "Corpus protocol", showcase: true, split: "dev", source: { dataset: "SPIRIT-CONSORT-TM", pmcid: "PMC1", license: "CC-BY-4.0" } },
      { doc_id: "prisma-suda2025-10", pair_id: "spirit-2013-2025", doc_type: "systematic_review", title: "XML review", showcase: true, split: "heldout", source: { dataset: "PRISMA-AI", pmcid: "PMC2", fulltext_source: "Europe PMC fullTextXML", license: "cc-by" } },
    ];
    const base = vi.mocked(fetch).getMockImplementation() as (url: string) => Promise<Response>;
    vi.mocked(fetch).mockImplementation(((url: string) =>
      url.includes("/documents?pair_id=spirit") ? Promise.resolve(json({ documents: sourced })) : base(url)) as typeof fetch);
    renderRg("/rg/start?pair=spirit-2013-2025");

    expect(await screen.findByRole("radio", { name: "Corpus protocol" })).toHaveAccessibleDescription(/Development split · Text from SPIRIT-CONSORT-TM/);
    expect(screen.getByRole("radio", { name: "XML review" })).toHaveAccessibleDescription(/Test set · JATS XML from Europe PMC/);
    expect(screen.getByText(/full text of a PubMed Central article/)).toBeInTheDocument();
  });

  it("points visitors without the XML file to pasting text", async () => {
    renderRg("/rg/start");
    fireEvent.click(await screen.findByRole("radio", { name: "Upload PMC article" }));
    expect(screen.getByText("Where do I get this file?")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Paste your text instead" }));
    expect(screen.getByRole("radio", { name: "Paste text" })).toBeChecked();
    expect(screen.getByLabelText("Legacy document text")).toBeInTheDocument();
  });

  it("validates uploads inline and shows a removable file card", async () => {
    renderRg("/rg/start");
    fireEvent.click(await screen.findByRole("radio", { name: "Upload PMC article" }));
    const input = screen.getByLabelText(/PMC JATS XML file/);
    expect(screen.getByRole("button", { name: /Run analysis/ })).toBeDisabled();
    expect(screen.getByText(/public or properly de-identified material only/)).toBeVisible();

    fireEvent.change(input, { target: { files: [new File(["hello"], "notes.pdf", { type: "application/pdf" })] } });
    expect(await screen.findByRole("alert")).toHaveTextContent(/not an XML file/);
    expect(input).toHaveAttribute("aria-invalid", "true");

    const big = new File(["x"], "huge.xml", { type: "application/xml" });
    Object.defineProperty(big, "size", { value: 5_000_000 });
    fireEvent.change(input, { target: { files: [big] } });
    expect(await screen.findByRole("alert")).toHaveTextContent(/5\.0 MB\. The limit is 4 MB/);

    fireEvent.change(input, { target: { files: [new File(["<root/>"], "plain.xml")] } });
    expect(await screen.findByRole("alert")).toHaveTextContent(/no JATS <article> element/);

    fireEvent.change(input, { target: { files: [new File(["<article><body/></article>"], "trial.nxml")] } });
    const fileCard = await screen.findByRole("group", { name: /Chosen file: trial\.nxml/ });
    expect(fileCard).toHaveFocus();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("button", { name: /Run analysis/ })).toBeEnabled();

    fireEvent.click(within(fileCard).getByRole("button", { name: "Remove trial.nxml" }));
    expect(screen.getByLabelText(/PMC JATS XML file/)).toHaveFocus();
    expect(screen.getByRole("button", { name: /Run analysis/ })).toBeDisabled();
  });

  it("shows the drag-over state and accepts a dropped file", async () => {
    renderRg("/rg/start");
    fireEvent.click(await screen.findByRole("radio", { name: "Upload PMC article" }));
    const zone = screen.getByLabelText(/PMC JATS XML file/).closest(".rgs-drop") as HTMLElement;
    fireEvent.dragEnter(zone);
    expect(zone).toHaveAttribute("data-dragging", "true");
    expect(zone).toHaveTextContent("Drop to add the file");
    fireEvent.drop(zone, { dataTransfer: { files: [new File(["<article/>"], "dropped.xml")] } });
    expect(await screen.findByRole("group", { name: /Chosen file: dropped\.xml/ })).toBeInTheDocument();
  });

  it("turns into the Analyze view while the upload is analysed, then opens the result", async () => {
    setReducedMotion(false);
    renderRg("/rg/start");
    fireEvent.click(await screen.findByRole("radio", { name: "Upload PMC article" }));
    fireEvent.change(screen.getByLabelText(/PMC JATS XML file/), {
      target: { files: [new File(["<article><body/></article>"], "trial.nxml")] },
    });
    await screen.findByRole("group", { name: /Chosen file: trial\.nxml/ });
    fireEvent.click(screen.getByRole("button", { name: /Run analysis/ }));

    const heading = await screen.findByRole("heading", { level: 1, name: "Analyzing the document" });
    expect(heading).toHaveFocus();
    expect(screen.getByText("trial.nxml")).toBeVisible();
    expect(screen.queryByRole("form", { name: "Set up an analysis" })).toBeNull();

    await act(async () => {
      resolveAnalyze?.(json(liveResult()));
      await Promise.resolve();
    });
    expect(await screen.findByRole("heading", { level: 1, name: /Analysis finished|Analysis ready/ })).toBeVisible();
    fireEvent.click(await screen.findByRole("button", { name: /Show results/ }));
    // The pick page unmounts: the results route takes over.
    expect(screen.queryByText("trial.nxml")).toBeNull();
  });
});

describe("pick page without the API", () => {
  beforeEach(() => setRgDataSource("mock"));
  afterEach(() => setRgDataSource(null));

  it("explains why pasted text cannot run and goes back to the setup with the text kept", async () => {
    renderRg("/rg/start");
    fireEvent.click(await screen.findByRole("radio", { name: /Paste text/ }));
    const text = "This protocol follows SPIRIT 2013. Participants are adults aged 18 or over.";
    fireEvent.change(screen.getByLabelText("Legacy document text"), { target: { value: text } });
    fireEvent.click(screen.getByRole("button", { name: /Run analysis/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/needs the RegBridge API/);
    expect(screen.getByRole("heading", { name: "The analysis did not run" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Back to setup" }));
    expect(screen.getByLabelText("Legacy document text")).toHaveValue(text);
  });
});

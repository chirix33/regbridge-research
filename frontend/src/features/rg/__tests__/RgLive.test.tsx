/** Live runs with a chosen model: the model picker, job polling, queued and running states, and the model label. */
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setRgDataSource } from "../api";
import { AnalysisProgress } from "../components/analyze/AnalysisProgress";
import { effectiveModel, type LiveCatalogue, type LiveJob } from "../live";
import { MOCK_SPIRIT_RESULT } from "../mocks/data";
import type { AnalysisResult } from "../types";
import { renderRg } from "./renderRg";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

function catalogue(overrides: Partial<LiveCatalogue> = {}): LiveCatalogue {
  return {
    live_enabled: true,
    default_model: "gpt-oss-120b",
    models: [
      { id: "gpt-oss-120b", label: "gpt-oss-120b", provider: "Ollama Cloud", provider_model: "gpt-oss:120b-cloud", licence: "Apache 2.0", available: true },
      { id: "beam", label: "Beam", provider: "Ollama Cloud", provider_model: "beam:cloud", licence: "Apache 2.0", available: false },
      { id: "deepseek-v4.1-flash", label: "DeepSeek-V4.1-Flash", provider: "Ollama Cloud", provider_model: "deepseek-v4.1-flash:1017-cloud", licence: "MIT", available: true },
    ],
    limits: { per_hour: 10, daily_cap: 200, max_text_chars: 200_000, max_jats_chars: 4_000_000, max_queued: 8 },
    note: "Live runs use the same prompts, rules and model settings as the evaluation in the paper. Model output can vary between runs.",
    ...overrides,
  };
}

function result(): AnalysisResult {
  return {
    ...MOCK_SPIRIT_RESULT,
    analysis_id: "rga-live-7",
    doc_id: "uploaded-7",
    model_mode: "live",
    model_name: "deepseek-v4.1-flash:1017-cloud",
    model_settings: { profile: "deepseek-v4.1-flash", temperature: 0 },
  };
}

function job(overrides: Partial<LiveJob> = {}): LiveJob {
  return {
    job_id: "job-1",
    status: "queued",
    model: "deepseek-v4.1-flash",
    pair_id: "spirit-2013-2025",
    created_at: "2026-12-11T10:00:00+00:00",
    started_at: null,
    finished_at: null,
    elapsed_seconds: 0,
    queued_seconds: 0,
    analysis_id: null,
    error: null,
    ...overrides,
  };
}

describe("effectiveModel", () => {
  it("uses the pick when it can run, else the default, else the first model that can", () => {
    expect(effectiveModel(catalogue(), "deepseek-v4.1-flash")).toBe("deepseek-v4.1-flash");
    expect(effectiveModel(catalogue(), "beam")).toBe("gpt-oss-120b");
    expect(effectiveModel(catalogue({ default_model: "beam" }), null)).toBe("gpt-oss-120b");
    expect(effectiveModel(catalogue({ live_enabled: false }), "gpt-oss-120b")).toBeNull();
    expect(effectiveModel(undefined, null)).toBeNull();
  });
});

describe("AnalysisProgress with a live job", () => {
  afterEach(() => vi.useRealTimers());

  it("shows a queued job as waiting, with the model and a ticking queue time, and no fake progress", () => {
    vi.useFakeTimers();
    const { rerender } = render(
      <AnalysisProgress pairId="spirit-2013-2025" status="running" live={{ status: "queued", model: "Beam", queuedSeconds: 12 }} />,
    );
    expect(screen.getByRole("heading", { name: "Waiting in the queue" })).toBeVisible();
    expect(screen.getByText(/Beam · queued 12 s/)).toBeVisible();
    const items = within(screen.getByRole("list", { name: "RegBridge pipeline steps" })).getAllByRole("listitem");
    expect(items.every((item) => item.getAttribute("data-state") === "pending")).toBe(true);
    expect(screen.getByRole("status")).toHaveTextContent("Live run with Beam is waiting in the queue.");
    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(screen.getByText(/Beam · queued 15 s/)).toBeVisible();

    rerender(
      <AnalysisProgress pairId="spirit-2013-2025" status="running" live={{ status: "running", model: "Beam", queuedSeconds: 16, elapsedSeconds: 48 }} />,
    );
    expect(screen.getByRole("heading", { name: "Analyzing the document" })).toBeVisible();
    expect(screen.getByText(/Beam · running 48 s/)).toBeVisible();
    expect(screen.getByText(/takes from under a minute to several minutes/)).toBeVisible();
    act(() => {
      vi.advanceTimersByTime(25_000);
    });
    expect(screen.getByText(/Beam · running 1 min 13 s/)).toBeVisible();
    within(screen.getByRole("list", { name: "RegBridge pipeline steps" }))
      .getAllByRole("listitem")
      .forEach((item) => expect(item).toHaveAttribute("data-state", "running"));
    expect(document.body.textContent).not.toMatch(/\d+\s?%/);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("names the model and the job's run time once the result is in", () => {
    render(
      <AnalysisProgress
        pairId="spirit-2013-2025"
        status="done"
        result={result()}
        live={{ status: "completed", model: "DeepSeek-V4.1-Flash", elapsedSeconds: 72 }}
      />,
    );
    expect(screen.getByText(/server time 1 min 12 s/)).toBeVisible();
    expect(screen.getByText(/Run with the model DeepSeek-V4\.1-Flash/)).toBeVisible();
  });
});

describe("pick page with live runs", () => {
  let models: LiveCatalogue = catalogue();
  let posted: Record<string, unknown> | null = null;
  let resolveJob: ((response: Response) => void) | null = null;
  let cancelCalls = 0;

  beforeEach(() => {
    setRgDataSource("api");
    models = catalogue();
    posted = null;
    resolveJob = null;
    cancelCalls = 0;
    sessionStorage.clear();
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string, init?: RequestInit) => {
        if (url.endsWith("/live/models")) return Promise.resolve(json(models));
        if (url.endsWith("/live/analyze")) {
          posted = JSON.parse(init?.body as string) as Record<string, unknown>;
          return Promise.resolve(json(job(), 202));
        }
        if (url.endsWith("/cancel")) {
          cancelCalls += 1;
          return Promise.resolve(json(job({ status: "cancelled", error: "The live run was cancelled. No decision was made." })));
        }
        if (url.includes("/live/jobs/")) return new Promise<Response>((resolve) => (resolveJob = resolve));
        if (url.includes("/documents?")) return Promise.resolve(json({ documents: [] }));
        if (url.endsWith("/pairs")) return Promise.resolve(json({ pairs: [{ pair_id: "spirit-2013-2025" }] }));
        return Promise.resolve(json({ detail: "not found" }, 404));
      }),
    );
  });
  afterEach(() => {
    setRgDataSource(null);
    vi.unstubAllGlobals();
  });

  async function chooseUpload() {
    renderRg("/rg/start");
    fireEvent.click(await screen.findByRole("radio", { name: "Upload XML" }));
    fireEvent.change(screen.getByLabelText(/Upload a PMC JATS XML file/), {
      target: { files: [new File(["<article><body/></article>"], "trial.nxml")] },
    });
    await screen.findByRole("group", { name: /Chosen file: trial\.nxml/ });
  }

  it("offers the models, runs the chosen one as a job, polls it and opens the result with its model named", async () => {
    await chooseUpload();
    const group = await screen.findByRole("radiogroup", { name: "Choose the model" });
    const gptOss = within(group).getByRole("radio", { name: "gpt-oss-120b default" });
    expect(gptOss).toBeChecked();
    expect(gptOss).toHaveAccessibleDescription("Ollama Cloud · Apache 2.0 licence");
    expect(within(group).getByRole("radio", { name: "DeepSeek-V4.1-Flash" })).toHaveAccessibleDescription("Ollama Cloud · MIT licence");
    const beam = within(group).getByRole("radio", { name: /Beam/ });
    expect(beam).toBeDisabled();
    expect(beam.closest("label")).toHaveTextContent("Not configured on this deployment");
    expect(screen.getByText(/Up to 10 live runs per hour from one visitor/)).toBeVisible();

    fireEvent.click(within(group).getByRole("radio", { name: /DeepSeek-V4\.1-Flash/ }));
    expect(screen.getByText(/with DeepSeek-V4\.1-Flash\. A live run takes/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /Run analysis/ }));

    expect(await screen.findByRole("heading", { level: 1, name: "Waiting in the queue" })).toHaveFocus();
    expect(screen.getByText(/DeepSeek-V4\.1-Flash · queued/)).toBeVisible();
    expect(posted).toMatchObject({ pair_id: "spirit-2013-2025", model: "deepseek-v4.1-flash", doc_type: "uploaded" });
    expect(posted).toHaveProperty("jats_xml");
    expect(posted).not.toHaveProperty("text");

    await act(async () => {
      resolveJob?.(json({ ...job({ status: "completed", elapsed_seconds: 41, analysis_id: "rga-live-7" }), result: result() }));
      await Promise.resolve();
    });
    // No animation in jsdom: the view hands over at once and the stored-analysis page takes over.
    const details = await screen.findByRole("list", { name: "Analysis details" });
    expect(details).toHaveTextContent("New analysis · made with DeepSeek-V4.1-Flash");
  });

  it("shows a failed job's message and goes back to the setup", async () => {
    await chooseUpload();
    await screen.findByRole("radiogroup", { name: "Choose the model" });
    fireEvent.click(screen.getByRole("button", { name: /Run analysis/ }));
    await screen.findByRole("heading", { name: "Waiting in the queue" });
    await act(async () => {
      resolveJob?.(json(job({ status: "failed", error: "The model did not answer in time. Try again, or try another model." })));
      await Promise.resolve();
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("The model did not answer in time.");
    fireEvent.click(screen.getByRole("button", { name: "Back to setup" }));
    expect(await screen.findByRole("group", { name: /Chosen file: trial\.nxml/ })).toBeInTheDocument();
  });

  it("cancels a queued run and goes back to the setup with the file still chosen", async () => {
    await chooseUpload();
    await screen.findByRole("radiogroup", { name: "Choose the model" });
    fireEvent.click(screen.getByRole("button", { name: /Run analysis/ }));
    await screen.findByRole("heading", { name: "Starting the live run" });
    await act(async () => {
      resolveJob?.(json(job({ status: "queued", queued_seconds: 3 })));
      await Promise.resolve();
    });
    expect(sessionStorage.getItem("rg-live-run:job-1")).toContain("trial.nxml");
    fireEvent.click(await screen.findByRole("button", { name: "Cancel run" }));
    expect(await screen.findByRole("group", { name: /Chosen file: trial\.nxml/ })).toBeInTheDocument();
    expect(cancelCalls).toBe(1);
    expect(sessionStorage.getItem("rg-live-run:job-1")).toBeNull();
  });

  it("picks a running job back up after a reload, from the job in the URL", async () => {
    sessionStorage.setItem(
      "rg-live-run:job-1",
      JSON.stringify({ source: { kind: "text", name: "Pasted text", detail: "510 characters" }, model: "deepseek-v4.1-flash" }),
    );
    renderRg("/rg/start?pair=spirit-2013-2025&job=job-1");
    expect(await screen.findByText("Pasted text")).toBeVisible();
    await act(async () => {
      resolveJob?.(json(job({ status: "running", started_at: "2026-12-11T10:00:05+00:00", elapsed_seconds: 20 })));
      await Promise.resolve();
    });
    expect(await screen.findByRole("heading", { level: 1, name: "Analyzing the document" })).toBeVisible();
    expect(screen.getByText(/DeepSeek-V4\.1-Flash · running/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Cancel run" })).toBeEnabled();
  });

  it("says live analysis is off instead of offering an upload that cannot run", async () => {
    models = catalogue({ live_enabled: false, models: catalogue().models.map((model) => ({ ...model, available: false })) });
    renderRg("/rg/start");
    fireEvent.click(await screen.findByRole("radio", { name: "Paste text" }));
    const note = await screen.findByRole("note", { name: "Live analysis unavailable" });
    expect(note).toHaveTextContent("Live analysis is turned off on this deployment");
    expect(screen.queryByLabelText("Legacy document text")).toBeNull();
    expect(screen.queryByRole("radiogroup", { name: "Choose the model" })).toBeNull();
    expect(screen.getByRole("button", { name: /Run analysis/ })).toBeDisabled();
    fireEvent.click(within(note).getByRole("button", { name: "Choose a benchmark document" }));
    expect(screen.getByRole("radio", { name: "Benchmark document" })).toBeChecked();
  });
});

describe("result of pasted or uploaded text", () => {
  afterEach(() => {
    setRgDataSource(null);
    vi.unstubAllGlobals();
  });

  it("shows the document returned inside the result instead of fetching it by id", async () => {
    setRgDataSource("api");
    const sentence = { sid: "s0001", section: "Methods", text: "Participants will be randomised by computer." };
    const withDocument: AnalysisResult = {
      ...result(),
      document: { doc_id: "uploaded-7", pair_id: "spirit-2013-2025", doc_type: "uploaded", title: "Pasted protocol", source: {}, sentences: [sentence] },
    };
    const fetchMock = vi.fn((url: string) => {
      if (url.endsWith("/analyses/rga-live-7")) return Promise.resolve(json(withDocument));
      if (url.endsWith("/live/models")) return Promise.resolve(json(catalogue()));
      return Promise.resolve(json({ detail: "not found" }, 404));
    });
    vi.stubGlobal("fetch", fetchMock);
    renderRg("/rg/spirit-2013-2025/analysis/rga-live-7?tab=document");
    expect(await screen.findByText(sentence.text)).toBeVisible();
    expect(screen.queryByText(/does not return the text of this document/)).toBeNull();
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/documents/uploaded-7"))).toBe(false);
  });
});

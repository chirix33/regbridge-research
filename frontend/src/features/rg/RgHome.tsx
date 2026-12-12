/**
 * Pick page (`/rg/start`): choose the guideline change, then a legacy document — a benchmark
 * document (opens its stored analysis) or your own (uploaded PMC JATS XML or pasted text, analysed
 * live with a model the visitor picks). While a live analysis runs, the page becomes the Analyze
 * view; the chosen file card morphs into it.
 *
 * Live runs go through `/api/v2/rg/live`: the page starts a job and polls it until the result is
 * ready. Mock data mode, and an API without the live routes, keep the core `/analyze` call.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CloudUpload, InfoCircle, Page, PageEdit, WarningTriangle } from "iconoir-react";
import { useId, useState, type FormEvent } from "react";
import { flushSync } from "react-dom";
import { useNavigate, useSearchParams } from "react-router-dom";

import { analyze, RgApiError } from "./api";
import { AnalysisProgress, type AnalysisSource, type LiveRunInfo } from "./components/analyze/AnalysisProgress";
import { DocumentCards } from "./components/start/DocumentCards";
import { DOC_SEARCH_THRESHOLD, matchesDocQuery } from "./components/start/docSearch";
import { ModelPicker } from "./components/start/ModelPicker";
import { PairCards } from "./components/start/PairCards";
import { UploadDrop } from "./components/start/UploadDrop";
import { formatBytes, type JatsFile } from "./components/start/upload";
import { useDataSource, useDocuments, usePairs, useStoredDocIds } from "./hooks";
import { cancelLiveJob, effectiveModel, liveModelsQuery, modelLabel, startLiveRun, useLiveJob, useLiveModels, type LiveJob } from "./live";
import { usePrefersReducedMotion } from "./motion";
import { PAIR_IDS, type AnalysisResult, type AnalyzeInput, type PairSummary } from "./types";
import "./start.css";

type InputMode = "document" | "jats" | "text";

const FALLBACK_PAIRS: PairSummary[] = PAIR_IDS.map((pair_id) => ({ pair_id }));
const MIN_TEXT = 40;

const MODES = [
  { value: "document", label: "Benchmark document", Icon: Page },
  { value: "jats", label: "Upload PMC article", Icon: CloudUpload },
  { value: "text", label: "Paste text", Icon: PageEdit },
] as const;

/** A run either answers at once (core route) or starts a live job that the page polls. */
type RunStart = { kind: "result"; result: AnalysisResult } | { kind: "job"; job: LiveJob };

type ViewTransitionDocument = Document & { startViewTransition?: (update: () => void) => unknown };

/** What the Analyze view shows while a run is in flight. */
type AnalyzingView = { source: AnalysisSource; model: string | null };

/**
 * A live job's id rides in the URL (`?job=`), so a reload or a reopened tab picks the run back up.
 * The card shown above the stages (file name, size) is kept for the tab in sessionStorage.
 */
const JOB_PARAM = "job";
const RUN_KEY = (jobId: string) => `rg-live-run:${jobId}`;
const RESUMED_SOURCE: AnalysisSource = { kind: "text", name: "Live run", detail: "Reopened after the page was reloaded" };

function rememberRun(jobId: string, view: AnalyzingView | null): void {
  try {
    if (view) globalThis.sessionStorage?.setItem(RUN_KEY(jobId), JSON.stringify(view));
  } catch {
    // Storage can be full or blocked; the run still resumes from the URL, with a generic card.
  }
}

function recallRun(jobId: string): AnalyzingView {
  try {
    const raw = globalThis.sessionStorage?.getItem(RUN_KEY(jobId));
    const parsed = raw ? (JSON.parse(raw) as Partial<AnalyzingView>) : null;
    if (parsed?.source && typeof parsed.source.name === "string") {
      return { source: parsed.source, model: typeof parsed.model === "string" ? parsed.model : null };
    }
  } catch {
    // Fall through to the generic card.
  }
  return { source: RESUMED_SOURCE, model: null };
}

function forgetRun(jobId: string | null): void {
  if (!jobId) return;
  try {
    globalThis.sessionStorage?.removeItem(RUN_KEY(jobId));
  } catch {
    // Nothing to clean up.
  }
}

export function RgHome() {
  const [params, setParams] = useSearchParams();
  const pairs = usePairs();
  const source = useDataSource().data;
  const pairId = params.get("pair") ?? PAIR_IDS[0];
  const [mode, setMode] = useState<InputMode>("document");
  const [docId, setDocId] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [jats, setJats] = useState<JatsFile | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [docQuery, setDocQuery] = useState("");
  const [analyzing, setAnalyzing] = useState<AnalyzingView | null>(null);
  const resumeJobId = params.get(JOB_PARAM);
  const [pickedModel, setPickedModel] = useState<string | null>(null);
  const liveModels = useLiveModels();
  const catalogue = liveModels.data;
  // Live runs use /live once the API lists its models; mock mode and an API without live routes keep the core path.
  const usesLive = source === "api" && Boolean(catalogue);
  const model = effectiveModel(catalogue, pickedModel);
  const liveOff = usesLive && !model;
  const modelsLoading = source === "api" && liveModels.isLoading;
  const documents = useDocuments(pairId);
  const stored = useStoredDocIds(pairId);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const reduced = usePrefersReducedMotion();
  const ids = { pair: useId(), doc: useId(), mode: useId(), text: useId(), notice: useId(), cta: useId(), model: useId(), modelNote: useId() };

  // Only documents with a stored analysis are offered: the others would need a model run to open.
  const storedIds = stored.data ? new Set(stored.data) : null;
  const allDocs = (documents.data ?? []).filter((doc) => !storedIds || storedIds.has(doc.doc_id));
  const docsLoading = documents.isLoading || stored.isLoading;
  const showcaseDocs = allDocs.filter((doc) => doc.showcase);
  const cardDocs = showcaseDocs.length ? showcaseDocs : allDocs;
  const otherDocs = showcaseDocs.length ? allDocs.filter((doc) => !doc.showcase) : [];
  // Many documents (local builds list about 90): a search box filters cards and list by title or id.
  const searching = allDocs.length > DOC_SEARCH_THRESHOLD && docQuery.trim().length > 0;
  const shownCards = searching ? cardDocs.filter((doc) => matchesDocQuery(doc, docQuery)) : cardDocs;
  const shownOthers = searching ? otherDocs.filter((doc) => matchesDocQuery(doc, docQuery)) : otherDocs;
  const visibleDocs = searching || showAll ? [...shownCards, ...shownOthers] : shownCards;
  const selectedDoc = docId && visibleDocs.some((doc) => doc.doc_id === docId) ? docId : (visibleDocs[0]?.doc_id ?? null);

  const run = useMutation({
    mutationFn: async (): Promise<RunStart> => {
      if (!source) throw new RgApiError("The service is still connecting.", 0);
      const input: AnalyzeInput =
        mode === "text"
          ? { pair_id: pairId, text, doc_type: "uploaded" }
          : { pair_id: pairId, jats_xml: jats?.content ?? "", doc_type: "uploaded" };
      // A run started before the catalogue loaded waits for it; an API without live routes keeps the core path.
      const live = source === "api" ? (catalogue ?? (await queryClient.ensureQueryData(liveModelsQuery).catch(() => undefined))) : undefined;
      if (live) {
        const model = effectiveModel(live, pickedModel);
        if (!model) throw new RgApiError("Live analysis is unavailable on this deployment. Benchmark documents still open their stored analyses.", 503);
        return { kind: "job", job: await startLiveRun({ ...input, model }) };
      }
      return { kind: "result", result: await analyze(source, input) };
    },
    onSuccess: (start) => {
      if (start.kind === "result") {
        queryClient.setQueryData(["rg", source, "analysis", start.result.analysis_id], start.result);
        return;
      }
      rememberRun(start.job.job_id, analyzing);
      setJobParam(start.job.job_id);
    },
  });
  const started = run.data?.kind === "job" ? run.data.job : undefined;
  const activeJobId = started?.job_id ?? resumeJobId;
  const job = useLiveJob(activeJobId);
  const jobState = job.data ?? started;
  const result = run.data?.kind === "result" ? run.data.result : jobState?.status === "completed" ? (jobState.result ?? undefined) : undefined;
  const failed =
    run.isError ||
    job.isError ||
    jobState?.status === "failed" ||
    jobState?.status === "cancelled" ||
    (jobState?.status === "completed" && !jobState.result);
  const failure =
    run.error?.message ??
    job.error?.message ??
    jobState?.error ??
    (jobState?.status === "completed" ? "The live run finished without a result. Run it again." : "The live run failed. Run it again.");

  /** Morph the file card into the Analyze view where the browser supports view transitions. */
  function transition(update: () => void) {
    const doc = document as ViewTransitionDocument;
    if (reduced || typeof doc.startViewTransition !== "function") {
      update();
      return;
    }
    doc.startViewTransition(() => flushSync(update));
  }

  function choosePair(next: string) {
    setDocId(null);
    setShowAll(false);
    setDocQuery("");
    setParams({ pair: next }, { replace: true });
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!canRun) return;
    if (mode === "document") {
      if (selectedDoc) void navigate(`/rg/${encodeURIComponent(pairId)}/doc/${encodeURIComponent(selectedDoc)}`);
      return;
    }
    const chosen: AnalysisSource =
      mode === "jats" && jats
        ? { kind: "file", name: jats.name, detail: `${formatBytes(jats.size)} · PMC JATS XML` }
        : { kind: "text", name: "Pasted text", detail: `${text.trim().length.toLocaleString("en")} characters` };
    transition(() => setAnalyzing({ source: chosen, model: usesLive ? model : null }));
    run.mutate();
  }

  function setJobParam(jobId: string | null) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (jobId) next.set(JOB_PARAM, jobId);
        else next.delete(JOB_PARAM);
        return next;
      },
      { replace: true },
    );
  }

  function openResult() {
    if (!result) return;
    // Drop the job from this page's URL first, so Back from the results returns to the setup.
    forgetRun(activeJobId);
    setJobParam(null);
    void navigate(`/rg/${encodeURIComponent(pairId)}/analysis/${encodeURIComponent(result.analysis_id)}`);
  }

  function backToSetup() {
    forgetRun(activeJobId);
    run.reset();
    cancel.reset();
    setJobParam(null);
    transition(() => setAnalyzing(null));
  }

  const cancel = useMutation({
    mutationFn: () => cancelLiveJob(activeJobId ?? ""),
    onSuccess: (stopped) => {
      if (stopped.status === "cancelled") {
        queryClient.setQueryData(["rg", "live-job", stopped.job_id], stopped);
        backToSetup();
      } else {
        // It finished just before the cancel arrived: show what it produced.
        void job.refetch();
      }
    },
  });

  const pairList = pairs.data?.length ? pairs.data : FALLBACK_PAIRS;
  const textLength = text.trim().length;
  const maxText = usesLive ? catalogue?.limits?.max_text_chars : undefined;
  const textTooLong = Boolean(maxText && textLength > maxText);
  const ownReady = !liveOff;
  const canRun =
    mode === "document"
      ? Boolean(selectedDoc)
      : ownReady && (mode === "text" ? textLength > MIN_TEXT && !textTooLong : Boolean(jats));
  const label = modelLabel(catalogue, model);

  const view = analyzing ?? (resumeJobId ? recallRun(resumeJobId) : null);
  if (view) {
    return (
      <div className="rgs rgs-analyzing">
        <AnalysisProgress
          pairId={jobState?.pair_id ?? pairId}
          status={failed ? "error" : result ? "done" : "running"}
          result={result}
          precomputed={false}
          inflight="analysis"
          error={failed ? failure : null}
          source={view.source}
          live={liveInfo(view.model ?? started?.model ?? jobState?.model ?? (resumeJobId ? "" : null))}
          onDone={openResult}
          onBack={backToSetup}
          onCancel={activeJobId ? () => cancel.mutate() : undefined}
          cancelling={cancel.isPending}
          headingLevel={1}
          autoFocus
        />
      </div>
    );
  }

  function liveInfo(runModel: string | null): LiveRunInfo | undefined {
    if (runModel === null) return undefined;
    return {
      status: jobState?.status ?? "submitting",
      model: modelLabel(catalogue, jobState?.model ?? runModel) ?? (runModel || "the chosen model"),
      queuedSeconds: jobState?.queued_seconds ?? null,
      elapsedSeconds: jobState?.elapsed_seconds ?? null,
    };
  }

  const runs = label ? `Runs RegBridge on your ${mode === "jats" ? "file" : "text"} with ${label}.` : `Runs RegBridge on your ${mode === "jats" ? "file" : "text"}.`;
  const duration = "A live run takes from under a minute to several minutes, depending on the document and the model.";
  const ctaHint =
    mode === "document"
      ? "Benchmark documents open a stored analysis; no model is called."
      : liveOff
        ? "Live analysis is off on this deployment. Choose a benchmark document instead."
        : modelsLoading
          ? "Checking which models can run…"
          : mode === "jats"
            ? jats
              ? `${runs} ${duration}`
              : "Choose the article's JATS XML file to continue."
            : textTooLong
              ? `Shorten the text to ${maxText?.toLocaleString("en")} characters or fewer.`
              : textLength > MIN_TEXT
                ? `${runs} ${duration}`
                : `Paste at least ${MIN_TEXT} characters to continue.`;
  const perHour = catalogue?.limits?.per_hour;

  return (
    <div className="rgs">
      <header className="rgs-hero">
        <h1>Can this legacy text be reused under the new checklist?</h1>
        <p className="rgs-lede">
          Pick a document written for an old reporting-guideline version. RegBridge decides, for every item of the new
          version, whether the text can be reused, needs repair, or must be written, citing the sentences and the
          official alignment table behind each decision.
        </p>
      </header>

      <form className="rgs-form" onSubmit={onSubmit} aria-label="Set up an analysis">
        <fieldset className="rgs-step">
          <legend id={ids.pair}>
            <span className="rgs-step-n" aria-hidden="true">1</span>
            Choose the guideline change
          </legend>
          <PairCards pairs={pairList} value={pairId} onChange={choosePair} labelledBy={ids.pair} />
        </fieldset>

        <fieldset className="rgs-step">
          <legend id={ids.doc}>
            <span className="rgs-step-n" aria-hidden="true">2</span>
            Choose the legacy document
          </legend>

          <div className="rgs-modes" role="radiogroup" aria-label="Document source">
            {MODES.map(({ value, label, Icon }) => (
              <label key={value} className="rgs-mode" data-selected={mode === value}>
                <input type="radio" name="mode" value={value} checked={mode === value} onChange={() => setMode(value)} />
                <Icon aria-hidden="true" width={16} height={16} />
                <span>{label}</span>
              </label>
            ))}
          </div>

          {mode === "document" ? (
            <div className="rgs-panel" key="document">
              {docsLoading ? <p className="rgs-quiet">Loading documents…</p> : null}
              {documents.error ? (
                <p className="rg-error" role="alert">
                  {documents.error.message}
                </p>
              ) : null}
              {documents.data && !docsLoading && allDocs.length === 0 ? (
                <p className="rgs-quiet">
                  {storedIds
                    ? "No stored analyses are available for this guideline change here. Paste text or upload a file to run one live."
                    : "No documents are available for this pair yet."}
                </p>
              ) : null}
              {!docsLoading && cardDocs.length ? (
                <DocumentCards
                  pairId={pairId}
                  docs={shownCards}
                  others={shownOthers}
                  query={docQuery}
                  onQueryChange={setDocQuery}
                  total={allDocs.length}
                  showcaseTotal={otherDocs.length ? cardDocs.length : 0}
                  showAll={showAll}
                  onToggleAll={() => setShowAll((value) => !value)}
                  value={selectedDoc}
                  onChange={setDocId}
                  labelledBy={ids.doc}
                />
              ) : null}
            </div>
          ) : (
            <div className="rgs-panel" key="own">
              {liveOff ? (
                <div className="rgs-live-off" role="note" aria-label="Live analysis unavailable">
                  <WarningTriangle aria-hidden="true" width={20} height={20} />
                  <div>
                    <p className="rgs-live-off-title">
                      {catalogue?.live_enabled ? "No model is configured for live runs here" : "Live analysis is turned off on this deployment"}
                    </p>
                    <p>
                      Your own documents cannot be analysed here. Benchmark documents still open their stored analyses,
                      which need no model.
                    </p>
                    <button type="button" className="rg-button" onClick={() => setMode("document")}>
                      <Page aria-hidden="true" width={16} height={16} />
                      Choose a benchmark document
                    </button>
                  </div>
                </div>
              ) : mode === "jats" ? (
                <UploadDrop file={jats} onFile={setJats} describedBy={ids.notice} onPasteInstead={() => setMode("text")} />
              ) : (
                <div className="rgs-paste">
                  <label htmlFor={ids.text}>Legacy document text</label>
                  <textarea
                    id={ids.text}
                    rows={9}
                    value={text}
                    onChange={(event) => setText(event.target.value)}
                    aria-describedby={ids.notice}
                    placeholder="Paste a protocol, results report or review written for the old checklist."
                  />
                  <p className="rgs-count" aria-live="off" data-invalid={textTooLong}>
                    {textLength.toLocaleString("en")}
                    {maxText ? ` of ${maxText.toLocaleString("en")}` : ""} characters
                    {textLength > 0 && textLength <= MIN_TEXT ? ` · at least ${MIN_TEXT} needed` : ""}
                    {textTooLong ? " · too long for a live run" : ""}
                  </p>
                </div>
              )}
              {liveOff ? null : (
                <p className="rgs-notice" id={ids.notice}>
                  <InfoCircle aria-hidden="true" width={16} height={16} />
                  <span>
                    Use public or properly de-identified material only; never confidential or personal data. Live
                    analysis may be turned off on public deployments, and results from your own documents are not
                    reportable benchmark results.
                  </span>
                </p>
              )}
            </div>
          )}
        </fieldset>

        {mode !== "document" && (modelsLoading || (usesLive && !liveOff)) ? (
          <fieldset className="rgs-step" aria-busy={modelsLoading}>
            <legend id={ids.model}>
              <span className="rgs-step-n" aria-hidden="true">3</span>
              Choose the model
            </legend>
            {catalogue && !liveOff ? (
              <>
                <ModelPicker
                  catalogue={catalogue}
                  value={model}
                  onChange={setPickedModel}
                  labelledBy={ids.model}
                  describedBy={ids.modelNote}
                />
                <p className="rgs-notice" id={ids.modelNote}>
                  <InfoCircle aria-hidden="true" width={16} height={16} />
                  <span>
                    {catalogue.note ?? "Live runs use the same prompts, rules and model settings as the evaluation."}
                    {perHour ? ` Up to ${perHour} live runs per hour from one visitor.` : ""}
                  </span>
                </p>
              </>
            ) : (
              <p className="rgs-quiet">Checking which models can run…</p>
            )}
          </fieldset>
        ) : null}

        <div className="rgs-cta">
          <button className="rg-button rg-button-primary rgs-cta-button" type="submit" disabled={!canRun || run.isPending} aria-describedby={ids.cta}>
            {mode === "document" ? "Open analysis" : "Run analysis"}
            <ArrowRight aria-hidden="true" width={16} height={16} />
          </button>
          <p className="rgs-cta-hint" id={ids.cta}>
            {ctaHint}
          </p>
        </div>
      </form>
    </div>
  );
}

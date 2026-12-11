import { ArrowLeft } from "iconoir-react";
import { lazy, Suspense, useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { DEFAULT_MODEL, modelDisplayName, systemLabel } from "./api";
import { plainWarning } from "./plain";
import { AnalysisProgress } from "./components/analyze/AnalysisProgress";
import { ComparisonView } from "./components/ComparisonView";
import { DocumentPane, type SentencePulse } from "./components/DocumentPane";
import { formatLicence } from "./components/start/licence";
import { DecisionCards } from "./components/results/DecisionCards";
import { doneStorageKey, useDoneItems } from "./components/results/done";
import { applyFilters, NO_FILTERS, orderDecisions, type CardFilters, type SortOrder } from "./components/results/filters";
import { EvidencePanel, type ItemNavigation } from "./components/results/EvidencePanel";
import { SummaryBand } from "./components/results/SummaryBand";
import { useComparison, useDataSource, useDocument, useDocumentAnalysis, usePair, useStoredAnalysis, useStoredDocIds } from "./hooks";
import { decisionHeading, useItemCatalogue } from "./items";
import { modelLabel, resultModelId, useLiveModels } from "./live";
import { itemKey, newVersionName, prettyPair, textLicence } from "./presentation";
import type { AnalysisResult } from "./types";
import "./results.css";

// The graph view pulls in a graph-layout library; load it only when the Graph tab opens.
const GraphExplorer = lazy(() => import("./components/graph/GraphExplorer").then((module) => ({ default: module.GraphExplorer })));

type Tab = "decisions" | "document" | "graph" | "compare";
const TABS: { id: Tab; label: string }[] = [
  { id: "decisions", label: "Decisions" },
  { id: "document", label: "Document" },
  { id: "graph", label: "Graph" },
  { id: "compare", label: "Compare systems" },
];
const isTab = (value: string | null): value is Tab => TABS.some((entry) => entry.id === value);

/** Below this width the evidence panel opens as a modal sheet instead of a side panel. */
const WIDE_QUERY = "(min-width: 64rem)";

function useIsWide(): boolean {
  const [wide, setWide] = useState(() =>
    typeof window !== "undefined" && typeof window.matchMedia === "function" ? window.matchMedia(WIDE_QUERY).matches : true,
  );
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const query = window.matchMedia(WIDE_QUERY);
    const onChange = () => setWide(query.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);
  return wide;
}

/** Input that means the user is scrolling themselves, so an automatic scroll must stop. */
const USER_SCROLL_EVENTS = ["wheel", "touchstart", "keydown", "pointerdown"] as const;

export function RgResultPage() {
  const { pairId = "", docId, analysisId } = useParams();
  const [params, setParams] = useSearchParams();
  const model = params.get("model") ?? DEFAULT_MODEL;
  const modelSelectId = useId();
  const docAnalysis = useDocumentAnalysis(pairId, docId ?? null, model);
  // A document with no stored run is analysed on request (POST /analyze), so say so while it runs.
  const storedIds = useStoredDocIds(docId ? pairId : null).data;
  const opening: "saved" | "analysis" = docId && storedIds && !storedIds.includes(docId) ? "analysis" : "saved";
  const stored = useStoredAnalysis(docId ? null : (analysisId ?? null));
  const query = docId ? docAnalysis : stored;
  const result: AnalysisResult | undefined = docId ? docAnalysis.data?.result : stored.data;
  const precomputed = docId ? docAnalysis.data?.precomputed : false;
  const effectiveDocId = docId ?? result?.doc_id ?? null;
  // Pasted and uploaded text comes back inside the result; only corpus documents are fetched by id.
  const inlineDocument = result?.document ?? null;
  const fetchedDocument = useDocument(inlineDocument ? null : effectiveDocId);
  const document = inlineDocument
    ? { data: inlineDocument, isLoading: false, error: null }
    : { data: fetchedDocument.data, isLoading: fetchedDocument.isLoading, error: fetchedDocument.error };
  const source = useDataSource().data;
  const run = docId ? docAnalysis.data?.run : undefined;
  const notReportable =
    source === "api" && Boolean(result) && (result?.model_mode === "fixture" || (run !== undefined && !run.reportable));

  const models = docId ? (docAnalysis.data?.models ?? []) : [];
  const rawTab = params.get("tab");
  const tab: Tab = isTab(rawTab) && !(rawTab === "compare" && !docId) ? rawTab : "decisions";
  const selectedKey = params.get("item");
  const comparison = useComparison(effectiveDocId, model, tab === "compare" && Boolean(docId));
  const pairKey = pairId || result?.pair_id || "";
  const catalogue = useItemCatalogue(pairKey || null);
  const pairDetail = usePair(pairKey || null).data;
  const newVersion = newVersionName(pairKey) ?? "new checklist";
  const [filters, setFilters] = useState<CardFilters>(NO_FILTERS);
  const [sort, setSort] = useState<SortOrder>("importance");
  // Done ticks live in this browser only, one list per document (or stored analysis) and model.
  const doneKey = result ? doneStorageKey(docId ?? `analysis-${analysisId ?? result.analysis_id}`, docId ? model : "live") : null;
  const { done, toggle: toggleDone } = useDoneItems(doneKey);
  const [pulse, setPulse] = useState<SentencePulse | null>(null);
  const [focusToken, setFocusToken] = useState(0);
  const [returnFocus, setReturnFocus] = useState<{ key: string; n: number } | null>(null);
  const tabRefs = useRef<Partial<Record<Tab, HTMLButtonElement | null>>>({});
  const wide = useIsWide();
  // Small screens show the evidence as a sheet; a citation closes it so the cited sentence is visible.
  const [sheetOpen, setSheetOpen] = useState(() => Boolean(params.get("item")));
  // An item selected through history (Back, Forward) opens the sheet again.
  const [sheetFor, setSheetFor] = useState(selectedKey);
  if (selectedKey !== sheetFor) {
    setSheetFor(selectedKey);
    setSheetOpen(Boolean(selectedKey));
  }

  // The progress view plays once, on the first load of a document's analysis; later reloads (a model switch) show
  // inline status. A stored analysis (/analysis/:id) was already shown in progress on the pick page, so it skips.
  const [progressDone, setProgressDone] = useState(!docId);
  const onProgressDone = useCallback(() => setProgressDone(true), []);
  const navigate = useNavigate();
  const backToSetup = useCallback(() => void navigate(`/rg/start?pair=${encodeURIComponent(pairId)}`), [navigate, pairId]);
  const showResults = progressDone && Boolean(result);

  // Tab and item changes are pushed, so browser Back walks back through them; the model switch replaces.
  const update = useCallback(
    (patch: Record<string, string | null>, history: "push" | "replace" = "push") => {
      setParams(
        (current) => {
          const next = new URLSearchParams(current);
          for (const [key, value] of Object.entries(patch)) {
            if (value === null) next.delete(key);
            else next.set(key, value);
          }
          return next;
        },
        { replace: history === "replace", preventScrollReset: true },
      );
    },
    [setParams],
  );

  const openItem = useCallback(
    (key: string) => {
      update({ item: key });
      setFocusToken((n) => n + 1);
      setSheetOpen(true);
    },
    [update],
  );
  /** Previous / next in the panel: focus stays on the button that was pressed. */
  const stepItem = useCallback((key: string) => update({ item: key }), [update]);
  // Opening an item from another tab mounts the Decisions panel afresh; focus its heading once it is there.
  const pendingPanelFocus = useRef(false);
  const openFromComparison = useCallback(
    (key: string) => {
      pendingPanelFocus.current = true;
      update({ item: key, tab: null });
      setFocusToken((n) => n + 1);
      setSheetOpen(true);
    },
    [update],
  );
  const closeItem = useCallback(() => {
    if (selectedKey) setReturnFocus((previous) => ({ key: selectedKey, n: (previous?.n ?? 0) + 1 }));
    setSheetOpen(false);
    update({ item: null });
  }, [selectedKey, update]);
  const cite = useCallback(
    (sid: string) => {
      setPulse((previous) => ({ sid, n: (previous?.n ?? 0) + 1 }));
      setSheetOpen(false);
      if (tab !== "document") update({ tab: "document" });
    },
    [tab, update],
  );

  // After closing the panel, focus returns to the card that opened it, else to the current tab.
  const tabRef = useRef(tab);
  useEffect(() => {
    tabRef.current = tab;
  }, [tab]);
  // The page keeps its scroll position: focus moves without scrolling, then the card is brought just into view.
  useEffect(() => {
    if (!returnFocus) return;
    const card = Array.from(globalThis.document.querySelectorAll<HTMLElement>("[data-item-open]")).find(
      (node) => node.dataset.itemOpen === returnFocus.key,
    );
    if (card) {
      card.focus({ preventScroll: true });
      card.scrollIntoView?.({ block: "nearest" });
    } else tabRefs.current[tabRef.current]?.focus({ preventScroll: true });
  }, [returnFocus]);

  const selected = useMemo(
    () => result?.decisions.find((decision) => itemKey(decision) === selectedKey) ?? null,
    [result, selectedKey],
  );

  // An item opened from the Graph or Compare tab: once the Decisions panel shows it, focus its heading.
  useEffect(() => {
    if (!pendingPanelFocus.current || tab !== "decisions" || !selected) return;
    const frame = requestAnimationFrame(() => {
      const heading = Array.from(globalThis.document.querySelectorAll<HTMLElement>(".rgr-panel-title")).find(
        (node) => node.offsetParent !== null || node.getClientRects().length > 0,
      );
      if (!heading) return;
      pendingPanelFocus.current = false;
      heading.focus({ preventScroll: true });
      heading.scrollIntoView?.({ block: "nearest" });
    });
    return () => cancelAnimationFrame(frame);
  }, [tab, selected]);

  // Card order and filters; the panel's previous / next walk the same list.
  const ordered = useMemo(() => (result ? orderDecisions(result.decisions, sort) : []), [result, sort]);
  const visible = useMemo(() => applyFilters(ordered, filters, done), [ordered, filters, done]);
  const navigation = useMemo<ItemNavigation | null>(() => {
    if (!selected) return null;
    const key = itemKey(selected);
    const list = visible.some((decision) => itemKey(decision) === key) ? visible : ordered;
    const index = list.findIndex((decision) => itemKey(decision) === key);
    if (index < 0) return null;
    const entry = (offset: number) => {
      const decision = list[index + offset];
      return decision ? { key: itemKey(decision), label: decisionHeading(decision, catalogue, newVersion).text } : null;
    };
    return { position: index + 1, total: list.length, previous: entry(-1), next: entry(1) };
  }, [selected, visible, ordered, catalogue, newVersion]);

  const enabledTabs = TABS.filter((entry) => entry.id !== "compare" || Boolean(docId));
  // A tab the user picks opens at its top, just below the sticky tab bar. Back and Forward restore the scroll
  // position instead, so only a click or arrow key sets this.
  // The scroll position when the tab was picked; null when no scroll is pending. Read at click time: once the new
  // tab renders (often short while it loads), the browser has already clamped the page.
  const pendingTabScroll = useRef<number | null>(null);
  const chooseTab = (next: Tab) => {
    if (next === tab) return;
    pendingTabScroll.current = globalThis.scrollY;
    update({ tab: next === "decisions" ? null : next });
  };
  useLayoutEffect(() => {
    const from = pendingTabScroll.current;
    if (from === null) return;
    pendingTabScroll.current = null;
    const doc = globalThis.document;
    const panel = doc.getElementById(`rg-panel-${tab}`);
    if (!panel || typeof ResizeObserver === "undefined") return;
    const target = () => {
      const bar = doc.querySelector<HTMLElement>(".rgr-tabs");
      const offset = (bar?.getBoundingClientRect().height ?? 0) + 8;
      return Math.max(0, panel.getBoundingClientRect().top + globalThis.scrollY - offset);
    };
    const first = target();
    if (from <= first) return; // the user was above the new tab's top: leave the page where it is
    // The new tab may still be loading (lazy graph, comparison fetch): keep its top in place while it grows,
    // until the user scrolls or the content settles.
    const align = () => {
      const top = target();
      if (Math.abs(globalThis.scrollY - top) > 1) globalThis.scrollTo({ top, behavior: "instant" as ScrollBehavior });
    };
    align();
    const observer = new ResizeObserver(align);
    // Watch the app root and the panel: the body itself may have a fixed height and never resize.
    observer.observe(doc.getElementById("root") ?? doc.body);
    observer.observe(panel);
    const stop = () => {
      observer.disconnect();
      clearTimeout(timer);
      for (const type of USER_SCROLL_EVENTS) globalThis.removeEventListener(type, stop);
    };
    const timer = setTimeout(stop, 2000);
    for (const type of USER_SCROLL_EVENTS) globalThis.addEventListener(type, stop, { passive: true });
    return stop;
  }, [tab]);

  function onTabKey(event: KeyboardEvent<HTMLButtonElement>) {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const index = enabledTabs.findIndex((entry) => entry.id === tab);
    const last = enabledTabs.length - 1;
    const nextIndex =
      event.key === "Home" ? 0 : event.key === "End" ? last : (index + (event.key === "ArrowRight" ? 1 : -1) + enabledTabs.length) % enabledTabs.length;
    const next = enabledTabs[nextIndex]?.id ?? "decisions";
    chooseTab(next);
    tabRefs.current[next]?.focus();
  }

  const licence = formatLicence(textLicence(document.data?.source));
  const pmcid = document.data?.source?.pmcid;
  const origin = precomputed ? "Saved analysis" : result?.model_mode === "live" ? "New analysis" : "Analysed on request";
  // A stored benchmark run names its model in the run (its result records the profile "custom"); a live run
  // records its model id in model_settings.profile, shown with the plain label from /live/models.
  const liveCatalogue = useLiveModels().data;
  const shownModel =
    modelDisplayName(run?.model_profile) ??
    (result?.model_mode === "live" ? modelLabel(liveCatalogue, resultModelId(result)) : null) ??
    modelDisplayName(result?.model_name);
  const madeWith = shownModel
    ? `made with ${shownModel}`
    : result?.model_mode === "fixture"
      ? "made with the offline test model, not a language model"
      : result?.model_mode === "none"
        ? "no language model used"
        : null;
  const title = document.data?.title ?? effectiveDocId ?? "Analysis";

  const panelProps = {
    decision: selected,
    document: document.data,
    graph: result?.graph ?? { nodes: [], edges: [] },
    onClose: closeItem,
    onCite: cite,
    focusToken,
    catalogue,
    pair: pairDetail,
    newVersion,
    navigation,
    onStep: stepItem,
    done: selected ? done.has(itemKey(selected)) : false,
    onToggleDone: toggleDone,
  };

  return (
    <div className="rgr-page">
      <Link className="rgr-back" to={`/rg/start?pair=${encodeURIComponent(pairId)}`}>
        <ArrowLeft aria-hidden="true" width={16} height={16} /> Choose another document
      </Link>

      <header className="rgr-head">
        <div className="rgr-head-main">
          <h1 className="rgr-title">{title}</h1>
          <ul className="rgr-meta" aria-label="Analysis details">
            <li className="rgr-meta-pair">{prettyPair(pairKey)}</li>
            {result ? (
              <>
                <li>
                  {origin}
                  {madeWith ? ` · ${madeWith}` : ""}
                </li>
                <li>{systemLabel(result.system_id)}</li>
                {result.execution_status !== "completed" ? <li>Run {result.execution_status.replace("_", " ")}</li> : null}
                <li>Document {result.doc_id}</li>
                {pmcid ? <li>{pmcid}</li> : null}
                {licence ? <li>Article licence {licence}</li> : null}
              </>
            ) : null}
          </ul>
        </div>
        {models.length > 1 ? (
          <div className="rgr-model">
            <label htmlFor={modelSelectId}>Model</label>
            <select
              id={modelSelectId}
              value={models.includes(model) ? model : (models[0] ?? "")}
              onChange={(event) => update({ model: event.target.value === DEFAULT_MODEL ? null : event.target.value }, "replace")}
            >
              {models.map((profile) => (
                <option key={profile} value={profile}>{modelDisplayName(profile)}</option>
              ))}
            </select>
            <p className="rgr-hint">Shows the saved analysis made with this model; Compare systems uses it for every model-based system.</p>
          </div>
        ) : null}
      </header>

      {notReportable ? (
        <aside className="rg-banner rg-banner-mock" role="note" aria-label="Result status">
          <p>
            <strong>Not a reportable result.</strong>{" "}
            {result?.model_mode === "fixture"
              ? "This analysis used the offline fixture model, which exercises the pipeline end to end without a language model. "
              : "This analysis comes from a harness-validation run that has not been frozen for reporting. "}
            Model-assisted steps are stand-ins, so do not read it as model performance.
            {run?.run_id ? ` Run: ${run.run_id}.` : ""}
          </p>
        </aside>
      ) : null}

      {!showResults ? (
        progressDone && !query.error ? (
          <p className="rgr-muted" role="status">Loading the analysis for this model…</p>
        ) : (
          <div className="rgr-progress">
            <AnalysisProgress
              inflight={opening}
              pairId={pairId || result?.pair_id || ""}
              status={query.error ? "error" : result ? "done" : "running"}
              result={result}
              precomputed={Boolean(precomputed)}
              error={query.error?.message ?? null}
              onDone={onProgressDone}
              onBack={backToSetup}
              sentenceCount={document.data?.sentences.length}
              source={
                docId
                  ? { kind: "document", name: document.data?.title ?? docId, detail: document.data ? `${document.data.sentences.length} sentences` : undefined }
                  : undefined
              }
            />
          </div>
        )
      ) : null}

      {showResults && result ? (
        <>
          {result.warnings?.length ? (
            <ul className="rgr-warnings" aria-label="Analysis warnings">
              {result.warnings.map((warning) => <li key={warning}>{plainWarning(warning)}</li>)}
            </ul>
          ) : null}

          <div className="rgr-tabs" role="tablist" aria-label="Result views">
            {TABS.map((entry) => {
              const disabled = entry.id === "compare" && !docId;
              return (
                <button
                  key={entry.id}
                  ref={(node) => {
                    tabRefs.current[entry.id] = node;
                  }}
                  type="button"
                  role="tab"
                  id={`rg-tab-${entry.id}`}
                  aria-selected={tab === entry.id}
                  aria-controls={`rg-panel-${entry.id}`}
                  tabIndex={tab === entry.id ? 0 : -1}
                  disabled={disabled}
                  title={disabled ? "Comparisons exist only for benchmark and showcase documents" : undefined}
                  onClick={() => chooseTab(entry.id)}
                  onKeyDown={onTabKey}
                >
                  {entry.label}
                </button>
              );
            })}
          </div>

          <div role="tabpanel" id={`rg-panel-${tab}`} aria-labelledby={`rg-tab-${tab}`} className="rgr-tabpanel" data-tab={tab}>
            {tab === "decisions" ? (
              <>
                <SummaryBand result={result} newVersion={newVersion} filters={filters} onFiltersChange={setFilters} />
                <div className="rgr-split">
                  <DecisionCards
                    decisions={result.decisions}
                    visible={visible}
                    ordered={ordered}
                    filters={filters}
                    onFiltersChange={setFilters}
                    sort={sort}
                    onSortChange={setSort}
                    selectedKey={selectedKey}
                    onOpenItem={openItem}
                    catalogue={catalogue}
                    newVersion={newVersion}
                    done={done}
                    onToggleDone={toggleDone}
                    document={document.data}
                    exportMeta={{ title, pair: prettyPair(pairKey), origin: `${origin}${madeWith ? `, ${madeWith}` : ""}` }}
                  />
                  {wide ? (
                    <div className="rgr-aside">
                      <EvidencePanel {...panelProps} modal={false} />
                    </div>
                  ) : (
                    <EvidencePanel {...panelProps} decision={sheetOpen ? selected : null} modal />
                  )}
                </div>
              </>
            ) : null}

            {tab === "document" ? (
              <div className="rgr-split rgr-split-doc">
                <DocumentPane
                  document={document.data}
                  loading={document.isLoading}
                  error={document.error}
                  decisions={result.decisions}
                  selected={selected}
                  pulse={pulse}
                  onOpenItem={openItem}
                />
                {wide ? (
                  <div className="rgr-aside">
                    <EvidencePanel
                      {...panelProps}
                      modal={false}
                      emptyHint="Select a highlighted sentence's item, or a decision on the Decisions tab, to see its evidence here."
                    />
                  </div>
                ) : (
                  <EvidencePanel {...panelProps} decision={sheetOpen ? selected : null} modal />
                )}
              </div>
            ) : null}

            {tab === "graph" ? (
              <Suspense fallback={<p className="rgr-muted" role="status">Loading the version graph…</p>}>
                <GraphExplorer result={result} selectedItemKey={selectedKey} onSelectItem={openItem} onOpenInDecisions={openFromComparison} />
              </Suspense>
            ) : null}

            {tab === "compare" ? (
              <ComparisonView
                comparison={comparison.data}
                loading={comparison.isLoading}
                error={comparison.error}
                onOpenItem={openFromComparison}
              />
            ) : null}
          </div>
        </>
      ) : null}
    </div>
  );
}

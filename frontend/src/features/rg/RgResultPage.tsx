import { ArrowLeft } from "iconoir-react";
import { useCallback, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { DEFAULT_MODEL } from "./api";
import { ComparisonView } from "./components/ComparisonView";
import { DecisionTable, type TableFilters } from "./components/DecisionTable";
import { DocumentPane } from "./components/DocumentPane";
import { ItemDrawer } from "./components/ItemDrawer";
import { useComparison, useDataSource, useDocument, useDocumentAnalysis, useStoredAnalysis } from "./hooks";
import { countDecisions, DECISION_LABELS, itemKey, prettyPair, textLicence } from "./presentation";
import { DECISIONS, type AnalysisResult } from "./types";

type Tab = "decisions" | "compare";
const TABS: { id: Tab; label: string }[] = [
  { id: "decisions", label: "Decisions and evidence" },
  { id: "compare", label: "Compare systems" },
];

export function RgResultPage() {
  const { pairId = "", docId, analysisId } = useParams();
  const [params, setParams] = useSearchParams();
  const model = params.get("model") ?? DEFAULT_MODEL;
  const modelSelectId = useId();
  const docAnalysis = useDocumentAnalysis(pairId, docId ?? null, model);
  const stored = useStoredAnalysis(docId ? null : (analysisId ?? null));
  const query = docId ? docAnalysis : stored;
  const result: AnalysisResult | undefined = docId ? docAnalysis.data?.result : stored.data;
  const precomputed = docId ? docAnalysis.data?.precomputed : false;
  const effectiveDocId = docId ?? result?.doc_id ?? null;
  const document = useDocument(effectiveDocId);
  const source = useDataSource().data;
  const run = docId ? docAnalysis.data?.run : undefined;
  const notReportable =
    source === "api" && Boolean(result) && (result?.model_mode === "fixture" || (run !== undefined && !run.reportable));

  const models = docId ? (docAnalysis.data?.models ?? []) : [];
  const tab: Tab = params.get("tab") === "compare" ? "compare" : "decisions";
  const selectedKey = params.get("item");
  const comparison = useComparison(effectiveDocId, model, tab === "compare" && Boolean(docId));
  const [filters, setFilters] = useState<TableFilters>({ decision: "all", change: "all", actionOnly: false });
  const tabRefs = useRef<Record<Tab, HTMLButtonElement | null>>({ decisions: null, compare: null });

  const update = useCallback(
    (patch: Record<string, string | null>) => {
      setParams(
        (current) => {
          const next = new URLSearchParams(current);
          for (const [key, value] of Object.entries(patch)) {
            if (value === null) next.delete(key);
            else next.set(key, value);
          }
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );
  const openItem = useCallback((key: string) => update({ item: key }), [update]);
  const closeItem = useCallback(() => update({ item: null }), [update]);

  const selected = useMemo(
    () => result?.decisions.find((decision) => itemKey(decision) === selectedKey) ?? null,
    [result, selectedKey],
  );
  const counts = result ? countDecisions(result) : null;

  function onTabKey(event: KeyboardEvent<HTMLButtonElement>) {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const index = TABS.findIndex((entry) => entry.id === tab);
    const nextIndex =
      event.key === "Home" ? 0 : event.key === "End" ? TABS.length - 1 : (index + (event.key === "ArrowRight" ? 1 : -1) + TABS.length) % TABS.length;
    const next = TABS[nextIndex]?.id ?? "decisions";
    update({ tab: next === "decisions" ? null : next });
    tabRefs.current[next]?.focus();
  }

  return (
    <div className="rg-result">
      <Link className="rg-back" to={`/rg?pair=${encodeURIComponent(pairId)}`}>
        <ArrowLeft aria-hidden="true" width={16} height={16} /> Choose another document
      </Link>

      <header className="rg-result-head">
        <p className="rg-eyebrow">{prettyPair(pairId)}</p>
        <h1>{document.data?.title ?? effectiveDocId ?? "Analysis"}</h1>
        {result ? (
          <p className="rg-muted rg-small">
            {result.doc_id} · system {result.system_id} · {precomputed ? "precomputed analysis" : result.model_mode === "live" ? "live analysis" : "analysed on request"} · status{" "}
            {result.execution_status}
            {result.model_mode ? ` · model ${result.model_mode}${result.model_name ? ` (${result.model_name})` : ""}` : ""}
            {textLicence(document.data?.source) ? ` · article licence ${textLicence(document.data?.source)}` : ""}
            {document.data?.source.pmcid ? ` · ${document.data.source.pmcid}` : ""}
          </p>
        ) : null}
        {models.length > 1 ? (
          <div className="rg-model-select">
            <label htmlFor={modelSelectId}>Model for model-based systems</label>
            <select
              id={modelSelectId}
              value={models.includes(model) ? model : (models[0] ?? "")}
              onChange={(event) => update({ model: event.target.value === DEFAULT_MODEL ? null : event.target.value })}
            >
              {models.map((profile) => (
                <option key={profile} value={profile}>{profile}</option>
              ))}
            </select>
            <span className="rg-hint">Each system uses this model where a stored run exists; every comparison column names its model.</span>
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

      {query.isLoading ? <p className="rg-muted" role="status">Loading analysis…</p> : null}
      {query.error ? <p className="rg-error" role="alert">{query.error.message}</p> : null}

      {result && counts ? (
        <>
          <dl className="rg-stats" aria-label="Analysis summary">
            <div><dt>Items analysed</dt><dd>{counts.total}</dd></div>
            <div data-tone="danger"><dt>Need action or review</dt><dd>{counts.action}</dd></div>
            <div data-tone="review"><dt>Human approval required</dt><dd>{counts.review}</dd></div>
            <div><dt>Abstentions</dt><dd>{counts.abstained}</dd></div>
          </dl>
          <p className="rg-sr-only">
            {DECISIONS.filter((decision) => counts.byDecision[decision])
              .map((decision) => `${DECISION_LABELS[decision]}: ${counts.byDecision[decision]}`)
              .join("; ")}
          </p>

          {result.warnings?.length ? (
            <ul className="rg-warnings" aria-label="Analysis warnings">
              {result.warnings.map((warning) => <li key={warning}>{warning}</li>)}
            </ul>
          ) : null}

          <div className="rg-tabs" role="tablist" aria-label="Result views">
            {TABS.map((entry) => (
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
                disabled={entry.id === "compare" && !docId}
                title={entry.id === "compare" && !docId ? "Comparisons exist only for benchmark and showcase documents" : undefined}
                onClick={() => update({ tab: entry.id === "decisions" ? null : entry.id })}
                onKeyDown={onTabKey}
              >
                {entry.label}
              </button>
            ))}
          </div>

          <div role="tabpanel" id={`rg-panel-${tab}`} aria-labelledby={`rg-tab-${tab}`} className="rg-tabpanel">
            {tab === "decisions" ? (
              <div className="rg-result-grid">
                <DecisionTable
                  decisions={result.decisions}
                  filters={filters}
                  onFiltersChange={setFilters}
                  selectedKey={selectedKey}
                  onOpenItem={openItem}
                />
                <DocumentPane
                  document={document.data}
                  loading={document.isLoading}
                  error={document.error}
                  decisions={result.decisions}
                  focusSids={selected?.evidence_sids ?? []}
                  onOpenItem={openItem}
                />
              </div>
            ) : (
              <ComparisonView
                comparison={comparison.data}
                loading={comparison.isLoading}
                error={comparison.error}
                onOpenItem={openItem}
              />
            )}
          </div>

          <ItemDrawer decision={selected} document={document.data} graph={result.graph} onClose={closeItem} />
        </>
      ) : null}
    </div>
  );
}

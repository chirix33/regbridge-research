import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Page, PageEdit, Upload } from "iconoir-react";
import { useId, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { analyze, RgApiError } from "./api";
import { useDataSource, useDocuments, usePairs } from "./hooks";
import { prettyPair, textLicence } from "./presentation";
import { PAIR_IDS, type AnalysisResult, type PairSummary } from "./types";

type InputMode = "document" | "text" | "jats";

const MAX_UPLOAD_BYTES = 4_000_000;

const FALLBACK_PAIRS: PairSummary[] = PAIR_IDS.map((pair_id) => ({ pair_id }));

const DOC_TYPE_HINT: Record<string, string> = {
  "spirit-2013-2025": "trial protocol",
  "consort-2010-2025": "trial results report",
  "prisma-2009-2020": "systematic review",
};

export function RgHome() {
  const [params, setParams] = useSearchParams();
  const pairs = usePairs();
  const source = useDataSource().data;
  const pairId = params.get("pair") ?? PAIR_IDS[0];
  const [mode, setMode] = useState<InputMode>("document");
  const [docId, setDocId] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [jats, setJats] = useState<{ name: string; content: string } | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const documents = useDocuments(pairId);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const ids = { pair: useId(), doc: useId(), mode: useId(), text: useId(), file: useId() };

  const allDocs = documents.data ?? [];
  const showcaseDocs = allDocs.filter((doc) => doc.showcase);
  const visibleDocs = showAll || showcaseDocs.length === 0 ? allDocs : showcaseDocs;
  const selectedDoc = docId && visibleDocs.some((doc) => doc.doc_id === docId) ? docId : (visibleDocs[0]?.doc_id ?? null);

  const run = useMutation({
    mutationFn: (): Promise<AnalysisResult> => {
      if (!source) throw new RgApiError("The service is still connecting.", 0);
      if (mode === "text") return analyze(source, { pair_id: pairId, text, doc_type: "uploaded" });
      return analyze(source, { pair_id: pairId, jats_xml: jats?.content ?? "", doc_type: "uploaded" });
    },
    onSuccess: (result) => {
      queryClient.setQueryData(["rg", source, "analysis", result.analysis_id], result);
      void navigate(`/rg/${encodeURIComponent(pairId)}/analysis/${encodeURIComponent(result.analysis_id)}`);
    },
  });

  function choosePair(next: string) {
    setDocId(null);
    setShowAll(false);
    setParams({ pair: next }, { replace: true });
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (mode === "document") {
      if (selectedDoc) void navigate(`/rg/${encodeURIComponent(pairId)}/doc/${encodeURIComponent(selectedDoc)}`);
      return;
    }
    run.mutate();
  }

  async function onFile(file: File | undefined) {
    setFileError(null);
    setJats(null);
    if (!file) return;
    if (file.size > MAX_UPLOAD_BYTES) {
      setFileError("This file is larger than 4 MB. Upload a smaller JATS XML file.");
      return;
    }
    if (!/\.(xml|nxml)$/i.test(file.name)) {
      setFileError("Choose a PMC JATS XML file (.xml or .nxml).");
      return;
    }
    setJats({ name: file.name, content: await file.text() });
  }

  const canRun =
    mode === "document" ? Boolean(selectedDoc) : mode === "text" ? text.trim().length > 40 : Boolean(jats);
  const pairList = pairs.data?.length ? pairs.data : FALLBACK_PAIRS;

  return (
    <div className="rg-home">
      <section className="rg-hero" aria-labelledby="rg-hero-title">
        <p className="rg-eyebrow">Version-aware reuse analysis</p>
        <h1 id="rg-hero-title">Can this legacy text be reused under the new checklist?</h1>
        <p className="rg-lede">
          Pick a document written for an old reporting-guideline version. RegBridge decides, for every item of the new
          version, whether the text can be reused, needs repair, or must be written, citing the sentences and the
          official alignment table behind each decision.
        </p>
      </section>

      <form className="rg-setup" onSubmit={onSubmit} aria-label="Set up an analysis">
        <fieldset className="rg-step">
          <legend><span className="rg-step-n">1</span> Choose the guideline change</legend>
          <div className="rg-pair-grid" role="radiogroup" aria-labelledby={ids.pair}>
            <span id={ids.pair} className="rg-sr-only">Guideline pair</span>
            {pairList.map((pair) => (
              <label key={pair.pair_id} className="rg-choice" data-selected={pair.pair_id === pairId} data-disabled={pair.available === false}>
                <input
                  type="radio"
                  name="pair"
                  value={pair.pair_id}
                  checked={pair.pair_id === pairId}
                  disabled={pair.available === false}
                  onChange={() => choosePair(pair.pair_id)}
                />
                <span className="rg-choice-title">{prettyPair(pair.pair_id)}</span>
                <span className="rg-choice-meta">
                  {pair.available === false
                    ? "Standards data unavailable"
                    : `Legacy ${DOC_TYPE_HINT[pair.pair_id] ?? pair.doc_type?.replace(/_/g, " ") ?? "document"}`}
                </span>
              </label>
            ))}
          </div>
        </fieldset>

        <fieldset className="rg-step">
          <legend><span className="rg-step-n">2</span> Choose the legacy document</legend>
          <div className="rg-mode" role="radiogroup" aria-labelledby={ids.mode}>
            <span id={ids.mode} className="rg-sr-only">Input type</span>
            {([
              ["document", "Showcase or benchmark document", Page],
              ["text", "Paste text", PageEdit],
              ["jats", "Upload PMC JATS XML", Upload],
            ] as const).map(([value, label, Icon]) => (
              <label key={value} className="rg-mode-option" data-selected={mode === value}>
                <input type="radio" name="mode" value={value} checked={mode === value} onChange={() => setMode(value)} />
                <Icon aria-hidden="true" width={16} height={16} />
                <span>{label}</span>
              </label>
            ))}
          </div>

          {mode === "document" ? (
            <div className="rg-doc-list">
              {documents.isLoading ? <p className="rg-muted">Loading documents…</p> : null}
              {documents.error ? <p className="rg-error" role="alert">{documents.error.message}</p> : null}
              {documents.data && allDocs.length === 0 ? (
                <p className="rg-muted">No documents are available for this pair yet.</p>
              ) : null}
              {visibleDocs.length ? (
                <div role="radiogroup" aria-labelledby={ids.doc} className="rg-doc-options">
                  <span id={ids.doc} className="rg-sr-only">Document</span>
                  {visibleDocs.map((doc) => (
                    <label key={doc.doc_id} className="rg-doc-option" data-selected={doc.doc_id === selectedDoc}>
                      <input
                        type="radio"
                        name="doc"
                        value={doc.doc_id}
                        checked={doc.doc_id === selectedDoc}
                        onChange={() => setDocId(doc.doc_id)}
                      />
                      <span className="rg-doc-title">{doc.title ?? doc.doc_id}</span>
                      <span className="rg-doc-meta">
                        {doc.doc_id} · {doc.doc_type}
                        {doc.showcase ? " · showcase" : ""}
                        {doc.split ? ` · ${doc.split} split` : ""}
                        {textLicence(doc.source) ? ` · article licence ${textLicence(doc.source)}` : ""}
                      </span>
                    </label>
                  ))}
                </div>
              ) : null}
              {showcaseDocs.length && showcaseDocs.length < allDocs.length ? (
                <button type="button" className="rg-link-button rg-doc-more" onClick={() => setShowAll((value) => !value)} aria-expanded={showAll}>
                  {showAll
                    ? `Show only the ${showcaseDocs.length} showcase documents`
                    : `Show all ${allDocs.length} benchmark documents`}
                </button>
              ) : null}
            </div>
          ) : null}

          {mode === "text" ? (
            <div className="rg-field">
              <label htmlFor={ids.text}>Legacy document text</label>
              <textarea
                id={ids.text}
                rows={10}
                value={text}
                onChange={(event) => setText(event.target.value)}
                placeholder="Paste a protocol, results report or review written for the old checklist. Use public or properly licensed text only."
              />
              <p className="rg-hint">Do not paste confidential or personal data. Live analysis may be disabled on public deployments.</p>
            </div>
          ) : null}

          {mode === "jats" ? (
            <div className="rg-field">
              <label htmlFor={ids.file}>PMC JATS XML file (up to 4 MB)</label>
              <input id={ids.file} type="file" accept=".xml,.nxml,application/xml,text/xml" onChange={(event) => void onFile(event.target.files?.[0])} />
              {jats ? <p className="rg-hint">Ready: {jats.name}</p> : null}
              {fileError ? <p className="rg-error" role="alert">{fileError}</p> : null}
            </div>
          ) : null}
        </fieldset>

        <div className="rg-run-row">
          <button className="rg-button rg-button-primary" type="submit" disabled={!canRun || run.isPending}>
            {run.isPending ? "Analyzing…" : mode === "document" ? "Open analysis" : "Run analysis"}
            <ArrowRight aria-hidden="true" width={16} height={16} />
          </button>
          {mode === "document" ? (
            <p className="rg-hint">Showcase and benchmark documents open a precomputed analysis; no model call is made.</p>
          ) : null}
        </div>
        {run.error ? <p className="rg-error" role="alert">{run.error.message}</p> : null}
      </form>
    </div>
  );
}

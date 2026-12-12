/**
 * Step 2a: benchmark documents. Only showcase documents appear as cards; the rest of the benchmark
 * sits behind a quiet toggle as a compact list. When a pair has many documents, a search box filters
 * both by title or document id. Every line on a card comes from the document data.
 */
import { CheckCircleSolid, Page, Search } from "iconoir-react";
import { useId, useLayoutEffect, useRef, type CSSProperties } from "react";

import { prettyPair, textLicence } from "../../presentation";
import type { RGDocumentSummary } from "../../types";
import { DOC_SEARCH_THRESHOLD } from "./docSearch";
import { formatLicence } from "./licence";

const DOC_TYPE: Record<string, string> = {
  protocol: "Trial protocol",
  results: "Trial results report",
  review: "Systematic review",
};

const SPLIT: Record<string, string> = { dev: "Development split", heldout: "Test set", train: "Training split" };

function docTypeLabel(docType: string): string {
  return DOC_TYPE[docType] ?? docType.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

/** The form the document's full text was read from, as its source record states it. */
function docFormat(doc: RGDocumentSummary): string | null {
  const source = doc.source;
  if (!source) return null;
  if (typeof source.fulltext_source === "string" && /fullTextXML/i.test(source.fulltext_source)) return "JATS XML from Europe PMC";
  if (source.dataset === "SPIRIT-CONSORT-TM") return "Text from SPIRIT-CONSORT-TM";
  return null;
}

/** What a document card shows below the title: pair, type, split, source format, licence, size. */
function docFacts(doc: RGDocumentSummary): string[] {
  const facts = [prettyPair(doc.pair_id), docTypeLabel(doc.doc_type)];
  if (doc.split) facts.push(SPLIT[doc.split] ?? `${doc.split} split`);
  const format = docFormat(doc);
  if (format) facts.push(format);
  const licence = formatLicence(textLicence(doc.source));
  if (licence) facts.push(`Article licence ${licence}`);
  return facts;
}

interface DocumentCardsProps {
  pairId: string;
  /** Showcase documents shown as cards (already filtered by the search). */
  docs: RGDocumentSummary[];
  /** Non-showcase documents (already filtered by the search), listed when `showAll` or while searching. */
  others: RGDocumentSummary[];
  showAll: boolean;
  onToggleAll: () => void;
  value: string | null;
  onChange: (docId: string) => void;
  labelledBy: string;
  /** Search text; the search box shows only when `total` exceeds the threshold. */
  query?: string;
  onQueryChange?: (query: string) => void;
  /** Documents offered for the pair before any search. */
  total?: number;
  /** Showcase documents before any search (for the toggle label). */
  showcaseTotal?: number;
}

export function DocumentCards({
  pairId,
  docs,
  others,
  showAll,
  onToggleAll,
  value,
  onChange,
  labelledBy,
  query = "",
  onQueryChange,
  total = docs.length + others.length,
  showcaseTotal = docs.length,
}: DocumentCardsProps) {
  const base = useId();
  const searchable = Boolean(onQueryChange) && total > DOC_SEARCH_THRESHOLD;
  const searching = searchable && query.trim().length > 0;
  const listOthers = searching || showAll;
  const shown = docs.length + (listOthers ? others.length : 0);
  const listed = [...docs, ...others];
  const fromPmc = listed.length > 0 && listed.every((doc) => typeof doc.source?.pmcid === "string" && doc.source.pmcid);

  // Collapsing the list would pull the toggle up and out of view; keep it where it was instead.
  const toggle = useRef<HTMLButtonElement>(null);
  const anchor = useRef<number | null>(null);
  useLayoutEffect(() => {
    if (anchor.current === null || !toggle.current) return;
    const delta = toggle.current.getBoundingClientRect().top - anchor.current;
    anchor.current = null;
    if (delta && typeof window.scrollBy === "function") window.scrollBy({ top: delta, left: 0, behavior: "instant" as ScrollBehavior });
  }, [showAll]);
  function onToggle() {
    anchor.current = showAll && toggle.current ? toggle.current.getBoundingClientRect().top : null;
    onToggleAll();
  }

  const ids = (doc: RGDocumentSummary) => ({ name: `${base}-${doc.doc_id}-name`, desc: `${base}-${doc.doc_id}-desc` });

  return (
    <div className="rgs-docs">
      {searchable ? (
        <div className="rgs-doc-search">
          <label htmlFor={`${base}-search`}>Find a document</label>
          <span className="rgs-doc-search-field">
            <Search aria-hidden="true" width={16} height={16} />
            <input
              id={`${base}-search`}
              type="search"
              value={query}
              onChange={(event) => onQueryChange?.(event.target.value)}
              placeholder="Title or document id"
              autoComplete="off"
              aria-describedby={`${base}-count`}
            />
          </span>
          <p className="rgs-doc-search-count" id={`${base}-count`} role="status" aria-live="polite">
            {searching
              ? shown
                ? `${shown} of ${total} documents match.`
                : `No documents match “${query.trim()}”.`
              : `${total} documents with a stored analysis.`}
          </p>
        </div>
      ) : null}
      {fromPmc ? (
        <p className="rgs-doc-origin">
          Each benchmark document is the full text of a PubMed Central article, split into its sections and sentences.
        </p>
      ) : null}
      <div role="radiogroup" aria-labelledby={labelledBy} className="rgs-doc-grid" key={pairId}>
        {docs.map((doc, index) => {
          const [pair, type, ...rest] = docFacts(doc);
          const selected = doc.doc_id === value;
          const { name, desc } = ids(doc);
          return (
            <label key={doc.doc_id} className="rgs-doc" data-selected={selected} style={{ "--i": index } as CSSProperties}>
              <input
                type="radio"
                name="doc"
                value={doc.doc_id}
                checked={selected}
                onChange={() => onChange(doc.doc_id)}
                aria-labelledby={name}
                aria-describedby={desc}
              />
              <span className="rgs-doc-top" aria-hidden="true">
                <span className="rgs-doc-icon">
                  <Page width={18} height={18} />
                </span>
                <CheckCircleSolid className="rgs-tick" width={22} height={22} />
              </span>
              <span className="rgs-doc-title" id={name}>
                {doc.title ?? doc.doc_id}
              </span>{" "}
              <span id={desc} className="rgs-doc-desc">
                <span className="rgs-doc-type">
                  {type} · {pair}
                </span>{" "}
                <span className="rgs-doc-facts">
                  {[...rest, typeof doc.n_sentences === "number" ? `${doc.n_sentences} sentences` : null, doc.title ? doc.doc_id : null]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </span>
            </label>
          );
        })}
        {listOthers && others.length ? (
          <div className="rgs-doc-more" role="presentation">
            <p className="rgs-doc-more-title" aria-hidden="true">
              {docs.length ? "Other benchmark documents" : "Benchmark documents"}
            </p>
            {others.map((doc) => {
              const selected = doc.doc_id === value;
              const { name, desc } = ids(doc);
              return (
                <label key={doc.doc_id} className="rgs-doc-row" data-selected={selected}>
                  <input
                    type="radio"
                    name="doc"
                    value={doc.doc_id}
                    checked={selected}
                    onChange={() => onChange(doc.doc_id)}
                    aria-labelledby={name}
                    aria-describedby={desc}
                  />
                  <span className="rgs-doc-row-title" id={name}>
                    {doc.title ?? doc.doc_id}
                  </span>{" "}
                  <span className="rgs-doc-row-meta" id={desc}>
                    {[doc.doc_id, ...docFacts(doc).slice(2)].join(" · ")}
                  </span>
                </label>
              );
            })}
          </div>
        ) : null}
      </div>
      {!searching && others.length && showcaseTotal ? (
        <button ref={toggle} type="button" className="rg-link-button rgs-quiet-link" onClick={onToggle} aria-expanded={showAll}>
          {showAll ? `Show only the ${showcaseTotal} showcase documents` : `Show all ${total} benchmark documents`}
        </button>
      ) : null}
    </div>
  );
}

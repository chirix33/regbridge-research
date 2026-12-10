import { useEffect, useMemo, useRef } from "react";

import { RgApiError } from "../api";
import { citationsBySentence, itemLabel, itemKey } from "../presentation";
import type { ItemDecision, RGDocument } from "../types";

interface DocumentPaneProps {
  document: RGDocument | undefined;
  loading: boolean;
  error: Error | null;
  decisions: ItemDecision[];
  /** Sentences cited by the selected item are emphasised and scrolled into view. */
  focusSids: string[];
  onOpenItem: (key: string) => void;
}

export function DocumentPane({ document, loading, error, decisions, focusSids, onOpenItem }: DocumentPaneProps) {
  const citations = useMemo(() => citationsBySentence(decisions), [decisions]);
  const focus = useMemo(() => new Set(focusSids), [focusSids]);
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const first = focusSids[0];
    if (!first || !container.current) return;
    const node = Array.from(container.current.querySelectorAll<HTMLElement>("[data-sid]")).find(
      (candidate) => candidate.dataset.sid === first,
    );
    node?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [focusSids]);

  return (
    <section className="rg-panel rg-doc" aria-labelledby="rg-doc-title">
      <div className="rg-panel-head">
        <h2 id="rg-doc-title" className="rg-panel-title">Legacy document</h2>
        {document ? (
          <p className="rg-muted rg-small">
            Highlighted sentences are cited as evidence. {citations.size} of {document.sentences.length} sentences cited.
          </p>
        ) : null}
      </div>
      {loading ? <p className="rg-muted">Loading document…</p> : null}
      {error ? (
        <p className="rg-muted">
          {error instanceof RgApiError && error.status === 404
            ? "The server does not return the text of this document (pasted and uploaded text is not stored), so sentences cannot be highlighted. Each item still lists its cited sentence ids."
            : `The document text is not available (${error.message}). Decisions and citations are still listed.`}
        </p>
      ) : null}
      {document ? (
        <div className="rg-doc-body" ref={container} tabIndex={0} aria-label="Document sentences">
          {document.title ? <p className="rg-doc-heading">{document.title}</p> : null}
          {document.sentences.map((sentence, index) => {
            const cited = citations.get(sentence.sid) ?? [];
            const showSection = sentence.section && sentence.section !== document.sentences[index - 1]?.section;
            return (
              <div key={sentence.sid}>
                {showSection ? <h3 className="rg-doc-section">{sentence.section}</h3> : null}
                <p className="rg-sentence" data-sid={sentence.sid} data-cited={cited.length > 0} data-focus={focus.has(sentence.sid)}>
                  <span className="rg-sid" aria-label={`Sentence ${sentence.sid}`}>{sentence.sid}</span>{" "}
                  {cited.length ? <mark>{sentence.text}</mark> : sentence.text}
                  {cited.length ? (
                    <span className="rg-cited-by">
                      <span className="rg-sr-only">Cited by </span>
                      {cited.map((decision) => (
                        <button
                          key={itemKey(decision)}
                          type="button"
                          className="rg-chip"
                          onClick={() => onOpenItem(itemKey(decision))}
                          aria-label={`Open item ${itemLabel(decision)}`}
                        >
                          {itemLabel(decision)}
                        </button>
                      ))}
                    </span>
                  ) : null}
                </p>
              </div>
            );
          })}
        </div>
      ) : null}
    </section>
  );
}

import { useEffect, useMemo, useRef } from "react";

import { RgApiError } from "../api";
import { decisionHeading, useItemCatalogue } from "../items";
import { usePrefersReducedMotion } from "../motion";
import { citationsBySentence, itemKey } from "../presentation";
import type { ItemDecision, RGDocument } from "../types";
import { citedSentenceCounts, newVersionOf } from "./documentText";
import "../document.css";

export interface SentencePulse {
  sid: string;
  /** Increments on every citation click, so the same sentence can pulse again. */
  n: number;
}

interface DocumentPaneProps {
  document: RGDocument | undefined;
  loading: boolean;
  error: Error | null;
  decisions: ItemDecision[];
  /** The selected decision; its evidence sentences are emphasised. */
  selected: ItemDecision | null;
  /** The sentence a citation chip asked to show: scrolled to, focused and pulsed. */
  pulse: SentencePulse | null;
  onOpenItem: (key: string) => void;
}

function sameText(a: string | null | undefined, b: string | null | undefined): boolean {
  const norm = (value: string | null | undefined) => (value ?? "").trim().replace(/[\s.:]+$/, "").toLowerCase();
  return norm(a) !== "" && norm(a) === norm(b);
}

function inView(node: HTMLElement): boolean {
  const rect = node.getBoundingClientRect();
  if (!rect.height) return false;
  return rect.bottom > 0 && rect.top < (window.innerHeight || document.documentElement.clientHeight);
}

/**
 * The legacy document, sentence by sentence. Cited sentences are marked; the selected decision's evidence stands out.
 * Section headings are shown as headings: they are not counted, marked or outlined as evidence.
 */
export function DocumentPane({ document: doc, loading, error, decisions, selected, pulse, onOpenItem }: DocumentPaneProps) {
  const citations = useMemo(() => citationsBySentence(decisions), [decisions]);
  const focus = useMemo(() => new Set(selected?.evidence_sids ?? []), [selected]);
  const pairId = doc?.pair_id ?? decisions[0]?.pair_id ?? null;
  const catalogue = useItemCatalogue(pairId);
  const newVersion = newVersionOf(pairId);
  const headers = useMemo(() => new Set((doc?.sentences ?? []).filter((s) => s.is_header).map((s) => s.sid)), [doc]);
  const counts = useMemo(() => (doc ? citedSentenceCounts(doc.sentences, citations) : null), [doc, citations]);
  const container = useRef<HTMLDivElement>(null);
  const reduced = usePrefersReducedMotion();

  const findSentence = (sid: string) =>
    Array.from(container.current?.querySelectorAll<HTMLElement>("[data-sid]") ?? []).find((node) => node.dataset.sid === sid);

  // A citation click: bring the sentence into view and move focus to it.
  useEffect(() => {
    if (!pulse) return;
    const node = findSentence(pulse.sid);
    node?.focus({ preventScroll: true });
    node?.scrollIntoView?.({ block: "center", behavior: reduced ? "auto" : "smooth" });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs once per pulse
  }, [pulse]);

  // A new selection without a pulse: show its first cited sentence, unless some of its evidence is already
  // on screen (for example after a "Cited by" chip), so the page does not jump away from where the reader is.
  const firstFocus = selected?.evidence_sids.find((sid) => !headers.has(sid)) ?? selected?.evidence_sids[0];
  useEffect(() => {
    if (!firstFocus || pulse) return;
    const visible = [...focus].some((sid) => {
      const node = headers.has(sid) ? undefined : findSentence(sid);
      return node ? inView(node) : false;
    });
    if (visible) return;
    findSentence(firstFocus)?.scrollIntoView?.({ block: "center", behavior: reduced ? "auto" : "smooth" });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only when the selection changes
  }, [firstFocus]);

  const selectedHeading = selected ? decisionHeading(selected, catalogue, newVersion) : null;

  return (
    <section className="rgr-doc" aria-labelledby="rg-doc-title">
      <div className="rgr-doc-head">
        <h2 id="rg-doc-title" className="rgr-section-title">Legacy document</h2>
        {doc && counts ? (
          <p className="rgr-muted">
            {counts.cited} of {counts.body} sentences are cited as evidence
            {counts.headings ? " (section headings not counted)" : ""}.
            {selectedHeading
              ? ` Sentences cited for ${selectedHeading.text} are outlined.`
              : " Select a decision to outline its evidence."}
          </p>
        ) : null}
      </div>
      {loading ? (
        <div className="rgr-doc-skeleton" role="status" aria-label="Loading document">
          {Array.from({ length: 6 }, (_, index) => <span key={index} />)}
        </div>
      ) : null}
      {error ? (
        <p className="rgr-muted">
          {error instanceof RgApiError && error.status === 404
            ? "The server does not return the text of this document (pasted and uploaded text is not stored), so sentences cannot be highlighted. Each decision still lists its cited sentence ids."
            : `The document text is not available (${error.message}). Decisions and citations are still listed.`}
        </p>
      ) : null}
      {doc ? (
        <div className="rgr-doc-body" ref={container}>
          {doc.title ? <p className="rgr-doc-title">{doc.title}</p> : null}
          {doc.sentences.map((sentence, index) => {
            const cited = citations.get(sentence.sid) ?? [];
            const showSection = sentence.section && sentence.section !== doc.sentences[index - 1]?.section;
            const pulsing = pulse?.sid === sentence.sid;
            const pulseAttr = pulsing ? (pulse.n % 2 ? "a" : "b") : undefined;

            if (sentence.is_header) {
              // A heading that repeats its section name replaces the section label instead of doubling it.
              const replacesSection = Boolean(showSection) && sameText(sentence.text, sentence.section);
              const Heading = replacesSection ? "h3" : "h4";
              return (
                <div key={sentence.sid}>
                  {showSection && !replacesSection ? <h3 className="rgr-doc-section">{sentence.section}</h3> : null}
                  <Heading
                    className="rgr-sentence rgr-heading-sentence"
                    data-sid={sentence.sid}
                    data-heading="true"
                    data-cited={false}
                    data-focus={false}
                    data-pulse={pulseAttr}
                    aria-current={pulsing ? "true" : undefined}
                    tabIndex={-1}
                  >
                    <span className="rgr-sid">
                      <span className="rg-sr-only">Heading </span>
                      {sentence.sid}
                    </span>
                    <span className="rgr-sentence-text">{sentence.text}</span>
                    {cited.length ? (
                      <span className="rgr-heading-cites">
                        Section heading, cited by {cited.length} item{cited.length === 1 ? "" : "s"}
                      </span>
                    ) : null}
                  </Heading>
                </div>
              );
            }

            const forOpenItem = focus.has(sentence.sid);
            return (
              <div key={sentence.sid}>
                {showSection ? <h3 className="rgr-doc-section">{sentence.section}</h3> : null}
                <p
                  className="rgr-sentence"
                  data-sid={sentence.sid}
                  data-cited={cited.length > 0}
                  data-focus={forOpenItem}
                  data-pulse={pulseAttr}
                  aria-current={pulsing ? "true" : undefined}
                  tabIndex={-1}
                >
                  <span className="rgr-sid">
                    <span className="rg-sr-only">Sentence </span>
                    {sentence.sid}
                    {forOpenItem && selectedHeading ? (
                      <span className="rg-sr-only">, evidence for {selectedHeading.accessible}</span>
                    ) : null}
                  </span>
                  <span className="rgr-sentence-text">
                    {cited.length ? <mark>{sentence.text}</mark> : sentence.text}
                  </span>
                  {cited.length ? (
                    <span className="rgr-cited-by">
                      <span className="rg-sr-only">Cited by </span>
                      {cited.map((decision) => {
                        const heading = decisionHeading(decision, catalogue, newVersion);
                        return (
                          <button
                            key={itemKey(decision)}
                            type="button"
                            className="rgr-cited-chip"
                            aria-pressed={selected ? itemKey(selected) === itemKey(decision) : false}
                            onClick={() => onOpenItem(itemKey(decision))}
                            aria-label={`Open ${heading.accessible}`}
                            title={heading.accessible}
                          >
                            {heading.text}
                          </button>
                        );
                      })}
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

import { Cpu, InfoCircle, NavArrowLeft, NavArrowRight, Settings, Xmark } from "iconoir-react";
import { ThinkingOrb } from "thinking-orbs";
import { useEffect, useId, useMemo, useRef, type KeyboardEvent, type ReactNode } from "react";

import { decisionHeading, humanizeItemRefs, type ItemCatalogue } from "../../items";
import {
  basisPlain,
  CONFIDENCE_EXPLANATION,
  confidenceLabel,
  conflictSides,
  displayDecision,
  findingBasis,
  modelCheck,
  NO_UNCERTAINTY_NOTE,
  plainRepair,
  uncertaintyLines,
  type BasisLine,
} from "../../plain";
import {
  abstentionSource,
  BASIS_LABELS,
  decisionEnforcement,
  itemKey,
  legacyItems,
  ruleModes,
  sentenceNumber,
} from "../../presentation";
import type { GraphView, ItemDecision, PairDetail, RGDocument, RGSentence } from "../../types";
import { GraphPath } from "../GraphPath";
import { CiteChip, CitedText } from "./CitedText";
import { BasisPill, ChangePill, DecisionPill, EnforcementPill, SeverityPill } from "./Pills";

/** Where the open item sits in the current card order, for previous and next. */
export interface ItemNavigation {
  position: number;
  total: number;
  previous: { key: string; label: string } | null;
  next: { key: string; label: string } | null;
}

export interface EvidencePanelProps {
  decision: ItemDecision | null;
  document: RGDocument | undefined;
  graph: GraphView;
  onClose: () => void;
  /** A citation chip was activated: show that sentence in the legacy document. */
  onCite: (sid: string) => void;
  /** Small screens: render as a modal sheet (<dialog>); otherwise a side panel (complementary landmark). */
  modal: boolean;
  /** Changes when the user opened this decision; focus then moves to the panel heading. */
  focusToken: number;
  /** Text for the empty state (side panel only). */
  emptyHint?: string;
  catalogue: ItemCatalogue;
  /** Items, crosswalk and sources of the pair, for conflicting official sources. */
  pair: PairDetail | undefined;
  newVersion: string;
  navigation: ItemNavigation | null;
  /** Previous / next: open another item without moving focus off the button. */
  onStep: (key: string) => void;
  done: boolean;
  onToggleDone: (key: string) => void;
}

/**
 * The selected decision's evidence and reasoning, plain first and technical details last. On wide screens it
 * is a side panel (an aside landmark; Escape closes); on small screens it is a modal sheet with contained focus.
 */
export function EvidencePanel(props: EvidencePanelProps) {
  const { decision, modal, onClose, focusToken, emptyHint } = props;
  const titleId = useId();
  const root = useRef<HTMLElement | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  // Modal sheet: open and close the <dialog> with the selection.
  useEffect(() => {
    const node = dialog.current;
    if (!modal || !node) return;
    if (decision && !node.open) {
      node.showModal();
      node.querySelector<HTMLElement>(".rgr-panel-title")?.focus({ preventScroll: true });
    } else if (!decision && node.open) node.close();
  }, [modal, decision]);

  useEffect(() => {
    const node = dialog.current;
    if (!modal || !node) return;
    const onCancel = (event: Event) => {
      event.preventDefault();
      onClose();
    };
    node.addEventListener("cancel", onCancel);
    return () => node.removeEventListener("cancel", onCancel);
  }, [modal, onClose]);

  // When the user opens an item, focus moves to the panel heading (the token may arrive a render before the selection).
  const handledToken = useRef(focusToken);
  useEffect(() => {
    if (!decision || focusToken === handledToken.current) return;
    handledToken.current = focusToken;
    const container = modal ? dialog.current : root.current;
    container?.querySelector<HTMLElement>(".rgr-panel-title")?.focus({ preventScroll: true });
  }, [focusToken, modal, decision]);

  // A new item starts at the top of the panel.
  const key = decision ? itemKey(decision) : null;
  useEffect(() => {
    const container = modal ? dialog.current : root.current;
    container?.scrollTo?.({ top: 0 });
  }, [key, modal]);

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "Escape" && !modal) {
      event.stopPropagation();
      onClose();
    }
  };

  if (modal) {
    return (
      <dialog
        ref={dialog}
        className="rgr-sheet"
        aria-labelledby={titleId}
        onClick={(event) => {
          if (event.target === dialog.current) onClose();
        }}
      >
        {decision ? <PanelBody {...props} decision={decision} titleId={titleId} /> : null}
      </dialog>
    );
  }

  if (!decision) {
    return (
      <aside className="rgr-panel rgr-panel-empty" aria-label="Item details">
        <InfoCircle aria-hidden="true" width={20} height={20} />
        <p>{emptyHint ?? "Select an item to see what to do, the evidence behind the decision and how it was reached."}</p>
      </aside>
    );
  }

  return (
    <aside ref={root} aria-labelledby={titleId} className="rgr-panel" onKeyDown={onKeyDown}>
      <PanelBody {...props} decision={decision} titleId={titleId} />
    </aside>
  );
}

const PART_LABEL: Record<BasisLine["part"], string> = {
  alignment: "Official alignment table",
  text: "Automated text search",
  model: "Model check",
};

function PanelBody({
  decision,
  document,
  graph,
  onClose,
  onCite,
  titleId,
  catalogue,
  pair,
  newVersion,
  navigation,
  onStep,
  done,
  onToggleDone,
}: EvidencePanelProps & { decision: ItemDecision; titleId: string }) {
  const sentences = useMemo(() => new Map(document?.sentences.map((s) => [s.sid, s]) ?? []), [document]);
  const known = useMemo(
    () => new Set([...decision.evidence_sids, ...(document?.sentences.map((s) => s.sid) ?? [])]),
    [decision, document],
  );
  const key = itemKey(decision);
  const heading = decisionHeading(decision, catalogue, newVersion);
  const display = displayDecision(decision);
  const basis = basisPlain(decision);
  const lines = findingBasis(decision, catalogue);
  const sides = conflictSides(decision, pair, catalogue);
  const check = modelCheck(decision);
  const rules = ruleModes(decision);
  const source = abstentionSource(decision);
  // The abstention has its own callout below, so its reason is not repeated among the open questions.
  const open = uncertaintyLines(decision).filter((line) => !(decision.abstained && line.startsWith("The analysis did not complete")));
  const doneId = useId();

  // Real sentences first; section headings ("Methods/design") stay listed, after them and muted.
  const evidence = decision.evidence_sids.map((sid) => ({ sid, sentence: sentences.get(sid) }));
  const ordered = [...evidence.filter((entry) => !entry.sentence?.is_header), ...evidence.filter((entry) => entry.sentence?.is_header)];

  return (
    <div className="rgr-panel-inner">
      <header className="rgr-panel-head">
        <div className="rgr-panel-heading">
          <h2 id={titleId} className="rgr-panel-title" tabIndex={-1}>{heading.text}</h2>
          <p className="rgr-panel-sub">
            {decision.target_item ? `${newVersion} item` : "Old item"}
            {heading.context ? ` · ${heading.context}` : ""}
          </p>
        </div>
        <button type="button" className="rg-icon-button rgr-panel-close" onClick={onClose} aria-label="Close item details">
          <Xmark aria-hidden="true" width={20} height={20} />
        </button>
        {navigation ? (
          <nav className="rgr-panel-nav" aria-label="Move between items">
            <button
              type="button"
              className="rg-button rgr-step"
              disabled={!navigation.previous}
              onClick={() => navigation.previous && onStep(navigation.previous.key)}
              aria-label={navigation.previous ? `Previous item: ${navigation.previous.label}` : "Previous item"}
            >
              <NavArrowLeft aria-hidden="true" width={16} height={16} /> Previous
            </button>
            <span className="rgr-step-pos">
              {navigation.position} of {navigation.total}
            </span>
            <button
              type="button"
              className="rg-button rgr-step"
              disabled={!navigation.next}
              onClick={() => navigation.next && onStep(navigation.next.key)}
              aria-label={navigation.next ? `Next item: ${navigation.next.label}` : "Next item"}
            >
              Next <NavArrowRight aria-hidden="true" width={16} height={16} />
            </button>
          </nav>
        ) : null}
        <p className="rg-sr-only" aria-live="polite">
          {navigation ? `Showing item ${navigation.position} of ${navigation.total}: ${heading.text}` : ""}
        </p>
      </header>

      <div key={key} className="rgr-panel-body">
        <Section title="Decision">
          <div className="rgr-decision-line">
            <DecisionPill display={display} />
            <SeverityPill severity={decision.severity} />
            <ChangePill change={decision.change_type} />
          </div>
          <p className="rgr-muted">{display.help}</p>
          <dl className="rgr-facts">
            <div data-strong={decision.human_review_required}>
              <dt>A person's approval</dt>
              <dd>{decision.human_review_required ? "Needed before acting on this decision" : "Not required by the analysis"}</dd>
            </div>
            <div>
              <dt>Confidence</dt>
              <dd>
                {confidenceLabel(decision)}
                <span className="rgr-fact-note">{CONFIDENCE_EXPLANATION}</span>
              </dd>
            </div>
          </dl>
          <p className="rgr-done rgr-done-panel">
            <input id={doneId} type="checkbox" checked={done} onChange={() => onToggleDone(key)} />
            <label htmlFor={doneId}>Mark this item as done</label>
            <span className="rgr-muted"> Saved in this browser only, not on the server.</span>
          </p>
        </Section>

        <Section title="What to do">
          <p className="rgr-prose">
            <CitedText text={plainRepair(decision, catalogue)} known={known} onCite={onCite} />
          </p>
        </Section>

        <Section title="Why">
          <p className="rgr-prose">
            <CitedText text={humanizeItemRefs(decision.rationale, catalogue)} known={known} onCite={onCite} />
          </p>
        </Section>

        <Section title="What the decision rests on">
          {lines.length ? (
            <ul className="rgr-basis-lines">
              {lines.map((line) => (
                <li key={line.part} data-official={line.official} data-check={line.checkManually ?? false}>
                  <span className="rgr-basis-tag">{PART_LABEL[line.part]}</span>
                  <span>{line.text}</span>
                </li>
              ))}
            </ul>
          ) : null}
          <p className="rgr-prose">
            <BasisPill mode={basis.mode} /> <span className="rgr-muted">{basis.help}</span>
          </p>
        </Section>

        {sides.length ? (
          <Section title="Official sources disagree">
            <p className="rgr-muted">
              The official sources place this content differently, so the analysis sent the item to a person. What each source says:
            </p>
            <ul className="rgr-conflict">
              {sides.map((side) => (
                <li key={side.edgeId}>
                  <p className="rgr-conflict-source">{side.source}</p>
                  <p className="rgr-prose">{side.mapping}</p>
                  {side.quote ? <blockquote>{side.quote}</blockquote> : null}
                  <p className="rgr-quote-meta">{side.locator}</p>
                </li>
              ))}
            </ul>
          </Section>
        ) : null}

        {decision.abstained ? (
          <section className="rgr-abstain-callout" aria-labelledby={`${titleId}-abstain`}>
            <h3 id={`${titleId}-abstain`} className="rgr-abstain-title">
              <ThinkingOrb state="breathing" size={20} theme="light" aria-hidden="true" className="rgr-orb" />
              The model could not decide
            </h3>
            <p className="rgr-prose">
              <CitedText text={humanizeItemRefs(decision.abstain_reason ?? "No reason recorded.", catalogue)} known={known} onCite={onCite} />
            </p>
            {source ? <p className="rgr-muted">{source}</p> : null}
            <p className="rgr-muted">
              Inspection of this item is incomplete, so it goes to a person. An unfinished check is not counted as a detected
              risk and never replaces an official-alignment finding.
            </p>
          </section>
        ) : null}

        <Section title="Open questions">
          {open.length ? (
            <ul className="rgr-open">
              {open.map((line) => (
                <li key={line}>{humanizeItemRefs(line, catalogue)}</li>
              ))}
            </ul>
          ) : (
            <p className="rgr-muted">{NO_UNCERTAINTY_NOTE}</p>
          )}
        </Section>

        <Section title="Cited text from the document">
          {ordered.length ? (
            <ul className="rgr-quotes">
              {ordered.map(({ sid, sentence }) => (
                <Quote key={sid} sid={sid} sentence={sentence} onCite={onCite} />
              ))}
            </ul>
          ) : (
            <p className="rgr-muted">No sentence of the document was linked to this item.</p>
          )}
        </Section>

        <Section title="Official checklist text">
          {decision.standard_evidence.length ? (
            <ul className="rgr-quotes rgr-quotes-standard">
              {decision.standard_evidence.map((evidence, index) => (
                <li key={`${evidence.source_id}-${index}`}>
                  {evidence.quote ? <blockquote>{evidence.quote}</blockquote> : null}
                  <p className="rgr-quote-meta">{evidence.locator}</p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="rgr-muted">No official source text is attached, so this decision cannot rest on the official alignment table alone.</p>
          )}
        </Section>

        <div className="rgr-path">
          <GraphPath decision={decision} graph={graph} />
        </div>

        <details className="rgr-tech">
          <summary>Technical details</summary>
          <div className="rgr-tech-body">
            <dl className="rgr-facts">
              <Fact term="Item id">{decision.target_item ?? "none (old item only)"}</Fact>
              <Fact term="Old item ids">{legacyItems(decision).join(", ") || "none"}</Fact>
              <Fact term="Decision class">
                <code className="rgr-code">{decision.decision}</code>
              </Fact>
              <Fact term="Severity">
                <code className="rgr-code">{decision.severity}</code>
              </Fact>
              <Fact term="Enforcement">
                <EnforcementPill mode={decisionEnforcement(decision)} /> {BASIS_LABELS[decision.basis ?? "default"] ?? decision.basis}
              </Fact>
              <Fact term="Repair code">
                <code className="rgr-code">{decision.repair.action_code}</code>
              </Fact>
              <Fact term="Repair text">{decision.repair.description}</Fact>
              <Fact term="Model check">
                {check.status === "unknown" ? "not recorded" : `status ${check.status}`}
                {check.confidence !== null ? `, the model's own confidence in its verdict ${check.confidence.toFixed(2)}` : ""}
              </Fact>
              <Fact term="Crosswalk edges">
                {decision.crosswalk_edge_ids?.length ? decision.crosswalk_edge_ids.map((id) => <code key={id} className="rgr-code">{id}</code>) : "none"}
              </Fact>
              <Fact term="Source ids">
                {decision.standard_evidence.length
                  ? [...new Set(decision.standard_evidence.map((evidence) => evidence.source_id))].map((id) => (
                      <code key={id} className="rgr-code">{id}</code>
                    ))
                  : "none"}
              </Fact>
            </dl>

            <div className="rgr-rule-group">
              <h4>Rules that fired</h4>
              {rules.length ? (
                <ul>
                  {rules.map((rule) => (
                    <li key={rule.id}>
                      <code className="rgr-code">{rule.id}</code>
                      <EnforcementPill mode={rule.mode} />
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="rgr-muted">No rule fired; the default policy applied.</p>
              )}
            </div>

            <div className="rgr-rule-group">
              <h4>Step-by-step trace</h4>
              {decision.trace.length ? (
                <ol className="rgr-trace">
                  {decision.trace.map((step, index) => {
                    const Icon = step.kind === "model" ? Cpu : Settings;
                    return (
                      <li key={`${step.step}-${index}`} data-kind={step.kind}>
                        <span className="rgr-trace-icon" aria-hidden="true">
                          <Icon width={14} height={14} />
                        </span>
                        <span className="rgr-trace-body">
                          <span className="rgr-trace-step">
                            {step.step}
                            <span className="rgr-trace-kind">{step.kind === "model" ? "model-assisted" : "deterministic"}</span>
                          </span>
                          <span className="rgr-trace-detail">{step.detail}</span>
                        </span>
                      </li>
                    );
                  })}
                </ol>
              ) : (
                <p className="rgr-muted">No trace recorded.</p>
              )}
            </div>
          </div>
        </details>
      </div>
    </div>
  );
}

function Quote({ sid, sentence, onCite }: { sid: string; sentence: RGSentence | undefined; onCite: (sid: string) => void }) {
  const header = Boolean(sentence?.is_header);
  return (
    <li data-header={header}>
      <span className="rgr-quote-top">
        <CiteChip sid={sid} onCite={onCite} />
        {header ? <span className="rgr-quote-kind">Section heading</span> : null}
      </span>
      <blockquote>
        {sentence ? sentence.text : <span className="rgr-muted">Text of sentence {sentenceNumber(sid)} is not available.</span>}
      </blockquote>
      {sentence?.section && !header ? <p className="rgr-quote-meta">{sentence.section}</p> : null}
    </li>
  );
}

function Fact({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div>
      <dt>{term}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <section className="rgr-section" aria-labelledby={id}>
      <h3 id={id} className="rgr-section-label">{title}</h3>
      {children}
    </section>
  );
}

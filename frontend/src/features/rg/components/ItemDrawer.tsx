import { Cpu, Settings, WarningTriangle, Xmark } from "iconoir-react";
import { useEffect, useRef } from "react";

import { BASIS_LABELS, formatConfidence, itemLabel } from "../presentation";
import type { GraphView, ItemDecision, RGDocument, TraceStep } from "../types";
import { DecisionBadge, SeverityTag } from "./DecisionBadge";
import { GraphPath } from "./GraphPath";

interface ItemDrawerProps {
  decision: ItemDecision | null;
  document: RGDocument | undefined;
  graph: GraphView;
  onClose: () => void;
}

/** Modal side drawer built on <dialog>: focus moves in on open, Escape closes, focus returns to the opener. */
export function ItemDrawer({ decision, document, graph, onClose }: ItemDrawerProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const open = decision !== null;

  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    if (open && !node.open) {
      opener.current = globalThis.document.activeElement as HTMLElement | null;
      node.showModal();
      node.querySelector<HTMLElement>(".rg-drawer-close")?.focus();
    } else if (!open && node.open) {
      node.close();
      opener.current?.focus?.();
    }
  }, [open]);

  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    const onCancel = (event: Event) => {
      event.preventDefault();
      onClose();
    };
    node.addEventListener("cancel", onCancel);
    return () => node.removeEventListener("cancel", onCancel);
  }, [onClose]);

  const sentenceText = (sid: string) => document?.sentences.find((sentence) => sentence.sid === sid)?.text;
  const deterministic = decision?.trace.filter((step) => step.kind === "deterministic") ?? [];
  const model = decision?.trace.filter((step) => step.kind === "model") ?? [];

  return (
    <dialog
      ref={dialog}
      className="rg-drawer"
      aria-labelledby="rg-drawer-title"
      onClick={(event) => {
        if (event.target === dialog.current) onClose();
      }}
    >
      {decision ? (
        <div className="rg-drawer-inner">
          <header className="rg-drawer-head">
            <div>
              <p className="rg-eyebrow">Target item</p>
              <h2 id="rg-drawer-title">{itemLabel(decision)}</h2>
            </div>
            <button type="button" className="rg-icon-button rg-drawer-close" onClick={onClose} aria-label="Close item details">
              <Xmark aria-hidden="true" width={20} height={20} />
            </button>
          </header>

          <div className="rg-drawer-summary">
            <DecisionBadge decision={decision.decision} abstained={decision.abstained} />
            <SeverityTag severity={decision.severity} />
            <span className="rg-meta">Confidence {formatConfidence(decision.confidence)}</span>
            {decision.basis ? <span className="rg-meta">{BASIS_LABELS[decision.basis] ?? decision.basis}</span> : null}
            {decision.human_review_required ? <span className="rg-meta rg-meta-strong">Human approval required</span> : null}
          </div>

          <section className="rg-drawer-section" aria-labelledby="rg-d-rationale">
            <h3 id="rg-d-rationale" className="rg-subhead">Rationale</h3>
            <p>{decision.rationale}</p>
          </section>

          {decision.abstained ? (
            <section className="rg-callout" data-tone="review" aria-labelledby="rg-d-abstain">
              <WarningTriangle aria-hidden="true" width={18} height={18} />
              <div>
                <h3 id="rg-d-abstain" className="rg-subhead">The model abstained</h3>
                <p>{decision.abstain_reason}</p>
                <p className="rg-small rg-muted">
                  An abstention is a completed check with incomplete evidence. It is not counted as a detected risk and
                  never replaces a hard structural finding.
                </p>
              </div>
            </section>
          ) : null}

          {decision.uncertainty ? (
            <section className="rg-drawer-section" aria-labelledby="rg-d-uncertainty">
              <h3 id="rg-d-uncertainty" className="rg-subhead">Unresolved uncertainty</h3>
              <p>{decision.uncertainty}</p>
            </section>
          ) : null}

          <section className="rg-drawer-section" aria-labelledby="rg-d-repair">
            <h3 id="rg-d-repair" className="rg-subhead">Minimum repair or next action</h3>
            <p>
              <code className="rg-code">{decision.repair.action_code}</code> {decision.repair.description}
            </p>
          </section>

          <section className="rg-drawer-section" aria-labelledby="rg-d-cited">
            <h3 id="rg-d-cited" className="rg-subhead">Cited legacy sentences</h3>
            {decision.evidence_sids.length ? (
              <ul className="rg-quote-list">
                {decision.evidence_sids.map((sid) => (
                  <li key={sid}>
                    <span className="rg-sid">{sid}</span> {sentenceText(sid) ?? <span className="rg-muted">(text not loaded)</span>}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="rg-muted">No legacy sentence supports this item.</p>
            )}
          </section>

          <section className="rg-drawer-section" aria-labelledby="rg-d-standard">
            <h3 id="rg-d-standard" className="rg-subhead">Official standard evidence</h3>
            {decision.standard_evidence.length ? (
              <ul className="rg-evidence-list">
                {decision.standard_evidence.map((evidence, index) => (
                  <li key={`${evidence.source_id}-${index}`}>
                    <p className="rg-small">
                      <strong>{evidence.source_id}</strong> · {evidence.locator}
                    </p>
                    {evidence.quote ? <blockquote>{evidence.quote}</blockquote> : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="rg-muted">No official evidence attached; this decision cannot rest on a hard rule.</p>
            )}
          </section>

          <GraphPath decision={decision} graph={graph} />

          <section className="rg-drawer-section" aria-labelledby="rg-d-trace">
            <h3 id="rg-d-trace" className="rg-subhead">Trace</h3>
            {decision.rule_ids.length ? (
              <p className="rg-small">
                Rules: {decision.rule_ids.map((rule) => <code key={rule} className="rg-code">{rule}</code>)}
              </p>
            ) : null}
            <div className="rg-trace-grid">
              <TraceColumn title="Deterministic steps" icon="deterministic" steps={deterministic} />
              <TraceColumn title="Model-assisted steps" icon="model" steps={model} />
            </div>
          </section>
        </div>
      ) : null}
    </dialog>
  );
}

function TraceColumn({ title, icon, steps }: { title: string; icon: "deterministic" | "model"; steps: TraceStep[] }) {
  const Icon = icon === "model" ? Cpu : Settings;
  return (
    <div className="rg-trace" data-kind={icon}>
      <h4>
        <Icon aria-hidden="true" width={16} height={16} /> {title}
      </h4>
      {steps.length ? (
        <ol>
          {steps.map((step, index) => (
            <li key={`${step.step}-${index}`}>
              <span className="rg-trace-step">{step.step}</span> {step.detail}
            </li>
          ))}
        </ol>
      ) : (
        <p className="rg-muted rg-small">None</p>
      )}
    </div>
  );
}

/**
 * "What you get": one real decision from a showcase document, read through the same hooks the results
 * page uses; nothing here is written by hand.
 */
import { ArrowRight } from "iconoir-react";
import { useMemo } from "react";
import { Link } from "react-router-dom";

import { DEFAULT_MODEL } from "../../api";
import { useDocument, useDocumentAnalysis, useDocuments, useStoredDocIds } from "../../hooks";
import { DECISION_LABELS, DECISION_TONE, changeLabel, itemKey, itemLabel } from "../../presentation";
import type { Decision, ItemDecision, RGSentence } from "../../types";
import { DecisionBadge } from "../DecisionBadge";

const PAIR = "spirit-2013-2025";

/** Most instructive first: a reusable item that still needs a change, then gaps, then review. */
const PREFERENCE: Decision[] = [
  "REUSE_WITH_NEW_CONTEXT",
  "REUSE_AFTER_METADATA_REPAIR",
  "BREAK_LINEAGE_AND_REAUTHOR",
  "ADD_REQUIRED_CONTENT",
  "HUMAN_EXPERT_REVIEW",
  "DO_NOT_REUSE",
  "REUSE_AS_IS",
];

const BASIS_TEXT: Record<string, string> = {
  hard: "Hard rule from the official alignment table",
  advisory: "Advisory rule (author interpretation)",
  semantic_signal: "Semantic signal from the model",
  disabled: "Disabled rule (kept for audit)",
  default: "Default policy",
};

function pickShowcaseDecision(decisions: ItemDecision[]): ItemDecision | undefined {
  const usable = decisions.filter((d) => !d.abstained && d.evidence_sids.length > 0 && d.standard_evidence.length > 0);
  for (const decision of PREFERENCE) {
    const hit = usable.find((d) => d.decision === decision);
    if (hit) return hit;
  }
  return usable[0] ?? decisions[0];
}

export function DecisionPreview() {
  const docs = useDocuments(PAIR);
  // The example comes from a document with a stored analysis; without one, the page would need a model run.
  // Wait for that list (null = no filter: mock data or an API without the route) before choosing.
  const stored = useStoredDocIds(PAIR);
  const storedIds = stored.data ? new Set(stored.data) : null;
  const candidates = stored.isLoading ? [] : (docs.data ?? []).filter((d) => !storedIds || storedIds.has(d.doc_id));
  const summary = candidates.find((d) => d.showcase) ?? candidates[0];
  const docId = summary?.doc_id ?? null;
  const analysis = useDocumentAnalysis(PAIR, docId, DEFAULT_MODEL);
  const document = useDocument(docId);
  const result = analysis.data?.result;
  const decision = useMemo(() => (result ? pickShowcaseDecision(result.decisions) : undefined), [result]);

  const tally = useMemo(() => {
    const counts = new Map<Decision, number>();
    for (const d of result?.decisions ?? []) counts.set(d.decision, (counts.get(d.decision) ?? 0) + 1);
    return PREFERENCE.slice()
      .reverse()
      .filter((d) => counts.get(d))
      .map((d) => ({ decision: d, count: counts.get(d) ?? 0 }));
  }, [result]);

  const cited: RGSentence[] = useMemo(() => {
    if (!decision || !document.data) return [];
    const ids = new Set(decision.evidence_sids);
    return document.data.sentences.filter((s) => ids.has(s.sid)).slice(0, 2);
  }, [decision, document.data]);

  const failed = docs.isError || analysis.isError || (docs.data && !stored.isLoading && !summary);
  const total = result?.decisions.length ?? 0;

  return (
    <div className="rl-preview">
      <div className="rl-preview-copy">
        <h2 id="rl-preview-title" className="rl-h2">
          A decision for every new item, with the evidence behind it.
        </h2>
        <p className="rl-lede">
          Each new checklist item gets one of seven decisions, the sentences it rests on, the official table row
          that triggered it, the smallest repair, and whether a person needs to look. When the evidence is thin,
          it says so instead of guessing.
        </p>
        {tally.length > 0 ? (
          <div className="rl-tally">
            <p className="rl-tally-title">
              {total} items in this {summary?.doc_type ?? "document"}
            </p>
            <div className="rl-tally-bar" aria-hidden="true">
              {tally.map((t) => (
                <span key={t.decision} data-tone={DECISION_TONE[t.decision]} style={{ flexGrow: t.count }} />
              ))}
            </div>
            <ul className="rl-tally-legend">
              {tally.map((t) => (
                <li key={t.decision} data-tone={DECISION_TONE[t.decision]}>
                  <span className="rl-tally-swatch" aria-hidden="true" />
                  {DECISION_LABELS[t.decision]} <strong>{t.count}</strong>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>

      <article className="rl-card" aria-label="Example decision">
        {failed ? (
          <p className="rl-card-empty">The example analysis could not be loaded. Start an analysis to see one.</p>
        ) : !decision || !summary ? (
          <p className="rl-card-empty" role="status">
            Loading an example decision…
          </p>
        ) : (
          <>
            <header className="rl-card-head">
              <p className="rl-card-doc">{summary.title ?? summary.doc_id}</p>
              <div className="rl-card-item">
                <span className="rl-card-target">{itemLabel(decision)}</span>
                <DecisionBadge decision={decision.decision} abstained={decision.abstained} />
              </div>
              <p className="rl-card-sub">
                {decision.legacy_item ? `From ${decision.legacy_item}` : "No legacy item"} · {changeLabel(decision.change_type)}
              </p>
            </header>
            {cited.length > 0 ? (
              <section className="rl-card-block" aria-label="Cited legacy text">
                <h3>Cited legacy text</h3>
                {cited.map((s) => (
                  <blockquote key={s.sid}>
                    <span className="rl-sid">{s.sid}</span> {s.text}
                  </blockquote>
                ))}
              </section>
            ) : null}
            <section className="rl-card-block" aria-label="Rationale">
              <h3>Why</h3>
              <p>{decision.rationale}</p>
            </section>
            {decision.standard_evidence[0] ? (
              <section className="rl-card-block" aria-label="Official evidence">
                <h3>Official evidence</h3>
                <p className="rl-locator">{decision.standard_evidence[0].locator}</p>
                {decision.standard_evidence[0].quote ? <q className="rl-std-quote">{decision.standard_evidence[0].quote}</q> : null}
              </section>
            ) : null}
            <section className="rl-card-block" aria-label="Repair">
              <h3>Smallest repair</h3>
              <p>{decision.repair.description}</p>
            </section>
            <dl className="rl-card-facts">
              <div>
                <dt>Basis</dt>
                <dd>{BASIS_TEXT[decision.basis ?? "default"] ?? decision.basis}</dd>
              </div>
              <div>
                <dt>Confidence</dt>
                <dd>{decision.confidence.toFixed(2)}</dd>
              </div>
              <div>
                <dt>Human review</dt>
                <dd>{decision.human_review_required ? "Required" : "Not required"}</dd>
              </div>
            </dl>
            <Link className="rl-link" to={`/rg/${PAIR}/doc/${encodeURIComponent(summary.doc_id)}?item=${encodeURIComponent(itemKey(decision))}`}>
              Open this analysis <ArrowRight aria-hidden="true" width={16} height={16} />
            </Link>
          </>
        )}
      </article>
    </div>
  );
}

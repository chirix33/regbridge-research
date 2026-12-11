import { useId, useMemo, type CSSProperties } from "react";

import { useCountUp, useInView, usePrefersReducedMotion } from "../../motion";
import { countTriage, displayDecision, rowCountExplanation, TRIAGE_HELP, TRIAGE_LABELS, TRIAGE_ORDER, type TriageGroup } from "../../plain";
import {
  countDecisions,
  countSeverities,
  DECISION_GROUP_ORDER,
  DECISION_HELP,
  DECISION_LABELS,
  SEVERITY_DISPLAY_ORDER,
  SEVERITY_LABELS,
} from "../../presentation";
import type { AnalysisResult, Decision, ItemDecision } from "../../types";
import type { CardFilters } from "./filters";

interface SummaryBandProps {
  result: AnalysisResult;
  /** "SPIRIT 2025", for the row-count explanation. */
  newVersion: string;
  filters: CardFilters;
  onFiltersChange: (filters: CardFilters) => void;
}

const RADIUS = 52;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;
const GAP = 3;

/** The label of a decision class in the legend; worded like the cards when every item in the class reads the same. */
function classLabel(decision: Decision, decisions: ItemDecision[]): string {
  const labels = new Set(decisions.filter((item) => item.decision === decision).map((item) => displayDecision(item).label));
  return labels.size === 1 ? ([...labels][0] ?? DECISION_LABELS[decision]) : DECISION_LABELS[decision];
}

const HEADLINE_PARTS: { group: TriageGroup; text: string }[] = [
  { group: "write", text: "to write or change" },
  { group: "decide", text: "to decide" },
  { group: "relocate", text: "to report under a new number" },
];

/**
 * What the document needs, by kind of work: write, decide, relabel. Each group, severity and decision class
 * filters the cards. Every number comes from the result.
 */
export function SummaryBand({ result, newVersion, filters, onFiltersChange }: SummaryBandProps) {
  const headingId = useId();
  const counts = useMemo(() => countDecisions(result), [result]);
  const triage = useMemo(() => countTriage(result.decisions), [result]);
  const severities = useMemo(() => countSeverities(result.decisions), [result]);
  const [ref, inView] = useInView<HTMLElement>({ threshold: 0.2 });
  const reduced = usePrefersReducedMotion();
  const total = counts.total;
  const counted = Math.round(useCountUp(total, inView));
  const shownTotal = reduced ? total : counted;

  const segments = useMemo(() => {
    const present = DECISION_GROUP_ORDER.filter((decision) => counts.byDecision[decision]);
    const gap = present.length > 1 ? GAP : 0;
    const shares = present.map((decision) => ((counts.byDecision[decision] ?? 0) / Math.max(total, 1)) * CIRCUMFERENCE);
    return present.map((decision, index) => ({
      decision,
      label: classLabel(decision, result.decisions),
      start: shares.slice(0, index).reduce((sum, share) => sum + share, 0),
      length: Math.max((shares[index] ?? 0) - gap, 0.5),
    }));
  }, [counts, total, result]);

  const parts = HEADLINE_PARTS.filter((part) => triage[part.group]).map((part) => `${triage[part.group]} ${part.text}`);
  const headline = total === 0 ? "No items were analysed" : parts.length ? parts.join(", ") : "No change expected for any item";
  const groups = TRIAGE_ORDER.filter((group) => triage[group]);

  return (
    <section ref={ref} className="rgr-summary" aria-labelledby={headingId} data-in-view={inView}>
      <figure className="rgr-ring" aria-labelledby={`${headingId}-ring`}>
        <svg viewBox="0 0 128 128" aria-hidden="true" focusable="false">
          <circle className="rgr-ring-track" cx="64" cy="64" r={RADIUS} />
          <g className="rgr-ring-segments" transform="rotate(-90 64 64)">
            {segments.map((segment, index) => (
              <circle
                key={segment.decision}
                className="rgr-ring-segment"
                data-decision={segment.decision}
                data-dim={filters.decision !== "all" && filters.decision !== segment.decision}
                cx="64"
                cy="64"
                r={RADIUS}
                strokeDasharray={`${segment.length} ${CIRCUMFERENCE}`}
                strokeDashoffset={-segment.start}
                style={{ "--rgr-len": segment.length, "--rgr-i": index } as CSSProperties}
              />
            ))}
          </g>
        </svg>
        <div className="rgr-ring-centre" aria-hidden="true">
          <span className="rgr-ring-number">{shownTotal}</span>
          <span className="rgr-ring-of">rows</span>
        </div>
        <figcaption id={`${headingId}-ring`} className="rg-sr-only">
          Decisions by class: {segments.map((segment) => `${segment.label} ${counts.byDecision[segment.decision]}`).join(", ")}.
        </figcaption>
      </figure>

      <div className="rgr-summary-body">
        <div className="rgr-summary-head">
          <h2 id={headingId} className="rgr-headline">{headline}</h2>
          <p className="rgr-muted">{rowCountExplanation(result.decisions, newVersion)}</p>
        </div>

        <div className="rgr-triage" role="group" aria-label="Show items by what they need">
          {groups.map((group) => {
            const pressed = filters.group === group;
            return (
              <button
                key={group}
                type="button"
                className="rgr-triage-item"
                data-group={group}
                aria-pressed={pressed}
                aria-label={`${TRIAGE_LABELS[group]}: ${triage[group]}`}
                aria-describedby={`${headingId}-${group}`}
                onClick={() => onFiltersChange({ ...filters, group: pressed ? "all" : group })}
              >
                <span className="rgr-triage-top">
                  <span className="rgr-triage-label">{TRIAGE_LABELS[group]}</span>
                  <strong className="rgr-triage-count">{triage[group]}</strong>
                </span>
                <span id={`${headingId}-${group}`} className="rgr-triage-help">{TRIAGE_HELP[group]}</span>
              </button>
            );
          })}
        </div>

        <div className="rgr-summary-row">
          <span className="rgr-filter-label" id={`${headingId}-sev`}>Severity</span>
          <ul className="rgr-chips" aria-labelledby={`${headingId}-sev`}>
            {SEVERITY_DISPLAY_ORDER.filter((severity) => severities[severity]).map((severity) => {
              const pressed = filters.severity === severity;
              return (
                <li key={severity}>
                  <button
                    type="button"
                    className="rgr-chip"
                    data-severity={severity}
                    aria-pressed={pressed}
                    onClick={() => onFiltersChange({ ...filters, severity: pressed ? "all" : severity })}
                  >
                    <span className="rgr-chip-dot" aria-hidden="true" />
                    <span className="rgr-chip-label">{SEVERITY_LABELS[severity]}</span>{" "}
                    <strong>{severities[severity]}</strong>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>

        <p className="rgr-muted rgr-review-line">
          {counts.review} {counts.review === 1 ? "item needs" : "items need"} a person's approval
          {counts.abstained ? (
            <>
              {" · "}the model could not decide on {counts.abstained} {counts.abstained === 1 ? "item" : "items"}
            </>
          ) : null}
          .
        </p>

        <div className="rgr-summary-row">
          <span className="rgr-filter-label" id={`${headingId}-dec`}>Decision</span>
          <ul className="rgr-legend" aria-labelledby={`${headingId}-dec`}>
            {segments.map((segment) => {
              const pressed = filters.decision === segment.decision;
              return (
                <li key={segment.decision}>
                  <button
                    type="button"
                    className="rgr-legend-item"
                    data-decision={segment.decision}
                    aria-pressed={pressed}
                    title={DECISION_HELP[segment.decision]}
                    onClick={() => onFiltersChange({ ...filters, decision: pressed ? "all" : segment.decision })}
                  >
                    <span className="rgr-swatch" aria-hidden="true" />
                    <span>{segment.label}</span>
                    <span className="rgr-legend-count">{counts.byDecision[segment.decision]}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      </div>
    </section>
  );
}

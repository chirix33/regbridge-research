import { useId, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { modelDisplayName } from "../api";
import { decisionHeading, useItemCatalogue, type DecisionHeading } from "../items";
import { displayDecision } from "../plain";
import { DECISION_LABELS, itemKey, needsAction, sortDecisions } from "../presentation";
import type { ComparisonResponse, ItemDecision, SystemResult } from "../types";
import { newVersionOf } from "./documentText";

interface ComparisonViewProps {
  comparison: ComparisonResponse | undefined;
  loading: boolean;
  error: Error | null;
  onOpenItem: (key: string) => void;
}

interface Row {
  key: string;
  heading: DecisionHeading;
  reference: ItemDecision | undefined;
  cells: (ItemDecision | undefined)[];
  disagree: boolean;
}

/**
 * Other systems' precomputed decisions for the same document, side by side with RegBridge.
 * RegBridge is the reference column for highlighting only; it is not gold. Scores against the reference
 * labels are on the Evaluation page. Rows are named by item number and checklist name; cells use the
 * same plain decision labels as the Decisions tab (the decision class itself is unchanged).
 */
export function ComparisonView({ comparison, loading, error, onOpenItem }: ComparisonViewProps) {
  const [onlyDisagreements, setOnlyDisagreements] = useState(false);
  const [showAblations, setShowAblations] = useState(false);
  const ids = { toggle: useId(), ablations: useId(), caption: useId() };
  const { reference, others, ablationCount } = useMemo(() => {
    const systems = comparison?.systems ?? [];
    const ref = systems.find((system) => system.system_id === "regbridge") ?? systems[0];
    const rest = systems.filter((system) => system !== ref);
    const isAblation = (id: string) => id.startsWith("regbridge");
    return {
      reference: ref,
      others: showAblations ? rest : rest.filter((system) => !isAblation(system.system_id)),
      ablationCount: rest.filter((system) => isAblation(system.system_id)).length,
    };
  }, [comparison, showAblations]);
  const pairId = comparison?.pair_id ?? reference?.result.pair_id ?? null;
  const catalogue = useItemCatalogue(pairId);
  const newVersion = newVersionOf(pairId);
  const shown = reference ? [reference, ...others] : [];
  const unreportable = shown.filter((system) => system.reportable === false);

  const rows = useMemo<Row[]>(() => {
    if (!reference) return [];
    const indexed = others.map((system) => new Map(system.result.decisions.map((decision) => [itemKey(decision), decision])));
    const keys = new Map<string, ItemDecision>();
    for (const decision of sortDecisions(reference.result.decisions)) keys.set(itemKey(decision), decision);
    for (const system of others) {
      for (const decision of system.result.decisions) if (!keys.has(itemKey(decision))) keys.set(itemKey(decision), decision);
    }
    return [...keys.entries()].map(([key, sample]) => {
      const ref = reference.result.decisions.find((decision) => itemKey(decision) === key);
      const cells = indexed.map((map) => map.get(key));
      return {
        key,
        heading: decisionHeading(sample, catalogue, newVersion),
        reference: ref,
        cells,
        disagree: cells.some((cell) => cell?.decision !== ref?.decision),
      };
    });
  }, [reference, others, catalogue, newVersion]);

  const misses = others.map((_, column) =>
    rows.filter((row) => row.reference && needsAction(row.reference) && row.cells[column]?.decision === "REUSE_AS_IS").length,
  );
  const visible = onlyDisagreements ? rows.filter((row) => row.disagree) : rows;

  if (loading) return <p className="rg-muted">Loading system comparison…</p>;
  if (error) return <p className="rg-error" role="alert">{error.message}</p>;
  if (!reference) {
    return (
      <section className="rg-panel rg-empty-state" aria-labelledby="rg-compare-empty">
        <h2 id="rg-compare-empty" className="rg-panel-title">No stored system runs for this document yet</h2>
        <p>
          Baseline and ablation outputs appear here once the evaluation harness has run on this document. Every system
          uses the same document, checklist pair and allowed decisions, so their answers can be compared item by item.
        </p>
        <p className="rg-muted rg-small">
          The RegBridge decisions on the other tab do not depend on these runs.
        </p>
      </section>
    );
  }

  return (
    <section className="rg-panel" aria-labelledby="rg-compare-title">
      <div className="rg-panel-head">
        <h2 id="rg-compare-title" className="rg-panel-title">Same document, other systems</h2>
        <p className="rg-muted rg-small">
          Stored outputs of each system on this document. Highlighted cells differ from RegBridge, which is shown
          for comparison, not as the correct answer. Scores against reference labels are on the{" "}
          <Link to="/rg/evaluation">Evaluation page</Link>.
        </p>
      </div>

      {unreportable.length ? (
        <p className="rg-banner rg-banner-mock rg-small" role="note">
          <span>
            <strong>Harness-validation runs.</strong> Columns marked “not reportable” come from runs that check the
            evaluation pipeline (fixture or unfrozen). They show how the comparison works, not how well any system
            performs.
          </span>
        </p>
      ) : null}

      {others.length ? (
        <ul className="rg-miss-summary" aria-label="Unconditional reuse where RegBridge flags action">
          {others.map((system, column) => (
            <li key={system.system_id} data-miss={(misses[column] ?? 0) > 0}>
              <strong>{system.label}</strong>: {misses[column]} item{misses[column] === 1 ? "" : "s"} marked “{DECISION_LABELS.REUSE_AS_IS}”
              where RegBridge flags action
            </li>
          ))}
        </ul>
      ) : (
        <p className="rg-muted">Only RegBridge has a stored result for this document.</p>
      )}

      <div className="rg-filters">
        <label className="rg-check" htmlFor={ids.toggle}>
          <input id={ids.toggle} type="checkbox" checked={onlyDisagreements} onChange={(event) => setOnlyDisagreements(event.target.checked)} />
          Disagreements only
        </label>
        {ablationCount ? (
          <label className="rg-check" htmlFor={ids.ablations}>
            <input id={ids.ablations} type="checkbox" checked={showAblations} onChange={(event) => setShowAblations(event.target.checked)} />
            Show RegBridge ablations ({ablationCount})
          </label>
        ) : null}
      </div>

      <div className="rg-table-scroll">
        <table className="rg-table rg-compare-table" aria-describedby={ids.caption}>
          <caption id={ids.caption} className="rg-sr-only">
            Decisions by system. Cells marked “differs” disagree with RegBridge; cells marked “possible unsafe reuse” say
            reuse as is where RegBridge flags action.
          </caption>
          <thead>
            <tr>
              <th scope="col">Item</th>
              <th scope="col">{columnLabel(reference)}</th>
              {others.map((system) => <th key={system.system_id} scope="col">{columnLabel(system)}</th>)}
            </tr>
          </thead>
          <tbody>
            {visible.map((row) => (
              <tr key={row.key} data-disagree={row.disagree}>
                <th scope="row">
                  <button type="button" className="rg-link-button" onClick={() => onOpenItem(row.key)} aria-label={row.heading.accessible}>
                    {row.heading.text}
                  </button>
                  {row.heading.context ? <span className="rg-col-model" aria-hidden="true">{row.heading.context}</span> : null}
                </th>
                <td>{row.reference ? <PlainBadge decision={row.reference} /> : <span className="rg-muted">no decision</span>}</td>
                {row.cells.map((cell, column) => {
                  const differs = cell?.decision !== row.reference?.decision;
                  const unsafe = Boolean(row.reference && needsAction(row.reference) && cell?.decision === "REUSE_AS_IS");
                  return (
                    <td key={others[column]?.system_id ?? column} data-differs={differs} data-unsafe={unsafe}>
                      {cell ? <PlainBadge decision={cell} /> : <span className="rg-muted">no decision</span>}
                      {unsafe ? <span className="rg-cell-flag">possible unsafe reuse</span> : differs ? <span className="rg-cell-flag rg-cell-flag-soft">differs</span> : null}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** A decision in plain words (e.g. "No matching 2025 item" for a removed old item); the tone follows the record. */
function PlainBadge({ decision }: { decision: ItemDecision }) {
  const display = displayDecision(decision);
  return (
    <span className="rg-badge" data-tone={display.tone} title={display.help}>
      {display.label}
      {decision.abstained ? <span className="rg-badge-flag"> · abstained</span> : null}
    </span>
  );
}

function columnLabel(system: SystemResult) {
  return (
    <>
      {system.label}
      {/* Baseline runs record model_mode "none" but still name their model profile; rule-only runs have none. */}
      {system.model_profile && system.model_mode !== "fixture" ? (
        <span className="rg-col-model">{modelDisplayName(system.model_profile)}</span>
      ) : null}
      {system.reportable === false ? <span className="rg-col-note">not reportable</span> : null}
    </>
  );
}

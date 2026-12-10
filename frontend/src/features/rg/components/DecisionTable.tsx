import { Filter } from "iconoir-react";
import { useId, useMemo } from "react";

import {
  changeLabel,
  DECISION_LABELS,
  formatConfidence,
  itemKey,
  itemLabel,
  needsAction,
  sortDecisions,
} from "../presentation";
import { DECISIONS, type Decision, type ItemDecision } from "../types";
import { DecisionBadge, SeverityTag } from "./DecisionBadge";

export interface TableFilters {
  decision: Decision | "all";
  change: string;
  actionOnly: boolean;
}

interface DecisionTableProps {
  decisions: ItemDecision[];
  filters: TableFilters;
  onFiltersChange: (filters: TableFilters) => void;
  selectedKey: string | null;
  onOpenItem: (key: string) => void;
}

export function DecisionTable({ decisions, filters, onFiltersChange, selectedKey, onOpenItem }: DecisionTableProps) {
  const ids = { decision: useId(), change: useId(), action: useId(), caption: useId() };
  const changeTypes = useMemo(
    () => [...new Set(decisions.map((decision) => decision.change_type ?? "NONE"))].sort(),
    [decisions],
  );
  const rows = useMemo(
    () =>
      sortDecisions(decisions).filter(
        (decision) =>
          (filters.decision === "all" || decision.decision === filters.decision) &&
          (filters.change === "all" || (decision.change_type ?? "NONE") === filters.change) &&
          (!filters.actionOnly || needsAction(decision)),
      ),
    [decisions, filters],
  );

  return (
    <section className="rg-panel rg-table-panel" aria-labelledby="rg-table-title">
      <div className="rg-panel-head">
        <h2 id="rg-table-title" className="rg-panel-title">Decisions per target item</h2>
        <div className="rg-filters" role="group" aria-label="Filter decisions">
          <Filter aria-hidden="true" width={16} height={16} />
          <label htmlFor={ids.decision}>Decision</label>
          <select
            id={ids.decision}
            value={filters.decision}
            onChange={(event) => onFiltersChange({ ...filters, decision: event.target.value as TableFilters["decision"] })}
          >
            <option value="all">All decisions</option>
            {DECISIONS.map((decision) => (
              <option key={decision} value={decision}>{DECISION_LABELS[decision]}</option>
            ))}
          </select>
          <label htmlFor={ids.change}>Change</label>
          <select
            id={ids.change}
            value={filters.change}
            onChange={(event) => onFiltersChange({ ...filters, change: event.target.value })}
          >
            <option value="all">All change types</option>
            {changeTypes.map((change) => (
              <option key={change} value={change}>{change === "NONE" ? "No change edge" : changeLabel(change)}</option>
            ))}
          </select>
          <label className="rg-check" htmlFor={ids.action}>
            <input
              id={ids.action}
              type="checkbox"
              checked={filters.actionOnly}
              onChange={(event) => onFiltersChange({ ...filters, actionOnly: event.target.checked })}
            />
            Needs action only
          </label>
        </div>
      </div>
      <div className="rg-table-scroll">
        <table className="rg-table" aria-describedby={ids.caption}>
          <caption id={ids.caption} className="rg-sr-only">
            {rows.length} of {decisions.length} items shown. Activate an item to open its evidence, graph path and trace.
          </caption>
          <thead>
            <tr>
              <th scope="col">Target item</th>
              <th scope="col">From (change)</th>
              <th scope="col">Decision</th>
              <th scope="col">Severity</th>
              <th scope="col">Confidence</th>
              <th scope="col">Cited</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((decision) => {
              const key = itemKey(decision);
              return (
                <tr key={key} data-selected={key === selectedKey} data-action={needsAction(decision)}>
                  <th scope="row">
                    <button type="button" className="rg-link-button" onClick={() => onOpenItem(key)}>
                      {itemLabel(decision)}
                    </button>
                  </th>
                  <td>
                    {decision.legacy_item ?? <span className="rg-muted">no legacy item</span>}
                    <span className="rg-change">{changeLabel(decision.change_type)}</span>
                  </td>
                  <td><DecisionBadge decision={decision.decision} abstained={decision.abstained} /></td>
                  <td><SeverityTag severity={decision.severity} /></td>
                  <td>{formatConfidence(decision.confidence)}</td>
                  <td>{decision.evidence_sids.length || <span className="rg-muted">0</span>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {rows.length === 0 ? <p className="rg-muted rg-empty">No items match these filters.</p> : null}
      </div>
    </section>
  );
}

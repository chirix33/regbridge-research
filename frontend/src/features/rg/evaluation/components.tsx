import { ArrowDown, ArrowUp, ArrowSeparateVertical } from "iconoir-react";
import { useId, useMemo, useState, type ReactNode } from "react";

import { decisionName, sortRows, type SortState } from "./format";
import type { Cell, Confusion, ResultTable, TableRow } from "./types";

// ------------------------------------------------------------------------------------------------
// Segmented radio group (native radios: arrow keys move, Tab leaves the group)
// ------------------------------------------------------------------------------------------------

export interface SegmentOption<T extends string> {
  value: T;
  label: string;
  note?: string;
  disabled?: boolean;
  disabledReason?: string;
}

export function Segmented<T extends string>({
  legend,
  value,
  options,
  onChange,
}: {
  legend: string;
  value: T;
  options: SegmentOption<T>[];
  onChange: (value: T) => void;
}) {
  const name = useId();
  return (
    <fieldset className="rg-eval-seg">
      <legend>{legend}</legend>
      <div className="rg-eval-seg-options">
        {options.map((option) => (
          <label
            key={option.value}
            className="rg-eval-seg-option"
            data-selected={option.value === value}
            data-disabled={option.disabled ? "true" : undefined}
            title={option.disabled ? option.disabledReason : undefined}
          >
            <input
              type="radio"
              name={name}
              value={option.value}
              checked={option.value === value}
              disabled={option.disabled}
              onChange={() => onChange(option.value)}
            />
            <span>{option.label}</span>
            {option.note ? <span className="rg-eval-seg-note">{option.note}</span> : null}
            {option.disabled && option.disabledReason ? (
              <span className="rg-sr-only">{` (unavailable: ${option.disabledReason})`}</span>
            ) : null}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

// ------------------------------------------------------------------------------------------------
// Sortable metric table
// ------------------------------------------------------------------------------------------------

export interface ColumnSpec {
  key: string;
  label?: string;
  hint?: string;
  better?: "lower" | "higher";
  /** Draw an in-cell bar scaled to this maximum. The number stays as text, so the bar is decorative. */
  barMax?: number;
}

function CellText({ cell, spec }: { cell: Cell | undefined; spec: ColumnSpec }) {
  if (!cell) return <span className="rg-muted">—</span>;
  const bar =
    spec.barMax && cell.value !== null ? (
      <span className="rg-eval-bar" aria-hidden="true">
        <span style={{ width: `${Math.max(0, Math.min(100, (100 * cell.value) / spec.barMax))}%` }} />
      </span>
    ) : null;
  return (
    <>
      <span className="rg-eval-num">{cell.text || "—"}</span>
      {bar}
    </>
  );
}

export function MetricTable({
  table,
  columns,
  caption,
  sort: controlledSort,
  onSort,
  highlight,
  selected,
  onSelect,
  rowNote,
}: {
  table: ResultTable;
  columns: ColumnSpec[];
  caption: ReactNode;
  /** Controlled sort (kept in the URL by the page); without it the table sorts with local state. */
  sort?: SortState;
  onSort?: (sort: SortState) => void;
  highlight?: (row: TableRow) => "ours" | "reference" | undefined;
  selected?: string | null;
  onSelect?: (row: TableRow) => void;
  rowNote?: (row: TableRow) => ReactNode;
}) {
  const [localSort, setLocalSort] = useState<SortState>(null);
  const sort = onSort ? (controlledSort ?? null) : localSort;
  const setSort = onSort ?? setLocalSort;
  const rows = useMemo(() => sortRows(table.rows, sort), [table.rows, sort]);
  const cycle = (key: string, better?: "lower" | "higher") => {
    const first = better === "lower" ? "asc" : "desc";
    if (!sort || sort.key !== key) setSort({ key, dir: first });
    else if (sort.dir === first) setSort({ key, dir: first === "asc" ? "desc" : "asc" });
    else setSort(null);
  };
  const ariaSort = (key: string) =>
    sort?.key === key ? (sort.dir === "asc" ? "ascending" : "descending") : "none";
  const icon = (key: string) =>
    sort?.key !== key ? (
      <ArrowSeparateVertical aria-hidden="true" width={14} height={14} />
    ) : sort.dir === "asc" ? (
      <ArrowUp aria-hidden="true" width={14} height={14} />
    ) : (
      <ArrowDown aria-hidden="true" width={14} height={14} />
    );

  return (
    <div className="rg-table-scroll">
      <table className="rg-table rg-eval-table">
        <caption className="rg-eval-caption">{caption}</caption>
        <thead>
          <tr>
            <th scope="col" aria-sort={ariaSort("__system")}>
              <button type="button" className="rg-eval-sort" onClick={() => cycle("__system", "higher")}>
                System {icon("__system")}
              </button>
            </th>
            {columns.map((col) => (
              <th key={col.key} scope="col" aria-sort={ariaSort(col.key)}>
                <button
                  type="button"
                  className="rg-eval-sort"
                  onClick={() => cycle(col.key, col.better)}
                  aria-label={`Sort by ${col.label ?? col.key}${col.better ? ` (${col.better} is better)` : ""}`}
                >
                  {col.label ?? col.key} {icon(col.key)}
                </button>
                {col.hint ? <span className="rg-eval-th-hint">{col.hint}</span> : null}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const tone = highlight?.(row);
            const isSelected = selected != null && row.system_id === selected;
            return (
              <tr key={row.system} data-tone={tone} data-selected={isSelected || undefined}>
                <th scope="row">
                  {onSelect && row.system_id ? (
                    <button
                      type="button"
                      className="rg-link-button"
                      aria-pressed={isSelected}
                      onClick={() => onSelect(row)}
                      title="Show this system's confusion matrix and output format"
                    >
                      {row.system}
                    </button>
                  ) : (
                    row.system
                  )}
                  {rowNote?.(row)}
                </th>
                {columns.map((col) => (
                  <td key={col.key}>
                    <CellText cell={row.cells[col.key]} spec={col} />
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------
// Confusion matrix
// ------------------------------------------------------------------------------------------------

export function ConfusionMatrix({ confusion }: { confusion: Confusion }) {
  const [showCodes, setShowCodes] = useState(false);
  const max = Math.max(1, ...confusion.matrix.flat());
  const total = confusion.matrix.flat().reduce((sum, v) => sum + v, 0);
  const correct = confusion.gold.reduce((sum, gold, i) => {
    const j = confusion.predicted.indexOf(gold);
    return sum + (j >= 0 ? (confusion.matrix[i]?.[j] ?? 0) : 0);
  }, 0);
  const unsafe = confusion.gold.reduce((sum, gold, i) => {
    const j = confusion.predicted.indexOf("REUSE_AS_IS");
    return sum + (gold !== "REUSE_AS_IS" && j >= 0 ? (confusion.matrix[i]?.[j] ?? 0) : 0);
  }, 0);
  const label = (code: string) => (showCodes ? code : decisionName(code));
  return (
    <figure className="rg-eval-figure">
      <div className="rg-table-scroll">
        <table className="rg-table rg-eval-confusion">
          <caption className="rg-eval-caption">
            {confusion.system}: reference label (rows) against system decision (columns), {total} items.{" "}
            {correct} on the diagonal; {unsafe} unsafe (reused as is although the reference label needs action).
          </caption>
          <thead>
            <tr>
              <th scope="col">Reference \ decision</th>
              {confusion.predicted.map((p) => (
                <th key={p} scope="col">
                  {label(p)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {confusion.gold.map((gold, i) => (
              <tr key={gold}>
                <th scope="row">{label(gold)}</th>
                {confusion.predicted.map((pred, j) => {
                  const v = confusion.matrix[i]?.[j] ?? 0;
                  const kind =
                    pred === gold ? "diag" : pred === "REUSE_AS_IS" && v > 0 ? "unsafe" : pred === "NO_OUTPUT" && v > 0 ? "none" : undefined;
                  return (
                    <td
                      key={pred}
                      data-kind={kind}
                      style={{ ["--rg-eval-heat" as string]: String(v / max) }}
                      aria-label={`${decisionName(gold)} labelled, ${decisionName(pred)} decided: ${v}${kind === "unsafe" ? ", unsafe" : ""}`}
                    >
                      {v}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <label className="rg-check rg-small">
        <input type="checkbox" checked={showCodes} onChange={(e) => setShowCodes(e.target.checked)} /> Show decision codes
      </label>
    </figure>
  );
}

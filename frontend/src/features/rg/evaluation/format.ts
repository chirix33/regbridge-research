import { DECISION_LABELS } from "../presentation";
import type { Decision } from "../types";
import type { TableRow } from "./types";

export type SortState = { key: string; dir: "asc" | "desc" } | null;

export function sortRows(rows: TableRow[], sort: SortState): TableRow[] {
  if (!sort) return rows;
  const factor = sort.dir === "asc" ? 1 : -1;
  return [...rows].sort((a, b) => {
    const va = sort.key === "__system" ? null : (a.cells[sort.key]?.value ?? null);
    const vb = sort.key === "__system" ? null : (b.cells[sort.key]?.value ?? null);
    if (sort.key === "__system") return factor * a.system.localeCompare(b.system);
    if (va === null && vb === null) return 0;
    if (va === null) return 1; // missing values always last
    if (vb === null) return -1;
    return factor * (va - vb);
  });
}

export function decisionName(code: string): string {
  if (code === "NO_OUTPUT") return "No decision";
  return DECISION_LABELS[code as Decision] ?? code;
}


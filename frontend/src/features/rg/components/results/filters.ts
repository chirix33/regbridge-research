import { itemNumber } from "../../items";
import { isRemovedItem, TRIAGE_ORDER, triageGroup, type TriageGroup } from "../../plain";
import { itemKey, SEVERITY_ORDER } from "../../presentation";
import type { Decision, ItemDecision, Severity } from "../../types";

export interface CardFilters {
  /** What kind of work an item needs (triage group). */
  group: TriageGroup | "all";
  severity: Severity | "all";
  decision: Decision | "all";
  change: string;
  hideDone: boolean;
}

export const NO_FILTERS: CardFilters = { group: "all", severity: "all", decision: "all", change: "all", hideDone: false };

/** "importance": grouped by what the item needs, most severe first. "item": checklist order. */
export type SortOrder = "importance" | "item";

export function isFiltered(filters: CardFilters): boolean {
  return (
    filters.group !== "all" || filters.severity !== "all" || filters.decision !== "all" || filters.change !== "all" || filters.hideDone
  );
}

export function applyFilters(decisions: ItemDecision[], filters: CardFilters, done: ReadonlySet<string>): ItemDecision[] {
  return decisions.filter(
    (decision) =>
      (filters.group === "all" || triageGroup(decision) === filters.group) &&
      (filters.severity === "all" || decision.severity === filters.severity) &&
      (filters.decision === "all" || decision.decision === filters.decision) &&
      (filters.change === "all" || (decision.change_type ?? "NONE") === filters.change) &&
      (!filters.hideDone || !done.has(itemKey(decision))),
  );
}

/** The item number used for checklist order: the new item, or the old one for an item with no new counterpart. */
function orderNumber(decision: ItemDecision): string {
  const id = decision.target_item ?? decision.legacy_item ?? "";
  return itemNumber(id);
}

function byItem(a: ItemDecision, b: ItemDecision): number {
  return (
    Number(isRemovedItem(a)) - Number(isRemovedItem(b)) ||
    orderNumber(a).localeCompare(orderNumber(b), undefined, { numeric: true }) ||
    itemKey(a).localeCompare(itemKey(b))
  );
}

/** Decisions in display order. Old items with no new counterpart always come last. */
export function orderDecisions(decisions: ItemDecision[], sort: SortOrder): ItemDecision[] {
  if (sort === "item") return [...decisions].sort(byItem);
  return [...decisions].sort(
    (a, b) =>
      TRIAGE_ORDER.indexOf(triageGroup(a)) - TRIAGE_ORDER.indexOf(triageGroup(b)) ||
      SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity] ||
      byItem(a, b),
  );
}

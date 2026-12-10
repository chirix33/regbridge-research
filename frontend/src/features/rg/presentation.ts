import type { AnalysisResult, Decision, ItemDecision, Severity } from "./types";

export const DECISION_LABELS: Record<Decision, string> = {
  REUSE_AS_IS: "Reuse as is",
  REUSE_WITH_NEW_CONTEXT: "Reuse in new location",
  REUSE_AFTER_METADATA_REPAIR: "Fix stale references",
  BREAK_LINEAGE_AND_REAUTHOR: "Restructure",
  ADD_REQUIRED_CONTENT: "Add required content",
  DO_NOT_REUSE: "Do not reuse",
  HUMAN_EXPERT_REVIEW: "Human review",
};

export const DECISION_HELP: Record<Decision, string> = {
  REUSE_AS_IS: "The item is unchanged and the legacy text is adequate.",
  REUSE_WITH_NEW_CONTEXT: "The text is adequate, but the item was renumbered or moved; update the checklist location.",
  REUSE_AFTER_METADATA_REPAIR: "The text is adequate but has stale references (version names, item numbers, captions).",
  BREAK_LINEAGE_AND_REAUTHOR: "The item was split or merged, so the legacy text must be restructured.",
  ADD_REQUIRED_CONTENT: "The requirement is new or expanded and no adequate legacy text exists.",
  DO_NOT_REUSE: "An official change removes or contradicts the content.",
  HUMAN_EXPERT_REVIEW: "The evidence is ambiguous, conflicting or low-confidence.",
};

/** Tone drives colour; every tone is also carried by text, never by colour alone. */
export type Tone = "ok" | "info" | "warn" | "danger" | "review";

export const DECISION_TONE: Record<Decision, Tone> = {
  REUSE_AS_IS: "ok",
  REUSE_WITH_NEW_CONTEXT: "info",
  REUSE_AFTER_METADATA_REPAIR: "warn",
  BREAK_LINEAGE_AND_REAUTHOR: "danger",
  ADD_REQUIRED_CONTENT: "danger",
  DO_NOT_REUSE: "danger",
  HUMAN_EXPERT_REVIEW: "review",
};

export const SEVERITY_ORDER: Record<Severity, number> = {
  blocking: 0,
  high: 1,
  unresolved: 2,
  medium: 3,
  low: 4,
  informational: 5,
};

export const CHANGE_LABELS: Record<string, string> = {
  UNCHANGED: "Unchanged",
  RENUMBERED: "Renumbered",
  REVISED: "Revised",
  MERGED_INTO: "Merged",
  SPLIT_INTO: "Split",
  REMOVED: "Removed",
  ADDED: "Added",
};

/** Readable change type; W3 joins several crosswalk edges with "+", e.g. "MERGED_INTO+SPLIT_INTO". */
export function changeLabel(change: string | null | undefined): string {
  if (!change) return "—";
  return change
    .split("+")
    .map((part) => CHANGE_LABELS[part] ?? part)
    .join(" + ");
}

export const BASIS_LABELS: Record<string, string> = {
  hard: "Hard rule (official alignment table)",
  advisory: "Advisory (author interpretation)",
  semantic_signal: "Semantic signal (model-assisted)",
  disabled: "Disabled rule",
  default: "Default",
};

export function itemKey(decision: Pick<ItemDecision, "target_item" | "legacy_item">): string {
  return decision.target_item ?? `removed:${decision.legacy_item ?? ""}`;
}

export function itemLabel(decision: Pick<ItemDecision, "target_item" | "legacy_item">): string {
  return decision.target_item ?? `${decision.legacy_item ?? "?"} (removed)`;
}

export function needsAction(decision: ItemDecision): boolean {
  return decision.decision !== "REUSE_AS_IS";
}

export function formatConfidence(value: number): string {
  return `${Math.round(value * 100)}%`;
}

export function sortDecisions(decisions: ItemDecision[]): ItemDecision[] {
  return [...decisions].sort(
    (a, b) =>
      SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity] ||
      itemLabel(a).localeCompare(itemLabel(b), undefined, { numeric: true }),
  );
}

export interface DecisionCounts {
  total: number;
  action: number;
  review: number;
  abstained: number;
  byDecision: Partial<Record<Decision, number>>;
}

export function countDecisions(result: AnalysisResult): DecisionCounts {
  const byDecision: Partial<Record<Decision, number>> = {};
  let action = 0;
  let review = 0;
  let abstained = 0;
  for (const decision of result.decisions) {
    byDecision[decision.decision] = (byDecision[decision.decision] ?? 0) + 1;
    if (needsAction(decision)) action += 1;
    if (decision.human_review_required) review += 1;
    if (decision.abstained) abstained += 1;
  }
  return { total: result.decisions.length, action, review, abstained, byDecision };
}

/** Map sentence id → decisions that cite it, for document highlighting. */
export function citationsBySentence(decisions: ItemDecision[]): Map<string, ItemDecision[]> {
  const map = new Map<string, ItemDecision[]>();
  for (const decision of decisions) {
    for (const sid of decision.evidence_sids) {
      const list = map.get(sid) ?? [];
      list.push(decision);
      map.set(sid, list);
    }
  }
  return map;
}

/** The licence of the document text itself: the article licence when the corpus records it, else `license`. */
export function textLicence(source: { license?: string | null; article_license?: unknown } | undefined): string | null {
  if (!source) return null;
  if (typeof source.article_license === "string" && source.article_license) return source.article_license;
  return source.license ?? null;
}

export function prettyPair(pairId: string): string {
  const match = /^([a-z]+)-(\d{4})-(\d{4})$/.exec(pairId);
  if (!match) return pairId;
  return `${(match[1] ?? "").toUpperCase()} ${match[2]} → ${match[3]}`;
}

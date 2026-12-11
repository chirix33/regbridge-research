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

// ---------------------------------------------------------------------------------------------
// Results page helpers (decisions page). Additive: nothing above changes.
// ---------------------------------------------------------------------------------------------

/** Decision groups on the results page, most severe first; reuse as-is last. */
export const DECISION_GROUP_ORDER: Decision[] = [
  "DO_NOT_REUSE",
  "BREAK_LINEAGE_AND_REAUTHOR",
  "ADD_REQUIRED_CONTENT",
  "HUMAN_EXPERT_REVIEW",
  "REUSE_AFTER_METADATA_REPAIR",
  "REUSE_WITH_NEW_CONTEXT",
  "REUSE_AS_IS",
];

/** Severity chips in the summary band, most severe first. */
export const SEVERITY_DISPLAY_ORDER: Severity[] = ["blocking", "high", "unresolved", "medium", "low", "informational"];

export function countSeverities(decisions: ItemDecision[]): Partial<Record<Severity, number>> {
  const counts: Partial<Record<Severity, number>> = {};
  for (const decision of decisions) counts[decision.severity] = (counts[decision.severity] ?? 0) + 1;
  return counts;
}

/** How a finding is enforced (AGENTS.md §5). `none` when the payload does not say. */
export type Enforcement = "hard" | "advisory" | "semantic_signal" | "disabled" | "none";

export const ENFORCEMENT_SHORT: Record<Enforcement, string> = {
  hard: "Hard rule",
  advisory: "Advisory",
  semantic_signal: "Semantic signal",
  disabled: "Disabled",
  none: "Default policy",
};

export const ENFORCEMENT_HELP: Record<Enforcement, string> = {
  hard: "Backed by the official alignment table and adjudicated; may drive the decision on its own.",
  advisory: "An author interpretation. It can escalate to human review but cannot alone block reuse.",
  semantic_signal: "A model-assisted reading of the text. It can escalate to human review but never overrides a hard rule.",
  disabled: "Kept for audit; excluded from the decision.",
  none: "No rule fired; the default policy applied.",
};

function asEnforcement(value: unknown): Enforcement | null {
  if (value === "hard" || value === "advisory" || value === "semantic_signal" || value === "disabled") return value;
  if (value === "semantic") return "semantic_signal";
  return null;
}

/** The enforcement mode that drove a decision: `basis` when present, else the strongest mode in the rules trace. */
export function decisionEnforcement(decision: ItemDecision): Enforcement {
  const basis = asEnforcement(decision.basis);
  if (basis) return basis;
  const modes = ruleModes(decision).map((rule) => rule.mode);
  for (const mode of ["hard", "advisory", "semantic_signal"] as const) if (modes.includes(mode)) return mode;
  return "none";
}

export interface AppliedRule {
  id: string;
  /** Mode recorded in the trace (`rule.id [mode]`); falls back to the decision basis when the trace omits it. */
  mode: Enforcement;
  /** True when the mode came from the trace rather than the fallback. */
  recorded: boolean;
}

/** Rules that fired for a decision, with the enforcement mode the pipeline recorded for each. */
export function ruleModes(decision: ItemDecision): AppliedRule[] {
  const recorded = new Map<string, Enforcement>();
  for (const step of decision.trace) {
    if (step.step !== "rules") continue;
    for (const match of step.detail.matchAll(/([\w.:-]+)\s*\[([a-z_]+)\]/g)) {
      const mode = asEnforcement(match[2]);
      if (match[1] && mode) recorded.set(match[1], mode);
    }
  }
  const fallback = asEnforcement(decision.basis) ?? "none";
  return decision.rule_ids.map((id) => {
    const mode = recorded.get(id);
    return { id, mode: mode ?? fallback, recorded: mode !== undefined };
  });
}

/** Where an abstention came from, when the payload records it (W3 additive `abstention_source`). */
export function abstentionSource(decision: ItemDecision): string | null {
  const source = (decision as ItemDecision & { abstention_source?: unknown }).abstention_source;
  switch (source) {
    case "model_tagging":
      return "The model abstained while tagging sentences.";
    case "model_semantic":
      return "The model abstained in the semantic check.";
    case "confidence_threshold":
      return "The model's confidence was below the configured threshold.";
    case "tagging_failure":
      return "Tagging did not finish for part of this document, so inspection is incomplete.";
    default:
      return null;
  }
}

/** All legacy items behind a decision (several for merged items). */
export function legacyItems(decision: ItemDecision): string[] {
  const all = (decision as ItemDecision & { legacy_items?: unknown }).legacy_items;
  if (Array.isArray(all) && all.length && all.every((item): item is string => typeof item === "string")) return all;
  return decision.legacy_item ? [decision.legacy_item] : [];
}

export type TextPart = { kind: "text"; text: string } | { kind: "sid"; sid: string };

/** Splits prose into text and sentence-id citations (e.g. `s015`). Only ids in `known` become citations. */
export function splitCitations(text: string, known: ReadonlySet<string>): TextPart[] {
  const parts: TextPart[] = [];
  let last = 0;
  for (const match of text.matchAll(/\bs\d{2,}\b/g)) {
    const sid = match[0];
    const at = match.index ?? 0;
    if (!known.has(sid)) continue;
    if (at > last) parts.push({ kind: "text", text: text.slice(last, at) });
    parts.push({ kind: "sid", sid });
    last = at + sid.length;
  }
  if (last < text.length) parts.push({ kind: "text", text: text.slice(last) });
  return parts;
}

// ---------------------------------------------------------------------------------------------
// Plain display helpers for the results page. Additive: nothing above changes.
// ---------------------------------------------------------------------------------------------

/** Severity as a person reads it. The recorded value is unchanged; "informational" means no issue was found. */
export const SEVERITY_LABELS: Record<Severity, string> = {
  blocking: "Blocking",
  high: "High",
  unresolved: "Unresolved",
  medium: "Medium",
  low: "Low",
  informational: "Info only",
};

/** "SPIRIT 2025" for "spirit-2013-2025"; null when the id does not parse. */
export function newVersionName(pairId: string): string | null {
  const match = /^([a-z]+)-(\d{4})-(\d{4})$/.exec(pairId);
  return match ? `${(match[1] ?? "").toUpperCase()} ${match[3]}` : null;
}

/** "188" for sentence id "s0188"; the id itself when it does not parse. */
export function sentenceNumber(sid: string): string {
  const match = /^s0*(\d+)$/.exec(sid);
  return match ? (match[1] ?? sid) : sid;
}

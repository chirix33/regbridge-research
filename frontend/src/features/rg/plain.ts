/**
 * Plain-language presentation of a decision, for first-time readers.
 *
 * Everything here changes only how a decision is shown, never what it says: the decision class,
 * severity, confidence, rules and evidence all come unchanged from the frozen pipeline. Internal
 * codes (rule ids, action codes, enforcement modes) stay available under "Technical details".
 */
import { humanizeItemRefs, itemName, itemNumber, itemRequirement, parseItemId, type ItemCatalogue } from "./items";
import { DECISION_HELP, DECISION_LABELS, DECISION_TONE, decisionEnforcement, legacyItems, type Enforcement, type Tone } from "./presentation";
import type { CrosswalkEdge, ItemDecision, PairDetail } from "./types";

// ------------------------------------------------------------------------------------------------
// Decision label and help text, refined by what the record shows
// ------------------------------------------------------------------------------------------------

export interface DecisionDisplay {
  label: string;
  help: string;
  tone: Tone;
}

function newYear(decision: ItemDecision): string {
  return /-(\d{4})-(\d{4})$/.exec(decision.pair_id)?.[2] ?? "";
}

function changeParts(decision: ItemDecision): string[] {
  return (decision.change_type ?? "").split("+").filter(Boolean);
}

/** True for an old item with no counterpart in the new checklist (the pipeline's "removed legacy" unit). */
export function isRemovedItem(decision: ItemDecision): boolean {
  return !decision.target_item;
}

/**
 * The label a person reads. The decision class is unchanged; only the wording follows the record:
 * - an old item with no new counterpart reads "No matching 2025 item", not "Do not reuse";
 * - added content that extends partial legacy text reads "Extend existing text";
 * - a new item whose text the model found elsewhere says so instead of "renumbered or moved".
 */
export function displayDecision(decision: ItemDecision): DecisionDisplay {
  const tone = DECISION_TONE[decision.decision];
  const action = decision.repair?.action_code ?? "";
  if (decision.decision === "DO_NOT_REUSE" && isRemovedItem(decision)) {
    const year = newYear(decision);
    const hasText = decision.evidence_sids.length > 0;
    return {
      label: year ? `No matching ${year} item` : "No matching new item",
      help: hasText
        ? "This old item was removed from the new checklist. Do not report this text against it; keep the text only if another item needs it."
        : "This old item was removed from the new checklist, and no text was found for it. Nothing needs to be carried over.",
      tone: hasText ? "warn" : "info",
    };
  }
  if (decision.decision === "ADD_REQUIRED_CONTENT" && action === "EXTEND_FOR_REVISED_ITEM") {
    return {
      label: "Extend existing text",
      help: "Some text exists, but the model check judged it only partly meets the revised requirement. Add what is missing.",
      tone,
    };
  }
  if (decision.decision === "REUSE_WITH_NEW_CONTEXT" && changeParts(decision).includes("ADDED")) {
    return {
      label: DECISION_LABELS.REUSE_WITH_NEW_CONTEXT,
      help: "This item is new. The model check found existing text that appears to cover it; report that text under the new item.",
      tone,
    };
  }
  if (decision.decision === "ADD_REQUIRED_CONTENT" && textSearch(decision).outcome === "not_found") {
    return {
      label: DECISION_LABELS.ADD_REQUIRED_CONTENT,
      help: "The item is new or changed, and automated search found no matching text for it in the document.",
      tone,
    };
  }
  return { label: DECISION_LABELS[decision.decision], help: DECISION_HELP[decision.decision], tone };
}

// ------------------------------------------------------------------------------------------------
// Triage groups: what kind of work an item needs
// ------------------------------------------------------------------------------------------------

export type TriageGroup = "write" | "decide" | "relocate" | "none" | "removed";

/** Most important work first. Removed-item notices come last, with low emphasis. */
export const TRIAGE_ORDER: TriageGroup[] = ["write", "decide", "relocate", "none", "removed"];

export const TRIAGE_LABELS: Record<TriageGroup, string> = {
  write: "Write or change text",
  decide: "Needs a person's decision",
  relocate: "Moved or renumbered only",
  none: "No change expected",
  removed: "Old items with no new counterpart",
};

export const TRIAGE_HELP: Record<TriageGroup, string> = {
  write: "New text is needed, or existing text must be extended, restructured or corrected.",
  decide: "The evidence is ambiguous, conflicting or incomplete. A person has to decide.",
  relocate: "The text can stay, but it must be reported under the new item number or location.",
  none: "The item is unchanged and the existing text appears adequate.",
  removed: "These old items were removed from the new checklist.",
};

export function triageGroup(decision: ItemDecision): TriageGroup {
  switch (decision.decision) {
    case "HUMAN_EXPERT_REVIEW":
      return "decide";
    case "REUSE_WITH_NEW_CONTEXT":
      return "relocate";
    case "REUSE_AS_IS":
      return "none";
    case "DO_NOT_REUSE":
      return isRemovedItem(decision) ? "removed" : "write";
    default:
      return "write";
  }
}

/** Items someone has to act on: everything except "No change expected" and removed old items with no text. */
export function needsWork(decision: ItemDecision): boolean {
  const group = triageGroup(decision);
  if (group === "none") return false;
  if (group === "removed") return decision.evidence_sids.length > 0;
  return true;
}

export function countTriage(decisions: ItemDecision[]): Record<TriageGroup, number> {
  const counts: Record<TriageGroup, number> = { write: 0, decide: 0, relocate: 0, none: 0, removed: 0 };
  for (const decision of decisions) counts[triageGroup(decision)] += 1;
  return counts;
}

/** "55 rows: 53 SPIRIT 2025 items plus 2 old items with no new counterpart." */
export function rowCountExplanation(decisions: ItemDecision[], newVersion: string): string {
  const removed = decisions.filter(isRemovedItem).length;
  const items = decisions.length - removed;
  if (!removed) return `${items} ${newVersion} items.`;
  return `${decisions.length} rows: ${items} ${newVersion} ${items === 1 ? "item" : "items"}, plus ${removed} old ${removed === 1 ? "item" : "items"} with no new counterpart.`;
}

// ------------------------------------------------------------------------------------------------
// Where each part of a finding comes from
// ------------------------------------------------------------------------------------------------

/** Plain names for enforcement modes, explained once in a legend rather than on every card. */
export const BASIS_PLAIN: Record<Enforcement, string> = {
  hard: "Official alignment",
  advisory: "Team interpretation",
  semantic_signal: "Model reading",
  disabled: "Not used",
  none: "Default policy",
};

export const BASIS_PLAIN_HELP: Record<Enforcement, string> = {
  hard: "Decided by the official alignment table between the two checklist versions. Can decide an item on its own.",
  advisory: "The research team's reading of the official sources. Can send an item to review but cannot block reuse alone.",
  semantic_signal: "A language model's reading of the text. Can send an item to review but never overrides the official alignment.",
  disabled: "Kept for audit; not used in the decision.",
  none: "No specific rule applied; the default policy decided.",
};

export function basisPlain(decision: ItemDecision): { mode: Enforcement; label: string; help: string } {
  const mode = decisionEnforcement(decision);
  return { mode, label: BASIS_PLAIN[mode], help: BASIS_PLAIN_HELP[mode] };
}

function step(decision: ItemDecision, name: string) {
  return decision.trace.find((entry) => entry.step === name);
}

export type TextSearchOutcome = "found" | "not_found" | "incomplete" | "unknown";

/** Whether automated tagging found legacy text for the item. Read from the trace, not inferred. */
export function textSearch(decision: ItemDecision): { outcome: TextSearchOutcome; count: number; kind: "model" | "deterministic" | null } {
  const tagging = step(decision, "tagging");
  if (!tagging) return { outcome: "unknown", count: decision.evidence_sids.length, kind: null };
  const sids = Array.isArray(tagging.data?.sids) ? (tagging.data.sids as unknown[]).length : null;
  const count = sids ?? Number(/(\d+) sentence/.exec(tagging.detail)?.[1] ?? decision.evidence_sids.length);
  const complete = tagging.data?.complete !== false;
  const outcome: TextSearchOutcome = count > 0 ? "found" : complete ? "not_found" : "incomplete";
  return { outcome, count, kind: tagging.kind };
}

export type ModelCheckStatus = "adequate" | "partial" | "absent" | "abstained" | "not_run" | "unknown";

/** The model check's verdict and its own confidence (0–1), when the trace records them. */
export function modelCheck(decision: ItemDecision): { status: ModelCheckStatus; confidence: number | null; note: string | null } {
  const check = step(decision, "semantic_check");
  if (!check) return { status: "unknown", confidence: null, note: null };
  const raw = typeof check.data?.status === "string" ? check.data.status : (/status (\w+)/.exec(check.detail)?.[1] ?? "unknown");
  const status: ModelCheckStatus = (["adequate", "partial", "absent", "abstained", "not_run"] as const).includes(raw as never)
    ? (raw as ModelCheckStatus)
    : raw === "abstain"
      ? "abstained"
      : "unknown";
  const conf = /confidence (\d(?:\.\d+)?)/.exec(check.detail)?.[1];
  const note = /:\s(.+)$/.exec(check.detail)?.[1] ?? null;
  return { status, confidence: conf ? Number(conf) : null, note };
}

export const MODEL_CHECK_PLAIN: Record<ModelCheckStatus, string> = {
  adequate: "judged the text adequate",
  partial: "judged the text only partly adequate",
  absent: "found no text that meets the item",
  abstained: "could not decide (abstained)",
  not_run: "was not run for this item",
  unknown: "is not recorded",
};

export interface BasisLine {
  /** Which part of the finding this line explains. */
  part: "alignment" | "text" | "model";
  /** True only for facts taken from the official alignment table. */
  official: boolean;
  text: string;
  /** Asks the reader to check by hand. */
  checkManually?: boolean;
}

/**
 * Splits a finding into its parts, so an official-table fact is never mixed up with an automated
 * text search. Example: "Add required content" for a revised item rests on (1) the official table
 * saying the item was revised and (2) automated tagging finding no matching text. Only (1) is official.
 */
export function findingBasis(decision: ItemDecision, catalogue: ItemCatalogue): BasisLine[] {
  const lines: BasisLine[] = [];
  const crosswalk = step(decision, "crosswalk");
  if (crosswalk) {
    lines.push({ part: "alignment", official: true, text: alignmentSentence(decision, catalogue) });
  }
  const search = textSearch(decision);
  const automated = search.kind === "model" ? "the model's sentence tagging" : "automated keyword tagging";
  if (search.outcome === "not_found") {
    lines.push({
      part: "text",
      official: false,
      checkManually: !isRemovedItem(decision),
      text: isRemovedItem(decision)
        ? `No text was linked to this old item by ${automated}.`
        : `No matching text was found by ${automated}. Check the document manually before writing new text.`,
    });
  } else if (search.outcome === "incomplete") {
    lines.push({
      part: "text",
      official: false,
      checkManually: true,
      text: `Tagging did not cover every sentence, so missing text is not confirmed. Check the document manually.`,
    });
  } else if (search.outcome === "found") {
    lines.push({
      part: "text",
      official: false,
      text: `${search.count} ${search.count === 1 ? "sentence was" : "sentences were"} linked to this item by ${automated}.`,
    });
  }
  const check = modelCheck(decision);
  if (check.status !== "unknown" && check.status !== "not_run") {
    lines.push({ part: "model", official: false, text: `The model check ${MODEL_CHECK_PLAIN[check.status]}.${check.note ? ` ${check.note}` : ""}` });
  }
  return lines;
}

function alignmentSentence(decision: ItemDecision, catalogue: ItemCatalogue): string {
  const legacy = legacyItems(decision);
  const parts = (decision.change_type ?? "").split("+").filter(Boolean);
  const target = decision.target_item;
  const ref = (id: string) => {
    const parsed = parseItemId(id);
    const name = itemName(id, catalogue);
    return `${parsed ? `${parsed.year} item ${parsed.number}` : id}${name ? ` (${name})` : ""}`;
  };
  const from = legacy.map(ref).join(" and ");
  if (!target) return `The official alignment table lists ${from || "this item"} as removed.`;
  const to = ref(target);
  if (parts.includes("ADDED") && !legacy.length) return `The official alignment table lists ${to} as a new item.`;
  const verb = parts.includes("MERGED_INTO")
    ? "merged into"
    : parts.includes("SPLIT_INTO")
      ? "split, with part going to"
      : parts.includes("REVISED")
        ? "revised as"
        : parts.includes("RENUMBERED")
          ? "renumbered as"
          : parts.includes("UNCHANGED")
            ? "unchanged as"
            : "mapped to";
  return `The official alignment table lists ${from || "the old item"} as ${verb} ${to}.`;
}

// ------------------------------------------------------------------------------------------------
// Confidence: one figure, explained
// ------------------------------------------------------------------------------------------------

export const CONFIDENCE_EXPLANATION =
  "A heuristic score, not a probability. It starts from the rule's fixed confidence and is multiplied by the average tagging confidence of the linked sentences and, where the model check decided the item, by the model's own confidence.";

/**
 * What shaped the confidence figure, read from the record (pipeline: rule base × mean tag confidence of the
 * linked sentences, when there are any × the model check's confidence, when a model-reading rule won).
 * No judgement words: "high" or "low" would be ours, not the data's.
 */
export function confidenceBasis(decision: ItemDecision): string {
  const tagged = textSearch(decision).count > 0;
  const winner = /winner\s+([\w.:-]+)/.exec(step(decision, "synthesis")?.detail ?? "")?.[1] ?? decision.rule_ids[0] ?? "";
  const modelWeighed =
    modelCheck(decision).confidence !== null && (decision.basis === "semantic_signal" || /^RG-(SEM|MO)-/.test(winner));
  if (tagged && modelWeighed) return "weighted by tagging and the model check";
  if (tagged) return "weighted by the tagging confidence of the linked text";
  if (modelWeighed) return "weighted by the model check";
  return "rule's base confidence; no text to weigh";
}

/** "75% (rule's base confidence; no text to weigh)" */
export function confidenceLabel(decision: ItemDecision): string {
  return `${Math.round(decision.confidence * 100)}% (${confidenceBasis(decision)})`;
}

/** What an empty `uncertainty` means, since "None recorded" reads as "certain". */
export function uncertaintyLines(decision: ItemDecision): string[] {
  const lines: string[] = [];
  if (decision.abstained && decision.abstain_reason) lines.push(`The analysis did not complete its inspection: ${decision.abstain_reason}.`);
  const recorded = decision.uncertainty ? decision.uncertainty.split(/;\s*/).filter(Boolean) : [];
  lines.push(...recorded);
  return lines;
}

export const NO_UNCERTAINTY_NOTE =
  "The pipeline recorded no specific open question for this item. That is not a guarantee: the decision still rests on automated steps listed above.";

// ------------------------------------------------------------------------------------------------
// Repairs as plain instructions
// ------------------------------------------------------------------------------------------------

/** The next step, as an instruction built from the item name and requirement. Codes stay in technical details. */
export function plainRepair(decision: ItemDecision, catalogue: ItemCatalogue): string {
  const action = decision.repair?.action_code ?? "";
  const target = decision.target_item;
  const name = target ? itemName(target, catalogue) : null;
  const requirement = target ? itemRequirement(target, catalogue) : null;
  const label = target ? `item ${itemNumber(target)}${name ? ` (${name})` : ""}` : "";
  const req = requirement ? ` The checklist asks for: “${requirement.replace(/\.$/, "")}.”` : "";
  switch (action) {
    case "AUTHOR_NEW_ITEM":
      return `Write new text for ${label}.${req}`;
    case "AUTHOR_MISSING_CONTENT":
      return `Write text for ${label}. Automated search found no matching text in the document; check it first.${req}`;
    default:
      return humanizeItemRefs(decision.repair?.description ?? "", catalogue);
  }
}

// ------------------------------------------------------------------------------------------------
// Conflicting official sources, side by side
// ------------------------------------------------------------------------------------------------

export interface ConflictSide {
  edgeId: string;
  /** Short source name, e.g. "Comparison table (S2 Appendix)". */
  source: string;
  locator: string;
  quote: string | null;
  /** "2013 item 29 → 2025 item 6 (Data sharing), merged" */
  mapping: string;
  mode: string | null;
}

/** For a decision that official sources disagree about: what each conflicting source says. */
export function conflictSides(decision: ItemDecision, pair: Pick<PairDetail, "crosswalk"> | null | undefined, catalogue: ItemCatalogue): ConflictSide[] {
  if (!pair?.crosswalk?.length) return [];
  const own = new Set(decision.crosswalk_edge_ids ?? []);
  const groups = new Set(pair.crosswalk.filter((edge) => own.has(edge.id) && edge.conflict_group).map((edge) => edge.conflict_group));
  if (!groups.size) return [];
  return pair.crosswalk
    .filter((edge) => edge.conflict_group && groups.has(edge.conflict_group))
    .map((edge) => sideOf(edge, catalogue));
}

function sideOf(edge: CrosswalkEdge, catalogue: ItemCatalogue): ConflictSide {
  const ref = (id: string | null) => {
    if (!id) return "none";
    const parsed = parseItemId(id);
    const name = itemName(id, catalogue);
    return `${parsed ? `${parsed.year} item ${parsed.number}` : id}${name ? ` (${name})` : ""}`;
  };
  const change = (edge.change_type ?? "").toLowerCase().replace("_into", "").replace(/_/g, " ");
  const locator = edge.evidence?.locator ?? "";
  return {
    edgeId: edge.id,
    source: sourceName(locator),
    locator,
    quote: edge.evidence?.quote ?? null,
    mapping: `${ref(edge.old_item)} → ${ref(edge.new_item)}${change ? `, ${change}` : ""}`,
    mode: edge.effective_mode ?? edge.enforcement_mode ?? null,
  };
}

function sourceName(locator: string): string {
  if (/^S\d Appendix/i.test(locator)) return `Comparison table (${locator.split(" ").slice(0, 2).join(" ")})`;
  if (/^Box \d/i.test(locator)) return `Summary of main changes (${/^Box \d+/i.exec(locator)?.[0] ?? "Box"})`;
  if (/^Table \d/i.test(locator)) return `Checklist (${/^Table \d+/i.exec(locator)?.[0] ?? "Table"})`;
  return locator.split(",")[0] ?? locator;
}

// ------------------------------------------------------------------------------------------------
// Run warnings
// ------------------------------------------------------------------------------------------------

/** A run warning in plain words; unknown warnings keep their text, with sentence ids made readable. */
export function plainWarning(warning: string): string {
  const batches = /^(\d+) of (\d+) tagging batches failed or abstained/.exec(warning);
  if (batches) {
    return `The model could not tag ${batches[1]} of ${batches[2]} batches of sentences, so some matching text may have been missed.`;
  }
  const readable = warning.replace(/\bs0*(\d+)\b/g, "sentence $1");
  const stale = /^stale references in sentences not linked to any item decision: (.+)$/.exec(readable);
  if (stale) return `Outdated version references (for example an old checklist name) in ${stale[1]}, which no item decision cites.`;
  return readable;
}

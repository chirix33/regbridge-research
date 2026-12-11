/**
 * Human-readable names for the version graph's kinds, link types and governance fields.
 *
 * Governance wording follows AGENTS.md §5 (review statuses, enforcement modes, verification bases).
 * Colours are hex constants because React Flow builds SVG marker ids from them; every colour is
 * paired with a text label in the legend, the panel and the list view.
 */
import { CHANGE_LABELS } from "../../presentation";

export const CHANGE_ORDER = [
  "UNCHANGED",
  "RENUMBERED",
  "REVISED",
  "MERGED_INTO",
  "SPLIT_INTO",
  "REMOVED",
  "ADDED",
] as const;

export const MODEL_LINKS = ["TAGGED_AS", "SUPPORTS", "MATCHES_PATTERN"] as const;

/** Stroke colours, each at least 3:1 against the surface (#FFFCF8) and the page (#F3E8DF). */
export const LINK_COLORS: Record<string, string> = {
  UNCHANGED: "#766358",
  RENUMBERED: "#2B6378",
  REVISED: "#A65A14",
  MERGED_INTO: "#7A3B78",
  SPLIT_INTO: "#4F4597",
  REMOVED: "#B23F34",
  ADDED: "#2A7559",
  TAGGED_AS: "#857064",
  SUPPORTS: "#603B3D",
  MATCHES_PATTERN: "#A65A14",
  OTHER: "#766358",
};

export function linkColor(kind: string): string {
  return LINK_COLORS[kind] ?? LINK_COLORS.OTHER ?? "#766358";
}

export const LINK_LABELS: Record<string, string> = {
  ...CHANGE_LABELS,
  TAGGED_AS: "Linked to old item",
  SUPPORTS: "Supports new item",
  MATCHES_PATTERN: "Outdated wording",
  FROM_SOURCE: "From source",
  OTHER: "Other link",
};

export const LINK_HELP: Record<string, string> = {
  UNCHANGED: "The official alignment table maps the old item to the new item without change.",
  RENUMBERED: "The official alignment table keeps the requirement but gives it a new number or place.",
  REVISED: "The official alignment table says the new item rewords or extends the old one.",
  MERGED_INTO: "The official alignment table merges several old items into this new item.",
  SPLIT_INTO: "The official alignment table splits the old item across several new items.",
  REMOVED: "The official alignment table lists the old item as having no counterpart in the new version.",
  ADDED: "The official alignment table lists the new item as having no counterpart in the old version.",
  TAGGED_AS: "Automated tagging linked this sentence to the old item. A suggestion only: it never decides an item on its own.",
  SUPPORTS: "The model check judged that this sentence covers the new item. A suggestion only: it never decides an item on its own.",
  MATCHES_PATTERN: "The sentence uses wording that is out of date in the new version, for example a checklist name without its year.",
};

export function linkLabel(kind: string): string {
  return LINK_LABELS[kind] ?? humanise(kind);
}

export const REVIEW_STATUS_TEXT: Record<string, { label: string; help: string }> = {
  candidate: {
    label: "Proposed",
    help: "Not yet reviewed by a person. It cannot decide an item on its own.",
  },
  source_verified: {
    label: "Checked against the official source",
    help: "A person checked it against the official publication: wording, location, version and scope.",
  },
  author_adjudicated_for_demo: {
    label: "Accepted by the research team",
    help: "The research team accepted this reading for the benchmark. An internal check, not an outside endorsement.",
  },
  rejected: {
    label: "Rejected",
    help: "Unsupported, incorrect, duplicated, contradicted or out of scope.",
  },
};

/** Plain names for enforcement modes (same wording as the Decisions tab, plain.ts BASIS_PLAIN). */
export const MODE_TEXT: Record<string, { label: string; help: string }> = {
  hard: {
    label: "Official alignment",
    help: "Taken from the official alignment table between the two checklist versions. Can decide an item on its own.",
  },
  advisory: {
    label: "Team interpretation",
    help: "The research team's reading of the official sources. Can send an item to review but cannot block reuse alone.",
  },
  semantic_signal: {
    label: "Model reading",
    help: "A language model's reading of the text. Can send an item to review but never overrides the official alignment.",
  },
  disabled: { label: "Not used", help: "Kept for audit; not used in decisions." },
};

export const BASIS_TEXT: Record<string, string> = {
  direct_standard_encoding: "Copied directly from the official alignment table",
  mechanical_derivation: "Derived mechanically from the official text",
  author_interpretation: "The research team's interpretation",
  semantic_inference: "A language model's reading",
};

export const FIELD_LABELS: Record<string, string> = {
  item_id: "Item id",
  number: "Item number",
  section: "Section",
  version: "Version",
  source_id: "Source id",
  locator: "Locator",
  quote: "Official quote",
  effective_mode: "Used as (effective_mode)",
  enforcement_mode: "Enforcement mode (enforcement_mode)",
  declared_mode: "Declared as (declared_mode)",
  review_status: "Review status",
  pending_adjudication: "Waiting for team review",
  verification_basis: "Basis",
  listed_in_change_summary: "Listed in the official change summary",
  conflict_group: "Conflict group",
  confidence: "Tagging confidence",
  match: "Matched text",
  verdict: "Model check verdict",
  edge_id: "Mapping id",
  pattern_id: "Pattern id",
  sid: "Sentence id",
  origin: "Origin",
  change_type: "Change type",
  license: "Licence",
  repair: "Suggested repair",
};

export function fieldLabel(key: string): string {
  return FIELD_LABELS[key] ?? humanise(key);
}

/** One recorded value in plain language. Booleans read Yes/No; missing values read "Not recorded". */
export function formatValue(key: string, value: unknown): string {
  if (value === null || value === undefined || value === "") return "Not recorded";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") {
    if (key === "confidence") return `${Math.round(value * 100)}%`;
    return String(value);
  }
  if (typeof value === "string") {
    if (key === "review_status") return REVIEW_STATUS_TEXT[value]?.label ?? humanise(value);
    if (key.endsWith("_mode")) return MODE_TEXT[value]?.label ?? humanise(value);
    if (key === "verification_basis") return BASIS_TEXT[value] ?? humanise(value);
    if (key === "change_type") return linkLabel(value);
    if (key === "verdict" || key === "origin") return humanise(value);
    return value;
  }
  if (Array.isArray(value)) return value.map((entry) => formatValue(key, entry)).join(", ") || "None";
  return JSON.stringify(value);
}

export function humanise(value: string): string {
  const text = value.replace(/[_-]+/g, " ").trim().toLowerCase();
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : value;
}

/** "PRISMA-2009" → "PRISMA 2009". */
export function prettyVersion(version: string | null | undefined): string {
  return version ? version.replace(/-/g, " ") : "";
}

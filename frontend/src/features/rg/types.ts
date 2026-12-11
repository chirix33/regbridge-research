/**
 * TypeScript mirror of the reporting-guideline (RG) pipeline contract.
 *
 * Binding source: docs/pivot/06-interface-contracts.md §3 and backend/app/rg/schemas.py (W3).
 * Contract fields are required here; fields W3 marks as additive are optional so the UI keeps
 * working against older or minimal payloads (for example precomputed baseline results).
 */

export const PAIR_IDS = ["spirit-2013-2025", "consort-2010-2025", "prisma-2009-2020"] as const;

export const DECISIONS = [
  "REUSE_AS_IS",
  "REUSE_WITH_NEW_CONTEXT",
  "REUSE_AFTER_METADATA_REPAIR",
  "BREAK_LINEAGE_AND_REAUTHOR",
  "ADD_REQUIRED_CONTENT",
  "DO_NOT_REUSE",
  "HUMAN_EXPERT_REVIEW",
] as const;
export type Decision = (typeof DECISIONS)[number];

export const SEVERITIES = ["informational", "low", "medium", "high", "blocking", "unresolved"] as const;
export type Severity = (typeof SEVERITIES)[number];

export const CHANGE_TYPES = [
  "UNCHANGED",
  "RENUMBERED",
  "REVISED",
  "MERGED_INTO",
  "SPLIT_INTO",
  "REMOVED",
  "ADDED",
] as const;
export type ChangeType = (typeof CHANGE_TYPES)[number];

export type ExecutionStatus = "completed" | "abstained" | "failed" | "not_applicable";
export type EnforcementBasis = "hard" | "advisory" | "semantic_signal" | "disabled" | "default";
export type TraceKind = "deterministic" | "model";

export interface StandardEvidence {
  source_id: string;
  locator: string;
  quote?: string | null;
}

export interface Repair {
  action_code: string;
  description: string;
}

export interface TraceStep {
  step: string;
  kind: TraceKind;
  detail: string;
  data?: Record<string, unknown>;
}

export interface ItemDecision {
  pair_id: string;
  doc_id: string;
  target_item: string | null;
  legacy_item: string | null;
  change_type: string | null;
  decision: Decision;
  severity: Severity;
  evidence_sids: string[];
  standard_evidence: StandardEvidence[];
  rule_ids: string[];
  rationale: string;
  repair: Repair;
  confidence: number;
  abstained: boolean;
  abstain_reason: string | null;
  human_review_required: boolean;
  trace: TraceStep[];
  crosswalk_edge_ids?: string[];
  basis?: EnforcementBasis;
  uncertainty?: string | null;
}

export interface TagAssignment {
  sid: string;
  old_item: string;
  confidence: number;
}

export interface GraphNodeView {
  id: string;
  kind: string;
  label: string;
  data?: Record<string, unknown>;
}

export interface GraphEdgeView {
  id: string;
  source: string;
  target: string;
  kind: string;
  data?: Record<string, unknown>;
}

export interface GraphView {
  nodes: GraphNodeView[];
  edges: GraphEdgeView[];
}

export interface Usage {
  requests: number;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
}

export interface AnalysisResult {
  analysis_id: string;
  system_id: string;
  doc_id: string;
  pair_id: string;
  decisions: ItemDecision[];
  tagging: TagAssignment[];
  graph: GraphView;
  usage: Usage;
  config_digest: string;
  execution_status: ExecutionStatus;
  created_at?: string | null;
  model_mode?: "fixture" | "live" | "none";
  model_name?: string | null;
  governance_notes?: string[];
  warnings?: string[];
  /** Model profile settings, no secrets; `profile` is the model id of a live run (e.g. "gpt-oss-120b"). */
  model_settings?: Record<string, unknown>;
  /** The parsed document, returned only for pasted and uploaded text (corpus documents come from GET /documents/{id}). */
  document?: RGDocument | null;
}

export interface RGSentence {
  sid: string;
  section?: string | null;
  text: string;
  /** True for a section heading (e.g. "Methods/design"); headings stay in the data but carry less weight in the UI. */
  is_header?: boolean;
  section_path?: string[] | null;
}

export interface RGDocumentSource {
  dataset?: string | null;
  pmcid?: string | null;
  license?: string | null;
  [key: string]: unknown;
}

export interface RGDocument {
  doc_id: string;
  pair_id: string;
  doc_type: string;
  title?: string | null;
  source: RGDocumentSource;
  sentences: RGSentence[];
}

/** Summary row from `GET /documents?pair_id=`. Not fixed by the contract; the UI reads it tolerantly. */
export interface RGDocumentSummary {
  doc_id: string;
  pair_id: string;
  doc_type: string;
  title?: string | null;
  source?: RGDocumentSource;
  showcase?: boolean;
  split?: string | null;
  n_sentences?: number;
}

export interface GuidelineItem {
  id: string;
  number: string;
  section?: string | null;
  /** Short item name from the checklist (e.g. "Eligibility criteria"). */
  topic?: string | null;
  text: string;
}

export interface CrosswalkEdge {
  id: string;
  old_item: string | null;
  new_item: string | null;
  change_type: ChangeType;
  evidence?: StandardEvidence;
  verification_basis?: string;
  enforcement_mode?: string;
  review_status?: string;
  note?: string;
  /** Edges that official sources place differently share a conflict group. */
  conflict_group?: string | null;
  effective_mode?: string;
  effective_note?: string | null;
}

/** `GET /pairs` row. */
export interface PairSummary {
  pair_id: string;
  label?: string;
  old_version?: string;
  new_version?: string;
  doc_type?: string | null;
  /** W3 returns a list of source licences. */
  license?: string | string[];
  /** False when the standards data for the pair failed to load. */
  available?: boolean;
  error?: string;
}

/** `GET /pairs/{pair_id}`. */
export interface PairDetail extends PairSummary {
  items_old: GuidelineItem[];
  items_new: GuidelineItem[];
  crosswalk: CrosswalkEdge[];
}

/** One system's precomputed result, as normalised from `GET /comparison/{doc_id}`. */
export interface SystemResult {
  system_id: string;
  label: string;
  run_id?: string | null;
  /** True only for frozen, declared runs that may be reported. Fixture runs are false. */
  reportable?: boolean;
  model_mode?: string | null;
  /** Model profile of the run (e.g. "gpt-oss-120b", "beam"), when the run manifest records one. */
  model_profile?: string | null;
  result: AnalysisResult;
}

export interface ComparisonResponse {
  doc_id: string;
  pair_id?: string;
  systems: SystemResult[];
  /** Open-weight model profiles with stored runs for this document, default first. */
  models?: string[];
  /** The model the systems were chosen for, when any run used one. */
  model?: string | null;
}

export type AnalyzeInput =
  | { pair_id: string; doc_id: string }
  | { pair_id: string; text: string; doc_type?: string }
  | { pair_id: string; jats_xml: string; doc_type?: string };

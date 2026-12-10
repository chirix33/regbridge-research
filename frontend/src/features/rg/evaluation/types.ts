/** Shapes served by the read-only `GET /api/v2/rg/evaluation[/{profile}]` routes (backend/app/rg_results). */

export interface Cell {
  /** Exact text of the frozen CSV cell. Always displayed as is. */
  text: string;
  /** Parsed number for sorting; null for "—" or "N/A". */
  value: number | null;
  ci?: [number, number];
  n?: number;
  d?: number;
  bound?: "<" | ">";
}

export interface PairedDetail {
  documents: number | null;
  rows: number | null;
  resamples: number | null;
}

export interface TableRow {
  system: string;
  system_id: string | null;
  cells: Record<string, Cell>;
  detail?: PairedDetail;
}

export interface ResultTable {
  name: string;
  caption: string | null;
  key_column: string;
  columns: string[];
  rows: TableRow[];
}

export interface Confusion {
  system: string;
  system_id: string;
  predicted: string[];
  gold: string[];
  matrix: number[][];
}

export interface ScoredTier {
  tier: "P" | "H";
  status: "scored";
  main: ResultTable | null;
  ablations: ResultTable | null;
  itemwise_subset: ResultTable | null;
  paired: ResultTable | null;
  change_types: ResultTable | null;
  confusion: Record<string, Confusion>;
}

export interface PendingTier {
  tier: "P" | "H" | "M";
  status: "pending";
}

export interface TierM {
  tier: "M";
  status: "scored";
  mechanical: ResultTable;
}

export interface UnsafeMiss {
  tier: string;
  doc_id: string;
  pair_id: string;
  target_item: string;
  legacy_item: string | null;
  change_type: string | null;
  gold: string;
  pred: string;
  confidence: number | null;
}

export interface RunSummary {
  run_id: string;
  system: string;
  system_id: string;
  role: "tier_p" | "tier_m";
  model_profile: string | null;
  documents: number;
  subset: { declared: string | null; definition: string | null; size: number | null };
  reportable: boolean | null;
  config_digest: string | null;
  gold_digest: string | null;
  usage: { documents?: number; requests?: number; cost_usd?: number } | null;
  invalid_output: { requested_rows?: number; pipeline_failed_items?: number; pipeline_failed_model_calls?: number } | null;
  failed_call_kinds?: Record<string, number> | null;
  unsafe_misses?: UnsafeMiss[] | null;
}

export interface FreezeRecord {
  frozen_at: string;
  note?: string;
  components: Record<string, string>;
}

export interface LayoutChange {
  date: string;
  change: string;
  file: string;
}

export interface ProfileIndex {
  profile: string;
  label: string;
  open_weight: boolean;
  tiers_scored: string[];
  has_tier_m: boolean;
  has_ablations: boolean;
}

export interface EvaluationIndex {
  schema: string;
  read_only: true;
  profiles: ProfileIndex[];
  freeze: FreezeRecord | null;
  layout_change: LayoutChange | null;
}

export interface EvaluationBundle {
  schema: string;
  read_only: true;
  profile: string;
  label: string;
  open_weight: boolean;
  tables_dir: string;
  tiers: { P: ScoredTier | PendingTier; H: ScoredTier | PendingTier; M: TierM | PendingTier };
  format_compliance: ResultTable | null;
  tagging: ResultTable | null;
  runs: RunSummary[];
  freeze: FreezeRecord | null;
  layout_change: LayoutChange | null;
}

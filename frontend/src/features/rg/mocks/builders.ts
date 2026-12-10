/**
 * Small helpers that keep the typed mock fixtures readable. Mock data only: nothing here is used
 * when the W3 API is reachable, and every mock payload is labelled as mock in the UI.
 */
import type {
  AnalysisResult,
  ChangeType,
  Decision,
  GraphEdgeView,
  GraphNodeView,
  ItemDecision,
  Severity,
  StandardEvidence,
  TraceStep,
} from "../types";

export interface MockDecisionSpec {
  target: string | null;
  legacy: string | null;
  change: ChangeType | null;
  decision: Decision;
  severity: Severity;
  sids?: string[];
  rules?: string[];
  rationale: string;
  repair: [string, string];
  confidence: number;
  abstain?: string;
  review?: boolean;
  edge?: string;
  basis?: ItemDecision["basis"];
  uncertainty?: string;
  evidence?: StandardEvidence[];
  trace?: TraceStep[];
}

export function buildDecision(pairId: string, docId: string, spec: MockDecisionSpec): ItemDecision {
  const abstained = Boolean(spec.abstain);
  return {
    pair_id: pairId,
    doc_id: docId,
    target_item: spec.target,
    legacy_item: spec.legacy,
    change_type: spec.change,
    decision: spec.decision,
    severity: spec.severity,
    evidence_sids: spec.sids ?? [],
    standard_evidence: spec.evidence ?? [],
    rule_ids: spec.rules ?? [],
    rationale: spec.rationale,
    repair: { action_code: spec.repair[0], description: spec.repair[1] },
    confidence: spec.confidence,
    abstained,
    abstain_reason: spec.abstain ?? null,
    human_review_required: spec.review ?? (spec.decision === "HUMAN_EXPERT_REVIEW" || abstained),
    trace: spec.trace ?? defaultTrace(spec),
    crosswalk_edge_ids: spec.edge ? [spec.edge] : [],
    basis: spec.basis ?? "hard",
    uncertainty: spec.uncertainty ?? null,
  };
}

function defaultTrace(spec: MockDecisionSpec): TraceStep[] {
  const steps: TraceStep[] = [
    {
      step: "tag",
      kind: "model",
      detail: spec.sids?.length
        ? `Tagged ${spec.sids.join(", ")} as ${spec.legacy ?? "no legacy item"}`
        : "No sentence tagged for this item",
    },
    {
      step: "project",
      kind: "deterministic",
      detail: `${spec.legacy ?? "∅"} -[${spec.change ?? "none"}]-> ${spec.target ?? "∅"}${spec.edge ? ` via ${spec.edge}` : ""}`,
    },
  ];
  for (const rule of spec.rules ?? []) {
    steps.push({ step: "rule", kind: "deterministic", detail: `Rule ${rule} fired` });
  }
  if (spec.change === "REVISED" || spec.change === "ADDED") {
    steps.push({
      step: "semantic",
      kind: "model",
      detail: spec.abstain ? "Semantic check abstained" : "Semantic check against the new item wording",
    });
  }
  steps.push({ step: "synthesise", kind: "deterministic", detail: `Precedence policy chose ${spec.decision}` });
  return steps;
}

export function buildGraph(decisions: ItemDecision[]): { nodes: GraphNodeView[]; edges: GraphEdgeView[] } {
  const nodes = new Map<string, GraphNodeView>();
  const edges: GraphEdgeView[] = [];
  for (const decision of decisions) {
    if (decision.legacy_item) {
      nodes.set(decision.legacy_item, { id: decision.legacy_item, kind: "item_old", label: decision.legacy_item });
    }
    if (decision.target_item) {
      nodes.set(decision.target_item, { id: decision.target_item, kind: "item_new", label: decision.target_item });
    }
    const edgeId = decision.crosswalk_edge_ids?.[0];
    if (edgeId && decision.change_type) {
      edges.push({
        id: edgeId,
        source: decision.legacy_item ?? `ADDED:${decision.target_item ?? ""}`,
        target: decision.target_item ?? `REMOVED:${decision.legacy_item ?? ""}`,
        kind: decision.change_type,
      });
    }
  }
  return { nodes: [...nodes.values()], edges };
}

export function buildResult(
  systemId: string,
  pairId: string,
  docId: string,
  decisions: ItemDecision[],
  overrides: Partial<AnalysisResult> = {},
): AnalysisResult {
  return {
    analysis_id: `mock-${systemId}-${docId}`,
    system_id: systemId,
    doc_id: docId,
    pair_id: pairId,
    decisions,
    tagging: decisions.flatMap((decision) =>
      decision.legacy_item
        ? decision.evidence_sids.map((sid) => ({ sid, old_item: decision.legacy_item ?? "", confidence: 0.8 }))
        : [],
    ),
    graph: buildGraph(decisions),
    usage: { requests: 0, input_tokens: 0, output_tokens: 0, latency_ms: 0 },
    config_digest: "mock",
    execution_status: "completed",
    created_at: "2026-12-06T00:00:00Z",
    model_mode: "fixture",
    model_name: null,
    governance_notes: ["Mock fixture for UI development. Not a model output and not a benchmark result."],
    warnings: [],
    ...overrides,
  };
}

/** Copy a result's decisions and override some, to mimic another system's answers. */
export function variant(
  base: AnalysisResult,
  systemId: string,
  overrides: Record<string, Partial<ItemDecision>>,
): AnalysisResult {
  const decisions = base.decisions.map((decision) => {
    const key = decision.target_item ?? decision.legacy_item ?? "";
    const patch = overrides[key];
    const copy: ItemDecision = {
      ...decision,
      rule_ids: [],
      trace: [{ step: "baseline", kind: "model", detail: `${systemId} prediction (mock)` }],
      basis: "semantic_signal",
    };
    return patch ? { ...copy, ...patch } : copy;
  });
  return { ...base, analysis_id: `mock-${systemId}-${base.doc_id}`, system_id: systemId, decisions, graph: { nodes: [], edges: [] } };
}

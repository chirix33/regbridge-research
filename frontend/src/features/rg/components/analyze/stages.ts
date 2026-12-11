/**
 * The RegBridge pipeline as the Analyze view shows it. Stage order and names follow
 * backend/app/rg/pipeline.py (`analyze_document`): parse → tag (model) → project onto the version
 * graph and scan stale references → evidence-bounded semantic check (model) → crosswalk rules →
 * synthesis of one decision per item. Every count is read from the finished `AnalysisResult`;
 * a count the result does not carry is left out, never estimated.
 */
import { countDecisions, prettyPair } from "../../presentation";
import type { AnalysisResult } from "../../types";

export type StageId = "parse" | "tag" | "graph" | "semantic" | "rules" | "decide";
export type OrbState = "shaping" | "searching" | "connecting" | "solving" | "weaving" | "composing";

export interface StageFact {
  value: number;
  /** Singular and plural label, e.g. ["sentence tagged", "sentences tagged"]. */
  label: readonly [string, string];
}

export interface Stage {
  id: StageId;
  title: string;
  /** Who owns the step, per AGENTS.md §5: deterministic code or the evidence-bounded model. */
  kind: "deterministic" | "model";
  orb: OrbState;
  /** One plain sentence on what the step does; shown while it runs. */
  doing: string;
  facts: StageFact[];
  /** Extra qualifier for the finished step (abstentions, fixture model, skipped). */
  note?: string;
}

/** Fields the backend adds to `AnalysisResult` that `types.ts` does not mirror; read tolerantly. */
interface ResultExtras {
  model_calls?: { stage?: string; status?: string }[];
  stale_references?: unknown[];
  failed_items?: string[];
  document?: { sentences?: unknown[] } | null;
  trace?: { step?: string; data?: Record<string, unknown> }[];
}

function oldVersion(pairId: string): string {
  // "SPIRIT 2013 → 2025" → "SPIRIT 2013"
  return prettyPair(pairId).split(" → ")[0] ?? pairId;
}

function newVersion(pairId: string): string {
  const pretty = prettyPair(pairId);
  const match = /^(\S+) \d{4} → (\d{4})$/.exec(pretty);
  return match ? `${match[1]} ${match[2]}` : pretty;
}

function fact(value: number | null | undefined, single: string, plural: string): StageFact[] {
  return typeof value === "number" && Number.isFinite(value) ? [{ value, label: [single, plural] }] : [];
}

/** The stage list before any result exists: titles and descriptions only. */
export function pipelineStages(pairId: string, result?: AnalysisResult, sentenceCount?: number): Stage[] {
  const extras = (result ?? {}) as ResultExtras;
  const calls = Array.isArray(extras.model_calls) ? extras.model_calls : null;
  const callsFor = (stage: string) => (calls ? calls.filter((call) => call.stage === stage) : null);
  const tagCalls = callsFor("tagging");
  const semanticCalls = callsFor("semantic");
  const fixture = result?.model_mode === "fixture";
  const noModel = result?.model_mode === "none";

  const sentences =
    sentenceCount ?? (Array.isArray(extras.document?.sentences) ? extras.document.sentences.length : undefined);
  const tagged = result ? new Set(result.tagging.map((tag) => tag.sid)).size : undefined;

  const semanticChecked = result
    ? result.decisions.filter((decision) =>
        decision.trace.some(
          (step) =>
            (step.step === "semantic_check" || step.step === "semantic") &&
            step.kind === "model" &&
            (step.data?.status ?? "run") !== "not_run",
        ),
      ).length
    : undefined;
  const abstained = result ? result.decisions.filter((decision) => decision.abstained).length : undefined;
  const rulesFired = result ? new Set(result.decisions.flatMap((decision) => decision.rule_ids)).size : undefined;
  const hard = result ? result.decisions.filter((decision) => decision.basis === "hard").length : undefined;
  const counts = result ? countDecisions(result) : null;
  const stale = Array.isArray(extras.stale_references) ? extras.stale_references.length : undefined;
  const failed = Array.isArray(extras.failed_items) ? extras.failed_items.length : 0;

  const modelNote = (stageCalls: typeof tagCalls): string | undefined => {
    if (noModel) return "No model in this run";
    const parts: string[] = [];
    if (fixture) parts.push("offline fixture model");
    if (stageCalls) {
      const stageAbstained = stageCalls.filter((call) => call.status === "abstained").length;
      const stageFailed = stageCalls.filter((call) => call.status === "failed").length;
      if (stageAbstained) parts.push(`${stageAbstained} call${stageAbstained === 1 ? "" : "s"} abstained`);
      if (stageFailed) parts.push(`${stageFailed} call${stageFailed === 1 ? "" : "s"} failed`);
    }
    return parts.length ? parts.join(" · ") : undefined;
  };

  return [
    {
      id: "parse",
      title: "Parse and segment the document",
      kind: "deterministic",
      orb: "shaping",
      doing: "Splitting the text into numbered sentences under their section headings.",
      facts: fact(sentences, "sentence", "sentences"),
    },
    {
      id: "tag",
      title: `Tag sentences to ${oldVersion(pairId)} items`,
      kind: "model",
      orb: "searching",
      doing: "The model labels each sentence with the old checklist items it reports, or abstains.",
      facts: [
        ...fact(tagged, "sentence tagged", "sentences tagged"),
        ...fact(tagCalls?.length, "model call", "model calls"),
      ],
      note: result ? modelNote(tagCalls) : undefined,
    },
    {
      id: "graph",
      title: "Build the version graph",
      kind: "deterministic",
      orb: "connecting",
      doing: "Joining sentences, old items and new items through the official alignment table.",
      facts: [
        ...fact(result?.graph.nodes.length, "node", "nodes"),
        ...fact(result?.graph.edges.length, "edge", "edges"),
        ...fact(stale, "stale reference", "stale references"),
      ],
    },
    {
      id: "semantic",
      title: "Check meaning against the new wording",
      kind: "model",
      orb: "solving",
      doing: `For revised and new ${newVersion(pairId)} items, the model compares cited sentences with the new wording.`,
      facts: [
        ...fact(semanticChecked, "item checked", "items checked"),
        ...fact(semanticCalls?.length, "model call", "model calls"),
        ...fact(abstained, "abstention", "abstentions"),
      ],
      note: result ? modelNote(semanticCalls) : undefined,
    },
    {
      id: "rules",
      title: "Apply crosswalk constraints",
      kind: "deterministic",
      orb: "weaving",
      doing: "Declarative rules fire on the graph facts; hard rules cannot be overridden by the model.",
      facts: [...fact(rulesFired, "rule fired", "rules fired"), ...(hard ? fact(hard, "hard finding", "hard findings") : [])],
    },
    {
      id: "decide",
      title: "Decide each item",
      kind: "deterministic",
      orb: "composing",
      doing: "Precedence picks one decision per item, with evidence, repair and uncertainty.",
      facts: [
        ...fact(counts?.total, "decision", "decisions"),
        ...fact(counts?.action, "needs action or review", "need action or review"),
      ],
      note: failed ? `${failed} item${failed === 1 ? "" : "s"} without a decision because a model step failed` : undefined,
    },
  ];
}

export function formatFact(item: StageFact, value: number = item.value): string {
  const rounded = Math.round(value);
  return `${rounded.toLocaleString("en")} ${item.value === 1 ? item.label[0] : item.label[1]}`;
}

/** One sentence a screen reader hears when a stage finishes. */
export function stageAnnouncement(stage: Stage): string {
  const facts = stage.facts.map((item) => formatFact(item)).join(", ");
  return `${stage.title}: done${facts ? `, ${facts}` : ""}.`;
}

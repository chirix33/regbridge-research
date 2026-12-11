/**
 * Client for the reporting-guideline API (`/api/v2/rg`, contract §3) with a typed mock fallback.
 *
 * Data source, chosen at build time with `VITE_RG_DATA`:
 * - `api`: always call the API;
 * - `mock`: always use `./mocks`;
 * - `auto` (default): probe `GET /api/v2/rg/pairs` once; use the API if it answers, otherwise mocks.
 * The UI labels mock data visibly, so a mock fallback can never pass for a real result.
 */
import {
  MOCK_COMPARISONS,
  MOCK_DOCUMENT_SUMMARIES,
  MOCK_DOCUMENTS,
  MOCK_PAIRS,
  MOCK_RESULTS,
  mockPairDetail,
} from "./mocks/data";
import type {
  AnalysisResult,
  AnalyzeInput,
  ComparisonResponse,
  PairDetail,
  PairSummary,
  RGDocument,
  RGDocumentSummary,
  SystemResult,
} from "./types";

export type DataSource = "api" | "mock";

const API_ORIGIN = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const BASE = `${API_ORIGIN}/api/v2/rg`;

let forcedSource: DataSource | null = null;
let sourcePromise: Promise<DataSource> | null = null;

/** Tests and stories can pin the data source. */
export function setRgDataSource(source: DataSource | null): void {
  forcedSource = source;
  sourcePromise = null;
}

export class RgApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "RgApiError";
  }
}

const STATUS_MESSAGES: Record<number, string> = {
  403: "Live analysis is turned off on this deployment. Choose a showcase document to see a precomputed analysis.",
  404: "This document or analysis was not found.",
  413: "This text is too large for the demo. Paste a shorter document.",
  415: "This file type isn't supported. Paste plain text or upload PMC JATS XML.",
  422: "The input could not be validated. Check the guideline pair and the text, then try again.",
  429: "The live-analysis rate limit was reached. Wait a minute, or open a precomputed showcase document.",
  503: "Live analysis is unavailable on this deployment (no model is configured). Precomputed showcase analyses still work.",
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { Accept: "application/json", ...(init?.body ? { "Content-Type": "application/json" } : {}) },
  });
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    const base = STATUS_MESSAGES[response.status] ?? "The analysis service returned an error. Please try again.";
    const detail = typeof payload?.detail === "string" && response.status < 500 ? ` Details: ${payload.detail}` : "";
    throw new RgApiError(base + detail, response.status);
  }
  return (await response.json()) as T;
}

export function resolveDataSource(): Promise<DataSource> {
  if (forcedSource) return Promise.resolve(forcedSource);
  const configured = (import.meta.env.VITE_RG_DATA ?? "auto") as string;
  if (configured === "api" || configured === "mock") return Promise.resolve(configured);
  sourcePromise ??= fetch(`${BASE}/pairs`, { headers: { Accept: "application/json" } })
    .then((response) => (response.ok ? ("api" as const) : ("mock" as const)))
    .catch(() => "mock" as const);
  return sourcePromise;
}

function notFound(what: string): never {
  throw new RgApiError(`${what} was not found in the mock data.`, 404);
}

// ------------------------------------------------------------------------------------------------
// Normalisers: the contract fixes AnalysisResult, but list and comparison envelopes are not fixed.
// ------------------------------------------------------------------------------------------------

function unwrapList<T>(payload: unknown, keys: string[]): T[] {
  if (Array.isArray(payload)) return payload as T[];
  if (payload && typeof payload === "object") {
    for (const key of keys) {
      const value = (payload as Record<string, unknown>)[key];
      if (Array.isArray(value)) return value as T[];
    }
  }
  return [];
}

/** User-facing system names (user preference, 6 Dec 2026): plain names, never the internal "b-" ids. */
const SYSTEM_LABELS: Record<string, string> = {
  regbridge: "RegBridge",
  "b-lc": "Long-Context",
  "b-itemwise": "ItemWise",
  "b-rag": "RAG",
  "b-agent": "Agent",
  "b-rules": "Rules-only",
  "b-graphrag": "GraphRAG",
  "regbridge-no-graph": "RegBridge w/o graph",
  "regbridge-no-rules": "RegBridge w/o rules",
  "regbridge-no-semantic": "RegBridge w/o semantic check",
  "regbridge-no-abstention": "RegBridge w/o abstention",
};

export function systemLabel(systemId: string): string {
  const known = SYSTEM_LABELS[systemId];
  if (known) return known;
  const ablation = /^regbridge[-_]no[-_](.+)$/.exec(systemId);
  if (ablation) return `RegBridge w/o ${(ablation[1] ?? "").replace(/[-_]/g, " ")}`;
  return systemId.replace(/^b-/, "");
}

function isAnalysisResult(value: unknown): value is AnalysisResult {
  return Boolean(value && typeof value === "object" && Array.isArray((value as AnalysisResult).decisions));
}

/** Accepts `{systems:[{system_id,result}]}`, `{systems:{id:result}}`, `{results:[...]}` or `[...]`. */
/**
 * Runs the demo must never show. User decision (7 Dec 2026): GPT-5.5 was removed from the project; only the
 * open-weight models (gpt-oss-120b, Beam and DeepSeek-V4.1-Flash on Ollama Cloud) appear. Matches run ids, model profiles, model
 * names and the OpenAI API host recorded in run manifests.
 */
const EXCLUDED_RUN = /gpt-5|api\.openai\.com/i;

function modelProfile(model: unknown, result: AnalysisResult): string | null {
  if (model && typeof model === "object") {
    const record = model as Record<string, unknown>;
    if (typeof record.profile === "string") return record.profile;
    if (typeof record.model === "string") return record.model;
  }
  if (typeof model === "string") return model;
  return result.model_name ?? null;
}

/** Model profiles the demo may show: the open-weight models, the offline fixture, or no model (rule-only). */
const ALLOWED_PROFILE = /^(gpt-oss|beam|deepseek-v4\.1-flash|fixture|none)/i;

export function isExcludedRun(runId: string | null | undefined, model: unknown, result: AnalysisResult): boolean {
  const haystack = [runId ?? "", JSON.stringify(model ?? ""), result.model_name ?? "", result.analysis_id].join(" ");
  if (EXCLUDED_RUN.test(haystack)) return true;
  const profile = modelProfile(model, result);
  return profile !== null && !ALLOWED_PROFILE.test(profile);
}

/** The model a comparison shows by default: the submission's first open-weight model. */
export const DEFAULT_MODEL = "gpt-oss-120b";

/** Model profiles a reader can switch between (open-weight runs only). */
const SELECTABLE_MODEL = /^(gpt-oss|beam|deepseek-v4\.1-flash)/i;

/** Plain names of the open-weight models, matched on a run's profile ("beam") or model name ("beam:cloud"). */
const MODEL_NAMES: [RegExp, string][] = [
  [/^gpt-oss[-:]?120b/i, "gpt-oss-120b"],
  [/^beam\b/i, "Beam"],
  [/^deepseek-v4\.1-flash\b/i, "DeepSeek-V4.1-Flash"],
];

/** The plain model name for a profile or model id; any other id is returned unchanged. */
export function modelDisplayName(id: string | null | undefined): string | null {
  if (!id) return null;
  return MODEL_NAMES.find(([pattern]) => pattern.test(id))?.[1] ?? id;
}

/**
 * One run per system for the chosen model. The API lists every stored run (reportable first,
 * then by run id, so "beam" sorts before "gpt-oss-120b"); without a choice the comparison
 * would silently mix or swap models. A system with no run for the chosen model falls back to
 * its first run, whose column then names its own model.
 */
export function normaliseComparison(docId: string, payload: unknown, model: string = DEFAULT_MODEL): ComparisonResponse {
  const runs: SystemResult[] = [];
  const push = (
    systemId: string | undefined,
    result: unknown,
    extra: Partial<SystemResult> & { model?: unknown } = {},
  ) => {
    if (!isAnalysisResult(result)) return;
    if (isExcludedRun(extra.run_id, extra.model, result)) return;
    const id = systemId ?? result.system_id;
    const profile = modelProfile(extra.model, result);
    // The API lists reportable runs first; keep the first run per system and model.
    if (runs.some((run) => run.system_id === id && run.model_profile === profile)) return;
    runs.push({
      system_id: id,
      // Known ids always use the agreed plain names; a run's own label is only a fallback.
      label: SYSTEM_LABELS[id] ?? (extra.label && extra.label !== id ? extra.label : systemLabel(id)),
      run_id: extra.run_id ?? null,
      reportable: extra.reportable ?? false,
      model_mode: extra.model_mode ?? result.model_mode ?? null,
      model_profile: profile,
      result,
    });
  };
  const envelope = payload && typeof payload === "object" && !Array.isArray(payload) ? (payload as Record<string, unknown>) : {};
  const raw = Array.isArray(payload) ? payload : (envelope.systems ?? envelope.results ?? []);
  if (Array.isArray(raw)) {
    for (const entry of raw) {
      if (isAnalysisResult(entry)) push(entry.system_id, entry);
      else if (entry && typeof entry === "object") {
        const row = entry as Record<string, unknown>;
        push(row.system_id as string | undefined, row.result ?? row.analysis, {
          label: typeof row.label === "string" ? row.label : undefined,
          run_id: typeof row.run_id === "string" ? row.run_id : null,
          reportable: row.reportable === true,
          model_mode: typeof row.model_mode === "string" ? row.model_mode : null,
          model: row.model ?? row.model_profile,
        });
      }
    }
  } else if (raw && typeof raw === "object") {
    for (const [systemId, result] of Object.entries(raw as Record<string, unknown>)) push(systemId, result);
  }
  const models = [...new Set(runs.map((run) => run.model_profile ?? "").filter((profile) => SELECTABLE_MODEL.test(profile)))].sort(
    (a, b) => Number(b === DEFAULT_MODEL) - Number(a === DEFAULT_MODEL) || a.localeCompare(b),
  );
  const systems: SystemResult[] = [];
  for (const run of runs) {
    if (systems.some((system) => system.system_id === run.system_id)) continue;
    systems.push(runs.find((other) => other.system_id === run.system_id && other.model_profile === model) ?? run);
  }
  // RegBridge first, then baselines alphabetically, then ablations.
  systems.sort((a, b) => rank(a.system_id) - rank(b.system_id) || a.system_id.localeCompare(b.system_id));
  return {
    doc_id: docId,
    pair_id: typeof envelope.pair_id === "string" ? envelope.pair_id : systems[0]?.result.pair_id,
    systems,
    models,
    model: models.includes(model) ? model : (models[0] ?? null),
  };
}

function rank(systemId: string): number {
  if (systemId === "regbridge") return 0;
  if (systemId.startsWith("regbridge")) return 2;
  return 1;
}

// ------------------------------------------------------------------------------------------------
// Public calls
// ------------------------------------------------------------------------------------------------

export async function listPairs(source: DataSource): Promise<PairSummary[]> {
  if (source === "mock") return MOCK_PAIRS;
  return unwrapList<PairSummary>(await request<unknown>("/pairs"), ["pairs", "items"]);
}

export async function getPair(source: DataSource, pairId: string): Promise<PairDetail> {
  if (source === "mock") return mockPairDetail(pairId);
  return request<PairDetail>(`/pairs/${encodeURIComponent(pairId)}`);
}

export async function listDocuments(source: DataSource, pairId: string): Promise<RGDocumentSummary[]> {
  if (source === "mock") return MOCK_DOCUMENT_SUMMARIES.filter((doc) => doc.pair_id === pairId);
  const payload = await request<unknown>(`/documents?pair_id=${encodeURIComponent(pairId)}`);
  return unwrapList<RGDocumentSummary>(payload, ["documents", "items"]);
}

/**
 * Documents of a pair that open a stored RegBridge analysis, so the pick page offers only those.
 * `null` means "no filter": mock data, or an API without the route.
 */
export async function listStoredDocIds(source: DataSource, pairId: string): Promise<string[] | null> {
  if (source === "mock") return null;
  try {
    const payload = await request<{ documents?: { doc_id?: unknown }[] }>(`/stored-analyses?pair_id=${encodeURIComponent(pairId)}`);
    return (payload.documents ?? []).map((doc) => doc.doc_id).filter((id): id is string => typeof id === "string");
  } catch (error) {
    if (error instanceof RgApiError && error.status === 404) return null;
    throw error;
  }
}

export async function getDocument(source: DataSource, docId: string): Promise<RGDocument> {
  if (source === "mock") return MOCK_DOCUMENTS.find((doc) => doc.doc_id === docId) ?? notFound("Document");
  return request<RGDocument>(`/documents/${encodeURIComponent(docId)}`);
}

export async function getComparison(source: DataSource, docId: string, model: string = DEFAULT_MODEL): Promise<ComparisonResponse> {
  if (source === "mock") return MOCK_COMPARISONS[docId] ?? { doc_id: docId, systems: [] };
  try {
    return normaliseComparison(docId, await request<unknown>(`/comparison/${encodeURIComponent(docId)}`), model);
  } catch (error) {
    // 404 means "no stored runs for this document yet": an empty comparison, not an error.
    if (error instanceof RgApiError && error.status === 404) return { doc_id: docId, systems: [] };
    throw error;
  }
}

/**
 * Showcase and benchmark documents: prefer the precomputed RegBridge result (served from results/rg/
 * through the comparison route), so the public demo never needs a live model. Fall back to
 * `POST /analyze {doc_id}`, which the backend may also answer from its precomputed store.
 */
export async function getDocumentAnalysis(
  source: DataSource,
  pairId: string,
  docId: string,
  model: string = DEFAULT_MODEL,
): Promise<{ result: AnalysisResult; precomputed: boolean; run?: SystemResult; models: string[] }> {
  if (source === "mock") {
    const result = MOCK_RESULTS[docId] ?? notFound("Analysis");
    return { result, precomputed: true, models: [] };
  }
  const comparison = await getComparison(source, docId, model);
  const own = comparison.systems.find((system) => system.system_id === "regbridge");
  if (own && own.result.pair_id === pairId) {
    return { result: own.result, precomputed: true, run: own, models: comparison.models ?? [] };
  }
  try {
    return { result: await analyze(source, { pair_id: pairId, doc_id: docId }), precomputed: false, models: [] };
  } catch (error) {
    if (error instanceof RgApiError && error.status === 503) {
      throw new RgApiError(
        "No precomputed RegBridge analysis is stored for this document yet, and this deployment does not run models. Choose a showcase document.",
        503,
      );
    }
    throw error;
  }
}

export async function analyze(source: DataSource, input: AnalyzeInput): Promise<AnalysisResult> {
  if (source === "mock") {
    if ("doc_id" in input) return MOCK_RESULTS[input.doc_id] ?? notFound("Analysis");
    throw new RgApiError(
      "Live analysis of pasted or uploaded text needs the RegBridge API, which is not connected (mock data mode). Choose a showcase document instead.",
      503,
    );
  }
  return request<AnalysisResult>("/analyze", { method: "POST", body: JSON.stringify(input) });
}

export async function getAnalysis(source: DataSource, analysisId: string): Promise<AnalysisResult> {
  if (source === "mock") {
    return Object.values(MOCK_RESULTS).find((result) => result.analysis_id === analysisId) ?? notFound("Analysis");
  }
  return request<AnalysisResult>(`/analyses/${encodeURIComponent(analysisId)}`);
}

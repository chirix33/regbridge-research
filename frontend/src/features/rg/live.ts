/**
 * Live analysis with a chosen model (`/api/v2/rg/live`).
 *
 * - `GET /models`: the selectable models, which are available here, and the run limits;
 * - `POST /analyze`: the core analyze body plus `model`; replies 202 with a job;
 * - `GET /jobs/{id}`: the job, with the full `AnalysisResult` once it is completed;
 * - `POST /jobs/{id}/cancel`: stops a queued or running job.
 *
 * A run takes from under a minute to several minutes, so the page polls the job. The finished
 * result is also stored by the server, so `/analyses/{analysis_id}` serves the results page.
 * Mock data mode has no live runs: the pick page keeps its "needs the API" path.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { RgApiError } from "./api";
import { useDataSource } from "./hooks";
import type { AnalysisResult, AnalyzeInput } from "./types";

const API_ORIGIN = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const LIVE = `${API_ORIGIN}/api/v2/rg/live`;

/** Poll interval for a queued or running job (the API asks for 2–3 s). */
export const LIVE_POLL_MS = 2500;

export interface LiveModel {
  id: string;
  label: string;
  provider: string;
  provider_model: string;
  licence: string;
  /** False when live runs are off or this model has no key on the deployment. */
  available: boolean;
}

export interface LiveLimits {
  per_hour: number;
  daily_cap: number;
  max_text_chars: number;
  max_jats_chars: number;
  max_queued: number;
}

export interface LiveCatalogue {
  live_enabled: boolean;
  default_model: string;
  models: LiveModel[];
  limits?: Partial<LiveLimits>;
  note?: string;
}

export type LiveJobStatus = "queued" | "running" | "completed" | "failed" | "cancelled";

export interface LiveJob {
  job_id: string;
  status: LiveJobStatus;
  model: string;
  pair_id: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  elapsed_seconds: number;
  queued_seconds: number;
  analysis_id: string | null;
  /** Plain-language message when the job failed. */
  error: string | null;
  /** Present on GET /jobs/{id} once the job is completed. */
  result?: AnalysisResult | null;
}

export type LiveAnalyzeInput = AnalyzeInput & { model: string };

const LIVE_MESSAGES: Record<number, string> = {
  404: "This live run is no longer on the server. Finished runs expire and a restart clears them; run the analysis again.",
  413: "This document is too large for a live run. Use a shorter document.",
  422: "The input could not be checked. Check the guideline pair, the model and the document, then try again.",
  429: "The live-analysis limit was reached. Wait a few minutes, or open a benchmark document, which needs no model.",
  503: "Live analysis is unavailable on this deployment, or the chosen model is not configured. Benchmark documents still open their stored analyses.",
};

async function live<T>(path: string, init?: RequestInit, messages: Record<number, string> = LIVE_MESSAGES): Promise<T> {
  const response = await fetch(`${LIVE}${path}`, {
    ...init,
    headers: { Accept: "application/json", ...(init?.body ? { "Content-Type": "application/json" } : {}) },
  });
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    const base = messages[response.status] ?? "The live-analysis service returned an error. Please try again.";
    const detail = typeof payload?.detail === "string" && response.status < 500 && response.status !== 404 ? ` Details: ${payload.detail}` : "";
    throw new RgApiError(base + detail, response.status);
  }
  return (await response.json()) as T;
}

/** The catalogue, checked at the boundary: anything else means this API has no live routes. */
export async function getLiveModels(): Promise<LiveCatalogue> {
  const payload = await live<unknown>("/models");
  const record = payload && typeof payload === "object" && !Array.isArray(payload) ? (payload as Record<string, unknown>) : null;
  const models = Array.isArray(record?.models) ? record.models : null;
  if (!record || !models || typeof record.live_enabled !== "boolean") {
    throw new RgApiError("This API does not offer live runs with a chosen model.", 0);
  }
  return {
    live_enabled: record.live_enabled,
    default_model: typeof record.default_model === "string" ? record.default_model : "",
    models: models
      .filter((model): model is Record<string, unknown> => Boolean(model) && typeof model === "object")
      .filter((model) => typeof model.id === "string")
      .map((model) => ({
        id: model.id as string,
        label: typeof model.label === "string" ? model.label : (model.id as string),
        provider: typeof model.provider === "string" ? model.provider : "",
        provider_model: typeof model.provider_model === "string" ? model.provider_model : "",
        licence: typeof model.licence === "string" ? model.licence : "",
        available: model.available === true,
      })),
    limits: record.limits && typeof record.limits === "object" ? (record.limits as Partial<LiveLimits>) : undefined,
    note: typeof record.note === "string" ? record.note : undefined,
  };
}

export function startLiveRun(input: LiveAnalyzeInput): Promise<LiveJob> {
  return live<LiveJob>("/analyze", { method: "POST", body: JSON.stringify(input) });
}

export function getLiveJob(jobId: string): Promise<LiveJob> {
  return live<LiveJob>(`/jobs/${encodeURIComponent(jobId)}`);
}

export function cancelLiveJob(jobId: string): Promise<LiveJob> {
  return live<LiveJob>(`/jobs/${encodeURIComponent(jobId)}/cancel`, { method: "POST" });
}

/** A job that will not change any more. */
export function isFinished(status: LiveJobStatus | undefined): boolean {
  return status === "completed" || status === "failed" || status === "cancelled";
}

/** The model a run starts with: the user's pick if it can run, else the default, else the first that can. */
export function effectiveModel(catalogue: LiveCatalogue | undefined, picked: string | null): string | null {
  if (!catalogue?.live_enabled) return null;
  const runnable = catalogue.models.filter((model) => model.available);
  const pick = (id: string | null) => (id ? runnable.find((model) => model.id === id) : undefined);
  return (pick(picked) ?? pick(catalogue.default_model) ?? runnable[0])?.id ?? null;
}

/** Plain label of a model id ("beam" → "Beam"); the id itself when the catalogue does not list it. */
export function modelLabel(catalogue: LiveCatalogue | undefined, modelId: string | null | undefined): string | null {
  if (!modelId) return null;
  return catalogue?.models.find((model) => model.id === modelId)?.label ?? modelId;
}

/** The model profile a result records (`model_settings.profile`, e.g. "gpt-oss-120b"). */
export function resultModelId(result: AnalysisResult | undefined): string | null {
  const profile = result?.model_settings?.profile;
  return typeof profile === "string" && profile ? profile : null;
}

/** Query options for the catalogue, shared by the hook and by a run started before it has loaded. */
export const liveModelsQuery = {
  queryKey: ["rg", "live-models"],
  queryFn: getLiveModels,
  staleTime: 60_000,
  retry: false,
} as const;

/** The model catalogue; only asked of the API (mock mode has no live runs). */
export function useLiveModels() {
  const source = useDataSource().data;
  return useQuery({ ...liveModelsQuery, enabled: source === "api" });
}

/**
 * Polls a live job until it completes or fails. A completed result is put into the analysis cache,
 * so the results page (`/analysis/:id`) opens without another request.
 */
export function useLiveJob(jobId: string | null) {
  const queryClient = useQueryClient();
  return useQuery({
    queryKey: ["rg", "live-job", jobId],
    queryFn: async () => {
      const job = await getLiveJob(jobId ?? "");
      if (job.status === "completed" && job.result) {
        queryClient.setQueryData(["rg", "api", "analysis", job.result.analysis_id], job.result);
      }
      return job;
    },
    enabled: Boolean(jobId),
    refetchInterval: (query) => {
      return isFinished(query.state.data?.status) || query.state.error ? false : LIVE_POLL_MS;
    },
    refetchIntervalInBackground: true,
    staleTime: 0,
    // A 404 means the job is gone; other failures may be a passing network error.
    retry: (count, error) => !(error instanceof RgApiError && error.status === 404) && count < 2,
  });
}

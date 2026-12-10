/**
 * Client for the read-only evaluation routes. There is deliberately no mock fallback: benchmark numbers
 * are only ever shown from the frozen result tables, so a missing API renders an "unavailable" state.
 */
import { useQuery } from "@tanstack/react-query";

import { RgApiError } from "../api";
import type { EvaluationBundle, EvaluationIndex } from "./types";

const API_ORIGIN = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const BASE = `${API_ORIGIN}/api/v2/rg/evaluation`;

async function getJson<T>(path: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, { headers: { Accept: "application/json" } });
  } catch {
    throw new RgApiError("The evaluation service could not be reached.", 0);
  }
  if (!response.ok) {
    throw new RgApiError(
      response.status === 404
        ? "These frozen results were not found on this deployment."
        : "The evaluation service returned an error.",
      response.status,
    );
  }
  return (await response.json()) as T;
}

export const getEvaluationIndex = () => getJson<EvaluationIndex>("");
export const getEvaluationBundle = (profile: string) =>
  getJson<EvaluationBundle>(`/${encodeURIComponent(profile)}`);

export const useEvaluationIndex = () =>
  useQuery({ queryKey: ["rg", "evaluation"], queryFn: getEvaluationIndex, staleTime: Infinity });

export const useEvaluationBundle = (profile: string | null) =>
  useQuery({
    queryKey: ["rg", "evaluation", profile],
    queryFn: () => getEvaluationBundle(profile ?? ""),
    enabled: Boolean(profile),
    staleTime: Infinity,
  });

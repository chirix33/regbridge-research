import { useQuery } from "@tanstack/react-query";

import {
  getAnalysis,
  getComparison,
  getDocument,
  getDocumentAnalysis,
  getPair,
  listDocuments,
  listPairs,
  listStoredDocIds,
  resolveDataSource,
  type DataSource,
} from "./api";

export function useDataSource() {
  return useQuery({ queryKey: ["rg", "source"], queryFn: resolveDataSource, staleTime: Infinity });
}

function useWithSource<T>(key: unknown[], fn: (source: DataSource) => Promise<T>, enabled = true) {
  const source = useDataSource().data;
  return useQuery({
    queryKey: ["rg", source, ...key],
    queryFn: () => fn(source as DataSource),
    enabled: Boolean(source) && enabled,
  });
}

export const usePairs = () => useWithSource(["pairs"], listPairs);

/** Items, crosswalk and sources of one guideline pair (`GET /pairs/{pair_id}`); cached for the session. */
export const usePair = (pairId: string | null) =>
  useWithSource(["pair", pairId], (source) => getPair(source, pairId ?? ""), Boolean(pairId));

export const useDocuments = (pairId: string | null) =>
  useWithSource(["documents", pairId], (source) => listDocuments(source, pairId ?? ""), Boolean(pairId));

export const useStoredDocIds = (pairId: string | null) =>
  useWithSource(["stored", pairId], (source) => listStoredDocIds(source, pairId ?? ""), Boolean(pairId));

export const useDocument = (docId: string | null) =>
  useWithSource(["document", docId], (source) => getDocument(source, docId ?? ""), Boolean(docId));

export const useDocumentAnalysis = (pairId: string, docId: string | null, model: string) =>
  useWithSource(["analysis-doc", pairId, docId, model], (source) => getDocumentAnalysis(source, pairId, docId ?? "", model), Boolean(docId));

export const useStoredAnalysis = (analysisId: string | null) =>
  useWithSource(["analysis", analysisId], (source) => getAnalysis(source, analysisId ?? ""), Boolean(analysisId));

export const useComparison = (docId: string | null, model: string, enabled: boolean) =>
  useWithSource(["comparison", docId, model], (source) => getComparison(source, docId ?? "", model), Boolean(docId) && enabled);

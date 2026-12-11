/** Search on the pick page, shown when a pair offers many benchmark documents. */
import type { RGDocumentSummary } from "../../types";

/** Show the search box when a pair offers more documents than this. */
export const DOC_SEARCH_THRESHOLD = 8;

/** True when the document's title or id contains the search text (case-insensitive). */
export function matchesDocQuery(doc: RGDocumentSummary, query: string): boolean {
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  return (doc.title ?? "").toLowerCase().includes(needle) || doc.doc_id.toLowerCase().includes(needle);
}

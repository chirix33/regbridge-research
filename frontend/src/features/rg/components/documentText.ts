/** Text helpers for the Document tab and the Compare table. */
import { prettyPair } from "../presentation";
import type { RGSentence } from "../types";

/** "spirit-2013-2025" → "SPIRIT 2025". */
export function newVersionOf(pairId: string | null | undefined): string | null {
  const match = /^(\S+) \d{4} → (\d{4})$/.exec(prettyPair(pairId ?? ""));
  return match ? `${match[1]} ${match[2]}` : null;
}

/** Cited sentences, not counting section headings (headings stay in the data but carry little evidence). */
export function citedSentenceCounts(sentences: RGSentence[], cited: ReadonlyMap<string, unknown>) {
  let body = 0;
  let citedBody = 0;
  let headings = 0;
  for (const sentence of sentences) {
    if (sentence.is_header) {
      headings += 1;
      continue;
    }
    body += 1;
    if (cited.has(sentence.sid)) citedBody += 1;
  }
  return { body, cited: citedBody, headings };
}

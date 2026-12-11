import { useMemo } from "react";

import { sentenceNumber, splitCitations } from "../../presentation";

interface CiteChipProps {
  sid: string;
  onCite: (sid: string) => void;
}

/** A sentence citation ("sentence 188"). Activating it shows the sentence in the legacy document. */
export function CiteChip({ sid, onCite }: CiteChipProps) {
  const number = sentenceNumber(sid);
  return (
    <button
      type="button"
      className="rgr-cite"
      onClick={() => onCite(sid)}
      aria-label={`Show sentence ${number} in the document`}
    >
      sentence {number}
    </button>
  );
}

interface CitedTextProps {
  text: string;
  /** Sentence ids that may become citation chips (the decision's evidence, or the document's sentences). */
  known: ReadonlySet<string>;
  onCite: (sid: string) => void;
}

/** Prose with its sentence ids turned into citation chips. */
export function CitedText({ text, known, onCite }: CitedTextProps) {
  const parts = useMemo(() => splitCitations(text, known), [text, known]);
  return (
    <>
      {parts.map((part, index) =>
        part.kind === "sid" ? <CiteChip key={`${part.sid}-${index}`} sid={part.sid} onCite={onCite} /> : part.text,
      )}
    </>
  );
}

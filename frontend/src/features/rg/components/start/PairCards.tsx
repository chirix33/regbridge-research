/** Step 1: the guideline change, one radio card per pair. */
import { CheckCircleSolid } from "iconoir-react";

import { prettyPair } from "../../presentation";
import type { PairSummary } from "../../types";

/** The legacy document each pair analyses (from the corpus; AGENTS.md §3). */
const LEGACY_DOC: Record<string, string> = {
  "spirit-2013-2025": "trial protocol",
  "consort-2010-2025": "trial results report",
  "prisma-2009-2020": "systematic review",
};

interface PairCardsProps {
  pairs: PairSummary[];
  value: string;
  onChange: (pairId: string) => void;
  labelledBy: string;
}

export function PairCards({ pairs, value, onChange, labelledBy }: PairCardsProps) {
  return (
    <div className="rgs-pairs" role="radiogroup" aria-labelledby={labelledBy}>
      {pairs.map((pair) => {
        const pretty = prettyPair(pair.pair_id);
        const [name, ...rest] = pretty.split(" ");
        const unavailable = pair.available === false;
        const selected = pair.pair_id === value;
        return (
          <label key={pair.pair_id} className="rgs-pair" data-selected={selected} data-disabled={unavailable}>
            <input
              type="radio"
              name="pair"
              value={pair.pair_id}
              checked={selected}
              disabled={unavailable}
              onChange={() => onChange(pair.pair_id)}
            />
            <span className="rgs-pair-name">{name}</span>{" "}
            <span className="rgs-pair-versions">{rest.join(" ")}</span>{" "}
            <span className="rgs-pair-meta">
              {unavailable
                ? "Standards data unavailable"
                : `Legacy ${LEGACY_DOC[pair.pair_id] ?? pair.doc_type?.replace(/_/g, " ") ?? "document"}`}
            </span>
            <CheckCircleSolid className="rgs-tick" aria-hidden="true" width={22} height={22} />
          </label>
        );
      })}
    </div>
  );
}

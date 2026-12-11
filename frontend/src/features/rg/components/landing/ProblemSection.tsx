import { ArrowRight } from "iconoir-react";
import type { CSSProperties } from "react";

import { CHANGE_WORDS, PAIR_FACTS, type PairFacts } from "./guidelineFacts";

const TALLY_ORDER = ["RENUMBERED", "MERGED_INTO", "SPLIT_INTO", "ADDED", "REMOVED", "REVISED"] as const;
const TALLY_WORDS: Record<(typeof TALLY_ORDER)[number], string> = {
  RENUMBERED: "renumbered",
  MERGED_INTO: "merged",
  SPLIT_INTO: "split",
  ADDED: "added",
  REMOVED: "removed",
  REVISED: "reworded",
};

export function ProblemSection() {
  return (
    <div className="rl-problem">
      <h2 id="rl-problem-title" className="rl-statement">
        <span>The checklist moved on.</span> <span className="rl-statement-soft">Your document did not.</span>
      </h2>
      <p className="rl-lede rl-problem-lede">
        Items were renumbered, merged, split and added, so a document written for the old checklist can look
        complete while missing what the new one asks for.
      </p>
      <ul className="rl-pairs" aria-label="Guideline version pairs">
        {PAIR_FACTS.map((pair, i) => (
          <PairColumn key={pair.pairId} pair={pair} index={i} />
        ))}
      </ul>
    </div>
  );
}

function PairColumn({ pair, index }: { pair: PairFacts; index: number }) {
  const tally = TALLY_ORDER.filter((k) => pair.changes[k]).map((k) => `${pair.changes[k]} ${TALLY_WORDS[k]}`);
  return (
    <li className="rl-pair" style={{ "--i": index } as CSSProperties}>
      <h3 className="rl-pair-name">
        {pair.name} <span className="rl-pair-versions">{pair.oldVersion} → {pair.newVersion}</span>
      </h3>
      <p className="rl-pair-meta">
        {pair.documentKind} · {pair.itemsOld} items became {pair.itemsNew}
      </p>
      <ul className="rl-moves" aria-label={`${pair.name} examples`}>
        {pair.examples.map((ex, j) => (
          <li key={ex.edges[0]} className="rl-move" data-change={ex.change} style={{ "--j": j } as CSSProperties}>
            <span className="rl-move-kind">{CHANGE_WORDS[ex.change]}</span>
            <span className="rl-move-path">
              <span className="rl-move-from">
                {ex.from.length ? ex.from.map((n) => <span key={n} className="rl-num">{n}</span>) : <span className="rl-num rl-num-none">new</span>}
              </span>
              <ArrowRight className="rl-move-arrow" aria-hidden="true" width={16} height={16} />
              <span className="rg-sr-only"> becomes </span>
              <span className="rl-move-to">
                {ex.to.map((n) => (
                  <span key={n} className="rl-num rl-num-new">
                    {n}
                  </span>
                ))}
              </span>
            </span>
            <span className="rl-move-topic">{ex.topic}</span>
          </li>
        ))}
      </ul>
      <p className="rl-pair-tally">
        <span className="rg-sr-only">Alignment-table links: </span>
        {tally.join(" · ")}
      </p>
      <p className="rl-pair-source">{pair.source}</p>
    </li>
  );
}

import { useId, type CSSProperties } from "react";
import { ThinkingOrb } from "thinking-orbs";

import { useInView } from "../../motion";
import { SKETCH_EDGES } from "./guidelineFacts";

const STEPS = [
  {
    title: "A typed version graph",
    body: "Old items, new items and the document's sentences become typed nodes. Every edge between versions comes from an official alignment table, with its locator and review status, never from a model.",
  },
  {
    title: "Executable constraints",
    body: "Renumbering, merges, splits, additions and removals become rules. Only rules backed by the exact official table run as hard constraints; interpretive ones stay advisory and can at most send an item to human review.",
  },
  {
    title: "Evidence-bounded language-model analysis",
    body: "A language model compares the legacy text with each new item. It must cite sentence ids it was given, it may abstain, and it can never override or soften a hard finding.",
  },
];

/* Sketch geometry (viewBox units). Old items on the left, new items on the right. */
const OLD_Y: Record<string, number> = { "4a": 56, "16": 148, "17a": 196, "17b": 244 };
const NEW_Y: Record<string, number> = { "12a": 56, "26": 196, "21c": 304 };
const X_OLD = 96;
const X_NEW = 404;
const NONE_Y = 304;

function edgePath(from: string | null, to: string): string {
  const y1 = from ? (OLD_Y[from] ?? 0) : NONE_Y;
  const y2 = NEW_Y[to] ?? 0;
  const x1 = X_OLD + 34;
  const x2 = X_NEW - 34;
  const mid = (x1 + x2) / 2;
  return `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`;
}

export function HowItWorks() {
  return (
    <div className="rl-how">
      <div className="rl-how-copy">
        <h2 id="rl-how-title" className="rl-h2">
          Three layers, each allowed to decide only what it can support.
        </h2>
        <ol className="rl-steps">
          {STEPS.map((s, i) => (
            <li key={s.title} className="rl-step" style={{ "--i": i } as CSSProperties}>
              <h3 className="rl-step-title">{s.title}</h3>
              <p>{s.body}</p>
            </li>
          ))}
        </ol>
      </div>
      <VersionSketch />
    </div>
  );
}

function VersionSketch() {
  const [ref, inView] = useInView<HTMLElement>({ threshold: 0.35 });
  const captionId = useId();
  return (
    <figure ref={ref} className="rl-sketch" data-drawn={inView ? "true" : "false"} aria-labelledby={captionId}>
      <svg viewBox="0 0 500 352" className="rl-sketch-svg" aria-hidden="true" focusable="false">
        <text x={X_OLD} y={18} className="rl-sk-col">CONSORT 2010</text>
        <text x={X_NEW} y={18} className="rl-sk-col">CONSORT 2025</text>
        {SKETCH_EDGES.map((e, i) => (
          <path
            key={e.id}
            d={edgePath(e.from, e.to)}
            pathLength={1}
            className="rl-sk-edge"
            data-change={e.change}
            style={{ "--i": i } as CSSProperties}
          />
        ))}
        {Object.entries(OLD_Y).map(([n, y], i) => (
          <g key={n} className="rl-sk-node" style={{ "--i": i } as CSSProperties}>
            <rect x={X_OLD - 34} y={y - 17} width={68} height={34} rx={17} />
            <text x={X_OLD} y={y + 5}>{n}</text>
          </g>
        ))}
        <g className="rl-sk-node rl-sk-none">
          <rect x={X_OLD - 34} y={NONE_Y - 17} width={68} height={34} rx={17} />
          <text x={X_OLD} y={NONE_Y + 5}>none</text>
        </g>
        {Object.entries(NEW_Y).map(([n, y], i) => (
          <g key={n} className="rl-sk-node rl-sk-new" style={{ "--i": i + 4 } as CSSProperties}>
            <rect x={X_NEW - 34} y={y - 17} width={68} height={34} rx={17} />
            <text x={X_NEW} y={y + 5}>{n}</text>
          </g>
        ))}
        <text x={250} y={44} className="rl-sk-label">renumbered</text>
        <text x={250} y={134} className="rl-sk-label">merged</text>
        <text x={250} y={296} className="rl-sk-label">added</text>
      </svg>
      <div className="rl-sketch-model">
        <ThinkingOrb state="weaving" size={20} theme="light" aria-hidden="true" />
        <span>Then the model reads the legacy text against each new item, and may abstain.</span>
      </div>
      <figcaption id={captionId} className="rl-sketch-caption">
        <span className="rg-sr-only">
          {" "}
          Item 4a is renumbered to 12a. Items 16, 17a and 17b merge into item 26. Item 21c is new, with no
          legacy source.
        </span>
      </figcaption>
    </figure>
  );
}

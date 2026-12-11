import { ArrowRight, Xmark } from "iconoir-react";
import { Link } from "react-router-dom";

const LIMITS = [
  "It does not certify that a document meets SPIRIT, CONSORT or PRISMA, and it does not predict journal acceptance.",
  "It does not replace review by an editor, methodologist or the trial team. It is decision support.",
  "It does not rewrite your document. It names the smallest repair and leaves the writing to you.",
  "Its reference labels come from the author and trained annotators. They are not expert-validated.",
  "It is not medical, legal or regulatory advice. Use public or de-identified text only.",
];

export function Closing() {
  return (
    <div className="rl-closing">
      <div className="rl-closing-cta">
        <h2 id="rl-closing-title" className="rl-h2 rl-closing-title">
          See what your old protocol, report or review still supports.
        </h2>
        <p className="rl-lede">
          Pick a guideline pair, then open a showcase document or paste your own text. Every decision links back to
          the sentence and the official table row behind it.
        </p>
        <div className="rl-actions">
          <Link className="rl-cta rl-cta-primary" to="/rg/start">
            Start an analysis <ArrowRight aria-hidden="true" width={18} height={18} />
          </Link>
          <Link className="rl-cta" to="/rg/about">
            How it was built
          </Link>
        </div>
      </div>
      <section className="rl-limits" aria-labelledby="rl-limits-title">
        <h3 id="rl-limits-title" className="rl-limits-title">
          What it does not do
        </h3>
        <ul>
          {LIMITS.map((l) => (
            <li key={l}>
              <Xmark aria-hidden="true" width={16} height={16} />
              <span>{l}</span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

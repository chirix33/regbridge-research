import { DECISION_HELP, DECISION_LABELS } from "./presentation";
import { DECISIONS } from "./types";

export function RgAbout() {
  return (
    <article className="rg-about">
      <h1>About this demo</h1>
      <p>
        When a reporting guideline changes version (SPIRIT 2013 → 2025, CONSORT 2010 → 2025, PRISMA 2009 → 2020),
        authors reuse text written for the old checklist. RegBridge is a research prototype that decides, for each item
        of the new version, how that legacy text can be reused, and shows why.
      </p>
      <h2>How a decision is made</h2>
      <ol>
        <li>Parse the document into sentences with stable identifiers.</li>
        <li>Tag sentences with old-checklist items (model-assisted; may abstain).</li>
        <li>Project tags through the version graph built from the official alignment tables.</li>
        <li>Run deterministic rules: stale references, removed and merged items, added items with no legacy text.</li>
        <li>Check revised and added items semantically (a signal only: it may abstain and never overrides a hard rule).</li>
        <li>Combine with a fixed precedence policy; take the repair from the rule that fired.</li>
      </ol>
      <h2>Decisions</h2>
      <dl className="rg-decision-list">
        {DECISIONS.map((decision) => (
          <div key={decision}>
            <dt>{DECISION_LABELS[decision]} <code className="rg-code">{decision}</code></dt>
            <dd>{DECISION_HELP[decision]}</dd>
          </div>
        ))}
      </dl>
      <h2>Limits</h2>
      <ul>
        <li>Decision support only. It does not certify reporting adequacy or predict acceptance by any journal.</li>
        <li>Alignment-table encodings are author-adjudicated; nothing here is expert-validated unless stated per item.</li>
        <li>Benchmark labels are author-adjudicated or produced by trained annotators, not by experts.</li>
        <li>Public deployments show precomputed analyses; live analysis is rate-limited and may be turned off.</li>
      </ul>
    </article>
  );
}

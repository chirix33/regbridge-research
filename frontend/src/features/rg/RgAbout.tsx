import { Github, NavArrowDown } from "iconoir-react";
import { useId, useState, type ReactNode } from "react";

import { DECISION_HELP, DECISION_LABELS } from "./presentation";
import { DECISIONS } from "./types";

export const REPOSITORY_URL = "https://github.com/chirix33/regbridge-research";

interface AccordionSectionProps {
  title: string;
  /** One line shown under the title while the section is closed, so readers know what is inside. */
  hint: string;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}

/**
 * One expandable section: a heading with a button (aria-expanded) and a region that slides open. Closed content is
 * inert, so keyboard and screen-reader users skip it just as sighted users do.
 */
function AccordionSection({ title, hint, open, onToggle, children }: AccordionSectionProps) {
  const id = useId();
  return (
    <section className="rg-acc" data-open={open}>
      <h2 className="rg-acc-heading">
        <button type="button" className="rg-acc-trigger" aria-expanded={open} aria-controls={`${id}-panel`} id={`${id}-trigger`} onClick={onToggle}>
          <span className="rg-acc-text">
            <span className="rg-acc-title">{title}</span>
            <span className="rg-acc-hint">{hint}</span>
          </span>
          <NavArrowDown className="rg-acc-icon" aria-hidden="true" width={20} height={20} />
        </button>
      </h2>
      <div className="rg-acc-panel" id={`${id}-panel`} role="region" aria-labelledby={`${id}-trigger`} inert={!open}>
        <div className="rg-acc-inner">
          <div className="rg-acc-body">{children}</div>
        </div>
      </div>
    </section>
  );
}

const SECTIONS = ["how", "decisions", "limits"] as const;
type Section = (typeof SECTIONS)[number];

export function RgAbout() {
  const [open, setOpen] = useState<Set<Section>>(new Set());
  const toggle = (section: Section) =>
    setOpen((current) => {
      const next = new Set(current);
      if (next.has(section)) next.delete(section);
      else next.add(section);
      return next;
    });
  const allOpen = open.size === SECTIONS.length;

  return (
    <article className="rg-about">
      <h1>About this demo</h1>
      <p className="rg-about-lede">
        When a reporting guideline changes version (SPIRIT 2013 → 2025, CONSORT 2010 → 2025, PRISMA 2009 → 2020),
        authors reuse text written for the old checklist. RegBridge is a research prototype that decides, for each item
        of the new version, how that legacy text can be reused, and shows why.
      </p>
      <div className="rg-about-actions">
        <a className="rg-about-repo" href={REPOSITORY_URL} target="_blank" rel="noreferrer">
          <Github aria-hidden="true" width={18} height={18} />
          Source code on GitHub
          <span className="rg-sr-only"> (opens in a new tab)</span>
        </a>
        <button type="button" className="rg-about-toggle-all" onClick={() => setOpen(allOpen ? new Set() : new Set(SECTIONS))}>
          {allOpen ? "Collapse all" : "Expand all"}
        </button>
      </div>

      <div className="rg-acc-list">
        <AccordionSection
          title="How a decision is made"
          hint="Six steps, from sentences to a decision"
          open={open.has("how")}
          onToggle={() => toggle("how")}
        >
          <ol>
            <li>Parse the document into sentences with stable identifiers.</li>
            <li>Tag sentences with old-checklist items (model-assisted; may abstain).</li>
            <li>Project tags through the version graph built from the official alignment tables.</li>
            <li>Run deterministic rules: stale references, removed and merged items, added items with no legacy text.</li>
            <li>Check revised and added items semantically (a signal only: it may abstain and never overrides a hard rule).</li>
            <li>Combine with a fixed precedence policy; take the repair from the rule that fired.</li>
          </ol>
        </AccordionSection>

        <AccordionSection
          title="Decisions"
          hint={`The ${DECISIONS.length} answers RegBridge can give for an item`}
          open={open.has("decisions")}
          onToggle={() => toggle("decisions")}
        >
          <dl className="rg-decision-list">
            {DECISIONS.map((decision) => (
              <div key={decision}>
                <dt>{DECISION_LABELS[decision]} <code className="rg-code">{decision}</code></dt>
                <dd>{DECISION_HELP[decision]}</dd>
              </div>
            ))}
          </dl>
        </AccordionSection>

        <AccordionSection
          title="Limits"
          hint="What the prototype does not claim"
          open={open.has("limits")}
          onToggle={() => toggle("limits")}
        >
          <ul>
            <li>Decision support only. It does not certify reporting adequacy or predict acceptance by any journal.</li>
            <li>Alignment-table encodings are author-adjudicated; nothing here is expert-validated unless stated per item.</li>
            <li>Benchmark labels are author-adjudicated or produced by trained annotators, not by experts.</li>
            <li>Public deployments show precomputed analyses; live analysis is rate-limited and may be turned off.</li>
          </ul>
        </AccordionSection>
      </div>
    </article>
  );
}

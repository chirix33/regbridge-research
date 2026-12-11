import { Cpu, Lock, PageEdit, User } from "iconoir-react";
import { ThinkingOrb } from "thinking-orbs";

import { BASIS_PLAIN, type DecisionDisplay } from "../../plain";
import {
  changeLabel,
  ENFORCEMENT_HELP,
  ENFORCEMENT_SHORT,
  SEVERITY_LABELS,
  type Enforcement,
} from "../../presentation";
import type { Severity } from "../../types";

/** Change type of the crosswalk edge, e.g. "Renumbered". */
export function ChangePill({ change }: { change: string | null }) {
  return (
    <span className="rgr-pill rgr-pill-change" data-change={change ?? "NONE"}>
      <span className="rg-sr-only">Change: </span>
      {change ? changeLabel(change) : "No change recorded"}
    </span>
  );
}

const ENFORCEMENT_ICON: Partial<Record<Enforcement, typeof Lock>> = {
  hard: Lock,
  advisory: PageEdit,
  semantic_signal: Cpu,
};

/**
 * How the finding is enforced, with the internal names ("Hard rule", "Advisory"). Kept for technical details.
 * Hard rules are solid; advisory findings are dashed; semantic signals are dotted with a model icon.
 */
export function EnforcementPill({ mode }: { mode: Enforcement }) {
  const Icon = ENFORCEMENT_ICON[mode];
  return (
    <span className="rgr-pill rgr-pill-enforcement" data-mode={mode} title={ENFORCEMENT_HELP[mode]}>
      {Icon ? <Icon aria-hidden="true" width={12} height={12} /> : null}
      <span className="rg-sr-only">Enforcement: </span>
      {ENFORCEMENT_SHORT[mode]}
    </span>
  );
}

/** What the decision rests on, in plain words ("Official alignment"). The legend above the cards explains each once. */
export function BasisPill({ mode }: { mode: Enforcement }) {
  const Icon = ENFORCEMENT_ICON[mode];
  return (
    <span className="rgr-pill rgr-pill-enforcement" data-mode={mode}>
      {Icon ? <Icon aria-hidden="true" width={12} height={12} /> : null}
      <span className="rg-sr-only">Basis: </span>
      {BASIS_PLAIN[mode]}
    </span>
  );
}

/** The decision as a person reads it (from displayDecision); colour follows the tone, the text always says it. */
export function DecisionPill({ display }: { display: DecisionDisplay }) {
  return (
    <span className="rgr-decision-pill" data-tone={display.tone}>
      <span className="rg-sr-only">Decision: </span>
      {display.label}
    </span>
  );
}

export function SeverityPill({ severity }: { severity: Severity }) {
  return (
    <span className="rgr-severity" data-severity={severity}>
      <span className="rg-sr-only">Severity: </span>
      {SEVERITY_LABELS[severity]}
    </span>
  );
}

/** The model could not decide. Neutral styling: an abstention is incomplete inspection, never a detected risk. */
export function AbstainedMarker({ compact = false }: { compact?: boolean }) {
  return (
    <span className="rgr-abstained" data-compact={compact}>
      <ThinkingOrb state="breathing" size={20} theme="light" aria-hidden="true" className="rgr-orb" />
      Model could not decide
    </span>
  );
}

export function HumanReviewFlag() {
  return (
    <span className="rgr-review-flag">
      <User aria-hidden="true" width={14} height={14} />
      Needs a person's approval
    </span>
  );
}

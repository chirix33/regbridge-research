import { DECISION_HELP, DECISION_LABELS, DECISION_TONE } from "../presentation";
import type { Decision } from "../types";

export function DecisionBadge({ decision, abstained = false }: { decision: Decision; abstained?: boolean }) {
  return (
    <span className="rg-badge" data-tone={DECISION_TONE[decision]} title={DECISION_HELP[decision]}>
      {DECISION_LABELS[decision]}
      {abstained ? <span className="rg-badge-flag"> · abstained</span> : null}
    </span>
  );
}

export function SeverityTag({ severity }: { severity: string }) {
  return (
    <span className="rg-severity" data-severity={severity}>
      {severity}
    </span>
  );
}

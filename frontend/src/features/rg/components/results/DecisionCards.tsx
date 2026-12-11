import { Download, NavArrowDown, NavArrowRight, Quote } from "iconoir-react";
import { useId, useMemo, useState, type CSSProperties, type KeyboardEvent } from "react";

import { decisionHeading, humanizeItemRefs, type ItemCatalogue } from "../../items";
import {
  BASIS_PLAIN_HELP,
  displayDecision,
  needsWork,
  plainRepair,
  TRIAGE_HELP,
  TRIAGE_LABELS,
  TRIAGE_ORDER,
  triageGroup,
  type TriageGroup,
} from "../../plain";
import { changeLabel, decisionEnforcement, formatConfidence, itemKey, type Enforcement } from "../../presentation";
import type { ItemDecision, RGDocument } from "../../types";
import { exportRows, toCsv, toMarkdown, downloadText, type ExportMeta } from "./exportList";
import { isFiltered, NO_FILTERS, type CardFilters, type SortOrder } from "./filters";
import { AbstainedMarker, BasisPill, ChangePill, DecisionPill, HumanReviewFlag, SeverityPill } from "./Pills";

interface DecisionCardsProps {
  decisions: ItemDecision[];
  /** The cards to show, filtered and in display order (the item panel's previous/next use the same list). */
  visible: ItemDecision[];
  filters: CardFilters;
  onFiltersChange: (filters: CardFilters) => void;
  sort: SortOrder;
  onSortChange: (sort: SortOrder) => void;
  selectedKey: string | null;
  onOpenItem: (key: string) => void;
  catalogue: ItemCatalogue;
  newVersion: string;
  done: ReadonlySet<string>;
  onToggleDone: (key: string) => void;
  /** For the to-do export: the document's sentences and a header line. */
  document: RGDocument | undefined;
  exportMeta: ExportMeta;
  /** All decisions in the current order, unfiltered (the export covers every item that needs work). */
  ordered: ItemDecision[];
}

/** Groups that start collapsed: nothing to do, or old items with no new counterpart. */
const COLLAPSED: TriageGroup[] = ["none", "removed"];

const BASIS_ORDER: Enforcement[] = ["hard", "advisory", "semantic_signal", "disabled", "none"];

/** Decision cards grouped by what the item needs, most important first; or one list in checklist order. */
/** Short note on the Filter and sort summary, so an active filter is visible while the panel is closed. */
function filterSummary(filters: CardFilters, sort: SortOrder): string {
  const parts: string[] = [];
  if (sort !== "importance") parts.push("by item number");
  if (isFiltered(filters)) parts.push("filtered");
  return parts.join(", ");
}

export function DecisionCards(props: DecisionCardsProps) {
  const { decisions, visible, filters, onFiltersChange, sort, onSortChange, selectedKey, onOpenItem, catalogue, newVersion, done, onToggleDone } = props;
  const headingId = useId();
  const sortId = useId();
  const [openGroups, setOpenGroups] = useState<ReadonlySet<TriageGroup>>(new Set());
  const changeTypes = useMemo(
    () => [...new Set(decisions.map((decision) => decision.change_type ?? "NONE"))].sort(),
    [decisions],
  );
  const bases = useMemo(() => {
    const present = new Set(decisions.map(decisionEnforcement));
    return BASIS_ORDER.filter((mode) => present.has(mode));
  }, [decisions]);

  const groups =
    sort === "importance"
      ? TRIAGE_ORDER.map((group) => ({ group, items: visible.filter((item) => triageGroup(item) === group) })).filter(
          (entry) => entry.items.length > 0,
        )
      : null;

  // Opening an item in a collapsed group from elsewhere (panel, graph, document, URL) expands that group.
  const selected = decisions.find((decision) => itemKey(decision) === selectedKey);
  const selectedGroup = selected ? triageGroup(selected) : null;
  const [expandedFor, setExpandedFor] = useState<string | null>(null);
  if (selectedKey && selectedGroup && COLLAPSED.includes(selectedGroup) && selectedKey !== expandedFor) {
    setExpandedFor(selectedKey);
    if (!openGroups.has(selectedGroup)) setOpenGroups(new Set([...openGroups, selectedGroup]));
  }

  const todo = decisions.filter(needsWork);
  const todoDone = todo.filter((decision) => done.has(itemKey(decision))).length;
  const filtered = isFiltered(filters);

  const renderCard = (decision: ItemDecision) => (
    <DecisionCard
      key={itemKey(decision)}
      decision={decision}
      selected={itemKey(decision) === selectedKey}
      onOpen={onOpenItem}
      catalogue={catalogue}
      newVersion={newVersion}
      done={done.has(itemKey(decision))}
      onToggleDone={onToggleDone}
      showGroup={sort === "item"}
    />
  );

  const exportFile = (format: "csv" | "md") => {
    const rows = exportRows(props.ordered, catalogue, props.document, done, newVersion);
    const base = `regbridge-todo-${props.exportMeta.title.replace(/[^\w.-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60) || "analysis"}`;
    if (format === "csv") downloadText(`${base}.csv`, toCsv(rows), "text/csv;charset=utf-8");
    else downloadText(`${base}.md`, toMarkdown(rows, props.exportMeta), "text/markdown;charset=utf-8");
  };

  return (
    <section className="rgr-cards" aria-labelledby={headingId}>
      <div className="rgr-cards-head">
        <h2 id={headingId} className="rgr-section-title">Decisions per item</h2>
        <p className="rgr-count" aria-live="polite">
          {visible.length === decisions.length ? `${decisions.length} rows` : `${visible.length} of ${decisions.length} rows shown`}
        </p>
      </div>

      {/* One compact toolbar so the first card stays near the top: progress, filters (collapsed), export. */}
      <div className="rgr-toolbar">
        <p className="rgr-toolbar-done">
          {todoDone} of {todo.length} to-do items done <span className="rgr-muted">(ticks saved in this browser only, not on the server)</span>
        </p>
        <div className="rgr-export" role="group" aria-label="Export the to-do list">
          <span className="rgr-toolbar-label">Export</span>
          <button type="button" className="rgr-tool-button" onClick={() => exportFile("csv")} aria-label="Export the to-do list as CSV">
            <Download aria-hidden="true" width={14} height={14} /> CSV
          </button>
          <button type="button" className="rgr-tool-button" onClick={() => exportFile("md")} aria-label="Export the to-do list as Markdown">
            <Download aria-hidden="true" width={14} height={14} /> Markdown
          </button>
        </div>
      </div>

      <div className="rgr-toolbar-row">
        <details className="rgr-fold rgr-filter-fold">
          <summary>
            <NavArrowRight aria-hidden="true" width={14} height={14} />
            Filter and sort
            {filtered || sort !== "importance" ? <span className="rgr-fold-note"> · {filterSummary(filters, sort)}</span> : null}
          </summary>
          <div className="rgr-filters">
            <div className="rgr-filter-row">
              <label htmlFor={sortId} className="rgr-filter-label">Order</label>
              <div className="rgr-filter-chips">
                <select id={sortId} className="rgr-select" value={sort} onChange={(event) => onSortChange(event.target.value as SortOrder)}>
                  <option value="importance">Most important first</option>
                  <option value="item">Checklist item number</option>
                </select>
              </div>
            </div>
            <ChipGroup
              label="Change"
              value={filters.change}
              options={[
                { value: "all", label: "All" },
                ...changeTypes.map((change) => ({ value: change, label: change === "NONE" ? "No change recorded" : changeLabel(change) })),
              ]}
              onChange={(value) => onFiltersChange({ ...filters, change: value })}
            />
            <div className="rgr-filter-row">
              <span className="rgr-filter-label">Show</span>
              <div className="rgr-filter-chips">
                <button
                  type="button"
                  className="rgr-filter-chip"
                  aria-pressed={filters.hideDone}
                  onClick={() => onFiltersChange({ ...filters, hideDone: !filters.hideDone })}
                >
                  Hide items marked done
                </button>
              </div>
            </div>
          </div>
        </details>
        {filtered ? (
          <button type="button" className="rgr-clear" onClick={() => onFiltersChange(NO_FILTERS)}>
            Clear filters
          </button>
        ) : null}
        {bases.length ? (
          <details className="rgr-fold rgr-basis-fold">
            <summary>
              <NavArrowRight aria-hidden="true" width={14} height={14} />
              What the basis labels mean
            </summary>
            <dl className="rgr-basis-legend" aria-label="What the basis labels mean">
              {bases.map((mode) => (
                <div key={mode}>
                  <dt><BasisPill mode={mode} /></dt>
                  <dd>{BASIS_PLAIN_HELP[mode]}</dd>
                </div>
              ))}
            </dl>
          </details>
        ) : null}
      </div>

      {visible.length === 0 ? (
        <div className="rgr-empty">
          <p>No items match these filters.</p>
          <button type="button" className="rg-button" onClick={() => onFiltersChange(NO_FILTERS)}>Clear filters</button>
        </div>
      ) : null}

      {groups
        ? groups.map(({ group, items }, index) => {
            const collapsible = COLLAPSED.includes(group) && filters.group !== group;
            const open = !collapsible || openGroups.has(group);
            const listId = `${headingId}-${group}`;
            return (
              <section
                key={group}
                className="rgr-group"
                data-group={group}
                aria-labelledby={`${listId}-title`}
                style={{ "--rgr-i": index } as CSSProperties}
              >
                <header className="rgr-group-head">
                  <h3 id={`${listId}-title`} className="rgr-group-title">
                    {TRIAGE_LABELS[group]}{" "}
                    <span className="rgr-group-count">{items.length}</span>
                  </h3>
                  <p className="rgr-group-help">{TRIAGE_HELP[group]}</p>
                  {collapsible ? (
                    <button
                      type="button"
                      className="rgr-disclosure"
                      aria-expanded={open}
                      aria-controls={listId}
                      onClick={() =>
                        setOpenGroups((current) => {
                          const next = new Set(current);
                          if (next.has(group)) next.delete(group);
                          else next.add(group);
                          return next;
                        })
                      }
                    >
                      {open ? "Hide" : "Show"} {items.length} item{items.length === 1 ? "" : "s"}
                      <NavArrowDown aria-hidden="true" width={16} height={16} data-open={open} />
                    </button>
                  ) : null}
                </header>
                <ul id={listId} className="rgr-card-list" hidden={!open}>
                  {items.map(renderCard)}
                </ul>
              </section>
            );
          })
        : visible.length ? (
            <ul className="rgr-card-list" aria-label="Items in checklist order">
              {visible.map(renderCard)}
            </ul>
          ) : null}
    </section>
  );
}

interface DecisionCardProps {
  decision: ItemDecision;
  selected: boolean;
  onOpen: (key: string) => void;
  catalogue: ItemCatalogue;
  newVersion: string;
  done: boolean;
  onToggleDone: (key: string) => void;
  showGroup: boolean;
}

function DecisionCard({ decision, selected, onOpen, catalogue, newVersion, done, onToggleDone, showGroup }: DecisionCardProps) {
  const key = itemKey(decision);
  const heading = decisionHeading(decision, catalogue, newVersion);
  const display = displayDecision(decision);
  const group = triageGroup(decision);
  const nothingToDo = !decision.repair?.action_code || decision.repair.action_code === "NONE";
  // Cards show prose only; sentence ids read as "sentence 4" (the panel turns them into links).
  const line = (nothingToDo ? humanizeItemRefs(decision.rationale, catalogue) : plainRepair(decision, catalogue)).replace(
    /\bs(\d{2,})\b/g,
    (_whole, digits: string) => `sentence ${Number(digits)}`,
  );
  const doneId = useId();
  return (
    <li
      className="rgr-card"
      data-selected={selected}
      data-abstained={decision.abstained}
      data-done={done}
      data-group={group}
      data-decision={decision.decision}
      onClick={(event) => {
        // A click anywhere on the card opens the item, except on its own controls (the Done box and its label)
        // or when the click ends a text selection. The title button stays the keyboard route.
        const target = event.target as HTMLElement;
        if (target.closest("button, a, input, label, select, textarea, summary, [role='button']")) return;
        if (globalThis.getSelection?.()?.toString()) return;
        onOpen(key);
      }}
    >
      <div className="rgr-card-top">
        <h4 className="rgr-card-title">
          <button
            type="button"
            className="rgr-card-open"
            data-item-open={key}
            aria-current={selected ? "true" : undefined}
            aria-label={heading.accessible}
            onClick={() => onOpen(key)}
          >
            {heading.text}
          </button>
          {heading.context ? <span className="rgr-card-from">{heading.context}</span> : null}
        </h4>
        <SeverityPill severity={decision.severity} />
      </div>
      <div className="rgr-card-pills">
        <DecisionPill display={display} />
        {showGroup ? <span className="rgr-pill rgr-pill-change">{TRIAGE_LABELS[group]}</span> : null}
        <ChangePill change={decision.change_type} />
        <BasisPill mode={decisionEnforcement(decision)} />
      </div>
      <p className="rgr-card-why">
        <span className="rgr-card-why-label">{nothingToDo ? "Why: " : "To do: "}</span>
        {line}
      </p>
      <div className="rgr-card-foot">
        <span className="rgr-card-meta">Confidence {formatConfidence(decision.confidence)}</span>
        <span className="rgr-card-meta">
          <Quote aria-hidden="true" width={12} height={12} />
          {decision.evidence_sids.length} {decision.evidence_sids.length === 1 ? "sentence" : "sentences"} cited
        </span>
        {decision.abstained ? <AbstainedMarker compact /> : null}
        {decision.human_review_required ? <HumanReviewFlag /> : null}
        <span className="rgr-done">
          <input id={doneId} type="checkbox" checked={done} onChange={() => onToggleDone(key)} />
          <label htmlFor={doneId}>
            Done<span className="rg-sr-only">: {heading.text}</span>
          </label>
        </span>
      </div>
    </li>
  );
}

interface ChipGroupProps {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
}

/** A row of toggle chips: one Tab stop, arrow keys move between chips (toolbar pattern). */
function ChipGroup({ label, value, options, onChange }: ChipGroupProps) {
  const id = useId();
  const active = options.some((option) => option.value === value) ? value : options[0]?.value;
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    const buttons = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>("button"));
    const index = buttons.indexOf(globalThis.document.activeElement as HTMLButtonElement);
    if (index < 0) return;
    event.preventDefault();
    const last = buttons.length - 1;
    const next =
      event.key === "Home" ? 0 : event.key === "End" ? last : event.key === "ArrowRight" ? Math.min(index + 1, last) : Math.max(index - 1, 0);
    buttons[next]?.focus();
  };
  return (
    <div className="rgr-filter-row">
      <span id={id} className="rgr-filter-label">{label}</span>
      <div className="rgr-filter-chips" role="toolbar" aria-labelledby={id} onKeyDown={onKeyDown}>
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            className="rgr-filter-chip"
            aria-pressed={value === option.value}
            tabIndex={option.value === active ? 0 : -1}
            onClick={() => onChange(option.value)}
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  );
}


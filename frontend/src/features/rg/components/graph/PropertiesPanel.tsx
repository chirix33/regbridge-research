/**
 * Details panel for the selected graph node or line, in plain language: what it is, what the
 * checklist asks, where it comes from, which decisions use it, and what it links to. Internal ids,
 * rule ids and raw recorded fields stay under "Technical details". Presentation only: statuses and
 * decisions are shown as recorded, never softened.
 */
import { Xmark } from "iconoir-react";
import { useState, type ReactNode, type RefObject } from "react";

import { displayDecision } from "../../plain";
import { formatConfidence, itemKey } from "../../presentation";
import type { ItemDecision } from "../../types";
import { BASIS_TEXT, LINK_HELP, MODE_TEXT, REVIEW_STATUS_TEXT, fieldLabel, formatValue, linkColor, linkLabel } from "./labels";
import { kindName, type GraphIndex, type Layout, type RawEdge, type RawNode, type SectionInfo } from "./model";
import type { GraphNames } from "./names";

export type GxSelection = { type: "node"; id: string } | { type: "edge"; id: string };

interface PanelProps {
  index: GraphIndex;
  layout: Layout;
  names: GraphNames;
  selection: GxSelection;
  selectedItemKey: string | null;
  titleRef: RefObject<HTMLHeadingElement | null>;
  onClose: () => void;
  onSelect: (selection: GxSelection) => void;
  /** Highlights the item's path on the graph (pressing it again clears the highlight). */
  onHighlightItem: (itemKey: string) => void;
  /** Selects the item and switches to the Decisions tab. */
  onOpenInDecisions: (itemKey: string) => void;
  onToggleSection: (sectionId: string) => void;
}

export function PropertiesPanel(props: PanelProps) {
  const { index, layout, names, selection, titleRef, onClose } = props;
  const resolved = resolveSelection(index, layout, names, selection);
  const titleId = "rg-gx-panel-title";
  return (
    <aside className="rg-gx-panel" aria-labelledby={titleId} data-testid="graph-panel">
      <header className="rg-gx-panel-head">
        <div className="rg-gx-panel-heading">
          <h3 id={titleId} ref={titleRef} tabIndex={-1} className="rg-gx-panel-title">
            {resolved.title}
          </h3>
          <p className="rg-gx-panel-meta">{resolved.meta}</p>
        </div>
        <button type="button" className="rg-icon-button rg-gx-panel-close" onClick={onClose} aria-label="Close details (Escape)" title="Close details (Escape)">
          <Xmark width={18} height={18} aria-hidden="true" />
        </button>
      </header>
      <div className="rg-gx-panel-body">{resolved.body(props)}</div>
    </aside>
  );
}

interface Resolved {
  title: string;
  meta: string;
  body: (props: PanelProps) => ReactNode;
}

function resolveSelection(index: GraphIndex, layout: Layout, names: GraphNames, selection: GxSelection): Resolved {
  if (selection.type === "node") {
    const section = index.sections.find((entry) => entry.id === selection.id);
    if (section) {
      return {
        title: section.name,
        meta: `Document section · ${count(section.sentenceIds.length, "linked sentence")}`,
        body: (props) => <SectionBody {...props} section={section} />,
      };
    }
    const node = index.nodes.get(selection.id);
    if (node) {
      const sectionName = typeof node.data.section === "string" ? node.data.section : null;
      return {
        title: node.canvasKind === "pattern" ? "Outdated wording" : names.withYear(node.id),
        meta: node.canvasKind === "sentence" && sectionName ? `${kindName(node, index)} · ${sectionName}` : kindName(node, index),
        body: (props) => <NodeBody {...props} node={node} />,
      };
    }
  } else {
    const edge = index.edgeById.get(selection.id);
    if (edge) {
      return {
        title: linkLabel(edge.kind),
        meta: `${names.withYear(edge.source)} → ${names.withYear(edge.target)}`,
        body: (props) => <EdgeBody {...props} edge={edge} />,
      };
    }
    const group = layout.edgeById.get(selection.id);
    if (group) {
      const members = group.members.map((id) => index.edgeById.get(id)).filter((edge): edge is RawEdge => Boolean(edge));
      return {
        title: `${linkLabel(group.kind)} · ${count(members.length, "link")}`,
        meta: `${names.withYear(group.source)} → ${names.withYear(group.target)}`,
        body: (props) => <GroupBody {...props} kind={group.kind} members={members} />,
      };
    }
  }
  return { title: "Not in this graph", meta: "", body: () => <p className="rg-muted">This element is not in the current graph.</p> };
}

function count(n: number, noun: string): string {
  return `${n} ${noun}${n === 1 ? "" : "s"}`;
}

const SEVERITY_PLAIN: Record<string, string> = {
  blocking: "blocking",
  high: "high",
  unresolved: "unresolved",
  medium: "medium",
  low: "low",
  informational: "for information only",
};

// ---------------------------------------------------------------------------------------------

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rg-gx-block">
      <h4 className="rg-gx-block-title">{title}</h4>
      {children}
    </section>
  );
}

/** Internal ids and raw recorded values, for people who need to trace the record. Closed by default. */
function TechnicalDetails({ rows = [], data = {}, rules = [] }: { rows?: [string, string][]; data?: Record<string, unknown>; rules?: string[] }) {
  const entries = Object.entries(data);
  if (!rows.length && !entries.length && !rules.length) return null;
  return (
    <details className="rg-gx-tech">
      <summary>Technical details</summary>
      <dl className="rg-gx-fields">
        {rows.map(([key, value]) => (
          <div key={key}>
            <dt>{key}</dt>
            <dd>
              <code>{value}</code>
            </dd>
          </div>
        ))}
        {rules.length ? (
          <div>
            <dt>Rule ids</dt>
            <dd>
              <ul className="rg-gx-codes">
                {rules.map((rule) => (
                  <li key={rule}>
                    <code>{rule}</code>
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        ) : null}
        {entries.map(([key, value]) => (
          <div key={key}>
            <dt>{fieldLabel(key)}</dt>
            <dd>
              <code>{rawValue(value)}</code>
            </dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

function rawValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "not recorded";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

/** Review status and how a mapping line is used, in plain words. Never softens an official alignment. */
function Status({ data, official }: { data: Record<string, unknown>; official: boolean }) {
  const review = typeof data.review_status === "string" ? data.review_status : null;
  const effective = typeof data.effective_mode === "string" ? data.effective_mode : typeof data.enforcement_mode === "string" ? data.enforcement_mode : null;
  const declared = typeof data.declared_mode === "string" ? data.declared_mode : null;
  const pending = data.pending_adjudication === true;
  const basis = typeof data.verification_basis === "string" ? data.verification_basis : null;
  if (!review && !effective && !declared && !basis) {
    return (
      <Block title="Status">
        <p className="rg-muted">No review status or use is recorded for this element.</p>
      </Block>
    );
  }
  const reviewText = review ? REVIEW_STATUS_TEXT[review] : null;
  const used = effective ? MODE_TEXT[effective] : null;
  const declaredText = declared ? MODE_TEXT[declared] : null;
  return (
    <Block title="Status">
      <dl className="rg-gx-fields">
        {official ? (
          <div>
            <dt>Source</dt>
            <dd>{basis ? (BASIS_TEXT[basis] ?? formatValue("verification_basis", basis)) : "Official alignment table"}</dd>
          </div>
        ) : basis ? (
          <div>
            <dt>Source</dt>
            <dd>{BASIS_TEXT[basis] ?? formatValue("verification_basis", basis)}</dd>
          </div>
        ) : null}
        {review ? (
          <div>
            <dt>Review</dt>
            <dd>
              <span className="rg-gx-status" data-status={review}>{reviewText?.label ?? formatValue("review_status", review)}</span>
              {reviewText ? <span className="rg-gx-help">{reviewText.help}</span> : null}
            </dd>
          </div>
        ) : null}
        {effective ? (
          <div>
            <dt>Used as</dt>
            <dd>
              <strong>{used?.label ?? formatValue("effective_mode", effective)}</strong>
              {used ? <span className="rg-gx-help">{used.help}</span> : null}
            </dd>
          </div>
        ) : null}
        {pending ? (
          <div>
            <dt>Waiting for review</dt>
            <dd>
              Yes
              {declared && declared !== effective ? (
                <span className="rg-gx-help rg-gx-help-warn">
                  Recorded as {declaredText?.label.toLowerCase() ?? declared}; used as {used?.label.toLowerCase() ?? effective} until the research
                  team reviews this mapping.
                </span>
              ) : null}
            </dd>
          </div>
        ) : null}
      </dl>
    </Block>
  );
}

function PlainBadge({ decision }: { decision: ItemDecision }) {
  const display = displayDecision(decision);
  return (
    <span className="rg-badge" data-tone={display.tone} title={display.help}>
      {display.label}
      {decision.abstained ? <span className="rg-badge-flag"> · abstained</span> : null}
    </span>
  );
}

function Decisions({
  title,
  decisions,
  names,
  selectedItemKey,
  onHighlightItem,
  onOpenInDecisions,
}: Pick<PanelProps, "names" | "selectedItemKey" | "onHighlightItem" | "onOpenInDecisions"> & { title: string; decisions: ItemDecision[] }) {
  if (!decisions.length) {
    return (
      <Block title={title}>
        <p className="rg-muted">No decision in this analysis uses this element.</p>
      </Block>
    );
  }
  return (
    <Block title={decisions.length > 1 ? `${title} (${decisions.length})` : title}>
      <ul className="rg-gx-decisions">
        {decisions.map((decision) => {
          const key = itemKey(decision);
          const current = key === selectedItemKey;
          const accessible = names.decisionAccessible(decision);
          return (
            <li key={key} data-current={current || undefined}>
              <span className="rg-gx-decision-line">
                <strong>{names.decision(decision)}</strong>
                <PlainBadge decision={decision} />
              </span>
              <span className="rg-gx-help">
                Severity: {SEVERITY_PLAIN[decision.severity] ?? decision.severity} · confidence {formatConfidence(decision.confidence)}
                {decision.human_review_required ? " · needs a person's review" : ""}
              </span>
              <span className="rg-gx-decision-actions">
                <button
                  type="button"
                  className="rg-button rg-gx-open"
                  aria-pressed={current}
                  aria-label={`Highlight the path for ${accessible}`}
                  onClick={() => onHighlightItem(key)}
                >
                  Highlight path
                </button>
                <button
                  type="button"
                  className="rg-button rg-gx-open rg-gx-open-primary"
                  aria-label={`Open the decision for ${accessible} in the Decisions tab`}
                  onClick={() => onOpenInDecisions(key)}
                >
                  Open in Decisions
                </button>
              </span>
            </li>
          );
        })}
      </ul>
    </Block>
  );
}

function LinkSwatch({ kind }: { kind: string }) {
  return <span className="rg-gx-swatch" data-link={kind} style={{ background: linkColor(kind) }} aria-hidden="true" />;
}

function Connections({
  index,
  names,
  nodeId,
  onSelect,
  limit = 12,
}: Pick<PanelProps, "index" | "names" | "onSelect"> & { nodeId: string; limit?: number }) {
  const [all, setAll] = useState(false);
  const edges = index.edges.filter((edge) => edge.source === nodeId || edge.target === nodeId);
  if (!edges.length) {
    return (
      <Block title="Linked to">
        <p className="rg-muted">Nothing else in this graph links to it.</p>
      </Block>
    );
  }
  edges.sort((a, b) => Number(b.isChange) - Number(a.isChange) || a.kind.localeCompare(b.kind));
  const shown = all ? edges : edges.slice(0, limit);
  return (
    <Block title={`Linked to (${edges.length})`}>
      <ul className="rg-gx-links">
        {shown.map((edge) => {
          const outgoing = edge.source === nodeId;
          const other = outgoing ? edge.target : edge.source;
          const confidence = typeof edge.data.confidence === "number" ? ` · ${formatConfidence(edge.data.confidence)} confidence` : "";
          return (
            <li key={edge.id}>
              <button type="button" className="rg-gx-link" onClick={() => onSelect({ type: "edge", id: edge.id })}>
                <LinkSwatch kind={edge.kind} />
                <span>
                  {connectionLabel(edge, outgoing)}: {names.withYear(other)}
                  <span className="rg-gx-help-inline">{confidence}</span>
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      {edges.length > limit ? (
        <button type="button" className="rg-link-button rg-gx-more" onClick={() => setAll((value) => !value)} aria-expanded={all}>
          {all ? "Show fewer" : `Show all ${edges.length}`}
        </button>
      ) : null}
    </Block>
  );
}

/** How a line reads from the selected node's side ("Linked sentence: Sentence 4", "Revised, to: 2025 item 1"). */
function connectionLabel(edge: RawEdge, outgoing: boolean): string {
  if (edge.kind === "TAGGED_AS") return outgoing ? "Linked to old item" : "Linked sentence";
  if (edge.kind === "SUPPORTS") return outgoing ? "Supports new item" : "Supporting sentence";
  if (edge.kind === "MATCHES_PATTERN") return outgoing ? "Outdated wording" : "Sentence using it";
  return `${linkLabel(edge.kind)}, ${outgoing ? "to" : "from"}`;
}

const MODEL_LINK_NOTE = "Links from sentences come from automated tagging. They are suggestions only and never decide an item on their own.";

// ---------------------------------------------------------------------------------------------

function NodeBody(props: PanelProps & { node: RawNode }) {
  const { node, index, names, onSelect } = props;
  const decisions = index.decisionsByNode.get(node.id) ?? [];
  const sectionId = index.sectionOfSentence.get(node.id);
  const section = sectionId ? index.sections.find((entry) => entry.id === sectionId) : undefined;
  const isItem = node.canvasKind === "old" || node.canvasKind === "new";
  const requirement = isItem ? names.requirement(node.id) : null;
  const text = node.canvasKind === "sentence" ? names.sentenceText(node.id) : null;
  const rules = isItem ? [...new Set(decisions.flatMap((decision) => decision.rule_ids))] : [];
  const technical: [string, string][] = [["Graph id", node.graphId]];
  return (
    <>
      {requirement ? (
        <Block title="What the checklist asks">
          <blockquote className="rg-gx-quote">{requirement}</blockquote>
        </Block>
      ) : null}
      {node.canvasKind === "sentence" ? (
        <>
          {text ? <blockquote className="rg-gx-quote">{text}</blockquote> : null}
          {section ? (
            <p className="rg-gx-help">
              In{" "}
              <button type="button" className="rg-link-button" onClick={() => onSelect({ type: "node", id: section.id })}>
                {section.name}
              </button>
            </p>
          ) : null}
          <p className="rg-gx-help">{MODEL_LINK_NOTE}</p>
        </>
      ) : null}
      {node.canvasKind === "pattern" ? (
        <>
          <p>{node.label}</p>
          <p className="rg-gx-help">{LINK_HELP.MATCHES_PATTERN}</p>
          <Status data={node.data} official={false} />
        </>
      ) : null}
      {node.synthetic && node.kind === "void" ? (
        <p className="rg-gx-help">
          {node.id === "void:added"
            ? "Items that are new in the new checklist start here: they have no counterpart in the old checklist."
            : "Old items that were removed end here: they have no counterpart in the new checklist."}
        </p>
      ) : null}
      {isItem ? <Decisions {...props} title="Decision" decisions={decisions} /> : null}
      <Connections index={index} names={names} nodeId={node.id} onSelect={onSelect} />
      {!isItem && decisions.length ? <Decisions {...props} title="Cited by" decisions={decisions} /> : null}
      <TechnicalDetails rows={technical} rules={rules} data={node.data} />
    </>
  );
}

function SectionBody(props: PanelProps & { section: SectionInfo }) {
  const { section, index, names, layout, onSelect, onToggleSection } = props;
  const [all, setAll] = useState(false);
  const expanded = layout.nodeById.get(section.id)?.expanded ?? false;
  const ids = new Set(section.sentenceIds);
  const links = index.edges.filter((edge) => ids.has(edge.source));
  const byKind = new Map<string, number>();
  for (const edge of links) byKind.set(edge.kind, (byKind.get(edge.kind) ?? 0) + 1);
  const decisions = index.decisionsByNode.get(section.id) ?? [];
  const shown = all ? section.sentenceIds : section.sentenceIds.slice(0, 24);
  return (
    <>
      <p className="rg-gx-help">
        The sentences in this section that the analysis links to. On the graph their links are drawn as one line per item until you show
        the sentences.
      </p>
      <button type="button" className="rg-button rg-gx-open" onClick={() => onToggleSection(section.id)}>
        {expanded ? "Group these sentences on the graph" : "Show these sentences on the graph"}
      </button>
      <Block title="Links from this section">
        {byKind.size ? (
          <ul className="rg-gx-links">
            {[...byKind].map(([kind, n]) => (
              <li key={kind} className="rg-gx-link-static">
                <LinkSwatch kind={kind} /> {linkLabel(kind)}: {n}
              </li>
            ))}
          </ul>
        ) : (
          <p className="rg-muted">No links recorded.</p>
        )}
        <p className="rg-gx-help">{MODEL_LINK_NOTE}</p>
      </Block>
      <Block title={`Sentences (${section.sentenceIds.length})`}>
        <ul className="rg-gx-sids">
          {shown.map((id) => (
            <li key={id}>
              <button type="button" className="rg-gx-sid" onClick={() => onSelect({ type: "node", id })} title={names.sentenceText(id) ?? undefined}>
                {names.short(id)}
              </button>
            </li>
          ))}
        </ul>
        {section.sentenceIds.length > 24 ? (
          <button type="button" className="rg-link-button rg-gx-more" onClick={() => setAll((value) => !value)} aria-expanded={all}>
            {all ? "Show fewer" : `Show all ${section.sentenceIds.length}`}
          </button>
        ) : null}
      </Block>
      <Decisions {...props} title="Cited by" decisions={decisions} />
    </>
  );
}

function EdgeBody(props: PanelProps & { edge: RawEdge }) {
  const { edge, index, names, onSelect } = props;
  const decisions = index.decisionsByEdge.get(edge.id) ?? [];
  const evidence = index.evidenceByEdge.get(edge.id) ?? (typeof edge.data.edge_id === "string" ? index.evidenceByEdge.get(edge.data.edge_id) : undefined);
  const rules = edge.isChange ? [...new Set(decisions.flatMap((decision) => decision.rule_ids))] : [];
  const technical: [string, string][] = [
    [edge.isChange ? "Mapping id" : "Link id", edge.id],
    ["Kind", edge.kind],
  ];
  if (evidence && typeof evidence.data.source_id === "string") technical.push(["Source id", evidence.data.source_id]);
  const confidence = typeof edge.data.confidence === "number" ? edge.data.confidence : null;
  const verdict = typeof edge.data.verdict === "string" ? edge.data.verdict : null;
  const match = typeof edge.data.match === "string" ? edge.data.match : null;
  return (
    <>
      {LINK_HELP[edge.kind] ? <p className="rg-gx-help">{LINK_HELP[edge.kind]}</p> : null}
      <div className="rg-gx-ends">
        <button type="button" className="rg-gx-link" onClick={() => onSelect({ type: "node", id: edge.source })}>
          From {names.withYear(edge.source)}
        </button>
        <button type="button" className="rg-gx-link" onClick={() => onSelect({ type: "node", id: edge.target })}>
          To {names.withYear(edge.target)}
        </button>
      </div>
      {!edge.isChange && (confidence !== null || verdict || match) ? (
        <dl className="rg-gx-fields">
          {confidence !== null ? (
            <div>
              <dt>Tagging confidence</dt>
              <dd>{formatConfidence(confidence)}</dd>
            </div>
          ) : null}
          {verdict ? (
            <div>
              <dt>Model check</dt>
              <dd>{formatValue("verdict", verdict)}</dd>
            </div>
          ) : null}
          {match ? (
            <div>
              <dt>Matched words</dt>
              <dd>
                <q>{match}</q>
              </dd>
            </div>
          ) : null}
        </dl>
      ) : null}
      {edge.isChange || edge.data.review_status ? <Status data={edge.data} official={edge.isChange} /> : null}
      {edge.isChange ? (
        <Block title="Official evidence">
          {evidence ? (
            <dl className="rg-gx-fields">
              <div>
                <dt>Where</dt>
                <dd>{formatValue("locator", evidence.data.locator ?? evidence.label)}</dd>
              </div>
              <div>
                <dt>Official text</dt>
                <dd>{typeof evidence.data.quote === "string" && evidence.data.quote ? <q>{evidence.data.quote}</q> : "Not recorded in this view"}</dd>
              </div>
            </dl>
          ) : (
            <p className="rg-muted">This graph view carries no official evidence for this mapping.</p>
          )}
        </Block>
      ) : null}
      {edge.isChange ? <Decisions {...props} title="Decisions using this mapping" decisions={decisions} /> : null}
      <TechnicalDetails rows={technical} rules={rules} data={edge.data} />
    </>
  );
}

function GroupBody(props: PanelProps & { kind: string; members: RawEdge[] }) {
  const { kind, members, names, onSelect } = props;
  const [all, setAll] = useState(false);
  const statuses = new Set(members.map((edge) => (typeof edge.data.review_status === "string" ? edge.data.review_status : "not recorded")));
  const shown = all ? members : members.slice(0, 16);
  return (
    <>
      {LINK_HELP[kind] ? <p className="rg-gx-help">{LINK_HELP[kind]}</p> : null}
      <Block title="Status">
        <p>
          {[...statuses].map((status) => REVIEW_STATUS_TEXT[status]?.label ?? status).join(", ")}
          {members.length > 1 ? `, all ${members.length}` : ""}.
        </p>
      </Block>
      <Block title={`Links (${members.length})`}>
        <ul className="rg-gx-links">
          {shown.map((edge) => {
            const detail =
              typeof edge.data.confidence === "number"
                ? `${formatConfidence(edge.data.confidence)} confidence`
                : typeof edge.data.verdict === "string"
                  ? formatValue("verdict", edge.data.verdict)
                  : typeof edge.data.match === "string"
                    ? `“${edge.data.match}”`
                    : "";
            return (
              <li key={edge.id}>
                <button type="button" className="rg-gx-link" onClick={() => onSelect({ type: "edge", id: edge.id })}>
                  <LinkSwatch kind={kind} />
                  <span>
                    {names.short(edge.source)}
                    {detail ? <span className="rg-gx-help-inline"> · {detail}</span> : null}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
        {members.length > 16 ? (
          <button type="button" className="rg-link-button rg-gx-more" onClick={() => setAll((value) => !value)} aria-expanded={all}>
            {all ? "Show fewer" : `Show all ${members.length}`}
          </button>
        ) : null}
      </Block>
    </>
  );
}

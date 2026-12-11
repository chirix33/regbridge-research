/**
 * The version graph as tables: the text alternative to the canvas (AGENTS.md §9). It shows the same
 * filtered nodes and lines, marks the highlighted path, and opens the same details panel.
 */
import { displayDecision } from "../../plain";
import { formatConfidence, itemKey } from "../../presentation";
import type { ItemDecision } from "../../types";
import { formatValue, linkColor, linkLabel } from "./labels";
import { kindName, linkKey, nodeFilterKey, type DecisionPath, type Filters, type GraphIndex, type RawNode } from "./model";
import type { GraphNames } from "./names";
import type { GxSelection } from "./PropertiesPanel";

interface ListProps {
  index: GraphIndex;
  names: GraphNames;
  filters: Filters;
  path: DecisionPath | null;
  selection: GxSelection | null;
  onSelect: (selection: GxSelection) => void;
}

function visibleNode(node: RawNode, filters: Filters): boolean {
  if (!node.canvasKind) return true;
  const key = nodeFilterKey(node.canvasKind === "sentence" ? "sentence" : node.canvasKind, node.id);
  return !key || !filters.hiddenNodes.has(key);
}

function PathMark({ on }: { on: boolean }) {
  return on ? <span className="rg-gx-pathmark">On path</span> : null;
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

export function GraphListView({ index, names, filters, path, selection, onSelect }: ListProps) {
  const nodeVisible = (id: string) => {
    const node = index.nodes.get(id);
    return node ? visibleNode(node, filters) : false;
  };
  const edges = index.edges.filter((edge) => !filters.hiddenLinks.has(linkKey(edge)) && nodeVisible(edge.source) && nodeVisible(edge.target));
  const changeEdges = edges.filter((edge) => edge.isChange);
  const links = edges.filter((edge) => !edge.isChange);
  const items = [...index.nodes.values()].filter(
    (node) => node.canvasKind && node.canvasKind !== "sentence" && visibleNode(node, filters),
  );
  const order = { old: 0, void: 1, pattern: 2, other: 3, new: 4, section: 5, sentence: 6 } as const;
  items.sort(
    (a, b) =>
      order[a.canvasKind ?? "other"] - order[b.canvasKind ?? "other"] ||
      (names.number(a.id) ?? a.label).localeCompare(names.number(b.id) ?? b.label, undefined, { numeric: true }),
  );
  const isSelected = (type: GxSelection["type"], id: string) => selection?.type === type && selection.id === id;
  const edgeOfEvidence = (node: RawNode) => (node.id.startsWith("ev:") ? index.edgeById.get(node.id.slice(3)) : undefined);

  return (
    <div className="rg-gx-list" data-testid="graph-list">
      <p className="rg-gx-help">
        The same graph as tables. The filters above apply here too. Choose a row&rsquo;s first cell for its details.
        {path ? " Rows on the highlighted path are marked “On path”." : ""}
      </p>

      <section className="rg-gx-list-block" aria-labelledby="rg-gx-list-changes">
        <h3 id="rg-gx-list-changes" className="rg-gx-list-title">Old → new checklist mapping ({changeEdges.length})</h3>
        {changeEdges.length ? (
          <div className="rg-table-scroll" tabIndex={0} role="region" aria-labelledby="rg-gx-list-changes">
            <table className="rg-table rg-gx-table">
              <thead>
                <tr>
                  <th scope="col">Change</th>
                  <th scope="col">Old item</th>
                  <th scope="col">New item</th>
                  <th scope="col">Used as</th>
                  <th scope="col">Review</th>
                  <th scope="col">Official source</th>
                  <th scope="col">Decision</th>
                </tr>
              </thead>
              <tbody>
                {changeEdges.map((edge) => {
                  const onPath = path?.edges.has(edge.id) ?? false;
                  const selected = isSelected("edge", edge.id);
                  const effective = edge.data.effective_mode ?? edge.data.enforcement_mode;
                  const declared = edge.data.declared_mode;
                  const evidence = index.evidenceByEdge.get(edge.id);
                  const decisions = index.decisionsByEdge.get(edge.id) ?? [];
                  return (
                    <tr key={edge.id} data-path={onPath || undefined} data-selected={selected || undefined}>
                      <th scope="row">
                        <button
                          type="button"
                          className="rg-gx-link"
                          onClick={() => onSelect({ type: "edge", id: edge.id })}
                          aria-current={selected || undefined}
                          aria-label={`${linkLabel(edge.kind)}: ${names.withYear(edge.source)} to ${names.withYear(edge.target)}`}
                        >
                          <span className="rg-gx-swatch" style={{ background: linkColor(edge.kind) }} aria-hidden="true" />
                          {linkLabel(edge.kind)}
                        </button>
                        <PathMark on={onPath} />
                      </th>
                      <td>{names.withYear(edge.source)}</td>
                      <td>{names.withYear(edge.target)}</td>
                      <td>
                        {effective ? formatValue("effective_mode", effective) : "Not recorded"}
                        {edge.data.pending_adjudication === true ? (
                          <span className="rg-gx-cell-sub">
                            waiting for team review{declared && declared !== effective ? ` (recorded as ${formatValue("declared_mode", declared).toLowerCase()})` : ""}
                          </span>
                        ) : null}
                      </td>
                      <td>{formatValue("review_status", edge.data.review_status)}</td>
                      <td className="rg-gx-cell-wrap">{evidence ? formatValue("locator", evidence.data.locator ?? evidence.label) : "Not in this view"}</td>
                      <td>
                        {decisions.length
                          ? decisions.map((decision) => (
                              <span key={itemKey(decision)} className="rg-gx-cell-decision">
                                {names.decision(decision)} <PlainBadge decision={decision} />
                              </span>
                            ))
                          : "None"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="rg-muted">No mapping lines match the filters.</p>
        )}
      </section>

      <section className="rg-gx-list-block" aria-labelledby="rg-gx-list-items">
        <h3 id="rg-gx-list-items" className="rg-gx-list-title">Checklist items and wording checks ({items.length})</h3>
        {items.length ? (
          <div className="rg-table-scroll" tabIndex={0} role="region" aria-labelledby="rg-gx-list-items">
            <table className="rg-table rg-gx-table">
              <thead>
                <tr>
                  <th scope="col">Item</th>
                  <th scope="col">Checklist</th>
                  <th scope="col">Decision</th>
                  <th scope="col">Links</th>
                </tr>
              </thead>
              <tbody>
                {items.map((node) => {
                  const onPath = path?.nodes.has(node.id) ?? false;
                  const selected = isSelected("node", node.id);
                  const decisions = (index.decisionsByNode.get(node.id) ?? []).filter((decision) =>
                    node.canvasKind === "new" ? Boolean(decision.target_item) : node.canvasKind === "old" ? !decision.target_item : false,
                  );
                  const degree = edges.filter((edge) => edge.source === node.id || edge.target === node.id).length;
                  return (
                    <tr key={node.id} data-path={onPath || undefined} data-selected={selected || undefined}>
                      <th scope="row">
                        <button
                          type="button"
                          className="rg-gx-link"
                          onClick={() => onSelect({ type: "node", id: node.id })}
                          aria-current={selected || undefined}
                          aria-label={node.canvasKind === "pattern" ? `Outdated wording: ${node.label}` : names.accessible(node.id)}
                        >
                          {node.canvasKind === "pattern" ? node.label : names.short(node.id)}
                        </button>
                        <PathMark on={onPath} />
                      </th>
                      <td>{kindName(node, index)}</td>
                      <td>{decisions.length ? decisions.map((decision) => <PlainBadge key={itemKey(decision)} decision={decision} />) : "—"}</td>
                      <td>{degree}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="rg-muted">No items match the filters.</p>
        )}
      </section>

      <section className="rg-gx-list-block" aria-labelledby="rg-gx-list-links">
        <details className="rg-gx-list-details" open={links.length <= 60 || undefined}>
          <summary>
            <h3 id="rg-gx-list-links" className="rg-gx-list-title">Linked sentences ({links.length} links)</h3>
          </summary>
          <p className="rg-gx-help">Links from sentences come from automated tagging. They are suggestions only and never decide an item on their own.</p>
          {links.length ? (
            <div className="rg-table-scroll" tabIndex={0} role="region" aria-labelledby="rg-gx-list-links">
              <table className="rg-table rg-gx-table">
                <thead>
                  <tr>
                    <th scope="col">Sentence</th>
                    <th scope="col">Section</th>
                    <th scope="col">Link</th>
                    <th scope="col">To</th>
                    <th scope="col">Confidence or detail</th>
                  </tr>
                </thead>
                <tbody>
                  {links.map((edge) => {
                    const source = index.nodes.get(edge.source);
                    const onPath = path?.edges.has(edge.id) ?? false;
                    const selected = isSelected("edge", edge.id);
                    const detail =
                      typeof edge.data.confidence === "number"
                        ? formatConfidence(edge.data.confidence)
                        : typeof edge.data.verdict === "string"
                          ? formatValue("verdict", edge.data.verdict)
                          : typeof edge.data.match === "string"
                            ? `“${edge.data.match}”`
                            : "—";
                    return (
                      <tr key={edge.id} data-path={onPath || undefined} data-selected={selected || undefined}>
                        <th scope="row">
                          <button
                            type="button"
                            className="rg-gx-link"
                            onClick={() => onSelect({ type: "edge", id: edge.id })}
                            aria-current={selected || undefined}
                            title={names.sentenceText(edge.source) ?? undefined}
                          >
                            {names.short(edge.source)}
                          </button>
                          <PathMark on={onPath} />
                        </th>
                        <td>{typeof source?.data.section === "string" ? source.data.section : "—"}</td>
                        <td className="rg-gx-nowrap">{linkLabel(edge.kind)}</td>
                        <td>{names.withYear(edge.target)}</td>
                        <td>{detail}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="rg-muted">No sentence links match the filters.</p>
          )}
        </details>
      </section>

      {index.offCanvas.length ? (
        <section className="rg-gx-list-block" aria-labelledby="rg-gx-list-evidence">
          <details className="rg-gx-list-details">
            <summary>
              <h3 id="rg-gx-list-evidence" className="rg-gx-list-title">Official evidence ({index.offCanvas.length})</h3>
            </summary>
            <p className="rg-gx-help">The official text behind each mapping line. Open a mapping line to read it in context.</p>
            <div className="rg-table-scroll" tabIndex={0} role="region" aria-labelledby="rg-gx-list-evidence">
              <table className="rg-table rg-gx-table">
                <thead>
                  <tr>
                    <th scope="col">For mapping</th>
                    <th scope="col">Where</th>
                    <th scope="col">Official text</th>
                  </tr>
                </thead>
                <tbody>
                  {index.offCanvas.map((node) => {
                    const edge = edgeOfEvidence(node);
                    return (
                      <tr key={node.id}>
                        <th scope="row">
                          {edge ? `${linkLabel(edge.kind)}: ${names.withYear(edge.source)} → ${names.withYear(edge.target)}` : kindName(node, index)}
                        </th>
                        <td className="rg-gx-cell-wrap">{formatValue("locator", node.data.locator ?? node.label)}</td>
                        <td className="rg-gx-cell-wrap">{typeof node.data.quote === "string" && node.data.quote ? <q>{node.data.quote}</q> : "Not recorded"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </details>
        </section>
      ) : null}
    </div>
  );
}

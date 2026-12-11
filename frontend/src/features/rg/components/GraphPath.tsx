import { useId } from "react";

import { itemShort, itemWithYear, parseItemId, useItemCatalogue, type ItemCatalogue } from "../items";
import { changeLabel as readableChange, legacyItems } from "../presentation";
import type { GraphEdgeView, GraphView, ItemDecision } from "../types";
import { MODE_TEXT, REVIEW_STATUS_TEXT, linkLabel } from "./graph/labels";
import { sentenceNumber } from "./graph/names";

interface GraphPathProps {
  decision: ItemDecision;
  graph: GraphView;
}

/** Other lines in the projected neighbourhood that touch this decision's items, excluding its own mapping. */
function neighbourhood(decision: ItemDecision, graph: GraphView): GraphEdgeView[] {
  // RegBridge prefixes graph node ids by kind (`old:`, `new:`); baselines use bare item ids.
  const ids = new Set<string>();
  for (const item of legacyItems(decision)) ids.add(item).add(`old:${item}`);
  if (decision.target_item) ids.add(decision.target_item).add(`new:${decision.target_item}`);
  const own = new Set(decision.crosswalk_edge_ids ?? []);
  return graph.edges.filter((edge) => !own.has(edge.id) && (ids.has(edge.source) || ids.has(edge.target)));
}

/** Plain name of a graph node id: "2013 item 7 · Objectives", "Sentence 12", or the node's label. */
function nodeName(graph: GraphView, id: string, catalogue: ItemCatalogue): string {
  const bare = id.replace(/^(old|new):/, "");
  if (parseItemId(bare)) return itemWithYear(bare, catalogue);
  if (id.startsWith("sent:")) return `Sentence ${sentenceNumber(id)}`;
  if (id === "void") return "nothing";
  return graph.nodes.find((node) => node.id === id)?.label ?? id;
}

/**
 * Old item → change → new item, drawn as a small SVG and repeated as text.
 * The SVG is decorative for assistive technology (aria-hidden); the ordered list carries the content.
 * Internal ids (mapping ids, raw statuses) stay under "Technical details".
 */
export function GraphPath({ decision, graph }: GraphPathProps) {
  const catalogue = useItemCatalogue(decision.pair_id);
  const titleId = useId();
  const markerId = `rg-arrow-${titleId.replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const change = decision.change_type ?? "UNKNOWN";
  const changeLabel = readableChange(change);
  const edgeIds = decision.crosswalk_edge_ids ?? [];
  const edgeId = edgeIds[0] ?? null;
  const graphEdge = edgeId ? graph.edges.find((edge) => edge.id === edgeId) : undefined;
  const data = graphEdge?.data ?? {};
  const str = (key: string) => (typeof data[key] === "string" ? data[key] : null);
  const enforcement = str("effective_mode") ?? str("enforcement_mode");
  const declared = str("declared_mode");
  const review = str("review_status");
  const pending = data.pending_adjudication === true;
  const legacy = legacyItems(decision);
  const oldText = legacy.length ? legacy.map((item) => itemWithYear(item, catalogue)).join(" and ") : "None (new item)";
  const newText = decision.target_item ? itemWithYear(decision.target_item, catalogue) : "None (removed item)";
  const oldShort = legacy.length ? legacy.map((item) => itemShort(item, catalogue)).join(" + ") : "none";
  const newShort = decision.target_item ? itemShort(decision.target_item, catalogue) : "none";
  const used = enforcement ? (MODE_TEXT[enforcement]?.label ?? enforcement) : null;
  const reviewed = review ? (REVIEW_STATUS_TEXT[review]?.label ?? review) : null;
  const extra = neighbourhood(decision, graph);

  return (
    <figure className="rg-graph" aria-labelledby={titleId}>
      <figcaption id={titleId} className="rg-subhead">Old → new checklist mapping</figcaption>
      <svg className="rg-graph-svg" viewBox="0 0 520 96" role="presentation" aria-hidden="true" focusable="false">
        <defs>
          <marker id={markerId} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" className="rg-graph-arrowhead" />
          </marker>
        </defs>
        <g className="rg-graph-node" data-kind="old" data-empty={!legacy.length}>
          <rect x="4" y="24" width="150" height="48" rx="8" />
          <text x="79" y="44" textAnchor="middle" className="rg-graph-kicker">old item</text>
          <text x="79" y="62" textAnchor="middle">{truncate(oldShort)}</text>
        </g>
        <line x1="158" y1="48" x2="358" y2="48" className="rg-graph-edge" data-change={change} markerEnd={`url(#${markerId})`} />
        <text x="258" y="38" textAnchor="middle" className="rg-graph-edge-label">{changeLabel}</text>
        <g className="rg-graph-node" data-kind="new" data-empty={!decision.target_item}>
          <rect x="366" y="24" width="150" height="48" rx="8" />
          <text x="441" y="44" textAnchor="middle" className="rg-graph-kicker">new item</text>
          <text x="441" y="62" textAnchor="middle">{truncate(newShort)}</text>
        </g>
      </svg>
      <ol className="rg-graph-text" aria-label="Mapping as text">
        <li><span className="rg-muted">Old item:</span> {oldText}</li>
        <li>
          <span className="rg-muted">Change:</span> {changeLabel}
          {edgeId && (used || reviewed) ? ` (${[used ? `used as ${used.toLowerCase()}` : null, reviewed ? reviewed.toLowerCase() : null].filter(Boolean).join(", ")})` : ""}
          {pending && declared && declared !== enforcement ? (
            <span className="rg-graph-note">
              {" "}Recorded as {(MODE_TEXT[declared]?.label ?? declared).toLowerCase()}; used as {(used ?? "team interpretation").toLowerCase()} until the
              research team reviews this mapping.
            </span>
          ) : null}
        </li>
        <li><span className="rg-muted">New item:</span> {newText}</li>
      </ol>
      {extra.length ? (
        <details className="rg-graph-more">
          <summary>Other links to these items ({extra.length})</summary>
          <ul>
            {extra.map((edge) => (
              <li key={edge.id}>
                {nodeName(graph, edge.source, catalogue)} → {nodeName(graph, edge.target, catalogue)}: {linkLabel(edge.kind)}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {edgeIds.length ? (
        <details className="rg-graph-more">
          <summary>Mapping ids</summary>
          <ul>
            <li>Mapping id: <code>{edgeIds.join(", ")}</code></li>
            {enforcement ? <li>effective_mode: <code>{enforcement}</code>{declared && declared !== enforcement ? <> · declared_mode: <code>{declared}</code></> : null}</li> : null}
            {review ? <li>review_status: <code>{review}</code></li> : null}
          </ul>
        </details>
      ) : null}
    </figure>
  );
}

function truncate(value: string): string {
  return value.length > 22 ? `${value.slice(0, 21)}…` : value;
}

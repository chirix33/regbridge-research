import { useId } from "react";

import { changeLabel as readableChange } from "../presentation";
import type { GraphEdgeView, GraphView, ItemDecision } from "../types";

interface GraphPathProps {
  decision: ItemDecision;
  graph: GraphView;
}

/** Edges in the projected neighbourhood that touch this decision's items, excluding the change edge. */
function neighbourhood(decision: ItemDecision, graph: GraphView): GraphEdgeView[] {
  // RegBridge prefixes graph node ids by kind (`old:`, `new:`); baselines use bare item ids.
  const ids = new Set<string>();
  if (decision.legacy_item) ids.add(decision.legacy_item).add(`old:${decision.legacy_item}`);
  if (decision.target_item) ids.add(decision.target_item).add(`new:${decision.target_item}`);
  const changeEdge = decision.crosswalk_edge_ids?.[0];
  return graph.edges.filter((edge) => edge.id !== changeEdge && (ids.has(edge.source) || ids.has(edge.target)));
}

function nodeLabel(graph: GraphView, id: string): string {
  return graph.nodes.find((node) => node.id === id)?.label ?? id;
}

/**
 * Old item → change edge → new item, drawn as a small SVG and repeated as text.
 * The SVG is decorative for assistive technology (aria-hidden); the ordered list carries the content.
 */
export function GraphPath({ decision, graph }: GraphPathProps) {
  const titleId = useId();
  const markerId = `rg-arrow-${titleId.replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const change = decision.change_type ?? "UNKNOWN";
  const changeLabel = readableChange(change);
  const edgeId = decision.crosswalk_edge_ids?.[0] ?? null;
  const graphEdge = edgeId ? graph.edges.find((edge) => edge.id === edgeId) : undefined;
  const data = graphEdge?.data ?? {};
  const str = (key: string) => (typeof data[key] === "string" ? (data[key]) : null);
  const enforcement = str("effective_mode") ?? str("enforcement_mode");
  const declared = str("declared_mode");
  const review = str("review_status");
  const pending = data.pending_adjudication === true;
  const oldLabel = decision.legacy_item ?? "No legacy item";
  const newLabel = decision.target_item ?? "No target item";
  const extra = neighbourhood(decision, graph);

  return (
    <figure className="rg-graph" aria-labelledby={titleId}>
      <figcaption id={titleId} className="rg-subhead">Version-graph path</figcaption>
      <svg className="rg-graph-svg" viewBox="0 0 520 96" role="presentation" aria-hidden="true" focusable="false">
        <defs>
          <marker id={markerId} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" className="rg-graph-arrowhead" />
          </marker>
        </defs>
        <g className="rg-graph-node" data-kind="old" data-empty={!decision.legacy_item}>
          <rect x="4" y="24" width="150" height="48" rx="8" />
          <text x="79" y="44" textAnchor="middle" className="rg-graph-kicker">legacy item</text>
          <text x="79" y="62" textAnchor="middle">{truncate(oldLabel)}</text>
        </g>
        <line x1="158" y1="48" x2="358" y2="48" className="rg-graph-edge" data-change={change} markerEnd={`url(#${markerId})`} />
        <text x="258" y="38" textAnchor="middle" className="rg-graph-edge-label">{changeLabel.toUpperCase()}</text>
        {edgeId ? <text x="258" y="68" textAnchor="middle" className="rg-graph-kicker">{edgeId}</text> : null}
        <g className="rg-graph-node" data-kind="new" data-empty={!decision.target_item}>
          <rect x="366" y="24" width="150" height="48" rx="8" />
          <text x="441" y="44" textAnchor="middle" className="rg-graph-kicker">target item</text>
          <text x="441" y="62" textAnchor="middle">{truncate(newLabel)}</text>
        </g>
      </svg>
      <ol className="rg-graph-text" aria-label="Version-graph path as text">
        <li><span className="rg-muted">Legacy item:</span> {oldLabel}</li>
        <li>
          <span className="rg-muted">Change edge:</span> {changeLabel}
          {edgeId ? ` (${edgeId}` : ""}
          {edgeId && enforcement ? `, enforced as ${enforcement}` : ""}
          {edgeId && review ? `, ${review}` : ""}
          {edgeId ? ")" : ""}
          {pending && declared && declared !== enforcement ? (
            <span className="rg-graph-note">
              {" "}Declared {declared}; runs as {enforcement ?? "advisory"} until the user adjudicates this edge.
            </span>
          ) : null}
        </li>
        <li><span className="rg-muted">Target item:</span> {newLabel}</li>
      </ol>
      {extra.length ? (
        <details className="rg-graph-more">
          <summary>Neighbourhood edges ({extra.length})</summary>
          <ul>
            {extra.map((edge) => (
              <li key={edge.id}>
                {nodeLabel(graph, edge.source)} —{edge.kind}→ {nodeLabel(graph, edge.target)}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </figure>
  );
}

function truncate(value: string): string {
  return value.length > 20 ? `${value.slice(0, 19)}…` : value;
}

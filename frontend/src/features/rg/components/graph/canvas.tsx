/**
 * Custom React Flow node and edge renderers for the version graph. Kept memoised and free of
 * store subscriptions so a 600-node benchmark graph stays smooth.
 */
import { BaseEdge, EdgeLabelRenderer, Handle, Position, getBezierPath, type Edge, type EdgeProps, type Node, type NodeProps } from "@xyflow/react";
import { NavArrowDown, NavArrowRight } from "iconoir-react";
import { memo, type CSSProperties } from "react";

import { DECISION_TONE } from "../../presentation";
import type { ItemDecision } from "../../types";
import { linkColor } from "./labels";
import type { LayoutEdge, LayoutNode } from "./model";

/** Solid change edges draw in along a unit path length; dashed links fade in instead. */
const SOLID = new Set(["UNCHANGED", "RENUMBERED", "REVISED", "MERGED_INTO", "SPLIT_INTO"]);

export type VisualState = "path" | "dim" | "muted" | "normal";

export interface GxNodeData extends Record<string, unknown> {
  layout: LayoutNode;
  title: string;
  subtitle: string;
  decision: ItemDecision | null;
  /** Plain decision label shown on the card (plain.ts displayDecision). */
  decisionLabel: string | null;
  extraDecisions: number;
  /** Full name for the mouse tooltip (titles are truncated on the card). */
  tooltip: string;
  state: VisualState;
  active: boolean;
  entering: boolean;
  delay: number;
  onToggleSection?: (sectionId: string) => void;
}

export interface GxHeaderData extends Record<string, unknown> {
  title: string;
  subtitle: string;
  entering: boolean;
  delay: number;
}

export interface GxEdgeData extends Record<string, unknown> {
  layout: LayoutEdge;
  state: VisualState;
  active: boolean;
  entering: boolean;
  delay: number;
  /** Seconds of pulse delay along the highlighted path, or null when the edge is not pulsing. */
  pulse: number | null;
  label: string | null;
  labelAria: string;
  strokeWidth: number;
  onOpen: (edgeId: string) => void;
}

export type GxNode = Node<GxNodeData, "item" | "section" | "sentence">;
export type GxHeaderNode = Node<GxHeaderData, "header">;
export type GxEdge = Edge<GxEdgeData, "gx">;

function nodeStyle(delay: number): CSSProperties {
  return { "--gx-delay": `${delay}ms` } as CSSProperties;
}

function Handles() {
  return (
    <>
      <Handle type="target" position={Position.Left} isConnectable={false} className="rg-gx-handle" />
      <Handle type="source" position={Position.Right} isConnectable={false} className="rg-gx-handle" />
    </>
  );
}

export const ItemNode = memo(function ItemNode({ data }: NodeProps<GxNode>) {
  const { layout, decision } = data;
  const tone = decision ? DECISION_TONE[decision.decision] : undefined;
  return (
    <div
      className="rg-gx-node rg-gx-card"
      data-kind={layout.canvasKind}
      data-state={data.state}
      data-active={data.active || undefined}
      data-entering={data.entering || undefined}
      data-tone={tone}
      style={nodeStyle(data.delay)}
      title={data.tooltip}
    >
      <Handles />
      <span className="rg-gx-card-line">
        <span className="rg-gx-card-title">{data.title}</span>
        {data.subtitle ? <span className="rg-gx-card-sub">{data.subtitle}</span> : null}
      </span>
      {decision ? (
        <span className="rg-gx-card-decision" data-tone={tone}>
          <span className="rg-gx-dot" aria-hidden="true" />
          {data.decisionLabel}
          {decision.abstained ? " · abstained" : ""}
          {data.extraDecisions ? ` +${data.extraDecisions}` : ""}
        </span>
      ) : null}
    </div>
  );
});

export const SectionNode = memo(function SectionNode({ data }: NodeProps<GxNode>) {
  const { layout } = data;
  const Icon = layout.expanded ? NavArrowDown : NavArrowRight;
  return (
    <div
      className="rg-gx-node rg-gx-card rg-gx-section"
      data-kind="section"
      data-state={data.state}
      data-active={data.active || undefined}
      data-entering={data.entering || undefined}
      data-expanded={layout.expanded || undefined}
      style={nodeStyle(data.delay)}
      title={data.tooltip}
    >
      <Handles />
      <span className="rg-gx-card-line">
        <span className="rg-gx-card-title">{data.title}</span>
      </span>
      <span className="rg-gx-card-meta">{data.subtitle}</span>
      <button
        type="button"
        className="rg-gx-section-toggle nodrag nopan"
        tabIndex={-1}
        aria-hidden="true"
        title={layout.expanded ? "Group sentences" : "Show sentences"}
        onClick={(event) => {
          event.stopPropagation();
          if (layout.sectionId) data.onToggleSection?.(layout.sectionId);
        }}
      >
        <Icon width={16} height={16} />
      </button>
    </div>
  );
});

export const SentenceNode = memo(function SentenceNode({ data }: NodeProps<GxNode>) {
  return (
    <div
      className="rg-gx-node rg-gx-sent"
      data-kind="sentence"
      data-state={data.state}
      data-active={data.active || undefined}
      data-entering={data.entering || undefined}
      style={nodeStyle(data.delay)}
      title={data.tooltip}
    >
      <Handles />
      {data.title}
    </div>
  );
});

export const HeaderNode = memo(function HeaderNode({ data }: NodeProps<GxHeaderNode>) {
  return (
    <div className="rg-gx-node rg-gx-colhead" data-entering={data.entering || undefined} style={nodeStyle(data.delay)}>
      <span className="rg-gx-colhead-title">{data.title}</span>
      <span className="rg-gx-colhead-sub">{data.subtitle}</span>
    </div>
  );
});

export const GraphEdge = memo(function GraphEdge(props: EdgeProps<GxEdge>) {
  const { id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, markerEnd, data } = props;
  const [path, labelX, labelY] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition });
  if (!data) return null;
  const kind = data.layout.kind;
  const color = linkColor(kind);
  const style = {
    "--gx-stroke": color,
    "--gx-width": `${data.strokeWidth}px`,
    "--gx-delay": `${data.delay}ms`,
  } as CSSProperties;
  return (
    <>
      <g
        className="rg-gx-edge"
        data-link={kind}
        data-change={data.layout.isChange || undefined}
        data-state={data.state}
        data-active={data.active || undefined}
        data-entering={data.entering || undefined}
        style={style}
      >
        <BaseEdge
          id={id}
          path={path}
          markerEnd={markerEnd}
          className="rg-gx-edge-line"
          interactionWidth={14}
          pathLength={SOLID.has(kind) ? 1 : undefined}
        />
        {data.pulse !== null ? (
          <path
            d={path}
            pathLength={1}
            className="rg-gx-edge-pulse"
            style={{ animationDelay: `${data.pulse}s` }}
            aria-hidden="true"
          />
        ) : null}
      </g>
      {data.label ? (
        <EdgeLabelRenderer>
          <button
            type="button"
            className="rg-gx-edge-label nodrag nopan"
            tabIndex={-1}
            data-edge-id={id}
            data-link={kind}
            data-state={data.state}
            data-active={data.active || undefined}
            data-entering={data.entering || undefined}
            style={{
              transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
              ...style,
            }}
            aria-label={data.labelAria}
            onClick={(event) => {
              // The label is portalled but still inside the edge in React's tree: keep the edge's own
              // click handler from reopening the panel without moving focus to it.
              event.stopPropagation();
              data.onOpen(id);
            }}
          >
            {data.label}
          </button>
        </EdgeLabelRenderer>
      ) : null}
    </>
  );
});

/**
 * Pure graph model for the version-graph explorer: normalisation, decision links, section grouping,
 * a deterministic layered layout, filters, search and the highlighted decision path.
 *
 * Input is `AnalysisResult.graph` as the RG pipeline projects it (backend/app/rg/graph.py `view`):
 * node ids are prefixed by kind (`old:`, `new:`, `sent:`, `ev:`, `pat:`, `void`), change edges run
 * old item (or `void`) → new item (or `void`), and model links (`TAGGED_AS`, `SUPPORTS`,
 * `MATCHES_PATTERN`) start at sentences. Baseline and mock graphs use bare item ids and may point at
 * `ADDED:<item>` / `REMOVED:<item>` endpoints that have no node; both are handled here.
 *
 * Nothing is invented: every node and edge on the canvas comes from the payload. The only synthetic
 * nodes are the two ends of the `void` node (split so ADDED and REMOVED edges read left to right) and
 * section groups, which aggregate the document's own sentences.
 */
import { itemKey } from "../../presentation";
import type { AnalysisResult, GraphEdgeView, GraphNodeView, ItemDecision } from "../../types";
import { CHANGE_ORDER, prettyVersion } from "./labels";

export type CanvasKind = "section" | "sentence" | "old" | "new" | "pattern" | "void" | "other";
export type NodeFilterKey = "document" | "old" | "new" | "pattern";

export interface RawNode {
  /** Canvas id (the two void ends get `void:added` / `void:removed`). */
  id: string;
  /** Id in the payload (`void` for both void ends, the dangling id for synthetic mock endpoints). */
  graphId: string;
  kind: string;
  canvasKind: CanvasKind | null;
  label: string;
  data: Record<string, unknown>;
  synthetic: boolean;
}

export interface RawEdge {
  id: string;
  source: string;
  target: string;
  kind: string;
  data: Record<string, unknown>;
  isChange: boolean;
}

export interface SectionInfo {
  id: string;
  name: string;
  sentenceIds: string[];
}

export interface GraphIndex {
  nodes: Map<string, RawNode>;
  edges: RawEdge[];
  edgeById: Map<string, RawEdge>;
  /** Evidence node for a change edge (`ev:<edge id>`), the official text behind it. */
  evidenceByEdge: Map<string, RawNode>;
  /** Nodes kept off the canvas (evidence, sources); listed in the list view and edge panels. */
  offCanvas: RawNode[];
  sections: SectionInfo[];
  sectionOfSentence: Map<string, string>;
  decisionsByNode: Map<string, ItemDecision[]>;
  decisionsByEdge: Map<string, ItemDecision[]>;
  decisionByKey: Map<string, ItemDecision>;
  oldVersion: string;
  newVersion: string;
  changeKinds: string[];
  linkKinds: string[];
  linkCounts: Map<string, number>;
  nodeCounts: Record<NodeFilterKey, number>;
}

const CHANGE_SET = new Set<string>(CHANGE_ORDER);

function natural(a: string, b: string): number {
  return a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" });
}

function canvasKindOf(kind: string): CanvasKind | null {
  switch (kind) {
    case "sentence":
      return "sentence";
    case "item_old":
      return "old";
    case "item_new":
      return "new";
    case "stale_pattern":
      return "pattern";
    case "void":
      return "void";
    case "evidence":
    case "source":
      return null;
    default:
      return "other";
  }
}

function legacyItems(decision: ItemDecision): string[] {
  const extra = (decision as ItemDecision & { legacy_items?: unknown }).legacy_items;
  const list = Array.isArray(extra) ? extra.filter((value): value is string => typeof value === "string") : [];
  if (decision.legacy_item && !list.includes(decision.legacy_item)) list.unshift(decision.legacy_item);
  return list;
}

function push<K, V>(map: Map<K, V[]>, key: K, value: V): void {
  const list = map.get(key);
  if (list) {
    if (!list.includes(value)) list.push(value);
  } else map.set(key, [value]);
}

function versionFromLabel(label: string): string | null {
  const match = /^(\S+)\s/.exec(label);
  return match?.[1] ?? null;
}

export function buildIndex(result: Pick<AnalysisResult, "graph" | "decisions" | "pair_id">): GraphIndex {
  const graph = result.graph ?? { nodes: [], edges: [] };
  const nodes = new Map<string, RawNode>();
  const offCanvas: RawNode[] = [];
  const evidenceByEdge = new Map<string, RawNode>();

  const addNode = (view: GraphNodeView) => {
    const canvasKind = canvasKindOf(view.kind);
    const node: RawNode = {
      id: view.id,
      graphId: view.id,
      kind: view.kind,
      canvasKind,
      label: view.label || view.id,
      data: view.data ?? {},
      synthetic: false,
    };
    if (view.kind === "void") return; // replaced by the two void ends below
    if (canvasKind === null) {
      offCanvas.push(node);
      if (view.kind === "evidence" && view.id.startsWith("ev:")) evidenceByEdge.set(view.id.slice(3), node);
    }
    nodes.set(view.id, node);
  };
  for (const node of graph.nodes ?? []) addNode(node);

  const firstVersion = (kind: string) => {
    for (const node of nodes.values()) {
      if (node.kind !== kind) continue;
      const version = typeof node.data.version === "string" ? node.data.version : versionFromLabel(node.label);
      if (version) return version;
    }
    return null;
  };
  const pairMatch = /^([a-z]+)-(\d{4})-(\d{4})$/.exec(result.pair_id ?? "");
  const pairName = (pairMatch?.[1] ?? "").toUpperCase();
  const oldVersion = prettyVersion(firstVersion("item_old")) || (pairMatch ? `${pairName} ${pairMatch[2]}` : "Old version");
  const newVersion = prettyVersion(firstVersion("item_new")) || (pairMatch ? `${pairName} ${pairMatch[3]}` : "New version");

  const voidEnd = (role: "added" | "removed", graphId: string): string => {
    const id = `void:${role}`;
    if (!nodes.has(id)) {
      nodes.set(id, {
        id,
        graphId,
        kind: "void",
        canvasKind: "void",
        label: role === "added" ? `Not in ${oldVersion}` : `Removed in ${newVersion}`,
        data: { role: role === "added" ? "Source of ADDED edges" : "Target of REMOVED edges" },
        synthetic: true,
      });
    }
    return id;
  };

  const edges: RawEdge[] = [];
  const edgeById = new Map<string, RawEdge>();
  const seenEdgeIds = new Map<string, number>();
  for (const view of graph.edges ?? ([] as GraphEdgeView[])) {
    const kind = view.kind;
    const isChange = CHANGE_SET.has(kind);
    let source = view.source;
    let target = view.target;
    if (source === "void" || source.startsWith("ADDED:")) source = voidEnd("added", source);
    if (target === "void" || target.startsWith("REMOVED:")) target = voidEnd("removed", target);
    for (const end of [source, target]) {
      if (!nodes.has(end)) {
        // Dangling endpoint in a minimal payload: show it rather than drop the edge.
        nodes.set(end, {
          id: end,
          graphId: end,
          kind: "unknown",
          canvasKind: "other",
          label: end,
          data: {},
          synthetic: true,
        });
      }
    }
    const count = seenEdgeIds.get(view.id) ?? 0;
    seenEdgeIds.set(view.id, count + 1);
    const id = count ? `${view.id}#${count}` : view.id;
    const edge: RawEdge = { id, source, target, kind, data: view.data ?? {}, isChange };
    edges.push(edge);
    edgeById.set(id, edge);
  }

  // Sections: the document's sentences, grouped by their section in document order.
  const sentences = [...nodes.values()].filter((node) => node.canvasKind === "sentence");
  const sidOf = (node: RawNode) => (typeof node.data.sid === "string" ? node.data.sid : node.id);
  sentences.sort((a, b) => natural(sidOf(a), sidOf(b)));
  const sections: SectionInfo[] = [];
  const sectionByName = new Map<string, SectionInfo>();
  const sectionOfSentence = new Map<string, string>();
  for (const sentence of sentences) {
    const name = typeof sentence.data.section === "string" && sentence.data.section.trim() ? sentence.data.section.trim() : "No section";
    let section = sectionByName.get(name);
    if (!section) {
      section = { id: `section:${sections.length}`, name, sentenceIds: [] };
      sections.push(section);
      sectionByName.set(name, section);
    }
    section.sentenceIds.push(sentence.id);
    sectionOfSentence.set(sentence.id, section.id);
  }

  // Decisions ↔ graph elements.
  const decisionsByNode = new Map<string, ItemDecision[]>();
  const decisionsByEdge = new Map<string, ItemDecision[]>();
  const decisionByKey = new Map<string, ItemDecision>();
  const resolve = (prefix: string, item: string): string | null =>
    nodes.has(`${prefix}${item}`) ? `${prefix}${item}` : nodes.has(item) ? item : null;
  for (const decision of result.decisions ?? []) {
    decisionByKey.set(itemKey(decision), decision);
    const path = decisionPath(decision, { nodes, edges, edgeById, sectionOfSentence });
    for (const id of path.nodes) push(decisionsByNode, id, decision);
    for (const id of path.changeEdges) push(decisionsByEdge, id, decision);
    for (const item of legacyItems(decision)) {
      const old = resolve("old:", item);
      if (old) push(decisionsByNode, old, decision);
    }
  }
  // Sections inherit the decisions that cite their sentences.
  for (const section of sections) {
    for (const sentenceId of section.sentenceIds) {
      for (const decision of decisionsByNode.get(sentenceId) ?? []) push(decisionsByNode, section.id, decision);
    }
  }

  const linkCounts = new Map<string, number>();
  for (const edge of edges) {
    const kind = linkKey(edge);
    linkCounts.set(kind, (linkCounts.get(kind) ?? 0) + 1);
  }
  const changeKinds = CHANGE_ORDER.filter((kind) => linkCounts.has(kind));
  const linkKinds = [...linkCounts.keys()].filter((kind) => !CHANGE_SET.has(kind));

  const nodeCounts: Record<NodeFilterKey, number> = { document: sentences.length, old: 0, new: 0, pattern: 0 };
  for (const node of nodes.values()) {
    if (node.canvasKind === "old") nodeCounts.old += 1;
    if (node.canvasKind === "new") nodeCounts.new += 1;
    if (node.canvasKind === "pattern") nodeCounts.pattern += 1;
  }

  return {
    nodes,
    edges,
    edgeById,
    evidenceByEdge,
    offCanvas,
    sections,
    sectionOfSentence,
    decisionsByNode,
    decisionsByEdge,
    decisionByKey,
    oldVersion,
    newVersion,
    changeKinds,
    linkKinds,
    linkCounts,
    nodeCounts,
  };
}

/** Filter key of an edge: its change type, or its model link kind; links that touch off-canvas nodes read OTHER. */
export function linkKey(edge: RawEdge): string {
  if (edge.isChange) return edge.kind;
  if (edge.kind === "TAGGED_AS" || edge.kind === "SUPPORTS" || edge.kind === "MATCHES_PATTERN") return edge.kind;
  return "OTHER";
}

// ---------------------------------------------------------------------------------------------
// Decision path
// ---------------------------------------------------------------------------------------------

interface PathContext {
  nodes: Map<string, RawNode>;
  edges: RawEdge[];
  edgeById: Map<string, RawEdge>;
  sectionOfSentence: Map<string, string>;
}

export interface DecisionPath {
  /** Graph node ids on the path (document sentences, old items, new item, void ends). */
  nodes: Set<string>;
  /** Every edge id on the path, change edges and sentence links. */
  edges: Set<string>;
  changeEdges: Set<string>;
  sentences: string[];
}

/** Legacy unit → old item → (change edge) → new item for one decision, from the decision's own links. */
export function decisionPath(decision: ItemDecision, ctx: PathContext): DecisionPath {
  const nodes = new Set<string>();
  const edges = new Set<string>();
  const changeEdges = new Set<string>();
  const resolve = (prefix: string, item: string): string | null =>
    ctx.nodes.has(`${prefix}${item}`) ? `${prefix}${item}` : ctx.nodes.has(item) ? item : null;

  const target = decision.target_item ? resolve("new:", decision.target_item) : null;
  if (target) nodes.add(target);
  const olds = legacyItems(decision)
    .map((item) => resolve("old:", item))
    .filter((id): id is string => Boolean(id));
  for (const id of olds) nodes.add(id);

  for (const edgeId of decision.crosswalk_edge_ids ?? []) {
    const edge = ctx.edgeById.get(edgeId);
    if (!edge) continue;
    changeEdges.add(edge.id);
    nodes.add(edge.source).add(edge.target);
  }
  if (!changeEdges.size) {
    // No recorded edge ids (older payloads): use the change edges between the decision's own items.
    for (const edge of ctx.edges) {
      if (!edge.isChange) continue;
      const fromOld = olds.includes(edge.source) || (!olds.length && edge.source === "void:added");
      const toNew = target ? edge.target === target : edge.target === "void:removed";
      if (fromOld && toNew) {
        changeEdges.add(edge.id);
        nodes.add(edge.source).add(edge.target);
      }
    }
  }
  for (const id of changeEdges) edges.add(id);

  const sentences: string[] = [];
  const itemEnds = new Set([...olds, ...(target ? [target] : [])]);
  for (const sid of decision.evidence_sids ?? []) {
    const id = ctx.nodes.has(`sent:${sid}`) ? `sent:${sid}` : ctx.nodes.has(sid) ? sid : null;
    if (!id) continue;
    sentences.push(id);
    nodes.add(id);
  }
  const sentenceSet = new Set(sentences);
  for (const edge of ctx.edges) {
    if (edge.isChange || !sentenceSet.has(edge.source)) continue;
    if (itemEnds.has(edge.target)) edges.add(edge.id);
  }
  return { nodes, edges, changeEdges, sentences };
}

export function pathForKey(index: GraphIndex, key: string | null): DecisionPath | null {
  if (!key) return null;
  const decision = index.decisionByKey.get(key);
  if (!decision) return null;
  return decisionPath(decision, index);
}

// ---------------------------------------------------------------------------------------------
// Layout
// ---------------------------------------------------------------------------------------------

export const LAYOUT = {
  docX: 0,
  docW: 220,
  oldX: 330,
  itemW: 260,
  newX: 810,
  itemH: 60,
  voidH: 48,
  sectionH: 60,
  chipW: 64,
  chipH: 26,
  chipGap: 6,
  chipsPerRow: 3,
  gap: 12,
  sectionGap: 16,
} as const;

export interface LayoutNode {
  id: string;
  canvasKind: CanvasKind;
  column: 0 | 1 | 2 | 3;
  x: number;
  y: number;
  width: number;
  height: number;
  /** Order within the column, used for keyboard movement and the entry stagger. */
  row: number;
  sectionId?: string;
  expanded?: boolean;
}

export interface LayoutEdge {
  id: string;
  source: string;
  target: string;
  kind: string;
  isChange: boolean;
  /** Payload edge ids drawn by this canvas edge (several when sentences are grouped by section). */
  members: string[];
}

export interface Layout {
  nodes: LayoutNode[];
  nodeById: Map<string, LayoutNode>;
  edges: LayoutEdge[];
  edgeById: Map<string, LayoutEdge>;
  /** Canvas id that shows a graph node (a sentence maps to its section while the section is collapsed). */
  canvasIdOf: (graphId: string) => string | null;
  /** Canvas edge ids that draw a payload edge. */
  canvasEdgeOf: Map<string, string>;
  columnTops: [number, number, number, number];
  height: number;
}

function numberKey(node: RawNode): string {
  return typeof node.data.number === "string" ? node.data.number : node.label;
}

export function layoutGraph(index: GraphIndex, expanded: ReadonlySet<string>): Layout {
  const L = LAYOUT;
  const all = [...index.nodes.values()].filter((node) => node.canvasKind !== null);
  const layoutNodes: LayoutNode[] = [];
  const y = new Map<string, number>();
  const centre = (id: string) => (y.get(id) ?? 0) + L.itemH / 2;

  // Column 2: new items in checklist order, the REMOVED sink last.
  const news = all.filter((node) => node.canvasKind === "new").sort((a, b) => natural(numberKey(a), numberKey(b)));
  let cursor = 0;
  news.forEach((node, row) => {
    y.set(node.id, cursor);
    layoutNodes.push({ id: node.id, canvasKind: "new", column: 2, x: L.newX, y: cursor, width: L.itemW, height: L.itemH, row });
    cursor += L.itemH + L.gap;
  });
  const removed = index.nodes.get("void:removed");
  if (removed) {
    y.set(removed.id, cursor + L.gap);
    layoutNodes.push({ id: removed.id, canvasKind: "void", column: 2, x: L.newX, y: cursor + L.gap, width: L.itemW, height: L.voidH, row: news.length });
    cursor += L.gap + L.voidH;
  }
  const newHeight = cursor;

  // Column 1: old items placed next to their new items (barycentre), then patterns, then the ADDED source.
  const changeTargets = new Map<string, string[]>();
  for (const edge of index.edges) if (edge.isChange) push(changeTargets, edge.source, edge.target);
  const olds = all
    .filter((node) => node.canvasKind === "old")
    .map((node) => {
      const targets = (changeTargets.get(node.id) ?? []).filter((id) => y.has(id) && id !== "void:removed");
      const desired = targets.length ? targets.reduce((sum, id) => sum + centre(id), 0) / targets.length - L.itemH / 2 : Number.POSITIVE_INFINITY;
      return { node, desired };
    })
    .sort((a, b) => a.desired - b.desired || natural(numberKey(a.node), numberKey(b.node)));
  cursor = 0;
  let row = 0;
  let previousBottom = -L.gap;
  for (const { node, desired } of olds) {
    const top = Math.max(Number.isFinite(desired) ? desired : previousBottom + L.gap, previousBottom + L.gap, 0);
    y.set(node.id, top);
    layoutNodes.push({ id: node.id, canvasKind: "old", column: 1, x: L.oldX, y: top, width: L.itemW, height: L.itemH, row: row++ });
    previousBottom = top + L.itemH;
  }
  const extras = [
    ...all.filter((node) => node.canvasKind === "pattern").sort((a, b) => natural(a.label, b.label)),
    ...all.filter((node) => node.canvasKind === "other").sort((a, b) => natural(a.id, b.id)),
  ];
  for (const node of extras) {
    const top = previousBottom + L.gap * 2;
    y.set(node.id, top);
    layoutNodes.push({ id: node.id, canvasKind: node.canvasKind as CanvasKind, column: 1, x: L.oldX, y: top, width: L.itemW, height: L.itemH, row: row++ });
    previousBottom = top + L.itemH;
  }
  const added = index.nodes.get("void:added");
  if (added) {
    const top = previousBottom + L.gap * 2;
    y.set(added.id, top);
    layoutNodes.push({ id: added.id, canvasKind: "void", column: 1, x: L.oldX, y: top, width: L.itemW, height: L.voidH, row: row++ });
    previousBottom = top + L.voidH;
  }
  const oldHeight = Math.max(previousBottom, 0);

  // Column 0: document sections in document order, from the top like the item columns.
  const blocks = index.sections.map((section) => {
    const open = expanded.has(section.id);
    const rows = open ? Math.ceil(section.sentenceIds.length / L.chipsPerRow) : 0;
    const height = L.sectionH + (open ? L.gap + rows * (L.chipH + L.chipGap) - L.chipGap : 0);
    return { section, open, height };
  });
  const itemsHeight = Math.max(newHeight, oldHeight);
  cursor = 0;
  const docTop = cursor;
  row = 0;
  for (const block of blocks) {
    layoutNodes.push({
      id: block.section.id,
      canvasKind: "section",
      column: 0,
      x: L.docX,
      y: cursor,
      width: L.docW,
      height: L.sectionH,
      row: row++,
      sectionId: block.section.id,
      expanded: block.open,
    });
    if (block.open) {
      block.section.sentenceIds.forEach((id, i) => {
        const r = Math.floor(i / L.chipsPerRow);
        const c = i % L.chipsPerRow;
        layoutNodes.push({
          id,
          canvasKind: "sentence",
          column: 0,
          x: L.docX + c * (L.chipW + L.chipGap) + (L.docW - (L.chipsPerRow * L.chipW + (L.chipsPerRow - 1) * L.chipGap)) / 2,
          y: cursor + L.sectionH + L.gap + r * (L.chipH + L.chipGap),
          width: L.chipW,
          height: L.chipH,
          row: row++,
          sectionId: block.section.id,
        });
      });
    }
    cursor += block.height + L.sectionGap;
  }

  // Keyboard and DOM order: column by column, top to bottom.
  layoutNodes.sort((a, b) => a.column - b.column || a.y - b.y || a.x - b.x);
  const nodeById = new Map(layoutNodes.map((node) => [node.id, node]));

  const canvasIdOf = (graphId: string): string | null => {
    if (nodeById.has(graphId)) return graphId;
    const section = index.sectionOfSentence.get(graphId);
    if (section && nodeById.has(section)) return section;
    if (graphId === "void") return nodeById.has("void:removed") ? "void:removed" : nodeById.has("void:added") ? "void:added" : null;
    return null;
  };

  // Edges: change edges as they are; sentence links grouped per section while it is collapsed.
  const layoutEdges: LayoutEdge[] = [];
  const edgeById = new Map<string, LayoutEdge>();
  const canvasEdgeOf = new Map<string, string>();
  for (const edge of index.edges) {
    const source = canvasIdOf(edge.source);
    const target = canvasIdOf(edge.target);
    if (!source || !target || source === target) continue;
    const kind = linkKey(edge);
    const grouped = source !== edge.source || target !== edge.target;
    const id = grouped ? `group|${kind}|${source}|${target}` : edge.id;
    let entry = edgeById.get(id);
    if (!entry) {
      entry = { id, source, target, kind, isChange: edge.isChange, members: [] };
      edgeById.set(id, entry);
      layoutEdges.push(entry);
    }
    entry.members.push(edge.id);
    canvasEdgeOf.set(edge.id, id);
  }

  const height = Math.max(itemsHeight, cursor - L.sectionGap);
  return {
    nodes: layoutNodes,
    nodeById,
    edges: layoutEdges,
    edgeById,
    canvasIdOf,
    canvasEdgeOf,
    columnTops: [docTop, 0, 0, 0],
    height,
  };
}

// ---------------------------------------------------------------------------------------------
// Viewport
// ---------------------------------------------------------------------------------------------

/**
 * Lowest zoom the explorer chooses by itself (fit, highlight, start view). Node titles are 13 px, so
 * text stays at about 10.5 px or larger; a path that does not fit is panned to, not shrunk.
 */
export const READABLE_ZOOM = 0.8;
/** Lowest zoom a person can reach with the zoom buttons or Ctrl + scroll (an overview). */
export const MIN_ZOOM = 0.45;
export const MAX_ZOOM = 1.75;

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface Viewport {
  x: number;
  y: number;
  zoom: number;
  /** False when the bounds only fit below the readable zoom; the viewport then centres on them at READABLE_ZOOM. */
  fits: boolean;
}

export function boundsOf(nodes: Iterable<Pick<LayoutNode, "x" | "y" | "width" | "height">>): Rect | null {
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (const node of nodes) {
    x0 = Math.min(x0, node.x);
    y0 = Math.min(y0, node.y);
    x1 = Math.max(x1, node.x + node.width);
    y1 = Math.max(y1, node.y + node.height);
  }
  return Number.isFinite(x0) ? { x: x0, y: y0, width: x1 - x0, height: y1 - y0 } : null;
}

/** Centre `bounds` in a `box`-sized canvas, never below `minZoom` (default READABLE_ZOOM) or above `maxZoom`. */
export function viewportFor(
  bounds: Rect,
  box: { width: number; height: number },
  { padding = 40, minZoom = READABLE_ZOOM, maxZoom = 1.1 }: { padding?: number; minZoom?: number; maxZoom?: number } = {},
): Viewport {
  const fitZoom = Math.min(
    (box.width - 2 * padding) / Math.max(bounds.width, 1),
    (box.height - 2 * padding) / Math.max(bounds.height, 1),
  );
  const zoom = Math.min(maxZoom, Math.max(minZoom, fitZoom));
  const cx = bounds.x + bounds.width / 2;
  const cy = bounds.y + bounds.height / 2;
  return { x: box.width / 2 - cx * zoom, y: box.height / 2 - cy * zoom, zoom, fits: fitZoom >= minZoom };
}

/** Start view: the three columns at a readable zoom, top first; centred when they fit, else left-aligned. */
export function startViewport(graphWidth: number, box: { width: number; height: number }, headerOffset: number): Viewport {
  const fitWidth = (box.width - 48) / graphWidth;
  const zoom = Math.min(1, Math.max(READABLE_ZOOM, fitWidth));
  const x = fitWidth >= READABLE_ZOOM ? (box.width - graphWidth * zoom) / 2 : 24;
  return { x, y: 24 + headerOffset * zoom, zoom, fits: fitWidth >= READABLE_ZOOM };
}

// ---------------------------------------------------------------------------------------------
// Filters
// ---------------------------------------------------------------------------------------------

export interface Filters {
  hiddenNodes: ReadonlySet<NodeFilterKey>;
  hiddenLinks: ReadonlySet<string>;
}

export function nodeFilterKey(kind: CanvasKind, id: string): NodeFilterKey | null {
  if (kind === "section" || kind === "sentence") return "document";
  if (kind === "old" || (kind === "void" && id === "void:added")) return "old";
  if (kind === "new" || (kind === "void" && id === "void:removed")) return "new";
  if (kind === "pattern") return "pattern";
  return null;
}

export interface VisibleGraph {
  nodes: LayoutNode[];
  edges: LayoutEdge[];
  /** Item nodes left without any visible change edge while a change type is filtered out. */
  muted: Set<string>;
}

export function applyFilters(layout: Layout, filters: Filters): VisibleGraph {
  const nodes = layout.nodes.filter((node) => {
    const key = nodeFilterKey(node.canvasKind, node.id);
    return !key || !filters.hiddenNodes.has(key);
  });
  const visibleIds = new Set(nodes.map((node) => node.id));
  const edges = layout.edges.filter(
    (edge) => !filters.hiddenLinks.has(edge.kind) && visibleIds.has(edge.source) && visibleIds.has(edge.target),
  );
  const muted = new Set<string>();
  const changeFiltered = [...filters.hiddenLinks].some((kind) => CHANGE_SET.has(kind));
  if (changeFiltered) {
    const touched = new Set<string>();
    for (const edge of edges) if (edge.isChange) touched.add(edge.source).add(edge.target);
    for (const node of nodes) {
      if ((node.canvasKind === "old" || node.canvasKind === "new" || node.canvasKind === "void") && !touched.has(node.id)) muted.add(node.id);
    }
  }
  return { nodes, edges, muted };
}

// ---------------------------------------------------------------------------------------------
// Search
// ---------------------------------------------------------------------------------------------

export interface SearchHit {
  type: "node" | "edge";
  id: string;
  label: string;
  detail: string;
}

export interface SearchNames {
  short: (id: string) => string;
  itemName: (id: string) => string | null;
}

export function searchGraph(index: GraphIndex, query: string, limit = 8, names?: SearchNames): SearchHit[] {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  const hits: { hit: SearchHit; score: number }[] = [];
  const score = (fields: (string | null | undefined)[]): number => {
    let best = 0;
    for (const field of fields) {
      if (!field) continue;
      const value = field.toLowerCase();
      if (value === q) best = Math.max(best, 3);
      else if (value.endsWith(` ${q}`) || value.startsWith(q)) best = Math.max(best, 2);
      else if (value.includes(q)) best = Math.max(best, 1);
    }
    return best;
  };
  for (const node of index.nodes.values()) {
    if (!node.canvasKind) continue;
    const display = names?.short(node.id);
    const s = score([
      node.label,
      node.id,
      str(node.data.item_id),
      str(node.data.number),
      str(node.data.sid),
      str(node.data.section),
      display,
      names?.itemName(node.id),
    ]);
    if (s) hits.push({ hit: { type: "node", id: node.id, label: display ?? node.label, detail: kindName(node, index) }, score: s + 0.5 });
  }
  for (const section of index.sections) {
    const s = score([section.name]);
    if (s) hits.push({ hit: { type: "node", id: section.id, label: section.name, detail: `Document section · ${section.sentenceIds.length} sentences` }, score: s });
  }
  for (const edge of index.edges) {
    if (!edge.isChange) continue;
    const s = score([edge.id, str(edge.data.edge_id)]);
    if (s) {
      const from = names?.short(edge.source) ?? index.nodes.get(edge.source)?.label ?? edge.source;
      const to = names?.short(edge.target) ?? index.nodes.get(edge.target)?.label ?? edge.target;
      hits.push({ hit: { type: "edge", id: edge.id, label: `Mapping ${edge.id}`, detail: `${from} → ${to}` }, score: s });
    }
  }
  hits.sort((a, b) => b.score - a.score || natural(a.hit.label, b.hit.label));
  return hits.slice(0, limit).map((entry) => entry.hit);
}

function str(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

export function kindName(node: RawNode, index: Pick<GraphIndex, "oldVersion" | "newVersion">): string {
  switch (node.canvasKind) {
    case "old":
      return `${index.oldVersion} checklist item`;
    case "new":
      return `${index.newVersion} checklist item`;
    case "sentence":
      return "Document sentence";
    case "section":
      return "Document section";
    case "pattern":
      return "Outdated-wording check";
    case "void":
      return node.id === "void:added" ? "Start of new items (no old counterpart)" : "End of removed items (no new counterpart)";
    default:
      if (node.kind === "evidence") return "Official evidence";
      if (node.kind === "source") return "Pinned source";
      return node.kind === "unknown" ? "Endpoint without a node" : node.kind;
  }
}

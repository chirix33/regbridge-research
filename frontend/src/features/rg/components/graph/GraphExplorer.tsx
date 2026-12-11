/**
 * Interactive version graph with a properties panel. Owned by the graph build session; the results
 * session renders it in the Graph tab. Keep this props contract stable.
 *
 * Layered left to right: legacy document (sections, expandable to sentences) → old checklist items →
 * new checklist items. Mapping lines carry the official alignment type; sentence links are
 * model-originated and stay candidate. The page's `?item=` decision highlights its path with a
 * travelling pulse; the List view shows the same graph as tables (AGENTS.md §9 text alternative).
 *
 * Presentation only: every node, edge, decision and status comes unchanged from the analysis result.
 */
import "@xyflow/react/dist/base.css";
import "../../graph.css";

import {
  Background,
  BackgroundVariant,
  MarkerType,
  MiniMap,
  Panel,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import { Check, Frame, List, Network, Position as PositionIcon, Search, Xmark, ZoomIn, ZoomOut } from "iconoir-react";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { useSearchParams } from "react-router-dom";

import { useDocument } from "../../hooks";
import { useItemCatalogue } from "../../items";
import { usePrefersReducedMotion } from "../../motion";
import { DECISION_TONE } from "../../presentation";
import type { AnalysisResult, ItemDecision } from "../../types";
import { GraphEdge, HeaderNode, ItemNode, SectionNode, SentenceNode, type GxEdgeData, type GxHeaderData, type GxNodeData, type VisualState } from "./canvas";
import { GraphListView } from "./GraphListView";
import { REVIEW_STATUS_TEXT, linkColor, linkLabel } from "./labels";
import {
  LAYOUT,
  MAX_ZOOM,
  MIN_ZOOM,
  applyFilters,
  boundsOf,
  buildIndex,
  kindName,
  layoutGraph,
  pathForKey,
  searchGraph,
  startViewport,
  viewportFor,
  type GraphIndex,
  type LayoutNode,
  type NodeFilterKey,
  type SearchHit,
  type Viewport,
} from "./model";
import { makeNames, sentenceNumber, type GraphNames } from "./names";
import { PropertiesPanel, type GxSelection } from "./PropertiesPanel";

export interface GraphExplorerProps {
  result: AnalysisResult;
  /** itemKey(decision) of the decision selected elsewhere on the page (URL `?item=`), or null. */
  selectedItemKey: string | null;
  /** Ask the page to select a decision (it updates `?item=`, shared by every results tab). */
  onSelectItem: (itemKey: string) => void;
  /** Opens the item in the Decisions tab and focuses its panel; without it the graph edits the URL itself. */
  onOpenInDecisions?: (itemKey: string) => void;
}

export function GraphExplorer(props: GraphExplorerProps) {
  return (
    <ReactFlowProvider>
      <Explorer key={`${props.result.analysis_id}|${props.result.system_id}`} {...props} />
    </ReactFlowProvider>
  );
}

const ARIA_LABELS = {
  "node.a11yDescription.default":
    "Press Enter for details. Up and down arrows move within a column; left and right arrows follow links and stop on mapping lines. Escape closes details.",
  "node.a11yDescription.keyboardDisabled": "Press Enter for details.",
  "edge.a11yDescription.default": "Press Enter for details.",
  "minimap.ariaLabel": "Mini map of the version graph",
};

const nodeTypes = { item: ItemNode, section: SectionNode, sentence: SentenceNode, header: HeaderNode };
const edgeTypes = { gx: GraphEdge };

const ENTRY_MS = 1700;
const HEADER_OFFSET = 76;
const GRAPH_WIDTH = LAYOUT.newX + LAYOUT.itemW;
/** Below this width the List view is the default: the canvas is hard to use on a phone. */
const NARROW_QUERY = "(max-width: 699px)";

type View = "graph" | "list";

function toggle<T>(set: ReadonlySet<T>, value: T): Set<T> {
  const next = new Set(set);
  if (next.has(value)) next.delete(value);
  else next.add(value);
  return next;
}

function count(n: number, noun: string, plural = `${noun}s`): string {
  return `${n} ${n === 1 ? noun : plural}`;
}

function initialView(): View {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return "graph";
  return window.matchMedia(NARROW_QUERY)?.matches ? "list" : "graph";
}

function primaryDecision(index: GraphIndex, node: LayoutNode): { decision: ItemDecision | null; extra: number } {
  if (node.canvasKind === "new") {
    const list = (index.decisionsByNode.get(node.id) ?? []).filter((decision) => decision.target_item);
    return { decision: list[0] ?? null, extra: Math.max(0, list.length - 1) };
  }
  if (node.canvasKind === "old") {
    // Removed items carry their own decision (target item null).
    const list = (index.decisionsByNode.get(node.id) ?? []).filter((decision) => !decision.target_item);
    return { decision: list[0] ?? null, extra: Math.max(0, list.length - 1) };
  }
  return { decision: null, extra: 0 };
}

function selectionTitle(index: GraphIndex, names: GraphNames, selection: GxSelection, layoutEdgeKind: string | null): string {
  if (selection.type === "node") {
    const node = index.nodes.get(selection.id);
    const kind = node ? kindName(node, index) : "document section";
    return `${names.short(selection.id)}, ${kind.toLowerCase()}`;
  }
  const edge = index.edgeById.get(selection.id);
  if (!edge) return layoutEdgeKind ? linkLabel(layoutEdgeKind) : "link";
  return `${linkLabel(edge.kind)}, from ${names.withYear(edge.source)} to ${names.withYear(edge.target)}`;
}

/**
 * Runs a state change without letting the page jump: focus moves, grid changes and React Flow
 * re-measuring can scroll the window, so the previous scroll position is put back for two frames.
 */
function keepScroll(action: () => void): void {
  if (typeof window === "undefined") {
    action();
    return;
  }
  const x = window.scrollX;
  const y = window.scrollY;
  action();
  const restore = () => {
    if (Math.abs(window.scrollY - y) > 1 || Math.abs(window.scrollX - x) > 1) window.scrollTo(x, y);
  };
  window.requestAnimationFrame(() => {
    restore();
    window.requestAnimationFrame(restore);
  });
}

function Explorer({ result, selectedItemKey, onSelectItem, onOpenInDecisions }: GraphExplorerProps) {
  const reduced = usePrefersReducedMotion();
  const rf = useReactFlow();
  const [, setSearchParams] = useSearchParams();
  const index = useMemo(() => buildIndex(result), [result]);
  const catalogue = useItemCatalogue(result.pair_id);
  const inlineDocument = result.document ?? null;
  const fetchedDocument = useDocument(inlineDocument ? null : result.doc_id || null).data;
  const document_ = inlineDocument ?? fetchedDocument ?? null;
  const sentenceTexts = useMemo(() => new Map((document_?.sentences ?? []).map((sentence) => [sentence.sid, sentence.text])), [document_]);
  const totalSentences = document_?.sentences.length ?? null;
  const names = useMemo(() => makeNames(index, catalogue, sentenceTexts), [index, catalogue, sentenceTexts]);

  const [expanded, setExpanded] = useState<ReadonlySet<string>>(() => new Set());
  const [hiddenNodes, setHiddenNodes] = useState<ReadonlySet<NodeFilterKey>>(() => new Set());
  /** "Show only" line types; empty shows every type. */
  const [onlyLinks, setOnlyLinks] = useState<ReadonlySet<string>>(() => new Set());
  const [view, setView] = useState<View>(initialView);
  const [selection, setSelection] = useState<GxSelection | null>(null);
  const [entering, setEntering] = useState(() => !reduced);
  const [query, setQuery] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [activeHit, setActiveHit] = useState(0);
  const [clearedNote, setClearedNote] = useState("");

  const canvasRef = useRef<HTMLDivElement | null>(null);
  const panelTitleRef = useRef<HTMLHeadingElement | null>(null);
  const viewButtonRefs = useRef<Partial<Record<View, HTMLButtonElement | null>>>({});
  const returnFocusRef = useRef<HTMLElement | { type: "node" | "edge"; id: string } | null>(null);
  const focusPanelRef = useRef(false);
  const pendingCentreRef = useRef<string | null>(null);

  const allLinkKinds = useMemo(() => [...index.changeKinds, ...index.linkKinds], [index]);
  const hiddenLinks = useMemo<ReadonlySet<string>>(
    () => (onlyLinks.size ? new Set(allLinkKinds.filter((kind) => !onlyLinks.has(kind))) : new Set()),
    [onlyLinks, allLinkKinds],
  );
  const layout = useMemo(() => layoutGraph(index, expanded), [index, expanded]);
  const filters = useMemo(() => ({ hiddenNodes, hiddenLinks }), [hiddenNodes, hiddenLinks]);
  const visible = useMemo(() => applyFilters(layout, filters), [layout, filters]);
  const path = useMemo(() => pathForKey(index, selectedItemKey), [index, selectedItemKey]);
  const selectedDecision = selectedItemKey ? (index.decisionByKey.get(selectedItemKey) ?? null) : null;

  const visibleNodeIds = useMemo(() => new Set(visible.nodes.map((node) => node.id)), [visible]);
  const canvasPath = useMemo(() => {
    if (!path) return null;
    const nodes = new Set<string>();
    const edges = new Set<string>();
    for (const id of path.nodes) {
      const canvasId = layout.canvasIdOf(id);
      if (canvasId) nodes.add(canvasId);
    }
    for (const id of path.edges) {
      const canvasId = layout.canvasEdgeOf.get(id);
      if (canvasId) edges.add(canvasId);
    }
    return { nodes, edges };
  }, [path, layout]);

  const activeCanvas = useMemo(() => {
    if (!selection) return null;
    if (selection.type === "node") return { type: "node" as const, id: layout.canvasIdOf(selection.id) };
    return { type: "edge" as const, id: layout.canvasEdgeOf.get(selection.id) ?? (layout.edgeById.has(selection.id) ? selection.id : null) };
  }, [selection, layout]);

  // Entry choreography runs once per mount.
  useEffect(() => {
    if (!entering) return;
    const timer = window.setTimeout(() => setEntering(false), ENTRY_MS);
    return () => window.clearTimeout(timer);
  }, [entering]);
  const playEntry = entering && !reduced;

  const toggleSection = useCallback((sectionId: string) => keepScroll(() => setExpanded((current) => toggle(current, sectionId))), []);

  const openSelection = useCallback((next: GxSelection) => {
    const active = document.activeElement;
    if (active instanceof HTMLElement && !active.closest(".rg-gx-panel")) {
      // Canvas elements re-render while the panel is open: remember them by id, not by DOM node.
      const label = active.closest(".rg-gx-edge-label")?.getAttribute("data-edge-id");
      const node = active.closest(".react-flow__node")?.getAttribute("data-id");
      returnFocusRef.current = label ? { type: "edge", id: label } : node ? { type: "node", id: node } : active;
    }
    focusPanelRef.current = true;
    keepScroll(() => setSelection(next));
  }, []);

  // A newly opened panel takes focus on its heading, so screen readers announce it and Tab continues inside it.
  useEffect(() => {
    if (selection && focusPanelRef.current) {
      focusPanelRef.current = false;
      panelTitleRef.current?.focus({ preventScroll: true });
    }
  }, [selection]);

  // The panel narrows the canvas: bring the selected node back into view once the canvas has resized.
  useEffect(() => {
    if (!selection || selection.type !== "node" || view !== "graph") return;
    const canvasId = layout.canvasIdOf(selection.id);
    const node = canvasId ? layout.nodeById.get(canvasId) : undefined;
    if (!node) return;
    const frame = window.requestAnimationFrame(() => {
      const root = canvasRef.current;
      const element = root ? [...root.querySelectorAll<HTMLElement>(".react-flow__node")].find((el) => el.getAttribute("data-id") === canvasId) : undefined;
      if (!root || !element) return;
      const box = root.getBoundingClientRect();
      const rect = element.getBoundingClientRect();
      if (rect.left < box.left + 16 || rect.right > box.right - 16 || rect.top < box.top + 16 || rect.bottom > box.bottom - 48) {
        void rf.setCenter(node.x + node.width / 2, node.y + node.height / 2, { zoom: rf.getZoom(), duration: reduced ? 0 : 400 });
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, [selection, layout, view, rf, reduced]);

  // ------------------------------------------------------------------ viewport

  const duration = reduced ? 0 : 650;
  const flowBox = useCallback(() => {
    const element = canvasRef.current?.querySelector<HTMLElement>(".react-flow") ?? canvasRef.current;
    const rect = element?.getBoundingClientRect();
    return rect && rect.width > 0 && rect.height > 0 ? { width: rect.width, height: rect.height } : null;
  }, []);
  const applyViewport = useCallback(
    (viewport: Viewport) => void rf.setViewport({ x: viewport.x, y: viewport.y, zoom: viewport.zoom }, { duration }),
    [rf, duration],
  );

  /** Readable start: the whole graph if it fits at a readable zoom, otherwise the top of the three columns. */
  const readableStart = useCallback(() => {
    const box = flowBox();
    if (!box) return;
    const all = boundsOf(visible.nodes);
    if (all) {
      const whole = viewportFor({ ...all, y: all.y - HEADER_OFFSET, height: all.height + HEADER_OFFSET }, box, { padding: 24, maxZoom: 1 });
      if (whole.fits) {
        applyViewport(whole);
        return;
      }
    }
    applyViewport(startViewport(GRAPH_WIDTH, box, HEADER_OFFSET));
  }, [flowBox, visible, applyViewport]);

  /** Centre the highlighted path at a readable zoom; when it is too tall, centre on its items instead of shrinking. */
  const centrePath = useCallback(() => {
    const box = flowBox();
    if (!box || !canvasPath?.nodes.size) return;
    const onPath = [...canvasPath.nodes].filter((id) => visibleNodeIds.has(id)).map((id) => layout.nodeById.get(id)).filter((node): node is LayoutNode => Boolean(node));
    const all = boundsOf(onPath);
    if (!all) return;
    let viewport = viewportFor(all, box);
    if (!viewport.fits) {
      const items = onPath.filter((node) => node.canvasKind === "old" || node.canvasKind === "new" || node.canvasKind === "void");
      const itemBounds = boundsOf(items);
      const itemView = itemBounds ? viewportFor(itemBounds, box) : null;
      if (itemView?.fits) viewport = itemView;
      else {
        const target = items.find((node) => node.canvasKind === "new") ?? items[0] ?? onPath[0];
        if (target) viewport = viewportFor(target, box);
      }
    }
    applyViewport(viewport);
  }, [flowBox, canvasPath, visibleNodeIds, layout, applyViewport]);

  const initialised = useRef(false);
  const onInit = useCallback(() => {
    initialised.current = true;
    if (canvasPath?.nodes.size) centrePath();
    else readableStart();
  }, [canvasPath, centrePath, readableStart]);

  // Centre on the page's decision whenever it changes.
  const lastKey = useRef<string | null>(selectedItemKey);
  useEffect(() => {
    if (!initialised.current || selectedItemKey === lastKey.current) return;
    lastKey.current = selectedItemKey;
    if (view === "graph" && selectedItemKey) centrePath();
  }, [selectedItemKey, centrePath, view]);

  // Centre on a search pick once its section has expanded.
  useEffect(() => {
    const target = pendingCentreRef.current;
    if (!target || view !== "graph") return;
    const node = layout.nodeById.get(target);
    if (!node) return;
    pendingCentreRef.current = null;
    void rf.setCenter(node.x + node.width / 2, node.y + node.height / 2, { zoom: Math.max(rf.getZoom(), 0.9), duration });
  }, [layout, rf, duration, view]);

  // ------------------------------------------------------------------ highlight

  /** Clears the highlighted path: removes `?item=` so every tab agrees nothing is selected. */
  const clearHighlight = useCallback(() => {
    const hadFocus = document.activeElement?.closest(".rg-gx-pathbar") != null;
    keepScroll(() =>
      setSearchParams(
        (current) => {
          const next = new URLSearchParams(current);
          next.delete("item");
          return next;
        },
        { replace: true },
      ),
    );
    setClearedNote("Highlight cleared. Showing the whole graph.");
    if (hadFocus) viewButtonRefs.current[view]?.focus({ preventScroll: true });
  }, [setSearchParams, view]);

  useEffect(() => {
    if (selectedItemKey) setClearedNote("");
  }, [selectedItemKey]);

  const highlightItem = useCallback(
    (key: string) => {
      if (key === selectedItemKey) clearHighlight();
      else keepScroll(() => onSelectItem(key));
    },
    [selectedItemKey, clearHighlight, onSelectItem],
  );

  /** Selects the item and switches the page to the Decisions tab, where its full decision is shown. */
  const openInDecisions = useCallback(
    (key: string) => {
      if (onOpenInDecisions) {
        onOpenInDecisions(key);
        return;
      }
      onSelectItem(key);
      setSearchParams(
        (current) => {
          const next = new URLSearchParams(current);
          next.set("item", key);
          next.delete("tab");
          return next;
        },
        { replace: true },
      );
    },
    [onSelectItem, onOpenInDecisions, setSearchParams],
  );

  // ------------------------------------------------------------------ React Flow elements

  const linkedSentences = index.nodeCounts.document;
  const sentenceCountText =
    totalSentences !== null && totalSentences !== linkedSentences ? `${linkedSentences} of ${totalSentences} sentences linked` : `${linkedSentences} linked sentences`;

  const freshNodes = useMemo<Node[]>(() => {
    const list: Node[] = [];
    const versions: [string, string, number][] = [
      ["Legacy document", `${count(index.sections.length, "section")} · ${sentenceCountText}`, LAYOUT.docX],
      [`${index.oldVersion} checklist`, count(index.nodeCounts.old, "item"), LAYOUT.oldX],
      [`${index.newVersion} checklist`, count(index.nodeCounts.new, "item"), LAYOUT.newX],
    ];
    const columnHasNodes = [0, 1, 2].map((column) => visible.nodes.some((node) => node.column === column));
    const columnTop = [0, 1, 2].map((column) =>
      Math.min(...visible.nodes.filter((node) => node.column === column).map((node) => node.y), Infinity),
    );
    versions.forEach(([title, subtitle, x], column) => {
      if (!columnHasNodes[column]) return;
      const data: GxHeaderData = { title, subtitle, entering: playEntry, delay: column * 140 };
      list.push({
        id: `header:${column}`,
        type: "header",
        position: { x, y: (columnTop[column] ?? 0) - HEADER_OFFSET + 8 },
        data,
        draggable: false,
        selectable: false,
        focusable: false,
        width: column === 0 ? LAYOUT.docW : LAYOUT.itemW,
        height: 52,
      });
    });

    for (const node of visible.nodes) {
      const raw = index.nodes.get(node.id);
      const section = node.canvasKind === "section" ? index.sections.find((entry) => entry.id === node.id) : undefined;
      let state: VisualState = "normal";
      if (canvasPath) state = canvasPath.nodes.has(node.id) ? "path" : "dim";
      else if (visible.muted.has(node.id)) state = "muted";
      const { decision, extra } = primaryDecision(index, node);
      const decisionLabel = decision ? names.decisionLabel(decision) : null;
      let title = raw?.label ?? node.id;
      let subtitle = "";
      let tooltip = names.short(node.id);
      let aria = "";
      if (node.canvasKind === "old" || node.canvasKind === "new") {
        title = names.number(node.id) ?? raw?.label ?? node.id;
        subtitle = names.itemName(node.id) ?? "";
        tooltip = names.withYear(node.id);
        aria = `${names.accessible(node.id)}${decisionLabel ? `. Decision: ${decisionLabel}${decision?.abstained ? ", abstained" : ""}` : ""}`;
      } else if (node.canvasKind === "section" && section) {
        const ids = new Set(section.sentenceIds);
        const links = index.edges.filter((edge) => ids.has(edge.source)).length;
        title = section.name;
        subtitle = `${count(section.sentenceIds.length, "linked sentence")} · ${count(links, "link")}`;
        tooltip = section.name;
        aria = `${section.name}, document section, ${subtitle}, ${node.expanded ? "sentences shown" : "sentences grouped"}`;
      } else if (node.canvasKind === "sentence") {
        const sid = typeof raw?.data.sid === "string" ? raw.data.sid : node.id;
        title = sentenceNumber(sid);
        const text = names.sentenceText(node.id);
        tooltip = `${names.short(node.id)}${text ? `: ${text.length > 160 ? `${text.slice(0, 159)}…` : text}` : ""}`;
        aria = `${names.short(node.id)}${typeof raw?.data.section === "string" ? `, ${raw.data.section}` : ""}`;
      } else if (node.canvasKind === "pattern") {
        title = "Outdated wording";
        subtitle = raw?.label ?? "";
        tooltip = raw?.label ?? "Outdated wording";
        aria = `Outdated-wording check: ${raw?.label ?? ""}`;
      } else if (node.canvasKind === "void") {
        const n = index.edges.filter((edge) => edge.source === node.id || edge.target === node.id).length;
        title = raw?.label ?? node.id;
        subtitle = node.id === "void:added" ? `${count(n, "added item")}` : `${count(n, "removed item")}`;
        tooltip = title;
        aria = `${title}, ${subtitle}`;
      } else {
        aria = `${title}, ${raw?.kind ?? "node"}`;
      }
      const active = activeCanvas?.type === "node" && activeCanvas.id === node.id;
      const data: GxNodeData = {
        layout: node,
        title,
        subtitle,
        decision,
        decisionLabel,
        extraDecisions: extra,
        tooltip,
        state,
        active,
        entering: playEntry,
        delay: node.column * 140 + Math.min(node.row, 14) * 26 + 60,
        onToggleSection: toggleSection,
      };
      list.push({
        id: node.id,
        type: node.canvasKind === "section" ? "section" : node.canvasKind === "sentence" ? "sentence" : "item",
        position: { x: node.x, y: node.y },
        data,
        draggable: false,
        selectable: false,
        width: node.width,
        height: node.height,
        ariaLabel: `${aria}${state === "path" ? ". On the highlighted path" : ""}`,
        domAttributes: active ? { "aria-current": "true" } : undefined,
        zIndex: state === "path" ? 2 : 1,
      });
    }
    return list;
  }, [index, names, visible, canvasPath, activeCanvas, playEntry, toggleSection, sentenceCountText]);
  const [nodeCache] = useState(() => new Map<string, Node>());
  const nodes = useMemo(() => reuseUnchanged(nodeCache, freshNodes), [nodeCache, freshNodes]);

  const openEdge = useCallback((edgeId: string) => openSelection({ type: "edge", id: edgeId }), [openSelection]);

  const freshEdges = useMemo<Edge[]>(() => {
    const activeNode = activeCanvas?.type === "node" ? activeCanvas.id : null;
    return visible.edges.map((edge) => {
      const onPath = canvasPath?.edges.has(edge.id) ?? false;
      let state: VisualState = "normal";
      if (canvasPath) state = onPath ? "path" : "dim";
      const active = (activeCanvas?.type === "edge" && activeCanvas.id === edge.id) || edge.source === activeNode || edge.target === activeNode;
      const color = linkColor(edge.kind);
      const n = edge.members.length;
      const strokeWidth = edge.isChange ? 2 : Math.min(1 + Math.log2(n) * 0.75, 4);
      const sourceColumn = layout.nodeById.get(edge.source)?.column ?? 0;
      const ends = `from ${names.withYear(edge.source)} to ${names.withYear(edge.target)}`;
      const data: GxEdgeData = {
        layout: edge,
        state,
        active,
        entering: playEntry,
        delay: sourceColumn * 140 + 420,
        pulse: onPath && !reduced ? (edge.isChange ? 0.55 : 0) : null,
        label: edge.isChange ? linkLabel(edge.kind) : null,
        labelAria: `${linkLabel(edge.kind)}, ${ends}${onPath ? ", on the highlighted path" : ""}. Open details`,
        strokeWidth,
        onOpen: openEdge,
      };
      return {
        id: edge.id,
        type: "gx",
        source: edge.source,
        target: edge.target,
        data,
        selectable: false,
        focusable: false,
        zIndex: onPath ? 1 : 0,
        markerEnd: edge.isChange ? { type: MarkerType.ArrowClosed, color, width: 16, height: 16, strokeWidth: 1 } : undefined,
        ariaLabel: `${linkLabel(edge.kind)}${n > 1 ? ` (${n} links)` : ""}, ${ends}`,
      };
    });
  }, [visible, canvasPath, activeCanvas, names, layout, playEntry, reduced, openEdge]);
  const [edgeCache] = useState(() => new Map<string, Edge>());
  const edges = useMemo(() => reuseUnchanged(edgeCache, freshEdges), [edgeCache, freshEdges]);

  // ------------------------------------------------------------------ keyboard

  /** Focus a canvas node (`node`) or a mapping line's label (`edge`) without scrolling the page. */
  const focusTarget = useCallback(
    (target: { type: "node" | "edge"; id: string }) => {
      const root = canvasRef.current;
      if (!root) return;
      if (target.type === "node") {
        // React Flow pans to a focused node itself (autoPanOnNodeFocus); the page must not scroll.
        [...root.querySelectorAll<HTMLElement>(".react-flow__node")].find((el) => el.getAttribute("data-id") === target.id)?.focus({ preventScroll: true });
        return;
      }
      const label = [...root.querySelectorAll<HTMLElement>(".rg-gx-edge-label")].find((el) => el.getAttribute("data-edge-id") === target.id);
      if (!label) return;
      label.focus({ preventScroll: true });
      const box = root.getBoundingClientRect();
      const rect = label.getBoundingClientRect();
      const edge = layout.edgeById.get(target.id);
      const a = edge ? layout.nodeById.get(edge.source) : undefined;
      const b = edge ? layout.nodeById.get(edge.target) : undefined;
      const outside = rect.left < box.left + 24 || rect.right > box.right - 24 || rect.top < box.top + 24 || rect.bottom > box.bottom - 60;
      if (outside && a && b) {
        void rf.setCenter((a.x + a.width + b.x) / 2, (a.y + a.height / 2 + b.y + b.height / 2) / 2, { zoom: rf.getZoom(), duration });
      }
    },
    [layout, rf, duration],
  );

  /** Mapping lines in reading order (by new item, then old item), for Up/Down between line labels. */
  const changeOrder = useMemo(() => {
    const y = (id: string) => layout.nodeById.get(id)?.y ?? 0;
    return visible.edges.filter((edge) => edge.isChange).sort((a, b) => y(a.target) - y(b.target) || y(a.source) - y(b.source));
  }, [visible, layout]);

  /**
   * Arrow keys walk the graph: Up/Down within a column (or between mapping lines), Right/Left along
   * links. From an item, Right/Left stops on its mapping line first, so lines are reachable without
   * putting dozens of them in the Tab order.
   */
  const step = useCallback(
    (from: { type: "node" | "edge"; id: string }, key: string): { type: "node" | "edge"; id: string } | null => {
      if (from.type === "edge") {
        const edge = layout.edgeById.get(from.id);
        if (!edge) return null;
        if (key === "ArrowRight") return { type: "node", id: edge.target };
        if (key === "ArrowLeft") return { type: "node", id: edge.source };
        const at = changeOrder.findIndex((entry) => entry.id === from.id);
        const next = changeOrder[at + (key === "ArrowDown" ? 1 : -1)];
        return next ? { type: "edge", id: next.id } : null;
      }
      const node = layout.nodeById.get(from.id);
      if (!node) return null;
      const near = (a: LayoutNode, b: LayoutNode) => Math.abs(a.y - node.y) - Math.abs(b.y - node.y);
      const inColumn = (column: number) => visible.nodes.filter((entry) => entry.column === column);
      if (key === "ArrowUp" || key === "ArrowDown") {
        const column = inColumn(node.column);
        const at = column.findIndex((entry) => entry.id === from.id);
        const next = column[at + (key === "ArrowDown" ? 1 : -1)];
        return next ? { type: "node", id: next.id } : null;
      }
      const forward = key === "ArrowRight";
      const links = visible.edges.filter((edge) => (forward ? edge.source === from.id : edge.target === from.id));
      const far = (edge: (typeof links)[number]) => layout.nodeById.get(forward ? edge.target : edge.source);
      const changes = links.filter((edge) => edge.isChange).sort((a, b) => near(far(a)!, far(b)!));
      if (changes[0]) return { type: "edge", id: changes[0].id };
      const adjacent = node.column + (forward ? 1 : -1);
      const linked = links
        .map(far)
        .filter((entry): entry is LayoutNode => Boolean(entry))
        .sort((a, b) => Number(a.column !== adjacent) - Number(b.column !== adjacent) || near(a, b));
      if (linked[0]) return { type: "node", id: linked[0].id };
      const column = inColumn(adjacent).sort(near);
      return column[0] ? { type: "node", id: column[0].id } : null;
    },
    [layout, visible, changeOrder],
  );

  const restoreFocusRef = useRef(false);
  const panelOpenRef = useRef(false);
  useEffect(() => {
    panelOpenRef.current = selection !== null;
  }, [selection]);
  const closePanel = useCallback((restoreFocus = true) => {
    restoreFocusRef.current = restoreFocus;
    keepScroll(() => setSelection(null));
  }, []);

  // Return focus to whatever opened the panel, once the panel has left the DOM.
  useEffect(() => {
    if (selection || !restoreFocusRef.current) return;
    restoreFocusRef.current = false;
    const target = returnFocusRef.current;
    if (target instanceof HTMLElement) {
      if (target.isConnected) target.focus({ preventScroll: true });
      return;
    }
    if (!target) {
      canvasRef.current?.querySelector<HTMLElement>(".react-flow__node[tabindex='0']")?.focus({ preventScroll: true });
      return;
    }
    // React Flow re-measures after the canvas widens and redraws edge labels, which drops focus to
    // the body. For a second, put focus back whenever it has fallen to the body; stop as soon as the
    // user moves it anywhere else or a panel reopens. Not cancelled on re-render on purpose.
    const attribute = target.type === "edge" ? "data-edge-id" : "data-id";
    let tries = 0;
    const attempt = () => {
      if (panelOpenRef.current) return;
      const active = document.activeElement;
      const onTarget = active?.getAttribute(attribute) === target.id;
      const lost = !active || active === document.body;
      if (!onTarget && !lost && tries > 0) return;
      if (!onTarget) focusTarget(target);
      if (tries++ < 20) window.setTimeout(attempt, 50);
    };
    attempt();
  }, [selection, focusTarget]);

  const onCanvasKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    const target = event.target as HTMLElement;
    const label = target.closest?.(".rg-gx-edge-label");
    const nodeElement = label ? null : target.closest?.(".react-flow__node");
    const from = label
      ? { type: "edge" as const, id: label.getAttribute("data-edge-id") ?? "" }
      : { type: "node" as const, id: nodeElement?.getAttribute("data-id") ?? "" };
    if (!from.id || from.id.startsWith("header:")) return;
    if (from.type === "node" && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      openSelection({ type: "node", id: from.id });
      return;
    }
    if (event.key === "ArrowUp" || event.key === "ArrowDown" || event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      event.stopPropagation();
      const next = step(from, event.key);
      if (next) focusTarget(next);
    }
  };

  /** Escape closes the open panel first; with no panel open it clears the highlighted path. */
  const onRootKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key !== "Escape" || event.defaultPrevented) return;
    if (selection) {
      event.preventDefault();
      closePanel(true);
    } else if (selectedItemKey) {
      event.preventDefault();
      clearHighlight();
    }
  };

  // Clicking empty canvas leaves focus on the page body, where the root handler never sees Escape.
  // Handle that case too, so Escape always clears what the graph shows.
  const escapeRef = useRef<() => boolean>(() => false);
  escapeRef.current = () => {
    if (selection) {
      closePanel(true);
      return true;
    }
    if (selectedItemKey) {
      clearHighlight();
      return true;
    }
    return false;
  };
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      // Leave Escape to text fields and open dialogs; anywhere else on the page it clears the graph.
      const active = document.activeElement;
      if (active instanceof HTMLElement && (active.closest("input, textarea, select, [contenteditable='true'], dialog") || active.isContentEditable)) return;
      if (escapeRef.current()) event.preventDefault();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  // ------------------------------------------------------------------ search

  const hits = useMemo(() => searchGraph(index, query, 8, names), [index, query, names]);
  const pickHit = (hit: SearchHit) => {
    setQuery("");
    setSearchOpen(false);
    setActiveHit(0);
    if (hit.type === "node") {
      const section = index.sectionOfSentence.get(hit.id);
      if (section && !expanded.has(section)) setExpanded((current) => new Set(current).add(section));
      const key = nodeFilterOf(index, hit.id);
      if (key && hiddenNodes.has(key)) setHiddenNodes((current) => toggle(current, key));
      pendingCentreRef.current = hit.id;
      if (layout.nodeById.has(hit.id)) {
        const node = layout.nodeById.get(hit.id);
        if (node && view === "graph") {
          pendingCentreRef.current = null;
          void rf.setCenter(node.x + node.width / 2, node.y + node.height / 2, { zoom: Math.max(rf.getZoom(), 0.9), duration });
        }
      }
    } else if (onlyLinks.size) {
      const kind = index.edgeById.get(hit.id)?.kind;
      if (kind && !onlyLinks.has(kind)) setOnlyLinks(new Set());
    }
    openSelection({ type: hit.type, id: hit.id });
  };
  const onSearchKeyDown = (event: ReactKeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown" && hits.length) {
      event.preventDefault();
      setSearchOpen(true);
      setActiveHit((value) => (value + 1) % hits.length);
    } else if (event.key === "ArrowUp" && hits.length) {
      event.preventDefault();
      setActiveHit((value) => (value - 1 + hits.length) % hits.length);
    } else if (event.key === "Enter") {
      const hit = hits[activeHit] ?? hits[0];
      if (hit) {
        event.preventDefault();
        pickHit(hit);
      }
    } else if (event.key === "Escape" && (searchOpen || query)) {
      event.preventDefault();
      event.stopPropagation();
      setQuery("");
      setSearchOpen(false);
    }
  };

  // ------------------------------------------------------------------ summaries

  const governance = useMemo(() => {
    const changes = index.edges.filter((edge) => edge.isChange);
    const statuses = new Map<string, number>();
    let pending = 0;
    for (const edge of changes) {
      const status = typeof edge.data.review_status === "string" ? edge.data.review_status : "not recorded";
      statuses.set(status, (statuses.get(status) ?? 0) + 1);
      if (edge.data.pending_adjudication === true) pending += 1;
    }
    return { total: changes.length, statuses: [...statuses], pending };
  }, [index]);

  const anyFilter = hiddenNodes.size > 0 || onlyLinks.size > 0;
  const nodeFilters: [NodeFilterKey, string, string, number][] = (
    [
      ["document", "Document", sentenceCountText, index.nodeCounts.document],
      ["old", `${index.oldVersion} items`, String(index.nodeCounts.old), index.nodeCounts.old],
      ["new", `${index.newVersion} items`, String(index.nodeCounts.new), index.nodeCounts.new],
      ["pattern", "Outdated-wording checks", String(index.nodeCounts.pattern), index.nodeCounts.pattern],
    ] as [NodeFilterKey, string, string, number][]
  ).filter(([, , , n]) => n > 0);
  const allExpanded = index.sections.length > 0 && index.sections.every((section) => expanded.has(section.id));
  const onlyText = [...onlyLinks].map(linkLabel).join(", ");

  const pathName = selectedDecision ? names.decision(selectedDecision) : (selectedItemKey ?? "");
  const pathAccessible = selectedDecision ? names.decisionAccessible(selectedDecision) : pathName;
  const hasPath = Boolean(path && canvasPath?.nodes.size);
  const pathText = selectedItemKey
    ? hasPath && canvasPath
      ? `Highlighting the path for ${pathAccessible}: ${count(canvasPath.nodes.size, "node")} and ${count(canvasPath.edges.size, "link")}. Everything else is grey. Press Escape or Clear highlight to show the whole graph.`
      : `${pathAccessible} has no path in this graph.`
    : clearedNote;
  const selectionText = selection
    ? `Details open: ${selectionTitle(index, names, selection, layout.edgeById.get(selection.id)?.kind ?? null)}.`
    : "";

  const empty = index.nodes.size === 0;
  const setViewKeepingScroll = (next: View) => keepScroll(() => setView(next));

  return (
    <div className="rg-gx" data-view={view} onKeyDown={onRootKeyDown}>
      <div className="rg-gx-toolbar">
        <div className="rg-gx-viewpick">
          <span className="rg-gx-filter-label" id="rg-gx-view-label">Show as</span>
          <div className="rg-gx-views" role="group" aria-labelledby="rg-gx-view-label">
            <button
              ref={(node) => {
                viewButtonRefs.current.graph = node;
              }}
              type="button"
              className="rg-gx-view"
              aria-pressed={view === "graph"}
              onClick={() => setViewKeepingScroll("graph")}
            >
              <Network width={16} height={16} aria-hidden="true" />
              Graph
            </button>
            <button
              ref={(node) => {
                viewButtonRefs.current.list = node;
              }}
              type="button"
              className="rg-gx-view"
              aria-pressed={view === "list"}
              onClick={() => setViewKeepingScroll("list")}
            >
              <List width={16} height={16} aria-hidden="true" />
              List
            </button>
          </div>
        </div>

        <div className="rg-gx-search">
          <Search width={16} height={16} aria-hidden="true" className="rg-gx-search-icon" />
          <input
            type="search"
            role="combobox"
            aria-label="Find in graph"
            aria-autocomplete="list"
            aria-expanded={searchOpen && query.trim().length > 0}
            aria-controls="rg-gx-search-list"
            aria-activedescendant={searchOpen && hits[activeHit] ? `rg-gx-hit-${activeHit}` : undefined}
            placeholder="Find an item number or name, a section or a sentence"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setSearchOpen(true);
              setActiveHit(0);
            }}
            onFocus={() => setSearchOpen(true)}
            onBlur={() => setSearchOpen(false)}
            onKeyDown={onSearchKeyDown}
          />
          {searchOpen && query.trim() ? (
            hits.length ? (
              <ul id="rg-gx-search-list" role="listbox" className="rg-gx-hits" aria-label="Matches">
                {hits.map((hit, i) => (
                  <li
                    key={`${hit.type}:${hit.id}`}
                    id={`rg-gx-hit-${i}`}
                    role="option"
                    aria-selected={i === activeHit}
                    className="rg-gx-hit"
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => pickHit(hit)}
                  >
                    <span className="rg-gx-hit-label">{hit.label}</span>
                    <span className="rg-gx-hit-detail">{hit.detail}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p id="rg-gx-search-list" className="rg-gx-hits rg-gx-hits-empty" role="status">
                Nothing matches &ldquo;{query.trim()}&rdquo;.
              </p>
            )
          ) : null}
        </div>

        {index.sections.length && view === "graph" ? (
          <button
            type="button"
            className="rg-gx-tool"
            onClick={() => keepScroll(() => setExpanded(allExpanded ? new Set() : new Set(index.sections.map((section) => section.id))))}
          >
            {allExpanded ? "Group sentences by section" : `Show the ${index.nodeCounts.document} linked sentences`}
          </button>
        ) : null}
      </div>

      {!empty ? (
        <div className="rg-gx-filters">
          <div className="rg-gx-filter-group" role="group" aria-labelledby="rg-gx-columns-label">
            <span className="rg-gx-filter-label" id="rg-gx-columns-label">Columns</span>
            {nodeFilters.map(([key, text, countText]) => {
              const shown = !hiddenNodes.has(key);
              return (
                <button
                  key={key}
                  type="button"
                  className="rg-gx-chip"
                  data-kind={key}
                  aria-pressed={shown}
                  title={shown ? `Hide ${text.toLowerCase()}` : `Show ${text.toLowerCase()}`}
                  onClick={() => setHiddenNodes((current) => toggle(current, key))}
                >
                  {shown ? <Check width={14} height={14} aria-hidden="true" className="rg-gx-chip-check" /> : <span className="rg-gx-chip-node" data-kind={key} aria-hidden="true" />}
                  {text}
                  <span className="rg-gx-chip-count">{countText}</span>
                </button>
              );
            })}
          </div>
          {allLinkKinds.length ? (
            <div className="rg-gx-filter-row">
              <span className="rg-gx-filter-label" aria-hidden="true">Show only</span>
              {index.changeKinds.length ? (
                <div className="rg-gx-filter-group" role="group" aria-label="Show only these mapping types">
                  {index.changeKinds.map((kind) => (
                    <LinkChip key={kind} kind={kind} n={index.linkCounts.get(kind) ?? 0} selected={onlyLinks.has(kind)} onToggle={() => setOnlyLinks((current) => toggle(current, kind))} />
                  ))}
                </div>
              ) : null}
              {index.linkKinds.length ? (
                <div className="rg-gx-filter-group" role="group" aria-label="Show only these sentence links">
                  {index.linkKinds.map((kind) => (
                    <LinkChip key={kind} kind={kind} n={index.linkCounts.get(kind) ?? 0} selected={onlyLinks.has(kind)} onToggle={() => setOnlyLinks((current) => toggle(current, kind))} />
                  ))}
                </div>
              ) : null}
            </div>
          ) : null}
          {anyFilter ? (
            <p className="rg-gx-filter-note" role="status">
              {onlyLinks.size ? `Showing only: ${onlyText}. Other lines are hidden.` : "Some columns are hidden."}{" "}
              <button
                type="button"
                className="rg-link-button rg-gx-reset"
                onClick={() => {
                  setHiddenNodes(new Set());
                  setOnlyLinks(new Set());
                }}
              >
                Show all
              </button>
            </p>
          ) : null}
        </div>
      ) : null}

      {governance.total || index.nodeCounts.document ? (
        <p className="rg-gx-governance">
          {governance.total ? (
            <>
              <strong>{count(governance.total, "mapping line")}</strong> join old items to new items, from the official alignment table:{" "}
              {governance.statuses.map(([status, n]) => `${n} ${(REVIEW_STATUS_TEXT[status]?.label ?? status).toLowerCase()}`).join(", ")}
              {governance.pending ? `; ${governance.pending} waiting for team review, so for now they can flag an item for review but not decide it` : ""}.{" "}
            </>
          ) : null}
          {index.nodeCounts.document ? (
            <>
              The graph draws only the <strong>{index.nodeCounts.document}</strong> sentences the analysis links to
              {totalSentences !== null ? `, out of ${totalSentences} in the document` : ""}. Sentence links come from automated tagging and
              are suggestions only.
            </>
          ) : null}
        </p>
      ) : null}

      {selectedItemKey && !empty ? (
        <div className="rg-gx-pathbar" role="region" aria-label="Highlighted path">
          <span className="rg-gx-pulse-dot" aria-hidden="true" />
          <p className="rg-gx-pathbar-text">
            {hasPath ? (
              <>
                Path for <strong>{pathName}</strong>
                {selectedDecision ? ` · ${names.decisionLabel(selectedDecision)}` : ""}
                <span className="rg-gx-pathbar-note">
                  {view === "graph" ? (
                    <>
                      <span className="rg-gx-grey-swatch" aria-hidden="true" /> Grey: not on this item&rsquo;s path.
                    </>
                  ) : (
                    "Rows on this item’s path are marked “On path”."
                  )}
                </span>
              </>
            ) : (
              <>No path for {pathName} in this graph.</>
            )}
          </p>
          <div className="rg-gx-pathbar-actions">
            {hasPath && view === "graph" ? (
              <button type="button" className="rg-gx-tool rg-gx-tool-small" onClick={centrePath}>
                <PositionIcon width={16} height={16} aria-hidden="true" />
                Centre path
              </button>
            ) : null}
            <button type="button" className="rg-gx-tool rg-gx-tool-small" onClick={clearHighlight} aria-keyshortcuts="Escape">
              <Xmark width={16} height={16} aria-hidden="true" />
              Clear highlight
            </button>
          </div>
        </div>
      ) : null}

      <div className="rg-gx-stage" data-panel={selection ? "open" : undefined}>
        {empty ? (
          <div className="rg-gx-empty">
            <p className="rg-gx-empty-title">This result carries no version graph.</p>
            <p className="rg-muted">The system that produced it returned no graph nodes, so there is nothing to draw or list.</p>
          </div>
        ) : view === "graph" ? (
          <div className="rg-gx-canvas" ref={canvasRef} onKeyDownCapture={onCanvasKeyDown} data-entering={playEntry || undefined}>
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              edgeTypes={edgeTypes}
              onInit={onInit}
              onNodeClick={(_, node) => {
                if (!node.id.startsWith("header:")) openSelection({ type: "node", id: node.id });
              }}
              onEdgeClick={(_, edge) => openSelection({ type: "edge", id: edge.id })}
              onPaneClick={() => (selection ? closePanel(false) : undefined)}
              nodesDraggable={false}
              nodesConnectable={false}
              elementsSelectable={false}
              nodesFocusable
              edgesFocusable={false}
              // The plain mouse wheel scrolls the page; Ctrl + wheel or a pinch zooms; dragging pans.
              preventScrolling={false}
              panOnScroll={false}
              zoomOnScroll={false}
              zoomOnPinch
              zoomOnDoubleClick={false}
              deleteKeyCode={null}
              selectionKeyCode={null}
              multiSelectionKeyCode={null}
              minZoom={MIN_ZOOM}
              maxZoom={MAX_ZOOM}
              ariaLabelConfig={ARIA_LABELS}
              proOptions={{ hideAttribution: false }}
              attributionPosition="bottom-right"
              aria-label="Version graph canvas"
            >
              <Background variant={BackgroundVariant.Dots} gap={22} size={1.3} color="#CDBDB2" />
              <Panel position="bottom-left" className="rg-gx-zoom">
                <button type="button" className="rg-gx-zoom-btn" onClick={() => void rf.zoomIn({ duration: reduced ? 0 : 200 })} aria-label="Zoom in" title="Zoom in">
                  <ZoomIn width={18} height={18} aria-hidden="true" />
                </button>
                <button type="button" className="rg-gx-zoom-btn" onClick={() => void rf.zoomOut({ duration: reduced ? 0 : 200 })} aria-label="Zoom out" title="Zoom out">
                  <ZoomOut width={18} height={18} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="rg-gx-zoom-btn"
                  onClick={hasPath ? centrePath : readableStart}
                  aria-label={hasPath ? "Reset view to the highlighted path" : "Reset view to the top of the graph"}
                  title={hasPath ? "Reset view to the highlighted path" : "Reset view to the top of the graph"}
                >
                  <Frame width={18} height={18} aria-hidden="true" />
                </button>
              </Panel>
              {selection ? null : (
                <MiniMap
                  className="rg-gx-minimap"
                  width={168}
                  height={112}
                  pannable
                  ariaLabel="Mini map of the version graph"
                  nodeColor={(node) => minimapColor(node as Node<GxNodeData>)}
                  nodeStrokeWidth={0}
                  maskColor="rgb(243 232 223 / 72%)"
                  bgColor="#FFFCF8"
                />
              )}
            </ReactFlow>
            <p className="rg-gx-keys">
              Drag to move · <kbd>Ctrl</kbd> + scroll or pinch to zoom · <kbd>Tab</kbd> to a node, arrows walk the graph, <kbd>Enter</kbd> opens
              details, <kbd>Esc</kbd> closes details, then clears the highlight · Prefer a table? Choose <strong>List</strong> above.
            </p>
          </div>
        ) : (
          <GraphListView index={index} names={names} filters={filters} path={path} selection={selection} onSelect={(next) => openSelection(next)} />
        )}

        {selection ? (
          <PropertiesPanel
            key={`${selection.type}:${selection.id}`}
            index={index}
            layout={layout}
            names={names}
            selection={selection}
            selectedItemKey={selectedItemKey}
            titleRef={panelTitleRef}
            onClose={() => closePanel(true)}
            onSelect={(next) => openSelection(next)}
            onHighlightItem={highlightItem}
            onOpenInDecisions={openInDecisions}
            onToggleSection={toggleSection}
          />
        ) : null}
      </div>

      <p className="rg-sr-only" aria-live="polite" data-testid="graph-path-status">
        {pathText}
      </p>
      <p className="rg-sr-only" aria-live="polite" data-testid="graph-selection-status">
        {selectionText}
      </p>
    </div>
  );
}

function LinkChip({ kind, n, selected, onToggle }: { kind: string; n: number; selected: boolean; onToggle: () => void }) {
  return (
    <button type="button" className="rg-gx-chip rg-gx-chip-only" aria-pressed={selected} onClick={onToggle}>
      <span className="rg-gx-chip-line" data-link={kind} style={{ color: linkColor(kind) }} aria-hidden="true" />
      {linkLabel(kind)}
      <span className="rg-gx-chip-count">{n}</span>
    </button>
  );
}

function shallowEqual(a: Record<string, unknown> | undefined, b: Record<string, unknown> | undefined): boolean {
  if (a === b) return true;
  if (!a || !b) return false;
  const keys = Object.keys(a);
  if (keys.length !== Object.keys(b).length) return false;
  return keys.every((key) => Object.is(a[key], b[key]));
}

/**
 * Keep the previous object for every node or edge whose fields did not change, so React Flow
 * re-renders only what a selection, filter or path change actually touched (smooth at 600 nodes).
 */
function reuseUnchanged<T extends { id: string; data?: Record<string, unknown> }>(cache: Map<string, T>, fresh: T[]): T[] {
  const seen = new Set<string>();
  const out = fresh.map((item) => {
    seen.add(item.id);
    const previous = cache.get(item.id);
    if (previous) {
      const { data: prevData, ...prevRest } = previous;
      const { data: nextData, ...nextRest } = item;
      if (shallowEqual(prevData, nextData) && sameShape(prevRest, nextRest)) return previous;
    }
    cache.set(item.id, item);
    return item;
  });
  for (const id of cache.keys()) if (!seen.has(id)) cache.delete(id);
  return out;
}

function sameShape(a: Record<string, unknown>, b: Record<string, unknown>): boolean {
  const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
  for (const key of keys) {
    const x = a[key];
    const y = b[key];
    if (Object.is(x, y)) continue;
    if (x && y && typeof x === "object" && typeof y === "object" && shallowEqual(x as Record<string, unknown>, y as Record<string, unknown>)) continue;
    return false;
  }
  return true;
}

function nodeFilterOf(index: GraphIndex, id: string): NodeFilterKey | null {
  if (index.sections.some((section) => section.id === id)) return "document";
  const node = index.nodes.get(id);
  if (!node) return null;
  if (node.canvasKind === "sentence") return "document";
  if (node.canvasKind === "old" || node.id === "void:added") return "old";
  if (node.canvasKind === "new" || node.id === "void:removed") return "new";
  if (node.canvasKind === "pattern") return "pattern";
  return null;
}

const TONE_FILL: Record<string, string> = {
  ok: "#7FB8A3",
  info: "#A78C84",
  warn: "#E3A66A",
  danger: "#D98A80",
  review: "#766358",
};

function minimapColor(node: Node<GxNodeData>): string {
  if (node.type === "header") return "transparent";
  const data = node.data;
  if (data?.decision) {
    return TONE_FILL[DECISION_TONE[data.decision.decision]] ?? "#C9B8AD";
  }
  if (data?.layout?.canvasKind === "section" || data?.layout?.canvasKind === "sentence") return "#DCCDC2";
  return "#C9B8AD";
}

/**
 * How graph nodes are named for people: checklist items by number and name ("14a · Eligibility
 * criteria"), sentences by number ("Sentence 188"), sections by their heading. Internal ids stay in
 * the panel's "Technical details". Names come from the pair's checklist data (items.ts); while it
 * loads, or for an id the data does not list, items fall back to their number.
 */
import { decisionHeading, itemAccessible, itemName, itemRequirement, itemShort, itemWithYear, parseItemId, type ItemCatalogue } from "../../items";
import { displayDecision } from "../../plain";
import type { ItemDecision } from "../../types";
import type { GraphIndex, RawNode } from "./model";

export interface GraphNames {
  /** Canvas and list label: "14a · Eligibility criteria", "Sentence 188", a section heading. */
  short: (id: string) => string;
  /** Label where both checklist versions appear side by side: "2013 item 7 · Objectives". */
  withYear: (id: string) => string;
  /** Screen-reader name: "SPIRIT 2025 item 14a, Eligibility criteria". */
  accessible: (id: string) => string;
  /** Item number alone ("14a"), or null for non-item nodes. */
  number: (id: string) => string | null;
  /** Checklist item name ("Eligibility criteria"), or null when unknown. */
  itemName: (id: string) => string | null;
  /** The checklist's requirement text for an item node, or null. */
  requirement: (id: string) => string | null;
  /** Item id ("SPIRIT-2025:14a") of an item node, or null. */
  itemId: (id: string) => string | null;
  /** The document's text for a sentence node, when the document is loaded. */
  sentenceText: (id: string) => string | null;
  /** Heading of a decision's item, as on the Decisions tab. */
  decision: (decision: ItemDecision) => string;
  decisionAccessible: (decision: ItemDecision) => string;
  /** Plain decision label ("Reuse in new location", "No matching 2025 item"). */
  decisionLabel: (decision: ItemDecision) => string;
}

/** "s0188" → "188"; other ids are kept as they are. */
export function sentenceNumber(sid: string): string {
  const match = /^s0*(\d+)$/i.exec(sid.replace(/^sent:/, ""));
  return match?.[1] ?? sid.replace(/^sent:/, "");
}

export function itemIdOfNode(node: RawNode | undefined): string | null {
  if (!node || (node.canvasKind !== "old" && node.canvasKind !== "new")) return null;
  if (typeof node.data.item_id === "string" && node.data.item_id) return node.data.item_id;
  const bare = node.graphId.replace(/^(old|new):/, "");
  return parseItemId(bare) ? bare.replace(" ", ":") : null;
}

export function makeNames(
  index: Pick<GraphIndex, "nodes" | "sections" | "newVersion">,
  catalogue: ItemCatalogue,
  sentences: ReadonlyMap<string, string> = new Map(),
): GraphNames {
  const sectionName = (id: string) => index.sections.find((entry) => entry.id === id)?.name ?? null;
  const sidOf = (node: RawNode) => (typeof node.data.sid === "string" ? node.data.sid : node.graphId.replace(/^sent:/, ""));
  const itemId = (id: string) => itemIdOfNode(index.nodes.get(id));

  const base = (id: string, item: (itemId: string) => string): string => {
    const section = sectionName(id);
    if (section) return section;
    const node = index.nodes.get(id);
    if (!node) return id;
    const ref = itemIdOfNode(node);
    if (ref) return item(ref);
    if (node.canvasKind === "sentence") return `Sentence ${sentenceNumber(sidOf(node))}`;
    if (node.canvasKind === "pattern") return `Outdated wording: ${node.label}`;
    return node.label;
  };

  return {
    short: (id) => base(id, (ref) => itemShort(ref, catalogue)),
    withYear: (id) => base(id, (ref) => itemWithYear(ref, catalogue)),
    accessible: (id) => base(id, (ref) => itemAccessible(ref, catalogue)),
    number: (id) => {
      const ref = itemId(id);
      return ref ? (parseItemId(ref)?.number ?? ref) : null;
    },
    itemName: (id) => itemName(itemId(id), catalogue),
    requirement: (id) => itemRequirement(itemId(id), catalogue),
    itemId,
    sentenceText: (id) => {
      const node = index.nodes.get(id);
      return node?.canvasKind === "sentence" ? (sentences.get(sidOf(node)) ?? null) : null;
    },
    decision: (decision) => decisionHeading(decision, catalogue, index.newVersion).text,
    decisionAccessible: (decision) => decisionHeading(decision, catalogue, index.newVersion).accessible,
    decisionLabel: (decision) => displayDecision(decision).label,
  };
}

/**
 * Guideline item names for display.
 *
 * Item ids such as "SPIRIT-2025:14a" are internal. People recognise items by number and short name
 * ("14a · Eligibility criteria"). Names come from the pair's checklist data (`GET /pairs/{pair_id}`,
 * CC BY item text in data/guidelines), never from code. While the pair loads, or for an id the data
 * does not list, every helper falls back to the number alone, so nothing breaks without names.
 */
import { useMemo } from "react";

import { usePair } from "./hooks";
import type { GuidelineItem, ItemDecision, PairDetail } from "./types";

export type ItemCatalogue = ReadonlyMap<string, GuidelineItem>;

const EMPTY: ItemCatalogue = new Map();

export function buildCatalogue(pair: Pick<PairDetail, "items_old" | "items_new"> | null | undefined): ItemCatalogue {
  if (!pair) return EMPTY;
  const map = new Map<string, GuidelineItem>();
  for (const item of [...(pair.items_old ?? []), ...(pair.items_new ?? [])]) map.set(item.id, item);
  return map;
}

/** The item catalogue of a pair; empty (never undefined) while loading or when the API has no names. */
export function useItemCatalogue(pairId: string | null | undefined): ItemCatalogue {
  const pair = usePair(pairId ?? null).data;
  return useMemo(() => buildCatalogue(pair), [pair]);
}

export interface ItemRef {
  /** "SPIRIT" */
  guideline: string;
  /** "2025" */
  year: string;
  /** "14a" */
  number: string;
}

/** Parses "SPIRIT-2025:14a" (and the rationale form "SPIRIT-2025 14a"). */
export function parseItemId(id: string): ItemRef | null {
  const match = /^([A-Za-z]+)-(\d{4})[: ](\w+)$/.exec(id.trim());
  if (!match) return null;
  return { guideline: (match[1] ?? "").toUpperCase(), year: match[2] ?? "", number: match[3] ?? "" };
}

/** Short checklist name of an item ("Eligibility criteria"), or null when unknown. */
export function itemName(id: string | null | undefined, catalogue: ItemCatalogue): string | null {
  if (!id) return null;
  const topic = catalogue.get(id)?.topic;
  return topic && topic.trim() ? topic.trim() : null;
}

/** The checklist requirement text of an item, or null when unknown. */
export function itemRequirement(id: string | null | undefined, catalogue: ItemCatalogue): string | null {
  if (!id) return null;
  return catalogue.get(id)?.text ?? null;
}

/** "14a" (falls back to the raw id when it does not parse). */
export function itemNumber(id: string): string {
  return parseItemId(id)?.number ?? id;
}

/** "SPIRIT 2025" */
export function itemVersion(id: string): string | null {
  const ref = parseItemId(id);
  return ref ? `${ref.guideline} ${ref.year}` : null;
}

/** Compact label for chips, cards and graph nodes: "14a · Eligibility criteria" (or "14a"). */
export function itemShort(id: string, catalogue: ItemCatalogue): string {
  const name = itemName(id, catalogue);
  return name ? `${itemNumber(id)} · ${name}` : itemNumber(id);
}

/** Label with the version, for places where both versions appear: "2013 item 7 · Objectives". */
export function itemWithYear(id: string, catalogue: ItemCatalogue): string {
  const ref = parseItemId(id);
  if (!ref) return id;
  const name = itemName(id, catalogue);
  return `${ref.year} item ${ref.number}${name ? ` · ${name}` : ""}`;
}

/** Full accessible name: "SPIRIT 2025 item 14a, Eligibility criteria". */
export function itemAccessible(id: string, catalogue: ItemCatalogue): string {
  const ref = parseItemId(id);
  if (!ref) return id;
  const name = itemName(id, catalogue);
  return `${ref.guideline} ${ref.year} item ${ref.number}${name ? `, ${name}` : ""}`;
}

export interface DecisionHeading {
  /** "14a", or "2013 item 32" for an old item with no new counterpart. */
  number: string;
  /** Checklist name, or null when unknown. */
  name: string | null;
  /** Secondary line, e.g. "from 2010 items 3b and 6b" or "no SPIRIT 2025 item". */
  context: string | null;
  /** One string for headings, titles and accessible names. */
  text: string;
  accessible: string;
}

function legacyOf(decision: ItemDecision): string[] {
  const all = (decision as ItemDecision & { legacy_items?: unknown }).legacy_items;
  if (Array.isArray(all) && all.length && all.every((item): item is string => typeof item === "string")) return all;
  return decision.legacy_item ? [decision.legacy_item] : [];
}

function joinList(parts: string[]): string {
  if (parts.length <= 1) return parts.join("");
  return `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
}

/** How a decision's item is named everywhere (cards, panel titles, graph, Compare rows). */
export function decisionHeading(decision: ItemDecision, catalogue: ItemCatalogue, newVersion?: string | null): DecisionHeading {
  const legacy = legacyOf(decision);
  if (decision.target_item) {
    const id = decision.target_item;
    const number = itemNumber(id);
    const name = itemName(id, catalogue);
    const merged = legacy.length > 1;
    const renamedFrom = legacy.length === 1 && legacy[0] && itemNumber(legacy[0]) !== number ? legacy[0] : null;
    let context: string | null = null;
    if (merged) {
      const year = parseItemId(legacy[0] ?? "")?.year ?? "";
      context = `from ${year} items ${joinList(legacy.map(itemNumber))}`;
    } else if (renamedFrom) {
      context = `was ${parseItemId(renamedFrom)?.year ?? ""} item ${itemNumber(renamedFrom)}`;
    }
    const text = name ? `${number} · ${name}` : `Item ${number}`;
    const accessible = `${itemAccessible(id, catalogue)}${context ? ` (${context})` : ""}`;
    return { number, name, context, text, accessible };
  }
  const old = legacy[0] ?? decision.legacy_item ?? "";
  const ref = parseItemId(old);
  const number = ref ? `${ref.year} item ${ref.number}` : old || "Removed item";
  const name = itemName(old, catalogue);
  const target = newVersion ?? (ref ? `${ref.guideline} ${guessNewYear(decision)}`.trim() : null);
  const context = target ? `no ${target} item` : "no matching new item";
  const text = name ? `${number} · ${name}` : number;
  const accessible = `${old ? itemAccessible(old, catalogue) : "Removed item"} (${context})`;
  return { number, name, context, text, accessible };
}

function guessNewYear(decision: ItemDecision): string {
  return /-(\d{4})-(\d{4})$/.exec(decision.pair_id)?.[2] ?? "";
}

/**
 * Rewrites item ids inside generated prose ("SPIRIT-2025 10 revises SPIRIT-2013 7") into readable
 * references ("2025 item 10 (Objectives) revises 2013 item 7 (Objectives)"). Version tokens on their
 * own ("new in SPIRIT-2025") become "SPIRIT 2025". The meaning of the text is unchanged.
 */
export function humanizeItemRefs(text: string, catalogue: ItemCatalogue): string {
  return text
    .replace(/\b([A-Z]+)-(\d{4})[: ](\d+[a-z]?)\b/g, (whole, guideline: string, year: string, number: string) => {
      const id = `${guideline}-${year}:${number}`;
      const name = itemName(id, catalogue);
      return `${year} item ${number}${name ? ` (${name})` : ""}`;
    })
    .replace(/\b(SPIRIT|CONSORT|PRISMA)-(\d{4})\b/g, "$1 $2");
}

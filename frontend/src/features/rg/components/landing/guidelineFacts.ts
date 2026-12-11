/**
 * A few real examples and counts from the encoded crosswalks in `data/guidelines/<pair>/`, quoted for
 * the landing page. Nothing here is invented: each example names its crosswalk edge ids, and
 * `__tests__/RgLanding.test.tsx` checks every id, item, change type, topic and count against the
 * YAML files. If the crosswalks are rebuilt, that test fails until this file is updated to match.
 */

export type ExampleChange = "RENUMBERED" | "MERGED_INTO" | "SPLIT_INTO" | "ADDED";

export interface CrosswalkExample {
  change: ExampleChange;
  /** Crosswalk edge ids in data/guidelines/<pair>/crosswalk.yaml. */
  edges: string[];
  /** Old item numbers (empty for an added item). */
  from: string[];
  /** New item numbers. */
  to: string[];
  /** Topic of the new item, from items_new.yaml. */
  topic: string;
}

export interface PairFacts {
  pairId: "spirit-2013-2025" | "consort-2010-2025" | "prisma-2009-2020";
  name: string;
  oldVersion: string;
  newVersion: string;
  documentKind: string;
  itemsOld: number;
  itemsNew: number;
  /** Count of crosswalk edges by change type. */
  changes: Partial<Record<"RENUMBERED" | "REVISED" | "MERGED_INTO" | "SPLIT_INTO" | "ADDED" | "REMOVED", number>>;
  /** Official alignment table the crosswalk encodes. */
  source: string;
  examples: CrosswalkExample[];
}

export const PAIR_FACTS: PairFacts[] = [
  {
    pairId: "spirit-2013-2025",
    name: "SPIRIT",
    oldVersion: "2013",
    newVersion: "2025",
    documentKind: "Trial protocols",
    itemsOld: 51,
    itemsNew: 53,
    changes: { RENUMBERED: 9, REVISED: 30, MERGED_INTO: 4, SPLIT_INTO: 14, ADDED: 1, REMOVED: 2 },
    source: "SPIRIT 2025, S2 Appendix (comparison of the 2025 and 2013 checklists)",
    examples: [
      { change: "RENUMBERED", edges: ["xw-spirit-0031"], from: ["13"], to: ["18"], topic: "Participant timeline" },
      { change: "MERGED_INTO", edges: ["xw-spirit-0015", "xw-spirit-0016"], from: ["31a", "31b"], to: ["8"], topic: "Dissemination policy" },
      {
        change: "ADDED",
        edges: ["xw-spirit-0020"],
        from: [],
        to: ["11"],
        topic: "Patient and public involvement",
      },
    ],
  },
  {
    pairId: "consort-2010-2025",
    name: "CONSORT",
    oldVersion: "2010",
    newVersion: "2025",
    documentKind: "Trial results reports",
    itemsOld: 37,
    itemsNew: 42,
    changes: { RENUMBERED: 4, REVISED: 24, MERGED_INTO: 8, SPLIT_INTO: 2, ADDED: 9 },
    source: "CONSORT 2025, S1 Appendix (comparison of the 2025 and 2010 checklists)",
    examples: [
      { change: "RENUMBERED", edges: ["xw-consort-0015"], from: ["4a"], to: ["12a"], topic: "Eligibility criteria" },
      {
        change: "MERGED_INTO",
        edges: ["xw-consort-0040", "xw-consort-0041", "xw-consort-0042"],
        from: ["16", "17a", "17b"],
        to: ["26"],
        topic: "Numbers analysed, outcomes and estimation",
      },
      {
        change: "ADDED",
        edges: ["xw-consort-0031"],
        from: [],
        to: ["21c"],
        topic: "Statistical methods",
      },
    ],
  },
  {
    pairId: "prisma-2009-2020",
    name: "PRISMA",
    oldVersion: "2009",
    newVersion: "2020",
    documentKind: "Systematic reviews",
    itemsOld: 27,
    itemsNew: 42,
    changes: { REVISED: 19, MERGED_INTO: 1, SPLIT_INTO: 16, ADDED: 7 },
    source: "Page et al. 2021, supplements 7 and 8 (PRISMA 2020 alignment with PRISMA 2009)",
    examples: [
      {
        change: "SPLIT_INTO",
        edges: ["xw-prisma-0014", "xw-prisma-0015", "xw-prisma-0016", "xw-prisma-0017"],
        from: ["14"],
        to: ["13a", "13b", "13c", "13d"],
        topic: "Synthesis methods",
      },
      { change: "SPLIT_INTO", edges: ["xw-prisma-0038", "xw-prisma-0039"], from: ["5"], to: ["24a", "24b"], topic: "Registration and protocol" },
      {
        change: "ADDED",
        edges: ["xw-prisma-0021"],
        from: [],
        to: ["15"],
        topic: "Certainty assessment",
      },
    ],
  },
];

export const CHANGE_WORDS: Record<ExampleChange, string> = {
  RENUMBERED: "Renumbered",
  MERGED_INTO: "Merged",
  SPLIT_INTO: "Split",
  ADDED: "Added",
};

/**
 * The CONSORT edges drawn in the "How it works" sketch. Every edge here is `hard` and `source_verified`
 * in data/guidelines/consort-2010-2025/crosswalk.yaml (checked by the landing test).
 */
export const SKETCH_EDGES: { id: string; from: string | null; to: string; change: "RENUMBERED" | "MERGED_INTO" | "ADDED" }[] = [
  { id: "xw-consort-0015", from: "4a", to: "12a", change: "RENUMBERED" },
  { id: "xw-consort-0040", from: "16", to: "26", change: "MERGED_INTO" },
  { id: "xw-consort-0041", from: "17a", to: "26", change: "MERGED_INTO" },
  { id: "xw-consort-0042", from: "17b", to: "26", change: "MERGED_INTO" },
  { id: "xw-consort-0031", from: null, to: "21c", change: "ADDED" },
];

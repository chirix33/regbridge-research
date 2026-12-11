/**
 * Typed mock data for developing the RG demo UI before W3's /api/v2/rg API is available.
 *
 * Everything here is MOCK: the documents are invented, item numbers are illustrative, and standard
 * "quotes" are placeholders, not official checklist wording. Mock document titles end in "(mock)".
 * Never cite them as results.
 */
import type {
  AnalysisResult,
  ComparisonResponse,
  PairDetail,
  PairSummary,
  RGDocument,
  RGDocumentSummary,
  StandardEvidence,
} from "../types";
import { buildDecision, buildResult, variant, type MockDecisionSpec } from "./builders";

const MOCK_QUOTE = "[mock placeholder — the official alignment-table text appears here once W1 encodes it]";

function ev(sourceId: string, locator: string): StandardEvidence[] {
  return [{ source_id: sourceId, locator: `${locator} (mock locator)`, quote: MOCK_QUOTE }];
}

export const MOCK_PAIRS: PairSummary[] = [
  {
    pair_id: "spirit-2013-2025",
    label: "SPIRIT 2013 → 2025",
    old_version: "SPIRIT-2013",
    new_version: "SPIRIT-2025",
    doc_type: "protocol",
    license: "CC-BY-4.0",
  },
  {
    pair_id: "consort-2010-2025",
    label: "CONSORT 2010 → 2025",
    old_version: "CONSORT-2010",
    new_version: "CONSORT-2025",
    doc_type: "results",
    license: "CC-BY-4.0",
  },
  {
    pair_id: "prisma-2009-2020",
    label: "PRISMA 2009 → 2020",
    old_version: "PRISMA-2009",
    new_version: "PRISMA-2020",
    doc_type: "review",
    license: "CC-BY-4.0",
  },
];

// ---------------------------------------------------------------------------------------------
// SPIRIT showcase protocol (invented text)
// ---------------------------------------------------------------------------------------------

const SPIRIT_DOC_ID = "mock-spirit-prot-0001";

export const MOCK_SPIRIT_DOC: RGDocument = {
  doc_id: SPIRIT_DOC_ID,
  pair_id: "spirit-2013-2025",
  doc_type: "protocol",
  title: "Home exercise after hip fracture: protocol for a randomised trial (mock)",
  source: { dataset: "mock", pmcid: null, license: "CC-BY-4.0" },
  sentences: [
    { sid: "s001", section: "Title", text: "A randomised controlled trial of a home-based exercise programme after hip fracture: study protocol." },
    { sid: "s002", section: "Abstract", text: "Trial registration: ISRCTN00000000 (mock identifier), registered 1 March 2019." },
    { sid: "s003", section: "Background", text: "This protocol follows the SPIRIT 2013 statement, and the completed SPIRIT 2013 checklist is provided as Additional file 1." },
    { sid: "s004", section: "Background", text: "Hip fracture is a common cause of lasting disability in older adults." },
    { sid: "s005", section: "Objectives", text: "The primary objective is to determine whether a 12-week home exercise programme improves mobility at 6 months." },
    { sid: "s006", section: "Trial design", text: "This is a two-arm, parallel-group, superiority randomised trial with 1:1 allocation." },
    { sid: "s007", section: "Setting", text: "Participants will be recruited from three hospitals." },
    { sid: "s008", section: "Eligibility", text: "Adults aged 65 years or over who have undergone surgical repair of a hip fracture are eligible." },
    { sid: "s009", section: "Interventions", text: "The intervention group receives six physiotherapist home visits and a printed exercise booklet." },
    { sid: "s010", section: "Outcomes", text: "The primary outcome is the Short Physical Performance Battery score at 6 months." },
    { sid: "s011", section: "Sample size", text: "A sample of 300 participants provides 90% power to detect a 1-point difference." },
    { sid: "s012", section: "Randomisation", text: "Allocation uses a computer-generated sequence with permuted blocks, concealed through a web-based system." },
    { sid: "s013", section: "Blinding", text: "Outcome assessors will be blinded to allocation." },
    { sid: "s014", section: "Data management", text: "Data will be entered into a secure database with range checks." },
    { sid: "s015", section: "Statistical methods", text: "The primary analysis uses a linear mixed model adjusted for site, as described under item 20a of the checklist." },
    { sid: "s016", section: "Harms", text: "Adverse events will be recorded at each visit." },
    { sid: "s017", section: "Monitoring", text: "A data monitoring committee independent of the sponsor will review safety data every six months." },
    { sid: "s018", section: "Monitoring", text: "Interim analyses will be reviewed by the same committee, which may recommend stopping the trial." },
    { sid: "s019", section: "Patient involvement", text: "Patients were consulted informally during the design of the exercise booklet." },
    { sid: "s020", section: "Registration", text: "All items from the World Health Organization Trial Registration Data Set are listed in Table 1." },
    { sid: "s021", section: "Ethics", text: "Ethical approval was granted by the regional research ethics committee." },
    { sid: "s022", section: "Dissemination", text: "Results will be published in peer-reviewed journals and presented at conferences." },
    { sid: "s023", section: "Funding", text: "The trial is funded by a national research grant; the funder has no role in the design." },
  ],
};

const SPIRIT_SPECS: MockDecisionSpec[] = [
  {
    target: "SPIRIT-2025:1", legacy: "SPIRIT-2013:1", change: "UNCHANGED", decision: "REUSE_AS_IS", severity: "informational",
    sids: ["s001"], rationale: "The title item is unchanged and the legacy title states the design and the word protocol.",
    repair: ["NONE", "No change needed."], confidence: 0.94, edge: "xw-spirit-mock-01", evidence: ev("spirit2025_plosmed", "Appendix 2, row 1"),
  },
  {
    target: "SPIRIT-2025:4", legacy: "SPIRIT-2013:2a", change: "RENUMBERED", decision: "REUSE_WITH_NEW_CONTEXT", severity: "low",
    sids: ["s002"], rules: ["rg.renumbered.location"],
    rationale: "Trial registration is still required but sits under a new item number in the 2025 checklist.",
    repair: ["UPDATE_CHECKLIST_LOCATION", "Report s002 against SPIRIT 2025 item 4 in the completed checklist."],
    confidence: 0.9, edge: "xw-spirit-mock-02", evidence: ev("spirit2025_plosmed", "Appendix 2, row 4"),
  },
  {
    target: null, legacy: "SPIRIT-2013:2b", change: "REMOVED", decision: "DO_NOT_REUSE", severity: "medium",
    sids: ["s020"], rules: ["rg.removed.item"],
    rationale: "The official alignment table removes the old item that required the full WHO registration data set in the protocol.",
    repair: ["REMOVE_OR_ARCHIVE", "Drop Table 1 from the checklist mapping; keep it only if another 2025 item needs it."],
    confidence: 0.88, edge: "xw-spirit-mock-03", evidence: ev("spirit2025_plosmed", "Appendix 2, removed items"),
  },
  {
    target: "SPIRIT-2025:12", legacy: "SPIRIT-2013:4", change: "UNCHANGED", decision: "REUSE_AS_IS", severity: "informational",
    sids: ["s023"], rationale: "Funding and funder role are reported and the item is unchanged.",
    repair: ["NONE", "No change needed."], confidence: 0.86, edge: "xw-spirit-mock-04", evidence: ev("spirit2025_plosmed", "Appendix 2, row 12"),
  },
  {
    target: "SPIRIT-2025:11", legacy: null, change: "ADDED", decision: "HUMAN_EXPERT_REVIEW", severity: "unresolved",
    sids: ["s019"], rules: ["rg.added.requires_content"], basis: "semantic_signal",
    rationale: "The 2025 checklist adds an item on patient and public involvement. One sentence mentions informal consultation, but it does not say who was involved, how, or in which stages.",
    repair: ["ESCALATE", "A reviewer should decide whether s019 is adequate or whether a fuller statement must be authored."],
    confidence: 0.41,
    abstain: "Semantic check confidence 0.41 is below the 0.60 threshold: s019 partly matches the new wording, and the evidence is too thin to call adequate or absent.",
    uncertainty: "Whether informal consultation on one booklet counts as involvement in trial design.",
    edge: "xw-spirit-mock-05", evidence: ev("spirit2025_plosmed", "Appendix 2, new item 11"),
  },
  {
    target: "SPIRIT-2025:6", legacy: null, change: "ADDED", decision: "ADD_REQUIRED_CONTENT", severity: "high",
    sids: [], rules: ["rg.added.no_legacy_text"],
    rationale: "The 2025 checklist adds a data-sharing statement (where and how individual de-identified data and code will be accessible). No legacy sentence addresses it.",
    repair: ["AUTHOR_NEW_SECTION", "Write a data-sharing statement: what data, when, where, and under what access conditions."],
    confidence: 0.83, edge: "xw-spirit-mock-06", evidence: ev("spirit2025_plosmed", "Appendix 2, new item 6"),
  },
  {
    target: "SPIRIT-2025:17", legacy: "SPIRIT-2013:8", change: "RENUMBERED", decision: "REUSE_WITH_NEW_CONTEXT", severity: "low",
    sids: ["s007"], rules: ["rg.renumbered.location"],
    rationale: "Study setting is unchanged in substance but moves to a new item number.",
    repair: ["UPDATE_CHECKLIST_LOCATION", "Map s007 to SPIRIT 2025 item 17."], confidence: 0.87, edge: "xw-spirit-mock-07",
    evidence: ev("spirit2025_plosmed", "Appendix 2, row 17"),
  },
  {
    target: "SPIRIT-2025:18", legacy: "SPIRIT-2013:10", change: "UNCHANGED", decision: "REUSE_AS_IS", severity: "informational",
    sids: ["s008"], rationale: "Eligibility criteria are stated and the item is unchanged.",
    repair: ["NONE", "No change needed."], confidence: 0.92, edge: "xw-spirit-mock-08", evidence: ev("spirit2025_plosmed", "Appendix 2, row 18"),
  },
  {
    target: "SPIRIT-2025:22", legacy: "SPIRIT-2013:12", change: "REVISED", decision: "REUSE_AS_IS", severity: "low",
    sids: ["s010"], basis: "semantic_signal",
    rationale: "The outcomes item was reworded. The semantic check found that s010 names the measure, the time point and the analysis metric needed by the new wording.",
    repair: ["NONE", "No change needed; confirm the analysis metric when updating the checklist."], confidence: 0.74,
    uncertainty: "Semantic signal only; the aggregation method is implied, not stated.",
    edge: "xw-spirit-mock-09", evidence: ev("spirit2025_plosmed", "Appendix 2, row 22"),
  },
  {
    target: "SPIRIT-2025:31", legacy: "SPIRIT-2013:20a", change: "RENUMBERED", decision: "REUSE_AFTER_METADATA_REPAIR", severity: "medium",
    sids: ["s015", "s003"], rules: ["rg.renumbered.location", "rg.stale.old_item_number", "rg.stale.guideline_version"],
    rationale: "The statistical methods text is adequate, but it cites old item number 20a and the protocol declares conformance to SPIRIT 2013.",
    repair: ["FIX_STALE_REFERENCE", "Replace 'item 20a' with the SPIRIT 2025 item number and update the SPIRIT 2013 statement in s003."],
    confidence: 0.91, edge: "xw-spirit-mock-10", evidence: ev("spirit2025_plosmed", "Appendix 2, row 31"),
  },
  {
    target: "SPIRIT-2025:28", legacy: "SPIRIT-2013:21a", change: "MERGED_INTO", decision: "BREAK_LINEAGE_AND_REAUTHOR", severity: "high",
    sids: ["s017", "s018"], rules: ["rg.merged.restructure"],
    rationale: "Two old monitoring items (data monitoring committee and interim analyses) merge into one 2025 item. The legacy text is split across two passages and must be restructured into one.",
    repair: ["RESTRUCTURE", "Combine s017 and s018 into a single monitoring statement under the merged 2025 item."],
    confidence: 0.85, edge: "xw-spirit-mock-11", evidence: ev("spirit2025_plosmed", "Appendix 2, rows 21a–21b"),
  },
  {
    target: "SPIRIT-2025:29", legacy: "SPIRIT-2013:22", change: "REVISED", decision: "HUMAN_EXPERT_REVIEW", severity: "medium",
    sids: ["s016"], rules: ["rg.revised.semantic_gap"], basis: "advisory", review: true,
    rationale: "The harms item was expanded. s016 states that adverse events are recorded but not how they are defined, assessed or reported.",
    repair: ["ESCALATE", "Check whether the full protocol defines harms elsewhere; if not, expand the harms section."],
    confidence: 0.62, uncertainty: "Advisory interpretation of how much detail the revised wording requires.",
    edge: "xw-spirit-mock-12", evidence: ev("spirit2025_plosmed", "Appendix 2, row 29"),
  },
  {
    target: "SPIRIT-2025:24", legacy: "SPIRIT-2013:16a", change: "UNCHANGED", decision: "REUSE_AS_IS", severity: "informational",
    sids: ["s012"], rationale: "Sequence generation and concealment are described; the item is unchanged.",
    repair: ["NONE", "No change needed."], confidence: 0.9, edge: "xw-spirit-mock-13", evidence: ev("spirit2025_plosmed", "Appendix 2, row 24"),
  },
];

export const MOCK_SPIRIT_RESULT: AnalysisResult = buildResult(
  "regbridge",
  "spirit-2013-2025",
  SPIRIT_DOC_ID,
  SPIRIT_SPECS.map((spec) => buildDecision("spirit-2013-2025", SPIRIT_DOC_ID, spec)),
);

const baselineMiss = {
  decision: "REUSE_AS_IS" as const,
  severity: "informational" as const,
  confidence: 0.8,
  abstained: false,
  abstain_reason: null,
  human_review_required: false,
};

export const MOCK_SPIRIT_COMPARISON: ComparisonResponse = {
  doc_id: SPIRIT_DOC_ID,
  pair_id: "spirit-2013-2025",
  systems: [
    { system_id: "regbridge", label: "RegBridge", result: MOCK_SPIRIT_RESULT },
    {
      system_id: "b-itemwise",
      label: "ItemWise",
      result: variant(MOCK_SPIRIT_RESULT, "b-itemwise", {
        "SPIRIT-2025:6": {
          ...baselineMiss,
          evidence_sids: ["s022"],
          rationale: "The dissemination sentence reports how results will be shared (mock baseline output).",
          repair: { action_code: "NONE", description: "No change needed." },
        },
        "SPIRIT-2025:11": { ...baselineMiss, rationale: "Patients were consulted (mock baseline output)." },
      }),
    },
    {
      system_id: "b-rag",
      label: "RAG",
      result: variant(MOCK_SPIRIT_RESULT, "b-rag", {
        "SPIRIT-2025:31": { ...baselineMiss, rationale: "Statistical methods are described (mock baseline output)." },
        "SPIRIT-2025:28": {
          decision: "REUSE_WITH_NEW_CONTEXT",
          severity: "low",
          rationale: "Monitoring is described (mock baseline output).",
        },
      }),
    },
    {
      system_id: "b-lc",
      label: "Long-Context",
      result: variant(MOCK_SPIRIT_RESULT, "b-lc", {
        "SPIRIT-2013:2b": { ...baselineMiss, target_item: null, rationale: "Registration data is present (mock baseline output)." },
        "SPIRIT-2025:29": { ...baselineMiss, rationale: "Adverse events are recorded (mock baseline output)." },
      }),
    },
    {
      system_id: "b-rules",
      label: "Rules-only",
      result: variant(MOCK_SPIRIT_RESULT, "b-rules", {
        "SPIRIT-2025:11": {
          decision: "ADD_REQUIRED_CONTENT",
          severity: "high",
          abstained: false,
          abstain_reason: null,
          evidence_sids: [],
          rationale: "No keyword match for the added item (mock baseline output).",
        },
        "SPIRIT-2025:22": {
          decision: "HUMAN_EXPERT_REVIEW",
          severity: "unresolved",
          rationale: "Revised item without semantic analysis (mock baseline output).",
        },
      }),
    },
  ],
};

// ---------------------------------------------------------------------------------------------
// CONSORT and PRISMA: short mock documents so all three pairs run through the same UI path
// ---------------------------------------------------------------------------------------------

const CONSORT_DOC_ID = "mock-consort-res-0001";
export const MOCK_CONSORT_DOC: RGDocument = {
  doc_id: CONSORT_DOC_ID,
  pair_id: "consort-2010-2025",
  doc_type: "results",
  title: "Results of a mock trial of a smoking-cessation app (mock)",
  source: { dataset: "mock", license: "CC-BY-4.0" },
  sentences: [
    { sid: "s001", section: "Title", text: "Effect of a smartphone app on smoking cessation: a randomised controlled trial." },
    { sid: "s002", section: "Methods", text: "This report follows the CONSORT 2010 statement." },
    { sid: "s003", section: "Methods", text: "Participants were randomised 1:1 using a computer-generated list." },
    { sid: "s004", section: "Results", text: "The participant flow is shown in the CONSORT 2010 flow diagram (Fig 1)." },
    { sid: "s005", section: "Results", text: "At 6 months, 18% of the app group and 11% of the control group were abstinent." },
  ],
};
const CONSORT_RESULT = buildResult(
  "regbridge",
  "consort-2010-2025",
  CONSORT_DOC_ID,
  [
    {
      target: "CONSORT-2025:1a", legacy: "CONSORT-2010:1a", change: "UNCHANGED" as const, decision: "REUSE_AS_IS" as const,
      severity: "informational" as const, sids: ["s001"], rationale: "The title identifies the trial as randomised.",
      repair: ["NONE", "No change needed."] as [string, string], confidence: 0.95, edge: "xw-consort-mock-01",
    },
    {
      target: "CONSORT-2025:26", legacy: "CONSORT-2010:13a", change: "RENUMBERED" as const, decision: "REUSE_AFTER_METADATA_REPAIR" as const,
      severity: "medium" as const, sids: ["s004", "s002"], rules: ["rg.stale.flow_diagram", "rg.stale.guideline_version"],
      rationale: "The participant flow is reported, but the caption names the CONSORT 2010 flow diagram.",
      repair: ["FIX_STALE_REFERENCE", "Update the figure caption and the conformance statement to CONSORT 2025."] as [string, string],
      confidence: 0.9, edge: "xw-consort-mock-02",
    },
    {
      target: "CONSORT-2025:4", legacy: null, change: "ADDED" as const, decision: "ADD_REQUIRED_CONTENT" as const,
      severity: "high" as const, rules: ["rg.added.no_legacy_text"],
      rationale: "The 2025 checklist adds a data-sharing item; nothing in the report addresses it.",
      repair: ["AUTHOR_NEW_SECTION", "Add a data-sharing statement."] as [string, string], confidence: 0.84, edge: "xw-consort-mock-03",
    },
  ].map((spec) => buildDecision("consort-2010-2025", CONSORT_DOC_ID, { ...spec, evidence: ev("consort2025_plosmed", "S1 Appendix") })),
);

const PRISMA_DOC_ID = "mock-prisma-rev-0001";
export const MOCK_PRISMA_DOC: RGDocument = {
  doc_id: PRISMA_DOC_ID,
  pair_id: "prisma-2009-2020",
  doc_type: "review",
  title: "Exercise for low back pain: a systematic review (mock)",
  source: { dataset: "mock", license: "CC-BY-SA-4.0" },
  sentences: [
    { sid: "s001", section: "Title", text: "Exercise therapy for chronic low back pain: a systematic review and meta-analysis." },
    { sid: "s002", section: "Methods", text: "We searched MEDLINE and Embase from inception to May 2018." },
    { sid: "s003", section: "Methods", text: "Risk of bias was assessed with the Cochrane tool." },
    { sid: "s004", section: "Results", text: "The PRISMA 2009 flow diagram summarises study selection." },
  ],
};
const PRISMA_RESULT = buildResult(
  "regbridge",
  "prisma-2009-2020",
  PRISMA_DOC_ID,
  [
    {
      target: "PRISMA-2020:1", legacy: "PRISMA-2009:1", change: "UNCHANGED" as const, decision: "REUSE_AS_IS" as const,
      severity: "informational" as const, sids: ["s001"], rationale: "The title identifies the report as a systematic review.",
      repair: ["NONE", "No change needed."] as [string, string], confidence: 0.96, edge: "xw-prisma-mock-01",
    },
    {
      target: "PRISMA-2020:7", legacy: "PRISMA-2009:8", change: "REVISED" as const, decision: "HUMAN_EXPERT_REVIEW" as const,
      severity: "unresolved" as const, sids: ["s002"], basis: "semantic_signal" as const,
      rationale: "PRISMA 2020 asks for the full search strategy for all databases; the review names databases and dates only.",
      repair: ["ESCALATE", "Check the supplement for full search strings."] as [string, string], confidence: 0.45,
      abstain: "The full search strategy may be in a supplement that is not part of the analysed text.",
      edge: "xw-prisma-mock-02",
    },
    {
      target: "PRISMA-2020:16a", legacy: "PRISMA-2009:17", change: "RENUMBERED" as const, decision: "REUSE_AFTER_METADATA_REPAIR" as const,
      severity: "medium" as const, sids: ["s004"], rules: ["rg.stale.flow_diagram"],
      rationale: "Study selection is reported, but with the superseded PRISMA 2009 flow diagram.",
      repair: ["FIX_STALE_REFERENCE", "Redraw the flow diagram with the PRISMA 2020 template."] as [string, string],
      confidence: 0.89, edge: "xw-prisma-mock-03",
    },
  ].map((spec) => buildDecision("prisma-2009-2020", PRISMA_DOC_ID, { ...spec, evidence: ev("prisma2020_plosmed", "Supplement 8") })),
);

export const MOCK_DOCUMENTS: RGDocument[] = [MOCK_SPIRIT_DOC, MOCK_CONSORT_DOC, MOCK_PRISMA_DOC];

export const MOCK_DOCUMENT_SUMMARIES: RGDocumentSummary[] = MOCK_DOCUMENTS.map((doc) => ({
  doc_id: doc.doc_id,
  pair_id: doc.pair_id,
  doc_type: doc.doc_type,
  title: doc.title,
  source: doc.source,
  showcase: true,
  n_sentences: doc.sentences.length,
}));

export const MOCK_RESULTS: Record<string, AnalysisResult> = {
  [SPIRIT_DOC_ID]: MOCK_SPIRIT_RESULT,
  [CONSORT_DOC_ID]: CONSORT_RESULT,
  [PRISMA_DOC_ID]: PRISMA_RESULT,
};

export const MOCK_COMPARISONS: Record<string, ComparisonResponse> = {
  [SPIRIT_DOC_ID]: MOCK_SPIRIT_COMPARISON,
  [CONSORT_DOC_ID]: { doc_id: CONSORT_DOC_ID, pair_id: "consort-2010-2025", systems: [{ system_id: "regbridge", label: "RegBridge", result: CONSORT_RESULT }] },
  [PRISMA_DOC_ID]: { doc_id: PRISMA_DOC_ID, pair_id: "prisma-2009-2020", systems: [{ system_id: "regbridge", label: "RegBridge", result: PRISMA_RESULT }] },
};

export function mockPairDetail(pairId: string): PairDetail {
  const summary = MOCK_PAIRS.find((pair) => pair.pair_id === pairId) ?? { pair_id: pairId };
  return { ...summary, items_old: [], items_new: [], crosswalk: [] };
}

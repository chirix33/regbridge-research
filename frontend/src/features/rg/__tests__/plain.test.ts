import { describe, expect, it } from "vitest";

import { buildCatalogue, decisionHeading, humanizeItemRefs, itemShort } from "../items";
import { confidenceLabel, conflictSides, displayDecision, findingBasis, plainRepair, rowCountExplanation, triageGroup } from "../plain";
import type { ItemDecision, PairDetail } from "../types";

const pair: PairDetail = {
  pair_id: "spirit-2013-2025",
  items_old: [
    { id: "SPIRIT-2013:7", number: "7", topic: "Objectives", text: "Specific objectives or hypotheses" },
    { id: "SPIRIT-2013:29", number: "29", topic: "Access to data", text: "Statement of who will have access" },
    { id: "SPIRIT-2013:32", number: "32", topic: "Informed consent materials", text: "Model consent form" },
  ],
  items_new: [
    { id: "SPIRIT-2025:10", number: "10", topic: "Objectives", text: "Specific objectives related to benefits and harms" },
    { id: "SPIRIT-2025:11", number: "11", topic: "Patient and public involvement", text: "Details of patient or public involvement" },
    { id: "SPIRIT-2025:6", number: "6", topic: "Data sharing", text: "Where and how data will be shared" },
    { id: "SPIRIT-2025:26", number: "26", topic: "Data management", text: "Plans for data entry" },
  ],
  crosswalk: [
    { id: "xw-1", old_item: "SPIRIT-2013:29", new_item: "SPIRIT-2025:6", change_type: "MERGED_INTO", conflict_group: "access", evidence: { source_id: "s2", locator: "S2 Appendix table, row 'Data sharing'", quote: "6 Where and how" } },
    { id: "xw-2", old_item: "SPIRIT-2013:29", new_item: "SPIRIT-2025:26", change_type: "MERGED_INTO", conflict_group: "access", evidence: { source_id: "main", locator: "Box 1 (Summary of main changes)", quote: null } },
  ],
};
const catalogue = buildCatalogue(pair);

function decision(patch: Partial<ItemDecision>): ItemDecision {
  return {
    pair_id: "spirit-2013-2025",
    doc_id: "d",
    target_item: "SPIRIT-2025:10",
    legacy_item: "SPIRIT-2013:7",
    change_type: "REVISED",
    decision: "ADD_REQUIRED_CONTENT",
    severity: "high",
    evidence_sids: [],
    standard_evidence: [],
    rule_ids: ["RG-XW-REVISED-NO-TEXT"],
    rationale: "SPIRIT-2025 10 revises SPIRIT-2013 7, and no legacy sentence was tagged to the old item.",
    repair: { action_code: "AUTHOR_MISSING_CONTENT", description: "Write content that answers the revised wording of SPIRIT-2025 10." },
    confidence: 0.75,
    abstained: false,
    abstain_reason: null,
    human_review_required: false,
    basis: "hard",
    trace: [
      { step: "crosswalk", kind: "deterministic", detail: "xw-spirit-0019 REVISED (hard)" },
      { step: "tagging", kind: "model", detail: "0 sentence(s) tagged at or above 0.50", data: { sids: [], complete: true } },
      { step: "semantic_check", kind: "model", detail: "status not_run", data: { status: "not_run" } },
    ],
    ...patch,
  };
}

describe("item names", () => {
  it("names items by number and checklist name, and rewrites ids in prose", () => {
    expect(itemShort("SPIRIT-2025:10", catalogue)).toBe("10 · Objectives");
    expect(itemShort("SPIRIT-2025:99", catalogue)).toBe("99");
    expect(humanizeItemRefs("SPIRIT-2025 10 revises SPIRIT-2013 7; new in SPIRIT-2025.", catalogue)).toBe(
      "2025 item 10 (Objectives) revises 2013 item 7 (Objectives); new in SPIRIT 2025.",
    );
    const removed = decisionHeading(decision({ target_item: null, legacy_item: "SPIRIT-2013:32", decision: "DO_NOT_REUSE" }), catalogue, "SPIRIT 2025");
    expect(removed.text).toBe("2013 item 32 · Informed consent materials");
    expect(removed.context).toBe("no SPIRIT 2025 item");
  });
});

describe("plain decision wording", () => {
  it("keeps the decision class but words removed items, partial text and new items honestly", () => {
    const removed = decision({ target_item: null, legacy_item: "SPIRIT-2013:32", decision: "DO_NOT_REUSE", severity: "informational" });
    expect(displayDecision(removed).label).toBe("No matching 2025 item");
    expect(triageGroup(removed)).toBe("removed");
    expect(displayDecision(decision({ repair: { action_code: "EXTEND_FOR_REVISED_ITEM", description: "x" } })).label).toBe("Extend existing text");
    expect(displayDecision(decision({ decision: "REUSE_WITH_NEW_CONTEXT", change_type: "ADDED" })).help).toMatch(/This item is new/);
    expect(triageGroup(decision({ decision: "REUSE_WITH_NEW_CONTEXT" }))).toBe("relocate");
    expect(triageGroup(decision({ decision: "HUMAN_EXPERT_REVIEW" }))).toBe("decide");
    expect(rowCountExplanation([decision({}), removed], "SPIRIT 2025")).toBe(
      "2 rows: 1 SPIRIT 2025 item, plus 1 old item with no new counterpart.",
    );
  });

  it("separates the official table from the automated text search", () => {
    const lines = findingBasis(decision({}), catalogue);
    expect(lines[0]).toMatchObject({ part: "alignment", official: true });
    expect(lines[0]?.text).toBe("The official alignment table lists 2013 item 7 (Objectives) as revised as 2025 item 10 (Objectives).");
    expect(lines[1]).toMatchObject({ part: "text", official: false, checkManually: true });
    expect(lines[1]?.text).toMatch(/No matching text was found by the model's sentence tagging/);
  });

  it("turns repair codes into instructions and shows conflicting sources side by side", () => {
    expect(plainRepair(decision({ target_item: "SPIRIT-2025:11", repair: { action_code: "AUTHOR_NEW_ITEM", description: "Add content for the new item SPIRIT-2025 11." } }), catalogue)).toBe(
      "Write new text for item 11 (Patient and public involvement). The checklist asks for: “Details of patient or public involvement.”",
    );
    const sides = conflictSides(decision({ crosswalk_edge_ids: ["xw-2"] }), pair, catalogue);
    expect(sides.map((side) => side.mapping)).toEqual([
      "2013 item 29 (Access to data) → 2025 item 6 (Data sharing), merged",
      "2013 item 29 (Access to data) → 2025 item 26 (Data management), merged",
    ]);
    expect(sides.map((side) => side.source)).toEqual(["Comparison table (S2 Appendix)", "Summary of main changes (Box 1)"]);
  });
});

describe("confidence label", () => {
  it("names what shaped the figure, with no judgement words", () => {
    expect(confidenceLabel(decision({}))).toBe("75% (rule's base confidence; no text to weigh)");
    const tagged = decision({
      confidence: 0.648,
      basis: "semantic_signal",
      rule_ids: ["RG-SEM-REVISED-INADEQUATE"],
      trace: [
        { step: "tagging", kind: "model", detail: "3 sentence(s) tagged at or above 0.50", data: { sids: ["s1", "s2", "s3"], complete: true } },
        { step: "semantic_check", kind: "model", detail: "status partial, confidence 0.90: harms missing.", data: { status: "partial" } },
        { step: "synthesis", kind: "deterministic", detail: "winner RG-SEM-REVISED-INADEQUATE (semantic_signal)" },
      ],
    });
    expect(confidenceLabel(tagged)).toBe("65% (weighted by tagging and the model check)");
    const hardWithText = decision({ confidence: 0.81, trace: [{ step: "tagging", kind: "model", detail: "2 sentence(s) tagged", data: { sids: ["s1", "s2"], complete: true } }] });
    expect(confidenceLabel(hardWithText)).toBe("81% (weighted by the tagging confidence of the linked text)");
    expect(confidenceLabel(decision({})).match(/high|moderate|low/)).toBeNull();
  });
});


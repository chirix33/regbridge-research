/**
 * A small hand-written bundle with the same shape as `GET /api/v2/rg/evaluation/{profile}`. Values are test
 * fixtures for the UI only, not results.
 */
import type { Cell, EvaluationBundle, EvaluationIndex, ResultTable, TableRow } from "../types";

function cell(text: string): Cell {
  const ci = /^([+-]?[\d.]+) \[([+-]?[\d.]+), ([+-]?[\d.]+)\]$/.exec(text);
  if (ci) return { text, value: Number(ci[1]), ci: [Number(ci[2]), Number(ci[3])] };
  const n = Number(text.replace("<", ""));
  return { text, value: Number.isFinite(n) && text !== "" && text !== "—" ? n : null };
}

function table(name: string, columns: string[], rows: [string, string | null, ...string[]][]): ResultTable {
  return {
    name,
    caption: `fixture ${name}`,
    key_column: "System",
    columns,
    rows: rows.map(([system, id, ...values]): TableRow => ({
      system,
      system_id: id,
      cells: Object.fromEntries(columns.map((c, i) => [c, cell(values[i] ?? "")])),
    })),
  };
}

const METRICS = ["Unsafe FNR % [95% CI]", "Worst-case FNR %", "Macro-F1", "Bal. acc.", "Review esc. %", "Abstained %", "Valid %", "Calls/doc", "Tok. in/doc", "Tok. out/doc", "USD/doc"];

const main = table("main", METRICS, [
  ["Long-Context", "b-lc", "54.1 [45.8, 62.2]", "54.3", "0.282", "0.414", "0.0", "0.0", "99.8", "1.0", "15668", "7960", "0.0071"],
  ["RAG", "b-rag", "8.9 [7.4, 10.7]", "8.9", "0.281", "0.354", "0.0", "0.0", "100.0", "45.1", "52571", "21948", "0.0211"],
  ["Rules-only", "b-rules", "0.0 [0.0, 0.3]", "0.0", "0.261", "0.255", "48.7", "0.0", "100.0", "0.0", "0", "0", "—"],
  ["RegBridge", "regbridge", "0.3 [0.1, 0.9]", "1.6", "0.741", "0.714", "9.9", "0.4", "98.8", "13.7", "45668", "21814", "0.0199"],
]);

const ablations = table("ablations", METRICS, [
  ["RegBridge", "regbridge", "0.3 [0.1, 0.9]", "1.6", "0.741", "0.714", "9.9", "0.4", "98.8", "13.7", "45668", "21814", "0.0199"],
  ["RegBridge w/o graph", "regbridge-no-graph", "45.4 [41.1, 49.7]", "46.7", "0.208", "0.427", "0.0", "1.1", "98.7", "19.1", "71452", "31946", "0.0299"],
]);

const itemwise = table("itemwise", METRICS, [
  ["Long-Context", "b-lc", "53.6 [39.1, 67.6]", "53.8", "0.273", "0.404", "0.0", "0.0", "99.8", "1.0", "16386", "8127", "0.0073"],
  ["ItemWise", "b-itemwise", "35.0 [28.7, 41.9]", "35.9", "0.252", "0.434", "0.0", "0.0", "99.0", "46.5", "480879", "28080", "0.0890"],
  ["RegBridge", "regbridge", "0.7 [0.2, 1.9]", "1.8", "0.721", "0.697", "9.9", "0.2", "99.0", "14.1", "49852", "21947", "0.0206"],
]);

const PAIRED = ["Docs", "ΔMacro-F1 [95% CI]", "p (Holm)", "ΔUnsafe FNR pts [95% CI]"];
const paired = table("paired", PAIRED, [
  ["Long-Context", "b-lc", "31", "+0.460 [+0.427, +0.497]", "<0.0002", "-53.8 [-61.6, -45.4]"],
  ["ItemWise", "b-itemwise", "12", "+0.469 [+0.431, +0.514]", "<0.0002", "-34.4 [-40.7, -28.0]"],
  ["Rules-only", "b-rules", "31", "+0.481 [+0.460, +0.502]", "<0.0002", "+0.3 [+0.1, +0.7]"],
  ["RegBridge w/o graph", "regbridge-no-graph", "31", "+0.533 [+0.512, +0.554]", "<0.0002", "-45.0 [-49.2, -40.8]"],
]);
for (const row of paired.rows) row.detail = { documents: 31, rows: 1267, resamples: 5000 };

const changeTypes = table("change", ["ADDED acc.", "REVISED acc."], [
  ["Long-Context", "b-lc", "0.474", "0.360"],
  ["RegBridge", "regbridge", "0.573", "0.828"],
]);

const compliance = table(
  "format",
  ["Model", "Requested rows", "Valid decisions", "Invalid rows n (%)", "Missing rows n (%)", "Unparseable responses", "Pipeline-failed items n (%)", "Coerced free text n (%)", "Failed docs"],
  [
    ["Long-Context", "b-lc", "fixture-model", "2466", "2460", "5 (0.2)", "1 (0.0)", "0", "0 (0.0)", "0 (0.0)", "0"],
    ["RegBridge", "regbridge", "fixture-model", "2466", "2364", "0 (0.0)", "0 (0.0)", "0", "102 (4.1)", "0 (0.0)", "0"],
  ],
);

const tierM = table("tierM", ["Rows", "Overall acc. %", "Presence acc. % (missing vs present)", "Crosswalk-appl. acc. % [n]", "Unsafe FN n/N", "Valid %"], [
  ["Long-Context", "b-lc", "2519", "30.2", "76.9", "11.9 [1336]", "921/2519", "99.8"],
  ["RegBridge", "regbridge", "2519", "88.4", "88.4", "100.0 [1629]", "0/2519", "100.0"],
  ["Crosswalk-only (reference, no text)", "crosswalk-only", "2519", "71.5", "71.5", "100.0 [1801]", "0/2519", "100.0"],
]);

const confusion = (system: string, id: string, unsafe: number) => ({
  system,
  system_id: id,
  predicted: ["ADD_REQUIRED_CONTENT", "NO_OUTPUT", "REUSE_AS_IS"],
  gold: ["ADD_REQUIRED_CONTENT", "REUSE_AS_IS"],
  matrix: [
    [170, 8, unsafe],
    [1, 0, 87],
  ],
});

export function fixtureBundle(profile: "gpt-oss-120b" | "beam"): EvaluationBundle {
  const beam = profile === "beam";
  return {
    schema: "rg_results.bundle/1",
    read_only: true,
    profile,
    label: beam ? "Beam" : "gpt-oss-120b",
    open_weight: true,
    tables_dir: `results/rg/heldout-tables/${profile}`,
    tiers: {
      P: {
        tier: "P",
        status: "scored",
        main,
        ablations: beam ? null : ablations,
        itemwise_subset: itemwise,
        paired,
        change_types: changeTypes,
        confusion: {
          regbridge: confusion("RegBridge", "regbridge", 4),
          "b-lc": confusion("Long-Context", "b-lc", 120),
          "b-itemwise": confusion("ItemWise", "b-itemwise", 60),
        },
      },
      H: { tier: "H", status: "pending" },
      M: { tier: "M", status: "scored", mechanical: tierM },
    },
    format_compliance: compliance,
    tagging: null,
    runs: [
      {
        run_id: "fixture-run-1",
        system: "RegBridge",
        system_id: "regbridge",
        role: "tier_p",
        model_profile: profile,
        documents: 55,
        subset: { declared: "headline", definition: "fixture", size: 55 },
        reportable: true,
        config_digest: "0123456789abcdef",
        gold_digest: "fedcba9876543210",
        usage: null,
        invalid_output: { requested_rows: 2466, pipeline_failed_items: 102 },
        failed_call_kinds: { unsupported_citation: 17, invalid_output: 1 },
        unsafe_misses: [1, 2, 3, 4].map((i) => ({
          tier: "P",
          doc_id: `fixture-doc-${i}`,
          pair_id: "prisma-2009-2020",
          target_item: "PRISMA-2020:1",
          legacy_item: "PRISMA-2009:1",
          change_type: "REVISED",
          gold: "ADD_REQUIRED_CONTENT",
          pred: "REUSE_AS_IS",
          confidence: 0.693,
        })),
      },
    ],
    freeze: { frozen_at: "2026-12-07T06:20:13.158371+00:00", components: { scoring_code: "5329aa498959964a" } },
    layout_change: null,
  };
}

export const FIXTURE_INDEX: EvaluationIndex = {
  schema: "rg_results.index/1",
  read_only: true,
  profiles: [
    { profile: "gpt-oss-120b", label: "gpt-oss-120b", open_weight: true, tiers_scored: ["P"], has_tier_m: true, has_ablations: true },
    { profile: "beam", label: "Beam", open_weight: true, tiers_scored: ["P"], has_tier_m: true, has_ablations: false },
  ],
  freeze: { frozen_at: "2026-12-07T06:20:13.158371+00:00", components: {} },
  layout_change: null,
};

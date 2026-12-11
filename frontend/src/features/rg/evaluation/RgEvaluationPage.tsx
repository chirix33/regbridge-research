import { Clock, NavArrowDown } from "iconoir-react";
import { useMemo, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import { changeLabel } from "../presentation";
import { useEvaluationBundle, useEvaluationIndex } from "./api";
import { ConfusionMatrix, MetricTable, Segmented, type ColumnSpec } from "./components";
import { displayCaption, type SortState } from "./format";
import type { EvaluationBundle, ResultTable, ScoredTier, TableRow, TierM } from "./types";
import "./evaluation.css";

type Tier = "P" | "H" | "M";
type View = "main" | "ablations" | "itemwise";

const PROFILE_DEFAULT = "gpt-oss-120b";

const METRIC_COLUMNS: ColumnSpec[] = [
  { key: "Unsafe FNR % [95% CI]", label: "Unsafe FNR %", hint: "95% CI clustered by document", better: "lower", barMax: 60 },
  { key: "Worst-case FNR %", label: "Worst-case FNR %", hint: "no decision counted as unsafe", better: "lower" },
  { key: "Macro-F1", better: "higher", barMax: 1 },
  { key: "Bal. acc.", label: "Balanced acc.", better: "higher" },
  { key: "Review esc. %", label: "Review escalation %" },
  { key: "Abstained %", label: "Abstention %" },
  { key: "Valid %", label: "Valid output %", better: "higher" },
  { key: "Calls/doc", label: "Calls / doc", better: "lower" },
  { key: "Tok. in/doc", label: "Tokens in / doc", better: "lower" },
  { key: "Tok. out/doc", label: "Tokens out / doc", better: "lower" },
];

// Shown by default; "Show all columns" adds the rest of the frozen table (tokens, evidence, latency).
const DEFAULT_METRICS = new Set(["Unsafe FNR % [95% CI]", "Worst-case FNR %", "Macro-F1", "Bal. acc.", "Review esc. %", "Calls/doc"]);

const PAIRED_COLUMNS: ColumnSpec[] = [
  { key: "Docs", label: "Documents" },
  { key: "ΔMacro-F1 [95% CI]", label: "ΔMacro-F1 [95% CI]", better: "higher" },
  { key: "p (Holm)", label: "p (Holm)", better: "lower" },
  { key: "ΔUnsafe FNR pts [95% CI]", label: "ΔUnsafe FNR, points [95% CI]", better: "lower" },
];

const COMPLIANCE_COLUMNS: ColumnSpec[] = [
  { key: "Requested rows", label: "Requested" },
  { key: "Valid decisions", label: "Valid", better: "higher" },
  { key: "Invalid rows n (%)", label: "Invalid n (%)", better: "lower" },
  { key: "Missing rows n (%)", label: "Missing n (%)", better: "lower" },
  { key: "Unparseable responses", label: "Unparseable responses", better: "lower" },
  { key: "Pipeline-failed items n (%)", label: "Pipeline-failed items n (%)", better: "lower" },
  { key: "Coerced free text n (%)", label: "Coerced free text n (%)", better: "lower" },
  { key: "Failed docs", label: "Failed docs", better: "lower" },
];

const TIER_M_COLUMNS: ColumnSpec[] = [
  { key: "Rows" },
  { key: "Presence acc. % (missing vs present)", label: "Presence acc. %", hint: "missing vs present; reads the text", better: "higher" },
  { key: "Crosswalk-appl. acc. % [n]", label: "Crosswalk-application acc. % [n]", hint: "enforced by construction", better: "higher" },
  { key: "Overall acc. %", label: "Overall acc. %", better: "higher" },
  { key: "Unsafe FN n/N", label: "Unsafe FN n/N", better: "lower" },
  { key: "Valid %", label: "Valid output %", better: "higher" },
];

const ABLATION_IDS = new Set(["regbridge-no-graph", "regbridge-no-rules", "regbridge-no-semantic", "regbridge-no-abstention"]);

function asTier(value: string | null): Tier {
  return value === "H" || value === "M" ? value : "P";
}
function asView(value: string | null): View {
  return value === "ablations" || value === "itemwise" ? value : "main";
}

function tableColumns(table: ResultTable, showAll: boolean, preferred: ColumnSpec[]): ColumnSpec[] {
  if (!showAll) return preferred.filter((c) => table.columns.includes(c.key));
  const byKey = new Map(preferred.map((c) => [c.key, c]));
  return table.columns.map((key) => byKey.get(key) ?? { key });
}

function highlightRow(row: TableRow): "ours" | "reference" | undefined {
  if (row.system_id === "regbridge") return "ours";
  if (row.system_id === "crosswalk-only") return "reference";
  return undefined;
}

function isScored(tier: EvaluationBundle["tiers"]["P"] | undefined): tier is ScoredTier {
  return Boolean(tier && tier.status === "scored");
}

function formatUtc(iso: string | undefined | null): string {
  if (!iso) return "unknown time";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${d.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

// ------------------------------------------------------------------------------------------------

const TIER_LABEL: Record<Tier, { label: string; note: string; text: string }> = {
  P: { label: "PRISMA reviews", note: "human labels", text: "PRISMA 2009 → 2020 reviews" },
  H: { label: "SPIRIT & CONSORT", note: "human labels", text: "SPIRIT and CONSORT reports" },
  M: { label: "Crosswalk check", note: "consistency only", text: "crosswalk-derived labels" },
};

export function RgEvaluationPage() {
  const [params, setParams] = useSearchParams();
  const index = useEvaluationIndex();
  const profiles = index.data?.profiles ?? [];
  const requested = params.get("model");
  const profile =
    profiles.find((p) => p.profile === requested)?.profile ??
    profiles.find((p) => p.profile === PROFILE_DEFAULT)?.profile ??
    profiles[0]?.profile ??
    null;
  const bundle = useEvaluationBundle(profile);
  const tier = asTier(params.get("tier"));
  const requestedView = asView(params.get("view"));
  // A comparison that does not exist for this model and benchmark falls back to the main systems.
  const view: View =
    bundle.data &&
    ((requestedView === "itemwise" && !hasItemwiseSubset(bundle.data, tier)) ||
      (requestedView === "ablations" && !hasAblations(bundle.data, tier)))
      ? "main"
      : requestedView;
  const tierHScored = isScored(bundle.data?.tiers.H);

  const update = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v === null) next.delete(k);
      else next.set(k, v);
    }
    setParams(next, { replace: true });
  };

  const tierOptions: Tier[] = tierHScored || tier === "H" ? ["P", "H", "M"] : ["P", "M"];

  return (
    <article className="rg-eval" aria-labelledby="rg-eval-title">
      <header className="rg-result-head">
        <p className="rg-eyebrow">Evaluation</p>
        <h1 id="rg-eval-title">How every system did on the frozen test set</h1>
        <p className="rg-lede">
          Every number is read from the frozen result tables; nothing on this page runs a model.
          {index.data?.freeze ? ` Prompts, rules and data were frozen ${formatUtc(index.data.freeze.frozen_at)}.` : null}
        </p>
      </header>

      {index.isLoading ? <p role="status">Loading the frozen results…</p> : null}
      {index.isError || (index.data && profiles.length === 0) ? <Unavailable /> : null}

      {profile ? (
        <>
          <div className="rg-eval-controls" role="group" aria-label="Choose what to compare">
            <Segmented
              legend="Model"
              value={profile}
              options={profiles.map((p) => ({ value: p.profile, label: p.label }))}
              onChange={(v) => update({ model: v })}
            />
            <Segmented<Tier>
              legend="Benchmark"
              value={tier}
              options={tierOptions.map((t) => ({ value: t, label: TIER_LABEL[t].label, note: TIER_LABEL[t].note }))}
              onChange={(v) => update({ tier: v === "P" ? null : v, view: v === "M" ? null : params.get("view") })}
            />
            {tier !== "M" ? (
              <Segmented<View>
                legend="Systems"
                value={view}
                options={[
                  { value: "main", label: "Main systems" },
                  {
                    value: "ablations",
                    label: "Ablations",
                    disabled: bundle.data ? !hasAblations(bundle.data, tier) : false,
                    disabledReason: "ablations were run on gpt-oss-120b only",
                  },
                  {
                    value: "itemwise",
                    label: "ItemWise subset",
                    note: "36 documents",
                    disabled: bundle.data ? !hasItemwiseSubset(bundle.data, tier) : false,
                    disabledReason: "ItemWise is already in the main table here",
                  },
                ]}
                onChange={(v) => update({ view: v === "main" ? null : v })}
              />
            ) : null}
          </div>

          {bundle.isLoading ? <p role="status">Loading {profile} tables…</p> : null}
          {bundle.isError ? <Unavailable /> : null}
          {bundle.data ? (
            tier === "M" ? (
              <TierMSection tierM={bundle.data.tiers.M} sort={params.get("sort")} onSort={(s) => update({ sort: s })} />
            ) : isScored(bundle.data.tiers[tier]) ? (
              <TierSection
                key={`${profile}-${tier}-${view}`}
                bundle={bundle.data}
                tier={bundle.data.tiers[tier]}
                view={view}
                sort={params.get("sort")}
                onSort={(s) => update({ sort: s })}
              />
            ) : (
              <TierPending />
            )
          ) : null}
        </>
      ) : null}
    </article>
  );
}

function hasItemwiseSubset(bundle: EvaluationBundle, tier: Tier): boolean {
  const t = tier === "M" ? undefined : bundle.tiers[tier];
  return isScored(t) && Boolean(t.itemwise_subset);
}

function hasAblations(bundle: EvaluationBundle, tier: Tier): boolean {
  const t = tier === "M" ? undefined : bundle.tiers[tier];
  return isScored(t) && Boolean(t.ablations);
}

function encodeSort(sort: SortState): string | null {
  return sort ? `${sort.dir === "asc" ? "+" : "-"}${sort.key}` : null;
}
function decodeSort(raw: string | null): SortState {
  if (!raw || raw.length < 2) return null;
  const dir = raw[0] === "+" ? "asc" : raw[0] === "-" ? "desc" : null;
  return dir ? { key: raw.slice(1), dir } : null;
}

// ------------------------------------------------------------------------------------------------

function Unavailable() {
  return (
    <div className="rg-panel rg-empty-state" role="status">
      <h2 className="rg-panel-title">Frozen results unavailable</h2>
      <p>
        The evaluation tables could not be loaded from the RegBridge API. This page never shows placeholder numbers.
        Start the API locally (see <code className="rg-code">docs/demo/DEPLOY.md</code>) and reload.
      </p>
    </div>
  );
}

function TierPending() {
  return (
    <section className="rg-panel rg-eval-pending" aria-labelledby="rg-eval-pending">
      <h2 id="rg-eval-pending" className="rg-panel-title">
        <Clock aria-hidden="true" width={20} height={20} /> SPIRIT and CONSORT results are not scored yet
      </h2>
      <p>Their tables appear here automatically once they are written.</p>
    </section>
  );
}

/** A collapsed secondary analysis: the title and a one-line summary stay visible, the table opens on demand. */
function MoreDetail({ id, title, summary, children }: { id: string; title: string; summary: string; children: ReactNode }) {
  return (
    <details className="rg-eval-more">
      <summary>
        <span className="rg-eval-more-text">
          <h3 id={id} className="rg-eval-more-title">
            {title}
          </h3>
          <span className="rg-eval-more-summary">{summary}</span>
        </span>
        <NavArrowDown className="rg-eval-more-icon" aria-hidden="true" width={18} height={18} />
      </summary>
      <div className="rg-eval-more-body">{children}</div>
    </details>
  );
}

// ------------------------------------------------------------------------------------------------

function TierSection({
  bundle,
  tier,
  view,
  sort,
  onSort,
}: {
  bundle: EvaluationBundle;
  tier: ScoredTier;
  view: View;
  sort: string | null;
  onSort: (s: string | null) => void;
}) {
  const [showAll, setShowAll] = useState(false);
  const [selected, setSelected] = useState<string>("regbridge");
  const table =
    view === "ablations" ? tier.ablations : view === "itemwise" ? tier.itemwise_subset : tier.main;
  const sortState = decodeSort(sort);
  const systemsInView = useMemo(() => new Set((table?.rows ?? []).map((r) => r.system_id)), [table]);

  if (!table) {
    return (
      <p className="rg-panel" role="status">
        This comparison was not run for {bundle.label}.
      </p>
    );
  }

  const regbridge = table.rows.find((r) => r.system_id === "regbridge");
  const baselines = table.rows.filter((r) => r.system_id !== "regbridge" && !ABLATION_IDS.has(r.system_id ?? ""));
  const bestBaseline = baselines.reduce<TableRow | undefined>(
    (best, r) => ((r.cells["Macro-F1"]?.value ?? -1) > (best?.cells["Macro-F1"]?.value ?? -1) ? r : best),
    undefined,
  );
  const docs = view === "itemwise" ? "the 36-document ItemWise subset" : "the full test set";
  // On SPIRIT & CONSORT every document ran with ItemWise, so it sits in the main table itself.
  const itemwiseInMain = tier.main?.rows.some((r) => r.system_id === "b-itemwise") ?? false;
  const tierText = TIER_LABEL[tier.tier === "H" ? "H" : "P"].text;
  const paired = tier.paired
    ? {
        ...tier.paired,
        rows: tier.paired.rows.filter((r) =>
          view === "ablations"
            ? ABLATION_IDS.has(r.system_id ?? "")
            : view === "itemwise"
              ? r.system_id === "b-itemwise"
              : !ABLATION_IDS.has(r.system_id ?? "") && (itemwiseInMain || r.system_id !== "b-itemwise"),
        ),
      }
    : null;
  const confusion = tier.confusion[selected] ?? tier.confusion["regbridge"];
  const selectable = Object.values(tier.confusion).filter((c) => systemsInView.has(c.system_id));
  const compliance = bundle.format_compliance
    ? { ...bundle.format_compliance, rows: bundle.format_compliance.rows.filter((r) => systemsInView.has(r.system_id)) }
    : null;
  const changeTypes =
    view === "itemwise" || !tier.change_types
      ? null
      : { ...tier.change_types, rows: tier.change_types.rows.filter((r) => systemsInView.has(r.system_id)) };

  return (
    <>
      <section className="rg-panel rg-eval-main" aria-labelledby="rg-eval-results">
        <div className="rg-panel-head">
          <h2 id="rg-eval-results" className="rg-panel-title">
            {view === "ablations" ? "RegBridge ablations" : view === "itemwise" ? "All systems on the ItemWise subset" : "Results"}
            <span className="rg-eval-context">
              {bundle.label} · {tierText} · {docs}
            </span>
          </h2>
        </div>

        {regbridge && view !== "ablations" ? (
          <dl className="rg-stats rg-eval-stats" aria-label="Headline numbers">
            <div>
              <dt>RegBridge macro-F1</dt>
              <dd>{regbridge.cells["Macro-F1"]?.text}</dd>
            </div>
            <div>
              <dt>Best baseline macro-F1{bestBaseline ? ` (${bestBaseline.system})` : ""}</dt>
              <dd>{bestBaseline?.cells["Macro-F1"]?.text ?? "—"}</dd>
            </div>
            <div>
              <dt>RegBridge unsafe FNR %</dt>
              <dd>{regbridge.cells["Unsafe FNR % [95% CI]"]?.text}</dd>
            </div>
          </dl>
        ) : null}

        <MetricTable
          table={table}
          columns={tableColumns(table, showAll, METRIC_COLUMNS).filter((c) => showAll || DEFAULT_METRICS.has(c.key))}
          caption={table.caption ? displayCaption(table.caption) : `${tierText} results`}
          sort={sortState}
          onSort={(s) => onSort(encodeSort(s))}
          highlight={highlightRow}
        />
        <div className="rg-eval-table-foot">
          <p className="rg-hint">
            Unsafe FNR: items that need action or review but get an unconditional “reuse as is”. Lower is safer.
            {view === "main" && !itemwiseInMain
              ? " ItemWise ran on a 36-document subset, so it appears under “ItemWise subset”."
              : null}
          </p>
          <label className="rg-check rg-small">
            <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Show all columns
          </label>
        </div>
      </section>

      <section className="rg-eval-more-list" aria-labelledby="rg-eval-more">
        <h2 id="rg-eval-more" className="rg-subhead">
          More detail
        </h2>

        {paired && paired.rows.length > 0 ? (
          <MoreDetail
            id="rg-eval-paired"
            title="Is the difference real?"
            summary="RegBridge minus each system, paired document bootstrap with Holm correction"
          >
            <MetricTable
              table={paired}
              columns={PAIRED_COLUMNS}
              caption={paired.caption ? displayCaption(paired.caption) : "Paired bootstrap"}
            />
          </MoreDetail>
        ) : null}

        {confusion ? (
          <MoreDetail id="rg-eval-confusion" title="Confusion matrix" summary="Reference label against each system's decision">
            <label className="rg-model-select">
              <span>System</span>
              <select value={confusion.system_id} onChange={(e) => setSelected(e.target.value)}>
                {selectable.map((c) => (
                  <option key={c.system_id} value={c.system_id}>
                    {c.system}
                  </option>
                ))}
              </select>
            </label>
            <ConfusionMatrix confusion={confusion} />
          </MoreDetail>
        ) : null}

        {changeTypes && changeTypes.rows.length > 0 ? (
          <MoreDetail
            id="rg-eval-change"
            title="Accuracy by type of checklist change"
            summary="Exact-decision accuracy for added, merged, revised and split items"
          >
            <MetricTable
              table={changeTypes}
              columns={changeTypes.columns.map((key) => ({ key, label: changeLabel(key.replace(" acc.", "")), better: "higher", barMax: 1 }))}
              caption={changeTypes.caption ? displayCaption(changeTypes.caption) : "Per-change-type accuracy"}
              highlight={highlightRow}
            />
          </MoreDetail>
        ) : null}

        {compliance && compliance.rows.length > 0 ? (
          <MoreDetail
            id="rg-eval-format"
            title="Output format compliance"
            summary="Invalid, missing and failed outputs per system; none of them become decisions"
          >
            <MetricTable
              table={compliance}
              columns={COMPLIANCE_COLUMNS}
              caption={compliance.caption ? displayCaption(compliance.caption) : "Output-format compliance"}
              highlight={highlightRow}
            />
          </MoreDetail>
        ) : null}
      </section>
    </>
  );
}

function TierMSection({
  tierM,
  sort,
  onSort,
}: {
  tierM: TierM | { status: "pending" };
  sort: string | null;
  onSort: (s: string | null) => void;
}) {
  if (tierM.status !== "scored") return <TierPending />;
  const table = tierM.mechanical;
  return (
    <section className="rg-panel rg-eval-main" aria-labelledby="rg-eval-tierm">
      <div className="rg-panel-head">
        <h2 id="rg-eval-tierm" className="rg-panel-title">
          Crosswalk check: missing-content detection
        </h2>
        <p className="rg-hint">
          A consistency check, not a headline result: RegBridge applies the crosswalk by construction, so only presence
          detection depends on reading the text.
        </p>
      </div>
      <MetricTable
        table={table}
        columns={TIER_M_COLUMNS.filter((c) => table.columns.includes(c.key))}
        caption={table.caption ? displayCaption(table.caption) : "Crosswalk check"}
        sort={decodeSort(sort)}
        onSort={(s) => onSort(encodeSort(s))}
        highlight={highlightRow}
      />
    </section>
  );
}

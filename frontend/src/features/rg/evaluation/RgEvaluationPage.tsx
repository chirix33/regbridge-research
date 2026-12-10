import { Clock, InfoCircle, Lock, StatsReport, WarningTriangle } from "iconoir-react";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { changeLabel } from "../presentation";
import { useEvaluationBundle, useEvaluationIndex } from "./api";
import { ConfusionMatrix, MetricTable, Segmented, type ColumnSpec } from "./components";
import { decisionName, type SortState } from "./format";
import type { EvaluationBundle, ResultTable, RunSummary, ScoredTier, TableRow, TierM } from "./types";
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

function regbridgeRun(bundle: EvaluationBundle): RunSummary | undefined {
  return bundle.runs.find((r) => r.system_id === "regbridge" && r.role === "tier_p");
}

// ------------------------------------------------------------------------------------------------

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
  const view = asView(params.get("view"));

  const update = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v === null) next.delete(k);
      else next.set(k, v);
    }
    setParams(next, { replace: true });
  };

  return (
    <article className="rg-eval" aria-labelledby="rg-eval-title">
      <header className="rg-result-head">
        <p className="rg-eyebrow">Held-out evaluation</p>
        <h1 id="rg-eval-title">How every system did on the frozen held-out benchmark</h1>
        <p className="rg-lede">
          Read-only view of the result tables written at the held-out freeze. Nothing on this page runs a model or
          re-scores a run: every number is the exact text of a frozen table under{" "}
          <code className="rg-code">results/rg/heldout-tables/</code>.
        </p>
        {index.data?.freeze ? (
          <p className="rg-eval-freeze rg-small">
            <Lock aria-hidden="true" width={14} height={14} />
            <span>
              Prompts, rules, splits and data frozen{" "}
            {formatUtc(index.data.freeze.frozen_at)}.
            {index.data.layout_change ? " Tables were regenerated once afterwards with a layout-only change (see Runs and provenance)." : null}
            </span>
          </p>
        ) : null}
      </header>

      {index.isLoading ? <p role="status">Loading the frozen results…</p> : null}
      {index.isError || (index.data && profiles.length === 0) ? <Unavailable /> : null}

      {profile ? (
        <>
          <HonestyNotes bundle={bundle.data} />
          <div className="rg-eval-controls" role="group" aria-label="Choose what to compare">
            <Segmented
              legend="Model"
              value={profile}
              options={profiles.map((p) => ({ value: p.profile, label: p.label, note: "open-weight" }))}
              onChange={(v) => update({ model: v })}
            />
            <Segmented<Tier>
              legend="Benchmark tier"
              value={tier}
              options={[
                { value: "P", label: "Tier P", note: "headline, 31 PRISMA reviews" },
                {
                  value: "H",
                  label: "Tier H",
                  note: isScored(bundle.data?.tiers.H) ? "headline, human-annotated" : "pending gold freeze",
                },
                { value: "M", label: "Tier M", note: "consistency check" },
              ]}
              onChange={(v) => update({ tier: v === "P" ? null : v })}
            />
            <Segmented<View>
              legend="Comparison"
              value={tier === "M" ? "main" : view}
              options={[
                { value: "main", label: "Main systems" },
                {
                  value: "ablations",
                  label: "Ablations",
                  disabled: tier === "M" || (bundle.data ? !hasAblations(bundle.data, tier) : false),
                  disabledReason:
                    tier === "M" ? "not reported on Tier M" : `ablations were run on gpt-oss-120b only`,
                },
                {
                  value: "itemwise",
                  label: "ItemWise subset",
                  note: "36 documents",
                  disabled: tier === "M",
                  disabledReason: "not reported on Tier M",
                },
              ]}
              onChange={(v) => update({ view: v === "main" ? null : v })}
            />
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
                onView={(v) => update({ view: v === "main" ? null : v })}
              />
            ) : (
              <TierPending tier={tier} />
            )
          ) : null}

          {bundle.data ? <Provenance bundle={bundle.data} /> : null}
        </>
      ) : null}
    </article>
  );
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
        The evaluation tables could not be loaded from the RegBridge API. This page never shows placeholder or mock
        numbers. Start the API locally (see <code className="rg-code">docs/demo/DEPLOY.md</code>) and reload.
      </p>
    </div>
  );
}

function TierPending({ tier }: { tier: Tier }) {
  return (
    <section className="rg-panel rg-eval-pending" aria-labelledby="rg-eval-pending">
      <h2 id="rg-eval-pending" className="rg-panel-title">
        <Clock aria-hidden="true" width={20} height={20} /> Tier {tier} is not scored yet
      </h2>
      <p>
        Tier H covers 24 held-out trial protocols and results reports labelled by trained annotators. It is scored
        only after the annotation gold freezes (noon, 9 December 2026), so that no system output can influence the
        labels. Its tables appear here automatically once they are written.
      </p>
    </section>
  );
}

function HonestyNotes({ bundle }: { bundle: EvaluationBundle | undefined }) {
  const run = bundle ? regbridgeRun(bundle) : undefined;
  const misses = run?.unsafe_misses ?? [];
  const missItems = [...new Set(misses.map((m) => m.target_item))];
  const failed = run?.invalid_output?.pipeline_failed_items ?? 0;
  const requested = run?.invalid_output?.requested_rows ?? 0;
  const kinds = run?.failed_call_kinds ?? {};
  const kindTotal = Object.values(kinds).reduce((a, b) => a + b, 0);
  const pct = requested ? (100 * failed) / requested : 0;
  return (
    <section className="rg-eval-notes" aria-labelledby="rg-eval-notes-title">
      <h2 id="rg-eval-notes-title" className="rg-subhead">
        <InfoCircle aria-hidden="true" width={16} height={16} /> Read these results with
      </h2>
      <ul>
        <li>
          <strong>Open-weight models only:</strong> gpt-oss-120b and Beam on Ollama Cloud. Every model-based system
          uses the same prompts, caps and documents on each model.
        </li>
        <li>
          <strong>Reference labels, not expert validation.</strong> Tier P labels come from PRISMA-AI human item
          judgements; Tier H labels from trained annotators; crosswalks and Tier M from the author&apos;s own
          adjudication of the official alignment tables. None is expert-validated.
        </li>
        <li>
          <strong>ItemWise ran on a pre-declared 36-document subset</strong> because of its cost (one prompt per
          item). It appears only in the “ItemWise subset” comparison, where every system is re-scored on the same
          documents.
        </li>
        <li>
          <strong>Tier M is a consistency check, not a headline result.</strong> Applying the crosswalk is enforced by
          construction; only presence detection depends on the document text. A text-blind crosswalk-only reference
          row is shown for scale.
        </li>
        {bundle && misses.length > 0 ? (
          <li data-tone="warn">
            <strong>Known RegBridge failure ({bundle.label}):</strong> all {misses.length} unsafe misses on the headline
            tier are on {missItems.join(", ")}
            {missItems.length === 1 && missItems[0] === "PRISMA-2020:1"
              ? " (the title). Each legacy title says “meta-analysis” but not “systematic review”; the advisory wording-only rule passed them as reusable without a semantic check."
              : "."}{" "}
            See “Unsafe misses” below.
          </li>
        ) : null}
        {bundle && failed > 0 ? (
          <li data-tone={pct >= 2 ? "warn" : undefined}>
            <strong>Items with no decision ({bundle.label}):</strong> RegBridge gave no decision for {failed} of{" "}
            {requested.toLocaleString("en")} items ({pct.toFixed(1)}%)
            {kindTotal > 0 ? (
              <>
                , because {kindTotal} semantic-check calls failed validation:{" "}
                {Object.entries(kinds)
                  .sort((a, b) => b[1] - a[1])
                  .map(([k, v]) => `${v} ${k.replace(/_/g, " ")}${v === 1 ? "" : "s"}`)
                  .join(", ")}
              </>
            ) : null}
            . They are never turned into decisions; they count as missing, and as unsafe in the worst-case FNR column.
          </li>
        ) : null}
      </ul>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------

function TierSection({
  bundle,
  tier,
  view,
  sort,
  onSort,
  onView,
}: {
  bundle: EvaluationBundle;
  tier: ScoredTier;
  view: View;
  sort: string | null;
  onSort: (s: string | null) => void;
  onView: (v: View) => void;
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
        This comparison was not run for {bundle.label} on Tier {tier.tier}.
      </p>
    );
  }

  const regbridge = table.rows.find((r) => r.system_id === "regbridge");
  const baselines = table.rows.filter((r) => r.system_id !== "regbridge" && !ABLATION_IDS.has(r.system_id ?? ""));
  const bestBaseline = baselines.reduce<TableRow | undefined>(
    (best, r) => ((r.cells["Macro-F1"]?.value ?? -1) > (best?.cells["Macro-F1"]?.value ?? -1) ? r : best),
    undefined,
  );
  const docs = view === "itemwise" ? "the 36-document ItemWise subset" : "the full held-out set";
  const tierText = tier.tier === "P" ? "Tier P (PRISMA 2009 → 2020)" : "Tier H (SPIRIT and CONSORT)";
  const paired = tier.paired
    ? {
        ...tier.paired,
        rows: tier.paired.rows.filter((r) =>
          view === "ablations"
            ? ABLATION_IDS.has(r.system_id ?? "")
            : view === "itemwise"
              ? r.system_id === "b-itemwise"
              : !ABLATION_IDS.has(r.system_id ?? "") && r.system_id !== "b-itemwise",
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
  const run = regbridgeRun(bundle);

  return (
    <>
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
          <div>
            <dt>Model</dt>
            <dd className="rg-eval-stat-small">{bundle.label}, open-weight</dd>
          </div>
        </dl>
      ) : null}

      <section className="rg-panel" aria-labelledby="rg-eval-results">
        <div className="rg-panel-head">
          <h2 id="rg-eval-results" className="rg-panel-title">
            <StatsReport aria-hidden="true" width={20} height={20} />{" "}
            {view === "ablations" ? "RegBridge ablations" : view === "itemwise" ? "All systems on the ItemWise subset" : "Main results"}
          </h2>
          <p className="rg-hint">
            {tierText}, {bundle.label}, on {docs}. Unsafe FNR is the share of items that need action or review but get
            an unconditional “reuse as is”. Select a column header to sort; select a system to see its confusion matrix.
          </p>
          <label className="rg-check rg-small">
            <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Show every column
            of the frozen table (evidence, cost, latency)
          </label>
        </div>
        <MetricTable
          table={table}
          columns={tableColumns(table, showAll, METRIC_COLUMNS)}
          caption={table.caption ?? `${tierText} results`}
          sort={sortState}
          onSort={(s) => onSort(encodeSort(s))}
          highlight={highlightRow}
          selected={confusion?.system_id ?? null}
          onSelect={(row) => row.system_id && setSelected(row.system_id)}
        />
        {view === "main" ? (
          <p className="rg-hint">
            ItemWise is not in this table: it ran on a pre-declared 36-document subset.{" "}
            <button type="button" className="rg-link-button" onClick={() => onView("itemwise")}>
              Compare all systems on that subset
            </button>
            .
          </p>
        ) : null}
        {view === "itemwise" ? (
          <p className="rg-hint">
            Tier P documents in the subset: {paired?.rows[0]?.cells["Docs"]?.text ?? "—"}. The other subset documents
            are SPIRIT and CONSORT reports, scored under Tier H.
          </p>
        ) : null}
      </section>

      {paired && paired.rows.length > 0 ? (
        <section className="rg-panel" aria-labelledby="rg-eval-paired">
          <div className="rg-panel-head">
            <h2 id="rg-eval-paired" className="rg-panel-title">Is the difference real? RegBridge minus each system</h2>
            <p className="rg-hint">
              Paired document-level bootstrap ({paired.rows[0]?.detail?.resamples?.toLocaleString("en") ?? "5,000"}{" "}
              resamples), two-sided p-values with Holm correction across all comparisons. Positive ΔMacro-F1 and
              negative ΔUnsafe FNR favour RegBridge.
            </p>
          </div>
          <MetricTable
            table={paired}
            columns={PAIRED_COLUMNS}
            caption={paired.caption ?? "Paired bootstrap"}
          />
        </section>
      ) : null}

      <div className="rg-eval-stack">
        {confusion ? (
          <section className="rg-panel" aria-labelledby="rg-eval-confusion">
            <div className="rg-panel-head">
              <h2 id="rg-eval-confusion" className="rg-panel-title">Confusion matrix</h2>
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
            </div>
            <ConfusionMatrix confusion={confusion} />
          </section>
        ) : null}

        {changeTypes && changeTypes.rows.length > 0 ? (
          <section className="rg-panel" aria-labelledby="rg-eval-change">
            <div className="rg-panel-head">
              <h2 id="rg-eval-change" className="rg-panel-title">Accuracy by type of checklist change</h2>
              <p className="rg-hint">Exact-decision accuracy (0–1) on items whose new-version entry has that change type.</p>
            </div>
            <MetricTable
              table={changeTypes}
              columns={changeTypes.columns.map((key) => ({ key, label: changeLabel(key.replace(" acc.", "")), better: "higher", barMax: 1 }))}
              caption={changeTypes.caption ?? "Per-change-type accuracy"}
              highlight={highlightRow}
            />
          </section>
        ) : null}
      </div>

      {compliance && compliance.rows.length > 0 ? (
        <section className="rg-panel" aria-labelledby="rg-eval-format">
          <div className="rg-panel-head">
            <h2 id="rg-eval-format" className="rg-panel-title">Output format compliance</h2>
            <p className="rg-hint">
              Over all held-out items for each system. Invalid, missing and pipeline-failed rows never become
              decisions. Coerced free text (a non-string rationale or repair turned into text) is accepted but
              counted.
            </p>
          </div>
          <MetricTable
            table={compliance}
            columns={COMPLIANCE_COLUMNS}
            caption={compliance.caption ?? "Output-format compliance"}
            highlight={highlightRow}
          />
        </section>
      ) : null}

      {view !== "ablations" && run?.unsafe_misses && run.unsafe_misses.length > 0 ? (
        <section className="rg-panel" aria-labelledby="rg-eval-misses">
          <div className="rg-panel-head">
            <h2 id="rg-eval-misses" className="rg-panel-title">
              <WarningTriangle aria-hidden="true" width={20} height={20} /> RegBridge unsafe misses ({bundle.label})
            </h2>
            <p className="rg-hint">
              Every headline-tier item RegBridge reused as is although the reference label needs action, read from the
              run&apos;s scored rows. These documents are not CC BY, so their text is not shown in the demo.
            </p>
          </div>
          <div className="rg-table-scroll">
            <table className="rg-table">
              <caption className="rg-sr-only">RegBridge unsafe misses</caption>
              <thead>
                <tr>
                  <th scope="col">Document</th>
                  <th scope="col">New item</th>
                  <th scope="col">Old item</th>
                  <th scope="col">Change</th>
                  <th scope="col">Reference label</th>
                  <th scope="col">RegBridge</th>
                  <th scope="col">Confidence</th>
                </tr>
              </thead>
              <tbody>
                {run.unsafe_misses.map((m) => (
                  <tr key={`${m.doc_id}-${m.target_item}`}>
                    <th scope="row">{m.doc_id}</th>
                    <td>{m.target_item}</td>
                    <td>{m.legacy_item ?? "—"}</td>
                    <td>{changeLabel(m.change_type)}</td>
                    <td>{decisionName(m.gold)}</td>
                    <td>{decisionName(m.pred)}</td>
                    <td>{m.confidence?.toFixed(2) ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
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
  if (tierM.status !== "scored") return <TierPending tier="M" />;
  const table = tierM.mechanical;
  return (
    <section className="rg-panel" aria-labelledby="rg-eval-tierm">
      <div className="rg-panel-head">
        <h2 id="rg-eval-tierm" className="rg-panel-title">Tier M: missing-content detection and crosswalk consistency</h2>
        <p className="rg-eval-callout">
          <WarningTriangle aria-hidden="true" width={16} height={16} />
          <span>
            <strong>Not a headline result.</strong> Tier M labels follow mechanically from the crosswalk change type
            plus whether the old item&apos;s text is present. RegBridge applies the crosswalk by construction, so its
            crosswalk-application accuracy is 100% by design; only presence detection depends on reading the text.
            The crosswalk-only reference reads no text at all.
          </span>
        </p>
      </div>
      <MetricTable
        table={table}
        columns={TIER_M_COLUMNS.filter((c) => table.columns.includes(c.key))}
        caption={table.caption ?? "Tier M"}
        sort={decodeSort(sort)}
        onSort={(s) => onSort(encodeSort(s))}
        highlight={highlightRow}
      />
    </section>
  );
}

function short(digest: string | null | undefined): string {
  return digest ? digest.slice(0, 12) : "—";
}

function Provenance({ bundle }: { bundle: EvaluationBundle }) {
  const freeze = bundle.freeze;
  return (
    <details className="rg-panel rg-eval-provenance">
      <summary>
        <strong>Runs and provenance</strong>{" "}
        <span className="rg-muted rg-small">
          ({bundle.runs.length} runs, all from <code className="rg-code">{bundle.tables_dir}</code>)
        </span>
      </summary>
      <div className="rg-table-scroll">
        <table className="rg-table">
          <caption className="rg-sr-only">Runs behind the {bundle.label} tables</caption>
          <thead>
            <tr>
              <th scope="col">System</th>
              <th scope="col">Used for</th>
              <th scope="col">Documents</th>
              <th scope="col">Reportable</th>
              <th scope="col">Config digest</th>
              <th scope="col">Gold digest</th>
            </tr>
          </thead>
          <tbody>
            {bundle.runs.map((r) => (
              <tr key={`${r.role}-${r.system_id}`}>
                <th scope="row">{r.system}</th>
                <td>{r.role === "tier_m" ? "Tier M" : r.subset.declared === "itemwise" ? "ItemWise subset" : "Headline tiers"}</td>
                <td>{r.documents}</td>
                <td>{r.reportable ? "yes" : "no"}</td>
                <td>
                  <code className="rg-code">{short(r.config_digest)}</code>
                </td>
                <td>
                  <code className="rg-code">{short(r.gold_digest)}</code>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {freeze ? (
        <>
          <h3 className="rg-subhead">Freeze record ({formatUtc(freeze.frozen_at)})</h3>
          <ul className="rg-eval-digests rg-small">
            {Object.entries(freeze.components).map(([k, v]) => (
              <li key={k}>
                {k.replace(/_/g, " ")}: <code className="rg-code">{short(v)}</code>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {bundle.layout_change ? (
        <p className="rg-small">
          Layout-only change after the runs ({formatUtc(bundle.layout_change.date)}, {bundle.layout_change.file}):{" "}
          {bundle.layout_change.change}
        </p>
      ) : null}
    </details>
  );
}

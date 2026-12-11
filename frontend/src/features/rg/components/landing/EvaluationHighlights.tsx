/**
 * Headline evaluation numbers, read only from the frozen test-set tables through the evaluation API.
 * No fallback numbers: if the API is unavailable the section says so and links to the evaluation page.
 */
import { ArrowRight, Lock } from "iconoir-react";
import { useId, useMemo, useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";

import { useEvaluationBundle, useEvaluationIndex } from "../../evaluation/api";
import type { Cell, EvaluationBundle, ResultTable, ScoredTier, TableRow } from "../../evaluation/types";
import { useCountUp, useInView } from "../../motion";

type HeadlineTier = "P" | "H";

const PROFILE_DEFAULT = "gpt-oss-120b";
const UNSAFE = "Unsafe FNR % [95% CI]";
const ESCALATION = "Review esc. %";
const VALID = "Valid %";

/** Share of items with no decision, when it is most of them: a near-zero unsafe rate then means little. */
function mostlyUndecided(row: TableRow): string | null {
  const valid = row.cells[VALID]?.value;
  return valid !== null && valid !== undefined && valid < 50 ? `${(100 - valid).toFixed(1)}% no decision` : null;
}
const HIDDEN_SYSTEMS = new Set([
  "crosswalk-only",
  "regbridge-no-graph",
  "regbridge-no-rules",
  "regbridge-no-semantic",
  "regbridge-no-abstention",
]);

const TIER_TEXT: Record<HeadlineTier, { label: string; detail: string }> = {
  P: { label: "PRISMA reviews", detail: "PRISMA 2009 → 2020 systematic reviews, PRISMA human labels" },
  H: { label: "SPIRIT & CONSORT", detail: "SPIRIT and CONSORT trial documents, human labels from trained annotators" },
};

const TILES: { key: string; label: string; note: string }[] = [
  { key: "Macro-F1", label: "Macro-F1", note: "Decision quality, averaged over decision classes. Higher is better." },
  { key: "Bal. acc.", label: "Balanced accuracy", note: "Mean recall over decision classes. Higher is better." },
  { key: "Evid. P", label: "Evidence precision", note: "Cited sentences that match the annotated evidence. Higher is better." },
];

function isScored(tier: EvaluationBundle["tiers"]["P"] | undefined): tier is ScoredTier {
  return Boolean(tier && tier.status === "scored" && tier.main);
}

/** Digits after the decimal point in the frozen cell text, so the counted number ends on the exact text. */
function decimalsOf(cell: Cell | undefined): number {
  const match = /^[<>]?\s*[+-]?\d+(?:\.(\d+))?/.exec(cell?.text ?? "");
  return match?.[1]?.length ?? 0;
}

function frozenDate(iso: string | undefined): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d.toISOString().slice(0, 10);
}

export function EvaluationHighlights() {
  const index = useEvaluationIndex();
  const profiles = index.data?.profiles ?? [];
  const [chosenProfile, setChosenProfile] = useState<string | null>(null);
  const profile =
    profiles.find((p) => p.profile === chosenProfile)?.profile ??
    profiles.find((p) => p.profile === PROFILE_DEFAULT)?.profile ??
    profiles[0]?.profile ??
    null;
  const bundle = useEvaluationBundle(profile);
  const [chosenTier, setChosenTier] = useState<HeadlineTier>("P");

  const scored = (["P", "H"] as HeadlineTier[]).filter((t) => isScored(bundle.data?.tiers[t]));
  const tierKey = scored.includes(chosenTier) ? chosenTier : (scored[0] ?? null);
  const tier = tierKey && bundle.data ? (bundle.data.tiers[tierKey] as ScoredTier) : null;

  const unavailable = index.isError || bundle.isError || (index.data && profiles.length === 0) || (bundle.data && !tier);
  const loading = !unavailable && (index.isLoading || bundle.isLoading || (Boolean(profile) && !bundle.data));

  return (
    <div className="rl-eval">
      <div className="rl-eval-head">
        <h2 id="rl-eval-title" className="rl-h2">
          Measured against the baselines, on documents it never saw.
        </h2>
        <p className="rl-lede">
          We ran every system on the same unseen documents. The key number is the{" "}
          <strong>unsafe false-negative rate</strong>: items that needed work but were marked “reuse as is”. Lower is safer.
        </p>
      </div>

      {loading ? (
        <p className="rl-eval-status" role="status">
          Loading the frozen results…
        </p>
      ) : null}

      {unavailable ? (
        <div className="rl-eval-empty" role="status">
          <Lock aria-hidden="true" width={20} height={20} />
          <div>
            <p>
              <strong>Results load from the evaluation service,</strong> which this deployment cannot reach right now.
              We do not show numbers we cannot read from the frozen result tables.
            </p>
            <Link className="rl-link" to="/rg/evaluation">
              Go to the evaluation page <ArrowRight aria-hidden="true" width={16} height={16} />
            </Link>
          </div>
        </div>
      ) : null}

      {tier && bundle.data && tierKey ? (
        <>
          <div className="rl-eval-controls">
            {scored.length > 1 ? (
              <Toggle
                legend="Benchmark"
                value={tierKey}
                options={scored.map((t) => ({ value: t, label: TIER_TEXT[t].label }))}
                onChange={(v) => setChosenTier(v as HeadlineTier)}
              />
            ) : null}
            {profiles.length > 1 ? (
              <Toggle
                legend="Model"
                value={profile ?? ""}
                options={profiles.map((p) => ({ value: p.profile, label: p.label }))}
                onChange={setChosenProfile}
              />
            ) : null}
          </div>
          <Results key={`${bundle.data.profile}-${tierKey}`} bundle={bundle.data} tier={tier} tierKey={tierKey} />
        </>
      ) : null}
    </div>
  );
}

function Toggle({
  legend,
  value,
  options,
  onChange,
}: {
  legend: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
}) {
  const name = useId();
  return (
    <fieldset className="rl-toggle">
      <legend>{legend}</legend>
      <div className="rl-toggle-track">
        {options.map((o) => (
          <label key={o.value} className="rl-toggle-option" data-checked={o.value === value ? "true" : "false"}>
            <input type="radio" name={name} value={o.value} checked={o.value === value} onChange={() => onChange(o.value)} />
            <span>{o.label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function scopeLine(bundle: EvaluationBundle, tier: ScoredTier, tierKey: HeadlineTier): string {
  const detail = tier.paired?.rows.find((r) => r.detail?.documents)?.detail;
  const parts = [`Test set`, TIER_TEXT[tierKey].detail];
  if (detail?.documents) parts.push(`${detail.documents} documents${detail.rows ? `, ${detail.rows.toLocaleString("en")} items` : ""}`);
  parts.push(`${bundle.label}, open-weight`);
  const date = frozenDate(bundle.freeze?.frozen_at);
  if (date) parts.push(`frozen ${date}`);
  return parts.join(" · ");
}

function Results({ bundle, tier, tierKey }: { bundle: EvaluationBundle; tier: ScoredTier; tierKey: HeadlineTier }) {
  const table = tier.main as ResultTable;
  const [ref, inView] = useInView<HTMLDivElement>({ threshold: 0.2 });
  const rows = useMemo(
    () =>
      table.rows
        .filter((r) => !HIDDEN_SYSTEMS.has(r.system_id ?? "") && r.cells[UNSAFE]?.value !== null && r.cells[UNSAFE] !== undefined)
        .map((r, order) => ({ r, order }))
        .sort((a, b) => (a.r.cells[UNSAFE]?.value ?? 0) - (b.r.cells[UNSAFE]?.value ?? 0) || a.order - b.order)
        .map(({ r }) => r),
    [table],
  );
  const regbridge = table.rows.find((r) => r.system_id === "regbridge");
  const baselines = rows.filter((r) => r.system_id !== "regbridge");
  const scaleMax = Math.max(10, ...rows.map((r) => r.cells[UNSAFE]?.ci?.[1] ?? r.cells[UNSAFE]?.value ?? 0));
  const tiles = TILES.filter((t) => regbridge?.cells[t.key]?.value !== null && regbridge?.cells[t.key] !== undefined);
  const chartId = useId();
  const anyUndecided = rows.some((r) => mostlyUndecided(r) !== null);

  return (
    <div ref={ref} className="rl-eval-results" data-inview={inView ? "true" : "false"}>
      <p className="rl-eval-scope">{scopeLine(bundle, tier, tierKey)}</p>
      <div className="rl-eval-grid">
        <figure className="rl-bars" aria-labelledby={chartId}>
          <figcaption id={chartId} className="rl-bars-title">
            Unsafe false-negative rate, % <span className="rl-muted">(95% CI; lower is safer)</span>
          </figcaption>
          <ol className="rl-bars-list">
            {rows.map((row, i) => (
              <BarRow key={row.system} row={row} max={scaleMax} start={inView} index={i} />
            ))}
          </ol>
          <p className="rl-bars-note">
            Systems that send many items to human review can reach a low rate by escalating; the share escalated is shown
            beside each bar.
            {anyUndecided ? " Items with no decision lower it the same way, so that share is shown too." : null}
          </p>
        </figure>

        {regbridge && tiles.length > 0 ? (
          <ul className="rl-tiles" aria-label="Other headline metrics for RegBridge">
            {tiles.map((t) => (
              <Tile key={t.key} tile={t} regbridge={regbridge} baselines={baselines} start={inView} />
            ))}
          </ul>
        ) : null}
      </div>
      <Link className="rl-link rl-eval-link" to="/rg/evaluation">
        See the full evaluation <ArrowRight aria-hidden="true" width={16} height={16} />
      </Link>
    </div>
  );
}

function CountedNumber({ cell, start }: { cell: Cell; start: boolean }) {
  const value = useCountUp(cell.value ?? 0, start);
  const decimals = decimalsOf(cell);
  const done = !start ? false : Math.abs(value - (cell.value ?? 0)) < 1e-9;
  // Screen readers get the exact frozen text; the counting figure is visual only.
  return (
    <>
      <span aria-hidden="true">{done ? cell.text.replace(/\s*\[.*\]$/, "") : value.toFixed(decimals)}</span>
      <span className="rg-sr-only">{cell.text.replace(/\s*\[.*\]$/, "")}</span>
    </>
  );
}

function BarRow({ row, max, start, index }: { row: TableRow; max: number; start: boolean; index: number }) {
  const cell = row.cells[UNSAFE] as Cell;
  const ours = row.system_id === "regbridge";
  const value = cell.value ?? 0;
  const ci = cell.ci;
  const escalation = row.cells[ESCALATION];
  // The interval exactly as the frozen cell writes it, e.g. "[0.0, 0.3]".
  const range = /\[[^\]]*\]$/.exec(cell.text)?.[0];
  const pct = (v: number) => `${Math.min(100, (v / max) * 100)}%`;
  return (
    <li className="rl-bar" data-ours={ours ? "true" : "false"} style={{ "--i": index } as CSSProperties}>
      <span className="rl-bar-name">{row.system}</span>
      <span className="rl-bar-track" aria-hidden="true">
        <span className="rl-bar-fill" style={{ "--w": pct(value) } as CSSProperties} />
        {ci ? <span className="rl-bar-ci" style={{ left: pct(ci[0]), width: `calc(${pct(ci[1])} - ${pct(ci[0])})` }} /> : null}
      </span>
      <span className="rl-bar-value">
        <CountedNumber cell={cell} start={start} />
        {range ? <span className="rl-bar-range"> {range}</span> : null}
      </span>
      <span className="rl-bar-esc">
        {mostlyUndecided(row) ?? (escalation?.value ? `${escalation.text}% to review` : "")}
      </span>
    </li>
  );
}

function Tile({
  tile,
  regbridge,
  baselines,
  start,
}: {
  tile: { key: string; label: string; note: string };
  regbridge: TableRow;
  baselines: TableRow[];
  start: boolean;
}) {
  const ours = regbridge.cells[tile.key] as Cell;
  const best = baselines.reduce<TableRow | undefined>(
    (acc, r) => ((r.cells[tile.key]?.value ?? -Infinity) > (acc?.cells[tile.key]?.value ?? -Infinity) ? r : acc),
    undefined,
  );
  const bestCell = best?.cells[tile.key];
  const top = Math.max(ours.value ?? 0, bestCell?.value ?? 0, tile.key.endsWith("%") ? 100 : 1);
  return (
    <li className="rl-tile">
      <p className="rl-tile-label">{tile.label}</p>
      <p className="rl-tile-value">
        <CountedNumber cell={ours} start={start} />
      </p>
      <div className="rl-tile-chart" aria-hidden="true">
        <span className="rl-tile-bar" data-ours="true" style={{ "--w": `${((ours.value ?? 0) / top) * 100}%` } as CSSProperties} />
        {bestCell?.value !== null && bestCell?.value !== undefined ? (
          <span className="rl-tile-bar" style={{ "--w": `${(bestCell.value / top) * 100}%` } as CSSProperties} />
        ) : null}
      </div>
      <p className="rl-tile-compare">
        {bestCell && bestCell.value !== null ? (
          <>
            Best baseline: <strong>{bestCell.text}</strong> ({best?.system})
          </>
        ) : (
          "No baseline reports this metric."
        )}
      </p>
      <p className="rl-tile-note">{tile.note}</p>
    </li>
  );
}

/**
 * Analyze step. Shows the real RegBridge pipeline stages (see ./stages.ts) while an analysis runs,
 * then fills each stage with counts read from the finished result.
 *
 * Honesty rules (AGENTS.md §4, coordinator brief):
 * - while an analysis request is in flight, nothing pretends to know progress: every stage shows as
 *   running, with no percentage and no per-stage timing;
 * - while a saved analysis is being fetched (`inflight="saved"`, the default when no live job is
 *   shown), nothing runs, so it says "Opening the saved analysis" and shows no steps at all;
 * - a stored, precomputed analysis is labelled as a replay of its recorded steps, plays for about
 *   2.5 s, and can be skipped; under reduced motion (or where nothing can animate, e.g. jsdom) it
 *   shows the counts and calls `onDone` at once;
 * - a live result reveals its (already finished) stages quickly and states the real server time;
 * - a live job (`live`) shows whether it is queued or running, with the model and the real elapsed
 *   time the server reports (ticking locally between polls), never a guessed share of the work.
 *
 * Props contract is fixed (other sessions build against it); only optional props were added.
 */
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Cpu,
  Page,
  PageEdit,
  Sparks,
  WarningCircle,
  Xmark,
} from "iconoir-react";
import { ThinkingOrb } from "thinking-orbs";
import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
} from "react";

import { modelDisplayName } from "../../api";
import { useCountUp, usePrefersReducedMotion } from "../../motion";
import { prettyPair } from "../../presentation";
import type { AnalysisResult } from "../../types";
import { isAnalysisProgressInstant } from "./replay";
import {
  formatFact,
  pipelineStages,
  stageAnnouncement,
  type Stage,
  type StageFact,
} from "./stages";
import "../../analyze.css";

/** What is being analysed, shown as a card at the top (the upload card morphs into it). */
export interface AnalysisSource {
  kind: "file" | "text" | "document";
  name: string;
  /** Size, sentence count or document type. */
  detail?: string;
}

/** State of a live job (`GET /api/v2/rg/live/jobs/{id}`) while the page polls it. */
export interface LiveRunInfo {
  /** "submitting" until the server has accepted the job. */
  status: "submitting" | "queued" | "running" | "completed" | "failed" | "cancelled";
  /** Plain model label, e.g. "gpt-oss-120b". */
  model: string;
  /** Seconds the job waited in the queue, as the server reports it. */
  queuedSeconds?: number | null;
  /** Seconds the job has been running, as the server reports it. */
  elapsedSeconds?: number | null;
}

export interface AnalysisProgressProps {
  /** Guideline pair being analysed, e.g. "spirit-2013-2025". */
  pairId: string;
  /** "running" while the request is in flight, "done" once `result` is set, "error" on failure. */
  status: "running" | "done" | "error";
  /** The finished analysis; stage counts must come from here, never from invented numbers. */
  result?: AnalysisResult;
  /** True when the analysis is a stored, precomputed one (the stages are a replay, and must say so). */
  precomputed?: boolean;
  /** Error message to show when status is "error". */
  error?: string | null;
  /** Called when the progress view has finished (or was skipped) and the results should show. */
  onDone?: () => void;
  /** Optional: sentence count of the parsed document, when the caller has it (corpus documents). */
  sentenceCount?: number;
  /** Optional: the document or file being analysed, shown as a card above the stages. */
  source?: AnalysisSource;
  /** Optional: offers "Back to setup" in the error state. */
  onBack?: () => void;
  /** Optional: heading level of the view title (default 2). */
  headingLevel?: 1 | 2;
  /** Optional: move focus to the title on mount (use when the view replaces the control that had focus). */
  autoFocus?: boolean;
  /** Optional: a live job's queue state, model and elapsed time while the page polls it. */
  live?: LiveRunInfo;
  /** Optional: offers "Cancel run" while a live job is queued or running. */
  onCancel?: () => void;
  /** Optional: true while the cancel request is on its way. */
  cancelling?: boolean;
  /**
   * Optional: what the in-flight request is. "saved" fetches a stored analysis (nothing runs, no
   * steps are shown); "analysis" runs the pipeline on the server (every step shows as running).
   * Defaults to "analysis" when `live` is set, else "saved" (the result page opens stored analyses).
   */
  inflight?: "analysis" | "saved";
}

/** Replay pacing: six stages × 380 ms ≈ 2.3 s, then a short hold so the last count can land. */
const REPLAY_STEP_MS = 380;
const LIVE_STEP_MS = 150;
const HOLD_MS = { replay: 650, live: 1000 } as const;

type Phase = "opening" | "inflight" | "replay" | "reveal" | "complete" | "error";

export function AnalysisProgress({
  pairId,
  status,
  result,
  precomputed = false,
  error,
  onDone,
  sentenceCount,
  source,
  onBack,
  headingLevel = 2,
  autoFocus = false,
  live,
  onCancel,
  cancelling = false,
  inflight,
}: AnalysisProgressProps) {
  // A live job always runs; otherwise the caller says what is in flight (default: a saved analysis).
  const fetchingSaved = !live && (inflight ?? "saved") === "saved";
  const reduced = usePrefersReducedMotion();
  const stages = useMemo(
    () => pipelineStages(pairId, result, sentenceCount),
    [pairId, result, sentenceCount],
  );
  const total = stages.length;
  const titleId = useId();
  const titleRef = useRef<HTMLHeadingElement>(null);

  // How many stages are finished on screen. Only meaningful once a result exists.
  const [revealed, setRevealed] = useState(0);
  const [skipped, setSkipped] = useState(false);
  const doneRef = useRef(false);
  const onDoneRef = useRef(onDone);
  useEffect(() => {
    onDoneRef.current = onDone;
  }, [onDone]);

  const ready = status === "done";
  // Hand over at once where nothing can animate: reduced motion, no matchMedia or rAF (jsdom),
  // the test hook, or a "done" without a result to show.
  const canAnimate =
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    typeof window.requestAnimationFrame === "function";
  const handOverNow = reduced || !canAnimate || isAnalysisProgressInstant() || !result;
  const instant = handOverNow || skipped;
  const shown = ready ? (instant ? total : revealed) : 0;
  const phase: Phase =
    status === "error"
      ? "error"
      : !ready
        ? fetchingSaved
          ? "opening"
          : "inflight"
        : shown >= total
          ? "complete"
          : precomputed
            ? "replay"
            : "reveal";

  // Step the reveal forward. Timers only run after the result exists, so no timing is ever faked.
  useEffect(() => {
    if (!ready || instant || revealed >= total) return;
    const delay = precomputed ? REPLAY_STEP_MS : LIVE_STEP_MS;
    const timer = window.setTimeout(
      () => setRevealed((value) => Math.min(total, value + 1)),
      revealed === 0 ? delay / 2 : delay,
    );
    return () => window.clearTimeout(timer);
  }, [ready, instant, revealed, total, precomputed]);

  const finish = useCallback(() => {
    if (doneRef.current) return;
    doneRef.current = true;
    onDoneRef.current?.();
  }, []);

  // Hand over to the results once every stage is filled in.
  useEffect(() => {
    if (phase !== "complete" || skipped) return;
    if (handOverNow) {
      finish();
      return;
    }
    const hold = precomputed ? HOLD_MS.replay : HOLD_MS.live;
    const timer = window.setTimeout(finish, hold);
    return () => window.clearTimeout(timer);
  }, [phase, skipped, precomputed, finish, handOverNow]);

  useEffect(() => {
    if (autoFocus) titleRef.current?.focus({ preventScroll: false });
  }, [autoFocus]);

  function skip() {
    setSkipped(true);
    finish();
  }

  const active = phase === "replay" ? stages[shown] : undefined;
  const latency = result?.usage.latency_ms ?? 0;
  const seconds =
    latency > 0
      ? `${(latency / 1000).toLocaleString("en", { maximumFractionDigits: 1 })} s`
      : null;
  const decisions = result?.decisions.length ?? 0;

  const liveStatus = phase === "inflight" ? live?.status : undefined;
  const waiting = liveStatus === "submitting" || liveStatus === "queued";
  const ticking = useTickingSeconds(
    liveStatus === "queued" ? live?.queuedSeconds : live?.elapsedSeconds,
    liveStatus === "queued" || liveStatus === "running",
  );
  const runTime =
    live && live.elapsedSeconds != null && live.elapsedSeconds > 0
      ? formatDuration(live.elapsedSeconds)
      : null;
  const copy =
    phase === "inflight" && live
      ? liveCopy(live, ticking)
      : headerCopy(
          phase,
          precomputed,
          live ? (runTime ?? seconds) : seconds,
          result?.model_mode ?? null,
          live?.model ?? modelDisplayName(result?.model_name),
        );
  const announcement =
    phase === "opening"
      ? "Opening the saved analysis."
      : phase === "inflight"
      ? live
        ? liveAnnouncement(live)
        : "Analysis running. The server runs every step in one request; counts appear when it returns."
      : phase === "error"
        ? ""
        : phase === "complete"
          ? `Analysis ready: ${decisions} decision${decisions === 1 ? "" : "s"}.`
          : shown > 0
            ? stageAnnouncement(stages[shown - 1] as Stage)
            : precomputed
              ? "Replaying the recorded steps of a stored analysis."
              : "Analysis finished. Showing its steps.";

  const Heading = headingLevel === 1 ? "h1" : "h2";
  const orbState =
    phase === "inflight" && !waiting ? "working" : (active?.orb ?? "breathing");

  return (
    <section
      className="rga"
      data-phase={phase}
      data-live={liveStatus}
      aria-labelledby={titleId}
    >
      {source ? <SourceCard source={source} /> : null}

      <header className="rga-head">
        <div className="rga-orb" data-phase={phase} aria-hidden="true">
          {phase === "error" ? (
            <WarningCircle width={36} height={36} />
          ) : phase === "complete" ? (
            <span className="rga-orb-done">
              <Check width={30} height={30} strokeWidth={2} />
            </span>
          ) : (
            <ThinkingOrb
              state={orbState}
              size={64}
              theme="light"
              aria-hidden="true"
            />
          )}
        </div>
        <div className="rga-head-text">
          <Heading
            id={titleId}
            ref={titleRef}
            tabIndex={-1}
            className="rga-title"
          >
            {copy.title}
          </Heading>
          <p className="rga-sub">
            <span className="rga-pair">{prettyPair(pairId)}</span>
            {copy.sub ? <span> · {copy.sub}</span> : null}
          </p>
        </div>
      </header>

      {phase === "error" ? (
        <div className="rga-error">
          <p className="rg-error" role="alert">
            {error ?? "The analysis failed."}
          </p>
          {onBack ? (
            <button type="button" className="rg-button" onClick={onBack}>
              <ArrowLeft aria-hidden="true" width={16} height={16} />
              Back to setup
            </button>
          ) : null}
        </div>
      ) : null}

      {phase !== "error" && phase !== "opening" ? (
        <ol
          className="rga-rail"
          aria-label="RegBridge pipeline steps"
          style={
            {
              "--rga-fill": phase === "inflight" ? 0 : shown / total,
            } as CSSProperties
          }
        >
          {stages.map((stage, index) => {
            const state =
              phase === "inflight"
                ? waiting
                  ? "pending"
                  : "running"
                : index < shown
                  ? "done"
                  : active && index === shown
                    ? "active"
                    : "pending";
            return (
              <StageRow
                key={stage.id}
                stage={stage}
                state={state}
                index={index}
              />
            );
          })}
        </ol>
      ) : null}

      {phase !== "error" ? (
        <footer className="rga-foot">
          <p className="rga-foot-note">{copy.foot}</p>
          {phase === "inflight" && onCancel && (liveStatus === "queued" || liveStatus === "running") ? (
            <button type="button" className="rg-button rga-skip" onClick={onCancel} disabled={cancelling}>
              <Xmark aria-hidden="true" width={16} height={16} />
              {cancelling ? "Cancelling…" : "Cancel run"}
            </button>
          ) : phase === "replay" || phase === "reveal" ? (
            <button type="button" className="rg-button rga-skip" onClick={skip}>
              {phase === "replay" ? "Skip replay" : "Show results"}
              <ArrowRight aria-hidden="true" width={16} height={16} />
            </button>
          ) : phase === "complete" && onDone ? (
            <button
              type="button"
              className="rg-button rg-button-primary rga-skip"
              onClick={skip}
            >
              Show results
              <ArrowRight aria-hidden="true" width={16} height={16} />
            </button>
          ) : null}
        </footer>
      ) : null}

      <p
        className="rg-sr-only"
        role="status"
        aria-live="polite"
        aria-atomic="true"
      >
        {announcement}
      </p>
    </section>
  );
}

/** Header copy while a live job is submitted, queued or running. */
function liveCopy(
  live: LiveRunInfo,
  seconds: number | null,
): { title: string; sub: string | null; foot: string } {
  const time = seconds != null ? formatDuration(seconds) : null;
  switch (live.status) {
    case "submitting":
      return {
        title: "Starting the live run",
        sub: live.model,
        foot: "Sending the document to the server. Nothing has been analysed yet.",
      };
    case "queued":
      return {
        title: "Waiting in the queue",
        sub: `${live.model}${time ? ` · queued ${time}` : " · queued"}`,
        foot: "Other live runs are ahead of this one. It starts when a slot is free; this page checks every few seconds.",
      };
    default:
      return {
        title: "Analyzing the document",
        sub: `${live.model}${time ? ` · running ${time}` : " · running"}`,
        foot: `The server runs all six steps with ${live.model}, so there is no step-by-step progress to show. A live run takes from under a minute to several minutes, depending on the document and the model; the counts appear when it finishes.`,
      };
  }
}

function liveAnnouncement(live: LiveRunInfo): string {
  switch (live.status) {
    case "submitting":
      return `Starting a live run with ${live.model}.`;
    case "queued":
      return `Live run with ${live.model} is waiting in the queue.`;
    default:
      return `Live run with ${live.model} is running. Counts appear when it finishes.`;
  }
}

/** "48 s", "1 min 12 s". */
function formatDuration(totalSeconds: number): string {
  const whole = Math.max(0, Math.floor(totalSeconds));
  if (whole < 60) return `${whole} s`;
  const minutes = Math.floor(whole / 60);
  const rest = whole % 60;
  return rest ? `${minutes} min ${rest} s` : `${minutes} min`;
}

/**
 * The server's seconds count, advanced by one each second between polls so the clock does not
 * stall for the poll interval. Resets to the server value whenever a poll brings a new one.
 */
function useTickingSeconds(
  base: number | null | undefined,
  active: boolean,
): number | null {
  const [clock, setClock] = useState({ base, extra: 0 });
  if (clock.base !== base) setClock({ base, extra: 0 });
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(
      () => setClock((current) => ({ ...current, extra: current.extra + 1 })),
      1000,
    );
    return () => window.clearInterval(timer);
  }, [active]);
  return base == null ? null : base + (clock.base === base ? clock.extra : 0);
}

function headerCopy(
  phase: Phase,
  precomputed: boolean,
  seconds: string | null,
  modelMode: string | null,
  modelName: string | null,
): { title: string; sub: string | null; foot: string } {
  const model =
    modelMode === "fixture"
      ? "offline fixture model"
      : modelMode === "none"
        ? "no model"
        : modelName
          ? `model ${modelName}`
          : null;
  switch (phase) {
    case "opening":
      return {
        title: "Opening the saved analysis…",
        sub: "stored result",
        foot: "Loading a result that was computed earlier. Nothing is analysed now.",
      };
    case "inflight":
      return {
        title: "Analyzing the document",
        sub: "running on the server",
        foot: "The server runs all six steps in one request, so there is no step-by-step progress to show. Counts appear when it returns.",
      };
    case "error":
      return { title: "The analysis did not run", sub: null, foot: "" };
    case "replay":
      return {
        title: "Replaying the recorded analysis",
        sub: "stored result",
        foot: `This analysis was computed earlier and stored${seconds ? ` (the recorded run took ${seconds})` : ""}. The steps replay its recorded counts; no model is called now.`,
      };
    case "reveal":
      return {
        title: "Analysis finished",
        sub: seconds ? `server time ${seconds}` : null,
        foot: model ? `Run with the ${model}.` : "Showing the finished steps.",
      };
    case "complete":
      return {
        title: "Analysis ready",
        sub: precomputed
          ? "stored result"
          : seconds
            ? `server time ${seconds}`
            : null,
        foot: precomputed
          ? `Recorded counts from a stored run${model ? ` with the ${model}` : ""}. Opening the decisions.`
          : `${model ? `Run with the ${model}. ` : ""}Opening the decisions.`,
      };
  }
}

function StageRow({
  stage,
  state,
  index,
}: {
  stage: Stage;
  state: "pending" | "active" | "done" | "running";
  index: number;
}) {
  const KindIcon = stage.kind === "model" ? Sparks : Cpu;
  const statusText = {
    pending: "waiting",
    active: "replaying",
    done: "done",
    running: "running",
  }[state];
  return (
    <li
      className="rga-stage"
      data-state={state}
      style={{ "--rga-i": index } as CSSProperties}
    >
      <span className="rga-marker" aria-hidden="true">
        {state === "active" ? (
          <ThinkingOrb
            state={stage.orb}
            size={20}
            theme="light"
            aria-hidden="true"
          />
        ) : state === "done" ? (
          <Check width={14} height={14} strokeWidth={2.4} />
        ) : null}
      </span>
      <div className="rga-stage-body">
        <p className="rga-stage-title">
          <span>{stage.title}</span>
          <span className="rga-kind" data-kind={stage.kind}>
            <KindIcon aria-hidden="true" width={13} height={13} />
            {stage.kind === "model" ? "Model-assisted" : "Deterministic"}
          </span>
          <span className="rg-sr-only">, {statusText}</span>
        </p>
        {state === "done" ? (
          stage.facts.length || stage.note ? (
            <p className="rga-facts">
              {stage.facts.map((item, i) => (
                <span key={item.label[1]} className="rga-fact">
                  <FactValue item={item} />
                  {i < stage.facts.length - 1 ? (
                    <span className="rga-dot" aria-hidden="true">
                      ·
                    </span>
                  ) : null}
                </span>
              ))}
              {stage.note ? (
                <span className="rga-note">{stage.note}</span>
              ) : null}
            </p>
          ) : null
        ) : state === "active" || state === "running" ? (
          <p className="rga-doing">{stage.doing}</p>
        ) : null}
      </div>
    </li>
  );
}

function FactValue({ item }: { item: StageFact }) {
  const value = useCountUp(item.value, true, 520);
  return (
    <>
      <span className="rga-num" aria-hidden="true">
        {formatFact(item, value)}
      </span>
      <span className="rg-sr-only">{formatFact(item)}</span>
    </>
  );
}

function SourceCard({ source }: { source: AnalysisSource }) {
  const Icon = source.kind === "text" ? PageEdit : Page;
  return (
    <div
      className="rga-source"
      style={{ viewTransitionName: "rg-source-card" } as CSSProperties}
    >
      <span className="rga-source-icon" aria-hidden="true">
        <Icon width={20} height={20} />
      </span>
      <span className="rga-source-text">
        <span className="rga-source-name">{source.name}</span>
        {source.detail ? (
          <span className="rga-source-detail">{source.detail}</span>
        ) : null}
      </span>
    </div>
  );
}

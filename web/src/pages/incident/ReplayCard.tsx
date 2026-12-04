// Sardar's step log (GET /incidents/{id}/trajectory, PLAN.md 8.5), replayed one step at a time.
// Every string here comes from the agent or from fixtures, so it is shown as plain text only.

import { type Ref, useEffect, useRef, useState } from "react";
import { ApiError } from "../../api";
import { Badge, Card, ErrorBox, Loading, type Tone } from "../../components/ui";
import { bstTime, count, words } from "../../format";
import type { AgentStep, IncidentStatus } from "../../types";

const STEP_MS = 1800;
const SPEEDS = [1, 2, 4];

const ROLE_TONE: Record<string, Tone> = { triage: "sky", attribution: "violet", planner: "leaf", verifier: "chai" };
const ROLE_DOT: Record<string, string> = {
  triage: "bg-sky-500",
  attribution: "bg-violet-500",
  planner: "bg-leaf-600",
  verifier: "bg-chai-500",
};
const VERDICT_TONE: Record<string, Tone> = { pass: "leaf", flag: "amber", reject: "red" };
const VERDICT_WORD: Record<string, string> = { pass: "passed", flag: "flagged", reject: "rejected" };

/** The worst guardrail decision of a step: a rejection beats a flag, a flag beats a pass. */
function worst(step: AgentStep): { verdict: "reject" | "flag"; layer: string } | null {
  const decisions = step.guardrail_decisions ?? [];
  const hit = decisions.find((d) => d.verdict === "reject") ?? decisions.find((d) => d.verdict === "flag");
  return hit ? { verdict: hit.verdict as "reject" | "flag", layer: hit.layer } : null;
}

function plainValue(v: unknown): string {
  return typeof v === "string" || typeof v === "number" || typeof v === "boolean" ? String(v) : JSON.stringify(v);
}

/** One line for the tool call, like query_logs(service=payments-api, contains=503). */
function callText(step: AgentStep): string {
  if (!step.tool) return "No tool call";
  const args = Object.entries(step.arguments ?? {})
    .filter(([, v]) => v !== null && v !== undefined)
    .map(([k, v]) => `${k}=${plainValue(v)}`);
  const text = `${step.tool}(${args.join(", ")})`;
  return text.length > 110 ? `${text.slice(0, 109)}…` : text;
}

function seconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)} s`;
}

export function ReplayCard({
  steps: data,
  error,
  loading,
  onRetry,
  status,
}: {
  steps: AgentStep[] | undefined;
  error: unknown;
  loading: boolean;
  onRetry: () => void;
  status: IncidentStatus;
}) {
  const steps = data ? [...data].sort((a, b) => a.step_no - b.step_no) : [];
  // null shows the whole log. A number replays up to and including that step.
  const [cursor, setCursor] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [open, setOpen] = useState<Set<number>>(new Set());
  const currentRow = useRef<HTMLLIElement | null>(null);

  const last = steps.length - 1;
  const shown = cursor === null ? steps.length : Math.min(cursor + 1, steps.length);
  const current = shown - 1;
  const running = playing && cursor !== null && cursor < last;

  useEffect(() => {
    if (!running) return;
    const timer = setTimeout(() => setCursor((c) => (c ?? 0) + 1), STEP_MS / speed);
    return () => clearTimeout(timer);
  }, [running, cursor, speed]);

  useEffect(() => {
    if (cursor !== null) currentRow.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [cursor]);

  const jump = (to: number) => {
    setPlaying(false);
    setCursor(Math.max(0, Math.min(last, to)));
  };
  const play = () => {
    if (cursor === null || cursor >= last) setCursor(0);
    setOpen(new Set());
    setPlaying(true);
  };
  // Rows are keyed by position: a live step log can repeat a step number.
  const toggle = (index: number) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });

  const totals = {
    tools: steps.filter((s) => s.tool).length,
    tokensIn: steps.reduce((n, s) => n + (s.tokens_in ?? 0), 0),
    tokensOut: steps.reduce((n, s) => n + (s.tokens_out ?? 0), 0),
    ms: steps.reduce((n, s) => n + (s.duration_ms ?? 0), 0),
    rejected: steps.filter((s) => worst(s)?.verdict === "reject").length,
    flagged: steps.filter((s) => worst(s)?.verdict === "flag").length,
  };

  return (
    <Card
      title="Sardar's steps"
      aside={
        steps.length > 0 && (
          <>
            <Badge>{steps.length} steps</Badge>
            {totals.rejected > 0 && <Badge tone="red">{totals.rejected} rejected by a guardrail</Badge>}
            {totals.flagged > 0 && <Badge tone="amber">{totals.flagged} flagged</Badge>}
          </>
        )
      }
    >
      {loading && !data && <Loading what="the step log" />}
      {error != null &&
        !data &&
        (error instanceof ApiError && error.status === 404 ? (
          // The incident itself loaded, so a 404 here means there is no step log to show yet.
          <p className="text-sm text-stone-500">
            No step log from the API for this incident yet.{" "}
            <span className="font-mono text-xs">{error.body.detail || error.body.message}</span>
          </p>
        ) : (
          <ErrorBox error={error} onRetry={onRetry} />
        ))}
      {data && steps.length === 0 && <p className="text-sm text-stone-500">Sardar has not taken a step yet.</p>}

      {steps.length > 0 && (
        <div className="space-y-4">
          <p className="text-sm text-stone-600">
            What the agent looked at, why, and what the guardrails decided at each step. The model proposes. Our code
            checks every output before anything acts on it.
          </p>

          <Controls
            cursor={cursor}
            last={last}
            running={running}
            speed={speed}
            onPlay={play}
            onPause={() => setPlaying(false)}
            onJump={jump}
            onSpeed={setSpeed}
            onShowAll={() => {
              setPlaying(false);
              setCursor(null);
            }}
          />

          <div className="flex flex-wrap items-center gap-1.5" aria-label="Steps">
            {steps.map((s, i) => {
              const bad = worst(s);
              return (
                <button
                  key={i}
                  type="button"
                  onClick={() => jump(i)}
                  title={`Step ${s.step_no}: ${s.role}, ${s.tool ?? "no tool"}`}
                  className={`size-3.5 rounded-full transition ${i < shown ? ROLE_DOT[s.role] ?? "bg-stone-500" : "bg-stone-200"} ${
                    bad?.verdict === "reject" && i < shown ? "ring-2 ring-red-500" : ""
                  } ${i === current && cursor !== null ? "ring-2 ring-chai-500 ring-offset-1" : ""}`}
                />
              );
            })}
            <span className="ml-2 text-xs text-stone-500 tabular">
              {cursor === null ? `All ${steps.length} steps` : `Step ${current + 1} of ${steps.length}`}
            </span>
          </div>

          <ol className="space-y-2">
            {steps.slice(0, shown).map((s, i) => (
              <StepRow
                key={i}
                step={s}
                expanded={i === current || open.has(i)}
                isCurrent={i === current && cursor !== null}
                rowRef={i === current ? currentRow : undefined}
                onToggle={() => toggle(i)}
              />
            ))}
          </ol>

          {shown === steps.length && (
            <p className="rounded-lg bg-stone-50 px-3 py-2 text-sm text-stone-600">
              Latest step. The incident is now <span className="font-medium text-stone-900">{words(status).toLowerCase()}</span>.
            </p>
          )}

          <p className="flex flex-wrap gap-x-5 gap-y-1 border-t border-stone-100 pt-3 text-xs text-stone-500 tabular">
            <span>{totals.tools} tool calls</span>
            <span>
              {count(totals.tokensIn)} tokens in, {count(totals.tokensOut)} out
            </span>
            <span>{seconds(totals.ms)} spent in steps</span>
            {steps[0]?.at && (
              <span>
                From {bstTime(steps[0].at, true)} to {bstTime(steps[last].at, true)}
              </span>
            )}
          </p>
        </div>
      )}
    </Card>
  );
}

// Drawn icons: the Unicode play and back symbols render as colour emoji on some systems.
const ICON_PATHS = {
  play: "M4 2.5v11l9-5.5z",
  pause: "M3.5 2.5h3v11h-3zM9.5 2.5h3v11h-3z",
  back: "M10.5 3 5.5 8l5 5",
  next: "M5.5 3l5 5-5 5",
  start: "M3.5 3v10M12 3 6.5 8l5.5 5z",
};

function Icon({ name }: { name: keyof typeof ICON_PATHS }) {
  const stroked = name === "back" || name === "next";
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true" className="size-3.5 shrink-0">
      <path
        d={ICON_PATHS[name]}
        fill={stroked ? "none" : "currentColor"}
        stroke="currentColor"
        strokeWidth={stroked ? 2 : 1.2}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function Controls({
  cursor,
  last,
  running,
  speed,
  onPlay,
  onPause,
  onJump,
  onSpeed,
  onShowAll,
}: {
  cursor: number | null;
  last: number;
  running: boolean;
  speed: number;
  onPlay: () => void;
  onPause: () => void;
  onJump: (to: number) => void;
  onSpeed: (s: number) => void;
  onShowAll: () => void;
}) {
  const btn =
    "inline-flex items-center gap-1.5 rounded-md border border-stone-300 bg-white px-2.5 py-1 text-sm text-stone-700 hover:bg-stone-50 disabled:cursor-not-allowed disabled:opacity-40";

  if (cursor === null) {
    return (
      <button
        type="button"
        onClick={onPlay}
        className="inline-flex items-center gap-1.5 rounded-md bg-leaf-800 px-3 py-1.5 text-sm font-medium text-white hover:bg-leaf-700"
      >
        <Icon name="play" />
        Replay from step 1
      </button>
    );
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <button type="button" className={btn} onClick={() => onJump(0)} disabled={cursor === 0} title="Back to step 1" aria-label="Back to step 1">
        <Icon name="start" />
      </button>
      <button type="button" className={btn} onClick={() => onJump(cursor - 1)} disabled={cursor === 0}>
        <Icon name="back" />
        Back
      </button>
      {running ? (
        <button
          type="button"
          onClick={onPause}
          className="inline-flex items-center gap-1.5 rounded-md bg-chai-600 px-3 py-1 text-sm font-medium text-white hover:bg-chai-500"
        >
          <Icon name="pause" />
          Pause
        </button>
      ) : (
        <button
          type="button"
          onClick={onPlay}
          className="inline-flex items-center gap-1.5 rounded-md bg-leaf-800 px-3 py-1 text-sm font-medium text-white hover:bg-leaf-700"
        >
          <Icon name="play" />
          {cursor >= last ? "Replay again" : "Play"}
        </button>
      )}
      <button type="button" className={btn} onClick={() => onJump(cursor + 1)} disabled={cursor >= last}>
        Next
        <Icon name="next" />
      </button>
      <div className="flex overflow-hidden rounded-md border border-stone-300" role="group" aria-label="Replay speed">
        {SPEEDS.map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => onSpeed(s)}
            className={`px-2 py-1 text-xs tabular ${s === speed ? "bg-leaf-800 text-white" : "bg-white text-stone-700 hover:bg-stone-50"}`}
          >
            {s}×
          </button>
        ))}
      </div>
      <button type="button" className={btn} onClick={onShowAll}>
        Show all
      </button>
    </div>
  );
}

function StepRow({
  step,
  expanded,
  isCurrent,
  rowRef,
  onToggle,
}: {
  step: AgentStep;
  expanded: boolean;
  isCurrent: boolean;
  rowRef?: Ref<HTMLLIElement>;
  onToggle: () => void;
}) {
  const bad = worst(step);
  const border = bad?.verdict === "reject" ? "border-red-300" : isCurrent ? "border-chai-400" : "border-stone-200";
  const noTokens = !step.tokens_in && !step.tokens_out;

  return (
    <li ref={rowRef} className={`rounded-lg border bg-white ${border} ${isCurrent ? "shadow-sm ring-1 ring-chai-200" : ""}`}>
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={expanded}
        className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-left hover:bg-stone-50"
      >
        <span className="w-6 text-right font-mono text-xs text-stone-400 tabular">{step.step_no}</span>
        <Badge tone={ROLE_TONE[step.role] ?? "stone"}>{step.role}</Badge>
        <span className="min-w-0 flex-1 truncate font-mono text-xs text-stone-800" title={callText(step)}>
          {callText(step)}
        </span>
        {bad && (
          <Badge tone={VERDICT_TONE[bad.verdict]}>
            {VERDICT_WORD[bad.verdict]} at {bad.layer}
          </Badge>
        )}
        <span className="text-xs text-stone-500 tabular">{bstTime(step.at, true)}</span>
      </button>

      {expanded && (
        <div className="space-y-3 border-t border-stone-100 px-3 py-3 text-sm sm:pl-12">
          <div>
            <p className="text-xs font-semibold tracking-wide text-stone-500 uppercase">Why</p>
            <p className="mt-0.5 text-stone-800">{step.reasoning_summary || "No reason given"}</p>
          </div>
          <div>
            <p className="text-xs font-semibold tracking-wide text-stone-500 uppercase">What came back</p>
            <p className="mt-0.5 text-stone-800">{step.result_summary || "Nothing"}</p>
          </div>
          {step.guardrail_decisions?.length > 0 && (
            <div>
              <p className="text-xs font-semibold tracking-wide text-stone-500 uppercase">Guardrails, in order</p>
              <ul className="mt-1 space-y-1">
                {step.guardrail_decisions.map((d, i) => (
                  <li key={`${d.layer}-${i}`} className="flex flex-wrap items-baseline gap-2">
                    <Badge tone={VERDICT_TONE[d.verdict] ?? "stone"}>
                      {d.layer}: {VERDICT_WORD[d.verdict] ?? d.verdict}
                    </Badge>
                    <span className="text-stone-700">{d.reason}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {step.tool && (
            <details>
              <summary className="cursor-pointer text-xs font-semibold tracking-wide text-stone-500 uppercase">
                Arguments sent to {step.tool}
              </summary>
              <pre className="mt-1 max-h-64 overflow-auto rounded-md bg-stone-50 p-2 font-mono text-xs whitespace-pre-wrap text-stone-800">
                {JSON.stringify(step.arguments ?? {}, null, 2)}
              </pre>
            </details>
          )}
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-stone-500 tabular">
            <span>{seconds(step.duration_ms ?? 0)}</span>
            <span>
              {noTokens
                ? "No new model call"
                : `${count(step.tokens_in)} tokens in, ${count(step.tokens_out)} out`}
            </span>
            <span className="font-mono">input {step.input_digest}</span>
          </p>
        </div>
      )}
    </li>
  );
}

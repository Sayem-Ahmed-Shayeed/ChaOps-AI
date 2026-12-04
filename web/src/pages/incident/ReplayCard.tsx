// Sardar's step log (GET /incidents/{id}/trajectory, PLAN.md 8.5), replayed one step at a time.
// Every string here comes from the agent or from fixtures, so it is shown as plain text only.

import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../api";
import { Badge, Card, ErrorBox, Loading } from "../../components/ui";
import { bstTime, count, words } from "../../format";
import type { AgentStep, IncidentStatus } from "../../types";
import { Controls } from "./replay/Controls";
import { StepRow } from "./replay/StepRow";
import { worst, seconds } from "./replay/steps";

const STEP_MS = 1800;
const ROLE_DOT: Record<string, string> = {
  triage: "bg-sky-500",
  attribution: "bg-violet-500",
  planner: "bg-leaf-600",
  verifier: "bg-chai-500",
};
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


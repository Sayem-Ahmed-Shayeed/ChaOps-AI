// One agent step in the replay: its role, the tool it called, and what the guardrails decided.

import { type Ref } from "react";
import { Badge, type Tone } from "../../../components/ui";
import { bstTime, count } from "../../../format";
import type { AgentStep } from "../../../types";
import { worst, callText, seconds } from "./steps";

const ROLE_TONE: Record<string, Tone> = { triage: "sky", attribution: "violet", planner: "leaf", verifier: "chai" };

const VERDICT_TONE: Record<string, Tone> = { pass: "leaf", flag: "amber", reject: "red" };
const VERDICT_WORD: Record<string, string> = { pass: "passed", flag: "flagged", reject: "rejected" };

export function StepRow({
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

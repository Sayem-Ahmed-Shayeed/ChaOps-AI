// The incident's place in the status flow of PLAN.md section 6.7, shown as a checklist with a progress bar.

import { ShimmerText } from "../../components/motion/shimmer-text";
import { IconCheck } from "../../components/icons";
import { Badge } from "../../components/ui";
import { words } from "../../format";
import type { IncidentStatus } from "../../types";

const MAIN_PATH: IncidentStatus[] = [
  "DETECTED",
  "ATTRIBUTING",
  "ATTRIBUTED",
  "PLANNING",
  "AWAITING_APPROVAL",
  "EXECUTING",
  "VERIFYING",
  "RESOLVED",
];

/** Steps where Sardar itself is working, so the current step shimmers. */
const WORKING: IncidentStatus[] = ["ATTRIBUTING", "PLANNING", "EXECUTING", "VERIFYING"];

/** `readyToRun`: the fix is approved and waits for a person to press Run, so nothing is executing yet. */
export function StatusFlow({ status, readyToRun = false }: { status: IncidentStatus; readyToRun?: boolean }) {
  const at = MAIN_PATH.indexOf(status);
  const offPath = at === -1;
  const done = offPath ? 0 : status === "RESOLVED" ? MAIN_PATH.length : at;
  const pct = (done / MAIN_PATH.length) * 100;

  return (
    <section className="rounded-[var(--radius-card)] border border-line bg-white p-6" aria-label="Status flow">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-[17px] font-medium tracking-[-0.01em]">Path to resolved</h2>
        <span className="flex items-center gap-3">
          {!offPath && (
            <>
              <span className="h-1.5 w-16 overflow-hidden rounded-full bg-stone-100" aria-hidden>
                <span className="block h-full rounded-full bg-leaf-600" style={{ width: `${pct}%` }} />
              </span>
              <span className="label-mono tabular">
                {done} of {MAIN_PATH.length}
              </span>
            </>
          )}
        </span>
      </div>

      {offPath && (
        <div className="mt-3">
          <Badge tone={status === "ESCALATED" ? "red" : "violet"}>{words(status)}: off the main path</Badge>
        </div>
      )}

      <ol className="mt-4 grid grid-cols-1 gap-x-4 gap-y-3 sm:grid-cols-2">
        {MAIN_PATH.map((step, i) => {
          const isDone = !offPath && (i < at || status === "RESOLVED");
          const current = i === at && status !== "RESOLVED";
          return (
            <li
              key={step}
              className="flex items-center gap-2.5 text-[14px]"
              aria-current={current || (status === "RESOLVED" && step === "RESOLVED") ? "step" : undefined}
            >
              {isDone ? (
                <span className="grid size-5 shrink-0 place-items-center rounded-full bg-leaf-600 text-white">
                  <IconCheck className="size-3" />
                </span>
              ) : current ? (
                <span className="grid size-5 shrink-0 place-items-center rounded-full ring-2 ring-chai-400 ring-inset">
                  <span className="size-2 rounded-full bg-chai-500" />
                </span>
              ) : (
                <span className="size-5 shrink-0 rounded-full ring-1 ring-stone-300 ring-inset" />
              )}
              {current && WORKING.includes(step) && !readyToRun ? (
                <ShimmerText text={words(step)} className="font-medium" />
              ) : (
                <span className={isDone ? "text-stone-800" : current ? "font-medium text-chai-800" : "text-stone-500"}>
                  {current && readyToRun ? "Approved, ready to run" : words(step)}
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

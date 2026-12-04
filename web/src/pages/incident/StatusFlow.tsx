// The incident's place in the status flow of PLAN.md section 6.7.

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

export function StatusFlow({ status }: { status: IncidentStatus }) {
  const at = MAIN_PATH.indexOf(status);
  const offPath = at === -1;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <ol className="flex flex-1 flex-wrap items-center gap-1 text-xs">
        {MAIN_PATH.map((step, i) => {
          const done = !offPath && i < at;
          const current = i === at;
          const cls = current
            ? "bg-chai-500 text-white ring-2 ring-chai-300"
            : done
              ? "bg-leaf-600 text-leaf-50"
              : "bg-stone-200 text-stone-500";
          return (
            <li key={step} className="flex items-center gap-1">
              <span className={`rounded-full px-2.5 py-1 font-medium ${cls}`} aria-current={current ? "step" : undefined}>
                {words(step)}
              </span>
              {i < MAIN_PATH.length - 1 && <span className={done ? "text-leaf-600" : "text-stone-300"}>›</span>}
            </li>
          );
        })}
      </ol>
      {offPath && <Badge tone={status === "ESCALATED" ? "red" : "violet"}>{words(status)}: off the main path</Badge>}
    </div>
  );
}

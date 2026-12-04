// Incidents opened per service, one column per day, for the week ending on the newest incident.

import { useMemo } from "react";
import { bstDayKey, bstShortDate, bstWeekday } from "../../format";
import type { IncidentSummary } from "../../types";

/** Incidents opened per service, one column per day, for the week ending on the newest incident. */
export function WeekGrid({ incidents }: { incidents: IncidentSummary[] }) {
  const { days, rows, total } = useMemo(() => {
    const newest = incidents.reduce((m, i) => (i.opened_at > m ? i.opened_at : m), incidents[0]?.opened_at ?? "");
    const end = newest ? new Date(newest) : new Date();
    const days = Array.from({ length: 7 }, (_, k) => new Date(end.getTime() - (6 - k) * 86_400_000));
    const keys = days.map((d) => bstDayKey(d));
    const services = [...new Set(incidents.map((i) => i.service))].slice(0, 8);
    const rows = services.map((svc) => ({
      service: svc,
      counts: keys.map((key) => incidents.filter((i) => i.service === svc && bstDayKey(i.opened_at) === key).length),
    }));
    // Every incident in the week, also those on services past the eighth row.
    const total = incidents.filter((i) => keys.includes(bstDayKey(i.opened_at))).length;
    return { days, rows, total };
  }, [incidents]);

  const tint = (n: number) => (n === 0 ? "bg-stone-100" : n === 1 ? "bg-leaf-200" : n === 2 ? "bg-leaf-500" : "bg-leaf-900");

  return (
    <section className="rounded-[var(--radius-card)] border border-line bg-white p-5">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-[17px] font-medium tracking-[-0.01em]">This week</h2>
        <span className="label-mono tabular">
          {bstShortDate(days[0])} – {bstShortDate(days[6])}
        </span>
      </div>
      <table className="mt-3 w-full table-fixed border-separate border-spacing-y-1.5">
        <thead>
          <tr>
            <th className="sr-only">Service</th>
            {days.map((d, k) => (
              <th key={k} className="w-6 pb-1 text-center">
                <span
                  className={`inline-block rounded-full px-1 py-0.5 font-mono text-[10px] font-normal ${
                    k === 6 ? "bg-stone-900 text-white" : "text-stone-500"
                  }`}
                >
                  {bstWeekday(d).slice(0, 2)}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.service}>
              <th scope="row" className="truncate pr-2 text-left text-[13px] font-normal text-stone-800" title={r.service}>
                {r.service}
              </th>
              {r.counts.map((n, k) => (
                <td key={k} className="text-center">
                  <span
                    className={`mx-auto block size-4 rounded-[4px] ${tint(n)}`}
                    title={`${n} incident${n === 1 ? "" : "s"} on ${bstShortDate(days[k])}`}
                  />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-[12.5px]">
        <span className="text-stone-700">
          {total} incident{total === 1 ? "" : "s"} this week
        </span>
        <span className="flex items-center gap-1 font-mono text-[10.5px] text-stone-500" aria-hidden>
          0 <span className="size-2.5 rounded-[3px] bg-stone-100" /> 1 <span className="size-2.5 rounded-[3px] bg-leaf-200" /> 2
          <span className="size-2.5 rounded-[3px] bg-leaf-500" /> 3+ <span className="size-2.5 rounded-[3px] bg-leaf-900" />
        </span>
      </div>
    </section>
  );
}

// The board's dark pine panel: the worst burn, who needs a human, and each open incident's burn against the page line.

import { bstTime, burnX, percent } from "../../format";
import type { IncidentSummary } from "../../types";

const needsHuman = (i: IncidentSummary) =>
  i.status === "AWAITING_APPROVAL" || i.status === "NEEDS_REVIEW" || i.status === "ESCALATED";

/** The dark pine panel: the worst burn, who needs a human, and each open incident's burn against the page line. */
export function MeshPanel({ incidents, live }: { incidents: IncidentSummary[]; live: boolean }) {
  const open = incidents.filter((i) => i.status !== "RESOLVED");
  const waiting = open.filter(needsHuman);
  const withBurn = open.filter((i) => i.burn?.single_window.burn != null);
  const worst = withBurn.reduce<IncidentSummary | null>(
    (m, i) => (!m || (i.burn!.single_window.burn ?? 0) > (m.burn!.single_window.burn ?? 0) ? i : m),
    null,
  );
  const budgets = open.map((i) => i.burn?.budget?.remaining_fraction).filter((v): v is number => v != null);
  const lowestBudget = budgets.length ? Math.min(...budgets) : null;
  const pageAt = worst?.burn?.tiers.find((t) => t.action === "page")?.factor ?? 14.4;
  const newest = incidents.reduce((m, i) => (i.opened_at > m ? i.opened_at : m), incidents[0]?.opened_at ?? "");

  const headline =
    open.length === 0
      ? "All clear. Nothing needs a human."
      : waiting.length === 0
        ? `${open.length} open. Sardar is working on ${open.length === 1 ? "it" : "them"}.`
        : `${waiting.length} of ${open.length} open ${waiting.length === 1 ? "needs" : "need"} a human.`;

  return (
    <section className="overflow-hidden rounded-[var(--radius-card)] bg-pine p-5 text-snow" aria-label="The mesh now">
      <span className="inline-flex w-fit items-center gap-2 rounded-full border border-snow/15 px-2.5 py-1 font-mono text-[11px] tracking-[0.06em] text-snow/80 uppercase">
        <span className={`size-1.5 rounded-full ${live ? "bg-bud" : "bg-ochre"}`} />
        {live ? "Live" : "Mock"} · Mesh{newest && ` · newest ${bstTime(newest).replace(" BST", "")}`}
      </span>

      <p className="mt-5 flex items-baseline gap-2">
        <span className="tabular text-[44px] leading-none font-medium tracking-[-0.03em]">
          {worst ? burnX(worst.burn!.single_window.burn) : "–"}
        </span>
        <span className="font-mono text-[12px] text-snow/60">worst burn</span>
      </p>
      <p className="mt-3 text-[17px] leading-[1.3] font-medium tracking-[-0.01em] text-balance">
        {headline}
        {waiting[0] && <span className="text-bud"> {waiting[0].service} is first.</span>}
      </p>

      <dl className="mt-5 grid grid-cols-3 border-t border-snow/10 pt-4 [&>div+div]:border-l [&>div+div]:border-snow/10 [&>div+div]:pl-3">
        <div className="flex flex-col-reverse">
          <dt className="mt-1 text-[12px] text-snow/60">open</dt>
          <dd className="tabular text-[20px] leading-none font-medium">{open.length}</dd>
        </div>
        <div className="flex flex-col-reverse">
          <dt className="mt-1 text-[12px] text-snow/60">need a human</dt>
          <dd className="tabular text-[20px] leading-none font-medium">{waiting.length}</dd>
        </div>
        <div className="flex flex-col-reverse">
          <dt className="mt-1 text-[12px] text-snow/60">lowest budget</dt>
          <dd className={`tabular text-[20px] leading-none font-medium ${lowestBudget != null && lowestBudget < 0 ? "text-alarm" : ""}`}>
            {lowestBudget == null ? "n/a" : percent(lowestBudget, 1)}
          </dd>
        </div>
      </dl>

      <div className="mt-5 rounded-[14px] bg-snow/[0.06] p-4 ring-1 ring-snow/10">
        <div className="flex items-baseline justify-between gap-2">
          <p className="text-[13.5px] font-medium">Burn by open incident</p>
          <p className="font-mono text-[10.5px] text-snow/65">log scale</p>
        </div>
        <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11.5px] text-snow/60">
          <span className="flex items-center gap-1.5">
            <span className="w-4 border-t border-dashed border-alarm" /> pages at {burnX(pageAt)}
          </span>
          <span className="flex items-center gap-1.5">
            <span className="size-2 rounded-full bg-bud" /> above the line
          </span>
        </p>
        <BurnBars incidents={withBurn} pageAt={pageAt} />
      </div>
    </section>
  );
}

function BurnBars({ incidents, pageAt }: { incidents: IncidentSummary[]; pageAt: number }) {
  if (incidents.length === 0) {
    return <p className="mt-6 text-center text-[12.5px] text-snow/65">No burn computed for open incidents.</p>;
  }
  const max = Math.max(pageAt * 1.5, ...incidents.map((i) => i.burn!.single_window.burn ?? 0));
  const x = (v: number) => (Math.log10(Math.max(v, 0) + 1) / Math.log10(max + 1)) * 100;
  return (
    <div className="relative mt-4">
      <div
        className="pointer-events-none absolute inset-y-0 border-l border-dashed border-alarm/80"
        style={{ left: `${x(pageAt)}%` }}
        aria-hidden
      />
      <ul className="space-y-3">
        {[...incidents]
          .sort((x, y) => (y.burn!.single_window.burn ?? 0) - (x.burn!.single_window.burn ?? 0))
          .slice(0, 6)
          .map((i) => {
          const v = i.burn!.single_window.burn ?? 0;
          const hot = v >= pageAt;
          return (
            <li key={i.id}>
              <div className="flex items-baseline justify-between gap-2 text-[12px]">
                <span className="truncate text-snow/75">
                  {i.service} <span className="font-mono text-[10.5px] text-snow/65">{i.id}</span>
                </span>
                <span className={`tabular font-mono ${hot ? "text-bud" : "text-snow/80"}`}>{burnX(v)}</span>
              </div>
              <div className="mt-1 h-1.5 rounded-full bg-snow/10">
                <div className={`h-full rounded-full ${hot ? "bg-bud" : "bg-mint"}`} style={{ width: `${Math.max(x(v), 2)}%` }} />
              </div>
            </li>
          );
        })}
      </ul>
      <div className="mt-2.5 flex justify-between font-mono text-[10px] text-snow/65" aria-hidden>
        <span>0×</span>
        <span>{burnX(Math.round(max))}</span>
      </div>
    </div>
  );
}

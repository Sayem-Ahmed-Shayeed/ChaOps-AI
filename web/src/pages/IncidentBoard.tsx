// The incident board (PLAN.md section 3.2): every incident with severity, status, service and budget.
// The incidents take the main column (about 70%); the right column (about 30%) shows the mesh and Sardar's own
// health: the live panel with burn by incident, the platform checks with small graphs, and the week grid.

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { IconPin, IconPlus } from "../components/icons";
import { PillTabs } from "../components/motion/pill-tabs";
import { Empty, ErrorBox, Loading, MockBanner, PageHeader, PRIMARY_BUTTON, SeverityBadge, StatusPill } from "../components/ui";
import { loadIncidents, useAsync, useSource } from "../data";
import { bstDateTime, bstShortDate, bstStamp, bstTime, burnX, count, percent } from "../format";
import type { IncidentSummary } from "../types";
import { HealthRail } from "./board/HealthRail";

type Filter = "mine" | "open" | "resolved" | "all";

const isOpen = (i: IncidentSummary) => i.status !== "RESOLVED";
const needsHuman = (i: IncidentSummary) =>
  i.status === "AWAITING_APPROVAL" || i.status === "NEEDS_REVIEW" || i.status === "ESCALATED";
/** What the human does next on a row that waits for one. */
const NEXT: Partial<Record<IncidentSummary["status"], string>> = {
  NEEDS_REVIEW: "Review the cause",
  AWAITING_APPROVAL: "Approve the fix",
  ESCALATED: "Take it from here",
};
const href = (i: IncidentSummary) => `/incidents/${encodeURIComponent(i.id)}`;

export function IncidentBoard() {
  const source = useSource();
  const { data, error, loading, reload } = useAsync(
    () => loadIncidents(source),
    source,
    source === "live" ? 5000 : undefined,
  );
  const [filter, setFilter] = useState<Filter>("open");
  const [now, setNow] = useState(() => new Date().toISOString());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date().toISOString()), 30_000);
    return () => clearInterval(timer);
  }, []);

  const all = data ?? [];
  const open = all.filter(isOpen);
  const resolved = all.filter((i) => !isOpen(i));
  const mine = all.filter(needsHuman);
  const shown = filter === "mine" ? mine : filter === "open" ? open : filter === "resolved" ? resolved : all;

  return (
    <div className="space-y-6">
      {source === "mock" && <MockBanner />}
      <PageHeader
        eyebrow={bstStamp(now)}
        title="Incidents"
        sub="Sardar investigates. The Malik approves and closes."
        actions={
          <Link to="/scenarios" className={PRIMARY_BUTTON}>
            <IconPlus className="size-4" />
            Run a scenario
          </Link>
        }
      />

      {loading && !data && <Loading what="incidents" />}
      {error != null && !data && <ErrorBox error={error} onRetry={reload} />}

      {data && (
        <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,7fr)_minmax(0,3fr)]">
          <section className="min-w-0 rounded-[var(--radius-card)] border border-line bg-white" aria-label="Incidents">
            <header className="flex flex-wrap items-center justify-between gap-3 px-5 pt-5 sm:px-6">
              <div className="flex items-baseline gap-3">
                <h2 className="text-[19px] font-medium tracking-[-0.01em]">
                  {filter === "mine"
                    ? "Waiting for you"
                    : filter === "open"
                      ? "Open incidents"
                      : filter === "resolved"
                        ? "Resolved incidents"
                        : "All incidents"}
                </h2>
                <span className="label-mono tabular">{shown.length} shown</span>
              </div>
              <PillTabs
                label="Which incidents"
                value={filter}
                onValueChange={(v) => setFilter(v as Filter)}
                tabs={[
                  { id: "mine", label: "Needs you", badge: mine.length },
                  { id: "open", label: "Open", badge: open.length },
                  { id: "resolved", label: "Resolved", badge: resolved.length },
                  { id: "all", label: "All" },
                ]}
              />
            </header>

            {all.length === 0 ? (
              <div className="p-5 sm:p-6">
                <Empty title="No incidents yet">
                  Load a scenario from the{" "}
                  <Link to="/scenarios" className="text-leaf-700 underline">
                    scenario runner
                  </Link>
                  .
                </Empty>
              </div>
            ) : shown.length === 0 ? (
              <p className="m-5 rounded-2xl bg-stone-50 px-4 py-10 text-center text-sm text-stone-500 sm:m-6">
                {filter === "mine" ? "Nothing is waiting for you." : filter === "open" ? "Nothing open. All quiet." : "None in this view."}
              </p>
            ) : (
              <IncidentList incidents={shown} />
            )}
          </section>

          <aside className="min-w-0" aria-label="Health">
            <HealthRail incidents={all} live={source === "live"} />
          </aside>
        </div>
      )}
    </div>
  );
}

const COLS = "md:grid-cols-[minmax(0,1fr)_80px_76px_112px_64px]";

/** Every column of the original board, one incident per row. Rows that need a human carry an ochre edge. */
function IncidentList({ incidents }: { incidents: IncidentSummary[] }) {
  return (
    <div className="mt-4">
      <div className={`hidden gap-4 border-y border-line px-6 py-2.5 md:grid ${COLS}`} aria-hidden>
        <span className="label-mono">Incident</span>
        <span className="label-mono text-right">User errors</span>
        <span className="label-mono text-right">Burn</span>
        <span className="label-mono">Budget left</span>
        <span className="label-mono text-right">Opened</span>
      </div>
      <ul className="divide-y divide-line border-t border-line md:border-t-0">
        {incidents.map((inc) => (
          <IncidentRow key={inc.id} inc={inc} />
        ))}
      </ul>
    </div>
  );
}

function IncidentRow({ inc }: { inc: IncidentSummary }) {
  const uv = inc.indicator?.user_visible;
  const burn = inc.burn?.single_window.burn;
  const pageAt = inc.burn?.tiers.find((t) => t.action === "page")?.factor;
  const hot = burn != null && pageAt != null && burn >= pageAt;
  const left = inc.burn?.budget?.remaining_fraction;
  const human = needsHuman(inc);
  const flags = Object.entries(inc.flags ?? {}).filter(([, on]) => on).length;

  return (
    <li className="relative">
      {human && <span className="absolute inset-y-3 left-0 w-[3px] rounded-r-full bg-chai-500" aria-hidden />}
      <Link
        to={href(inc)}
        className={`grid grid-cols-3 gap-x-4 gap-y-3 px-5 py-4 transition-colors duration-150 hover:bg-stone-50 sm:px-6 ${COLS}`}
      >
        <div className="col-span-3 min-w-0 md:col-span-1">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge level={inc.severity.level} reason={inc.severity.reason} />
            <StatusPill status={inc.status} />
            {human && NEXT[inc.status] && (
              <span className="text-[12.5px] font-medium text-chai-800">→ {NEXT[inc.status]}</span>
            )}
            {flags > 0 && (
              <span className="font-mono text-[11px] text-red-700">
                {flags} flag{flags === 1 ? "" : "s"}
              </span>
            )}
          </div>
          <p className="mt-2 text-[15.5px] leading-snug font-medium text-stone-900">{inc.summary}</p>
          <p className="mt-1 flex flex-wrap items-center gap-x-2 text-[12.5px] text-stone-500">
            <span className="font-mono">{inc.id}</span>
            <span aria-hidden>·</span>
            <span className="flex items-center gap-1 whitespace-nowrap">
              <IconPin className="size-3.5" />
              {inc.service}
            </span>
            <span aria-hidden>·</span>
            <span>{inc.reading} reading</span>
            <span className="tabular font-mono md:hidden">· opened {bstDateTime(inc.opened_at)}</span>
          </p>
        </div>

        <Metric label="User errors" className="md:text-right">
          <span className="text-[15px] text-stone-900">{percent(uv?.error_rate)}</span>
          {uv && uv.total > 0 && (
            <span className="block font-mono text-[11px] text-stone-500">
              {count(uv.errors)} / {count(uv.total)}
            </span>
          )}
        </Metric>

        <Metric label="Burn" className="md:text-right">
          <span className={`text-[15px] ${hot ? "font-medium text-red-700" : "text-stone-900"}`}>{burnX(burn)}</span>
          {pageAt != null && <span className="block font-mono text-[11px] text-stone-500">page {burnX(pageAt)}</span>}
        </Metric>

        <Metric label="Budget left">
          <span className={`text-[15px] ${left != null && left < 0 ? "text-red-700" : "text-stone-900"}`}>
            {left == null ? "n/a" : percent(left, 2)}
          </span>
          <BudgetBar left={left} />
        </Metric>

        <div className="col-span-3 hidden text-right md:col-span-1 md:block">
          <span className="tabular block font-mono text-[12.5px] text-stone-800">{bstTime(inc.opened_at).replace(" BST", "")}</span>
          <span className="block text-[11.5px] text-stone-500">{bstShortDate(inc.opened_at)}</span>
        </div>
      </Link>
    </li>
  );
}

function Metric({ label, className = "", children }: { label: string; className?: string; children: React.ReactNode }) {
  return (
    <div className={`tabular min-w-0 font-mono ${className}`}>
      <span className="label-mono mb-1 block !text-[10px] md:hidden">{label}</span>
      {children}
    </div>
  );
}

/** The error budget left, as a bar: pine while it lasts, red once it is gone. */
function BudgetBar({ left }: { left: number | null | undefined }) {
  if (left == null) return <span className="mt-2 block h-1.5 rounded-full bg-stone-100" aria-hidden />;
  const w = Math.max(0, Math.min(1, left)) * 100;
  const tone = left < 0 ? "bg-red-500" : left < 0.25 ? "bg-amber-500" : "bg-leaf-600";
  return (
    <span className="mt-2 block h-1.5 overflow-hidden rounded-full bg-stone-100" aria-hidden>
      {left < 0 ? <span className="block h-full w-full bg-red-500/30" /> : <span className={`block h-full rounded-full ${tone}`} style={{ width: `${Math.max(w, 2)}%` }} />}
    </span>
  );
}

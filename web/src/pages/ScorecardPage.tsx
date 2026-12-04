// The scorecard (signature move 6): every scenario checked against the organisers' expected answers,
// from GET /scorecard, the same checks as `make scorecard`. Scenarios are listed in the order the API
// gives them. The page never decides anything from a scenario letter.

import { useMemo, useState } from "react";
import { api } from "../api";
import { Badge, ErrorBox, Loading, type Tone } from "../components/ui";
import { useAsync } from "../data";
import { bstTime, count } from "../format";
import type { Scorecard, ScorecardCheck } from "../types";

type Filter = "all" | "fail" | "todo";

const STATUS: Record<ScorecardCheck["status"], { label: string; tone: Tone }> = {
  pass: { label: "Pass", tone: "leaf" },
  fail: { label: "Fail", tone: "red" },
  todo: { label: "To do", tone: "amber" },
};

const READING: Record<string, string> = {
  part1: "original",
  corrected: "corrected",
  both: "both readings",
  part2: "72 hours",
};

const FIVE_MINUTE = new Set(["part1", "corrected", "both"]);

function Totals({ card, busy, onRefresh }: { card: Scorecard; busy: boolean; onRefresh: () => void }) {
  const cells: { status: ScorecardCheck["status"]; n: number; note: string; color: string }[] = [
    { status: "pass", n: card.totals.pass, note: "match the expected answer", color: "text-leaf-800" },
    { status: "fail", n: card.totals.fail, note: "differ from it", color: card.totals.fail ? "text-red-700" : "text-stone-500" },
    { status: "todo", n: card.totals.todo, note: "not built yet", color: "text-amber-700" },
  ];
  return (
    <div className="flex flex-wrap items-end gap-4 rounded-[var(--radius-card)] border border-stone-200 bg-white px-5 py-4">
      {cells.map((c) => (
        <div key={c.status} className="min-w-32">
          <p className={`tabular font-display text-4xl font-medium tracking-[-0.02em] ${c.color}`}>{count(c.n)}</p>
          <p className="text-xs text-stone-600">
            <span className="font-medium">{STATUS[c.status].label}</span>: {c.note}
          </p>
        </div>
      ))}
      <div className="ml-auto text-right text-xs text-stone-500">
        <p>
          Checked at {bstTime(card.ran_at, true)} in {card.seconds} s
        </p>
        <button
          type="button"
          disabled={busy}
          onClick={onRefresh}
          className="mt-1.5 rounded-md border border-leaf-300 bg-white px-3 py-1.5 text-xs font-medium text-leaf-800 hover:bg-leaf-50 disabled:opacity-50"
        >
          {busy ? "Checking every scenario…" : "Run every check again"}
        </button>
      </div>
    </div>
  );
}

function ScenarioRow({ id, checks, open }: { id: string; checks: ScorecardCheck[]; open: boolean }) {
  const n = (s: ScorecardCheck["status"]) => checks.filter((c) => c.status === s).length;
  const readings = [...new Set(checks.map((c) => READING[c.reading] ?? c.reading))];
  return (
    <details open={open} className="group border-b border-stone-100 last:border-b-0">
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-3 px-5 py-3 hover:bg-stone-50">
        <span className="w-8 font-mono text-sm font-semibold text-leaf-900">{id}</span>
        <span className="flex gap-1.5">
          <Badge tone="leaf">{n("pass")} pass</Badge>
          {n("fail") > 0 && <Badge tone="red">{n("fail")} fail</Badge>}
          {n("todo") > 0 && <Badge tone="amber">{n("todo")} to do</Badge>}
        </span>
        <span className="flex-1 text-xs text-stone-500">{readings.join(", ")}</span>
        <span className="text-xs text-leaf-700 group-open:hidden">Show the checks</span>
        <span className="hidden text-xs text-leaf-700 group-open:inline">Hide</span>
      </summary>
      <ul className="space-y-1.5 px-5 pb-4">
        {checks.map((c, i) => (
          <li key={`${c.reading}-${c.name}-${i}`} className="flex gap-3 text-sm">
            <span className="w-14 shrink-0">
              <Badge tone={STATUS[c.status].tone}>{STATUS[c.status].label}</Badge>
            </span>
            <span className="w-24 shrink-0 text-xs leading-5 text-stone-500">{READING[c.reading] ?? c.reading}</span>
            <span className="min-w-0 flex-1 break-words">
              <span className="font-medium text-stone-800">{c.name}</span>
              {c.detail && <span className="block text-xs text-stone-600">{c.detail}</span>}
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}

export function ScorecardPage() {
  const card = useAsync(() => api<Scorecard>("/scorecard"), "scorecard");
  const [filter, setFilter] = useState<Filter>("all");
  // Running every check again keeps the old totals on screen until the new ones arrive.
  const [rerun, setRerun] = useState<{ busy: boolean; error: unknown }>({ busy: false, error: null });
  const runAgain = async () => {
    setRerun({ busy: true, error: null });
    try {
      await api<Scorecard>("/scorecard?refresh=true");
      card.reload();
      setRerun({ busy: false, error: null });
    } catch (error) {
      setRerun({ busy: false, error });
    }
  };

  const groups = useMemo(() => {
    const byId = new Map<string, ScorecardCheck[]>();
    for (const c of card.data?.checks ?? []) {
      if (filter !== "all" && c.status !== filter) continue;
      byId.set(c.scenario, [...(byId.get(c.scenario) ?? []), c]);
    }
    const all = [...byId.entries()];
    return [
      {
        title: "Part I: five minutes of requests",
        note: "Each file is checked in the original and the corrected reading.",
        rows: all.filter(([, cs]) => cs.some((c) => FIVE_MINUTE.has(c.reading))),
      },
      {
        title: "Part II: 72 hours of counters, and the agentic faults",
        note: "Cause, ranking, latent risks and the guardrails, against the Part II cases.",
        rows: all.filter(([, cs]) => !cs.some((c) => FIVE_MINUTE.has(c.reading))),
      },
    ].filter((g) => g.rows.length > 0);
  }, [card.data, filter]);

  if (card.loading && !card.data) return <Loading what="the scorecard (every scenario is checked, about 20 s)" />;
  if (!card.data) return <ErrorBox error={card.error} onRetry={card.reload} />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-[34px] leading-[1.1] font-medium tracking-[-0.025em] text-stone-950 sm:text-[44px]">Scorecard</h1>
        <p className="text-sm text-stone-600">
          Every scenario file run through the platform and checked against the organisers' expected answers. These are the
          same checks as <span className="font-mono">make scorecard</span>.
        </p>
      </div>

      <Totals card={card.data} busy={rerun.busy} onRefresh={runAgain} />
      {rerun.error != null && <ErrorBox error={rerun.error} onRetry={runAgain} />}

      <div className="flex flex-wrap items-center gap-2 text-sm" role="group" aria-label="Show">
        <span className="text-xs text-stone-500">Show</span>
        {(
          [
            ["all", "Every check"],
            ["fail", `Failed (${card.data.totals.fail})`],
            ["todo", `To do (${card.data.totals.todo})`],
          ] as [Filter, string][]
        ).map(([f, label]) => (
          <button
            key={f}
            type="button"
            onClick={() => setFilter(f)}
            className={`rounded-md px-3 py-1 text-xs font-medium ${
              filter === f ? "bg-leaf-700 text-white" : "border border-stone-300 bg-white text-stone-700 hover:bg-stone-50"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {groups.length === 0 && (
        <p className="rounded-xl border border-dashed border-stone-300 bg-white/60 px-6 py-8 text-center text-sm text-stone-600">
          {filter === "fail" ? "No check fails." : "Nothing is left to do."}
        </p>
      )}
      {groups.map((g) => (
        <section key={g.title} className="rounded-[var(--radius-card)] border border-line bg-white">
          <header className="px-6 pt-5 pb-3">
            <h2 className="text-[17px] font-medium tracking-[-0.01em] text-stone-900">{g.title}</h2>
            <p className="text-xs text-stone-500">{g.note}</p>
          </header>
          {g.rows.map(([id, checks]) => (
            <ScenarioRow key={`${id}-${filter}`} id={id} checks={checks} open={filter !== "all"} />
          ))}
        </section>
      ))}
    </div>
  );
}

// The board's right-hand column: how the mesh is doing (from the incidents on the board) and how Sardar itself
// is doing (from the same endpoints as the Platform health page, every 5 seconds). Each source can fail on its own.

import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, type Tone } from "../../components/ui";
import { useAsync } from "../../data";
import { bstDayKey, bstShortDate, bstTime, bstWeekday, burnX, count, percent } from "../../format";
import {
  BEAT_LATE_S,
  BEAT_STOPPED_S,
  duration,
  loadSnapshot,
  POLL_MS,
  QUEUE_SLOW_S,
  QUEUE_STALLED_S,
  type Snapshot,
} from "../../platformHealth";
import type { IncidentSummary } from "../../types";

const needsHuman = (i: IncidentSummary) =>
  i.status === "AWAITING_APPROVAL" || i.status === "NEEDS_REVIEW" || i.status === "ESCALATED";

export function HealthRail({ incidents, live }: { incidents: IncidentSummary[]; live: boolean }) {
  return (
    <div className="space-y-5">
      <MeshPanel incidents={incidents} live={live} />
      {live ? <PlatformCard /> : <MockPlatformNote />}
      <WeekGrid incidents={incidents} />
    </div>
  );
}

/* ----------------------------------------------------------------------------------------------- mesh panel */

/** The dark pine panel: the worst burn, who needs a human, and each open incident's burn against the page line. */
function MeshPanel({ incidents, live }: { incidents: IncidentSummary[]; live: boolean }) {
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

/* ----------------------------------------------------------------------------------------- platform health */

interface Sample {
  at: string;
  rt: number | null;
  beat: number | null;
}

const MAX_SAMPLES = 36; // three minutes at one check every 5 s

const DOT: Record<Tone, string> = {
  leaf: "bg-leaf-500",
  chai: "bg-chai-500",
  red: "bg-red-500",
  amber: "bg-amber-500",
  sky: "bg-sky-500",
  violet: "bg-violet-500",
  stone: "bg-stone-300",
};

const ADAPTER: Record<string, string> = { llm: "Claude", rules: "Rules only", fault: "Fault replay" };

function PlatformCard() {
  const snap = useAsync(loadSnapshot, "board-health", POLL_MS);
  const s = snap.data;
  const [samples, setSamples] = useState<Sample[]>([]);

  useEffect(() => {
    if (!s) return;
    const beat = s.ready.ok ? s.ready.value.checks.worker_heartbeat_age_s : null;
    setSamples((prev) =>
      prev.at(-1)?.at === s.at
        ? prev
        : [...prev, { at: s.at, rt: s.roundTripMs, beat: typeof beat === "number" ? beat : null }].slice(-MAX_SAMPLES),
    );
  }, [s]);

  return (
    <section className="rounded-[var(--radius-card)] border border-line bg-white" aria-label="Platform health">
      <header className="flex items-center justify-between gap-2 px-5 pt-5">
        <h2 className="text-[17px] font-medium tracking-[-0.01em]">Platform health</h2>
        <Link to="/platform" className="text-[12.5px] text-stone-500 underline-offset-2 hover:text-stone-900 hover:underline">
          Details
        </Link>
      </header>
      {!s ? (
        <p className="px-5 pt-3 pb-5 text-[13px] text-stone-500">Checking the API, the database, the worker and the AI…</p>
      ) : (
        <PlatformBody s={s} samples={samples} />
      )}
    </section>
  );
}

function PlatformBody({ s, samples }: { s: Snapshot; samples: Sample[] }) {
  // loadSnapshot settles every source, so "failed" means none of them answered.
  const stale = [s.health, s.ready, s.platform, s.settings, s.alerts].every((r) => !r.ok);
  const platform = s.platform.ok ? s.platform.value : null;
  const ready = s.ready.ok ? s.ready.value : null;
  const settings = s.settings.ok ? s.settings.value : null;
  const alerts = s.alerts.ok ? s.alerts.value.alerts : null;

  const apiUp = s.health.ok;
  const dbOk = platform?.db.ok ?? null;
  const wait = platform?.queue.oldest_queued_age_s ?? null;
  const queueTone: Tone = wait == null ? "leaf" : wait >= QUEUE_STALLED_S ? "red" : wait >= QUEUE_SLOW_S ? "amber" : "leaf";
  const heartbeat = ready?.checks.worker_heartbeat_age_s;
  const beatAge = typeof heartbeat === "number" ? heartbeat : null;
  const beatTone: Tone = beatAge == null ? "stone" : beatAge >= BEAT_STOPPED_S ? "red" : beatAge >= BEAT_LATE_S ? "amber" : "leaf";
  const workerTone: Tone = [queueTone, beatTone].includes("red")
    ? "red"
    : [queueTone, beatTone].includes("amber")
      ? "amber"
      : beatTone;
  const breaker = ready?.checks.llm_breaker;
  const aiTone: Tone = !settings ? "stone" : breaker === "open" ? "amber" : settings.reasoning_adapter === "llm" ? "leaf" : "chai";
  const telemetry = ready?.checks.telemetry;
  const telTone: Tone = telemetry == null ? "stone" : /unreachable|down|error/i.test(telemetry) ? "amber" : "leaf";
  const firing = alerts?.filter((a) => a.firing) ?? [];

  const overall: { label: string; tone: Tone } = !apiUp
    ? { label: "API down", tone: "red" }
    : dbOk === false
      ? { label: "Database down", tone: "red" }
      : [workerTone, aiTone].includes("red") || firing.length
        ? { label: "Attention", tone: "red" }
        : [workerTone, aiTone, telTone].includes("amber") || (ready && !ready.ready)
          ? { label: "Degraded", tone: "amber" }
          : { label: "Normal", tone: "leaf" };

  const errRate = platform && platform.http.requests ? platform.http.server_errors / platform.http.requests : null;

  return (
    <div className="px-5 pt-3 pb-5">
      <div className="flex items-center justify-between gap-2">
        <Badge tone={overall.tone}>{overall.label}</Badge>
        <span className="font-mono text-[11px] text-stone-500 tabular">
          {stale ? "refresh failed · " : ""}checked {bstTime(s.at, true).replace(" BST", "")}
        </span>
      </div>

      <ul className="mt-4 divide-y divide-line">
        <Row
          tone={apiUp ? (ready?.ready === false ? "amber" : "leaf") : "red"}
          name="API"
          value={apiUp ? (s.roundTripMs == null ? "up" : `${s.roundTripMs} ms`) : "down"}
          note={apiUp ? "round trip" : s.health.ok ? "" : s.health.error}
          spark={samples.map((p) => p.rt)}
        />
        <Row
          tone={platform ? workerTone : "stone"}
          name="Worker"
          value={beatAge == null ? "–" : `${duration(beatAge)} ago`}
          note={
            !platform
              ? "not read"
              : beatTone === "red"
                ? "stopped"
                : queueTone === "red"
                  ? "queue stalled"
                  : beatTone === "amber"
                    ? "heartbeat late"
                    : "last heartbeat"
          }
          spark={samples.map((p) => p.beat)}
        />
        <Row
          tone={dbOk == null ? "stone" : dbOk ? "leaf" : "red"}
          name="Database"
          value={platform ? `${platform.db.ping_ms} ms` : "–"}
          note={dbOk == null ? (s.platform.ok ? "" : "not read") : dbOk ? "ping" : "not reachable"}
        />
        <Row
          tone={aiTone}
          name="AI"
          value={settings ? (ADAPTER[settings.reasoning_adapter] ?? settings.reasoning_adapter) : "–"}
          note={breaker ? `breaker ${breaker.replace(/_/g, " ")}` : settings ? "" : "not read"}
        />
        <Row
          tone={telTone}
          name="Telemetry"
          value={settings ? settings.telemetry_adapter : "–"}
          note={telemetry ? telemetry.replace(/_/g, " ") : "not measured"}
        />
      </ul>

      {platform && (
        <div className="mt-4 border-t border-line pt-4">
          <QueueBar q={platform.queue} />
          <dl className="mt-4 grid grid-cols-2 gap-3">
            <div className="rounded-xl bg-stone-50 px-3 py-2.5">
              <dt className="label-mono !text-[10px]">Requests</dt>
              <dd className="tabular mt-1 text-[17px] font-medium text-stone-900">{count(platform.http.requests)}</dd>
            </div>
            <div className="rounded-xl bg-stone-50 px-3 py-2.5">
              <dt className="label-mono !text-[10px]">Server errors</dt>
              <dd className={`tabular mt-1 text-[17px] font-medium ${platform.http.server_errors ? "text-red-700" : "text-stone-900"}`}>
                {count(platform.http.server_errors)}
                <span className="ml-1 font-mono text-[11px] font-normal text-stone-500">{errRate == null ? "" : percent(errRate, 2)}</span>
              </dd>
            </div>
          </dl>
        </div>
      )}

      <div className="mt-4 border-t border-line pt-4">
        <div className="flex items-baseline justify-between gap-2">
          <h3 className="text-[14px] font-medium text-stone-900">Alerts on Sardar</h3>
          {alerts && <span className="label-mono">{firing.length ? `${firing.length} firing` : "none firing"}</span>}
        </div>
        {!s.alerts.ok ? (
          <p className="mt-2 rounded-lg bg-red-50 px-3 py-2 text-[12px] text-red-800">Could not read /alerts: {s.alerts.error}</p>
        ) : (
          <ul className="mt-2 space-y-1.5">
            {s.alerts.value.alerts.map((a) => (
              <li key={a.name} className="flex items-start gap-2 text-[13px]">
                <span className={`mt-1.5 size-2 shrink-0 rounded-full ${a.firing ? "bg-red-500" : "bg-leaf-500"}`} />
                <span className="min-w-0 flex-1">
                  <span className={a.firing ? "font-medium text-stone-900" : "text-stone-700"}>{a.title}</span>
                  {a.firing && a.detail && <span className="block text-[12px] text-stone-500">{a.detail}</span>}
                </span>
                <span className={`font-mono text-[11px] ${a.firing ? "text-red-700" : "text-stone-400"}`}>{a.firing ? "firing" : "ok"}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

/** In Mock mode the board reads no API, so the platform checks wait for Live. */
function MockPlatformNote() {
  return (
    <section className="rounded-[var(--radius-card)] border border-line bg-white p-5" aria-label="Platform health">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-[17px] font-medium tracking-[-0.01em]">Platform health</h2>
        <Badge tone="chai">Live only</Badge>
      </div>
      <p className="mt-2 text-[13px] leading-relaxed text-stone-600">
        These checks read Sardar's own API. Switch the data source to Live to see the API, worker, database, AI and
        alerts.
      </p>
    </section>
  );
}

function Row({
  tone,
  name,
  value,
  note,
  spark,
}: {
  tone: Tone;
  name: string;
  value: string;
  note?: string;
  spark?: (number | null)[];
}) {
  return (
    <li className="flex items-center gap-3 py-2.5">
      <span className={`size-2 shrink-0 rounded-full ${DOT[tone]}`} aria-hidden />
      <span className="min-w-0 flex-1">
        <span className="block text-[13.5px] text-stone-900">{name}</span>
        {note && <span className="block truncate text-[11.5px] text-stone-500">{note}</span>}
      </span>
      {spark && <Sparkline values={spark} tone={tone} />}
      <span className="tabular shrink-0 text-right font-mono text-[12.5px] text-stone-800">{value}</span>
    </li>
  );
}

/** A small line of the last few minutes of checks. Gaps are failed checks. */
function Sparkline({ values, tone }: { values: (number | null)[]; tone: Tone }) {
  const nums = values.filter((v): v is number => v != null);
  if (nums.length < 2) return <span className="h-6 w-16 shrink-0" aria-hidden />;
  const max = Math.max(...nums) * 1.15 || 1;
  const step = 100 / (values.length - 1);
  const segments: string[] = [];
  let cur: string[] = [];
  values.forEach((v, k) => {
    if (v == null) {
      if (cur.length) segments.push(cur.join(" "));
      cur = [];
      return;
    }
    cur.push(`${(k * step).toFixed(1)},${(22 - (v / max) * 20).toFixed(1)}`);
  });
  if (cur.length) segments.push(cur.join(" "));
  const color = tone === "red" ? "text-red-500" : tone === "amber" ? "text-amber-500" : "text-leaf-500";
  return (
    <svg viewBox="0 0 100 24" preserveAspectRatio="none" className={`h-6 w-16 shrink-0 ${color}`} aria-hidden>
      {segments.map((pts, k) => (
        <polyline key={k} points={pts} fill="none" stroke="currentColor" strokeWidth={1.5} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      ))}
    </svg>
  );
}

function QueueBar({ q }: { q: { queued: number; running: number; done: number; failed: number } }) {
  const parts = [
    { key: "done", n: q.done, cls: "bg-leaf-500" },
    { key: "running", n: q.running, cls: "bg-chai-400" },
    { key: "queued", n: q.queued, cls: "bg-stone-400" },
    { key: "failed", n: q.failed, cls: "bg-red-500" },
  ];
  const total = parts.reduce((a, p) => a + p.n, 0);
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="text-[14px] font-medium text-stone-900">Run queue</h3>
        <span className="label-mono tabular">{count(total)} runs</span>
      </div>
      <div className="mt-2 flex h-2 overflow-hidden rounded-full bg-stone-100" role="img" aria-label={parts.map((p) => `${p.n} ${p.key}`).join(", ")}>
        {total > 0 && parts.map((p) => p.n > 0 && <span key={p.key} className={p.cls} style={{ width: `${(p.n / total) * 100}%` }} />)}
      </div>
      <p className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11.5px] text-stone-600">
        {parts.map((p) => (
          <span key={p.key} className="flex items-center gap-1.5">
            <span className={`size-2 rounded-full ${p.cls}`} />
            <span className="tabular">{count(p.n)}</span> {p.key}
          </span>
        ))}
      </p>
    </div>
  );
}

/* ---------------------------------------------------------------------------------------------- week grid */

/** Incidents opened per service, one column per day, for the week ending on the newest incident. */
function WeekGrid({ incidents }: { incidents: IncidentSummary[] }) {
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

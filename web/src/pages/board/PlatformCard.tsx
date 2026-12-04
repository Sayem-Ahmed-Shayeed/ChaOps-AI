// How Sardar itself is doing, on the board: the same checks as the Platform health page, every 5 seconds, with
// a short line of the last few minutes for each.

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, type Tone } from "../../components/ui";
import { useAsync } from "../../data";
import { bstTime, count, percent } from "../../format";
import {
  BEAT_LATE_S,
  BEAT_STOPPED_S,
  duration,
  LATENCY_SLOW_MS,
  loadSnapshot,
  ms,
  POLL_MS,
  QUEUE_SLOW_S,
  QUEUE_STALLED_S,
  type Snapshot,
} from "../../platformHealth";

interface Sample {
  at: string;
  rt: number | null;
  beat: number | null;
  p95: number | null;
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

export function PlatformCard() {
  const snap = useAsync(loadSnapshot, "board-health", POLL_MS);
  const s = snap.data;
  const [samples, setSamples] = useState<Sample[]>([]);

  useEffect(() => {
    if (!s) return;
    const beat = s.ready.ok ? s.ready.value.checks.worker_heartbeat_age_s : null;
    setSamples((prev) =>
      prev.at(-1)?.at === s.at
        ? prev
        : [
            ...prev,
            {
              at: s.at,
              rt: s.roundTripMs,
              beat: typeof beat === "number" ? beat : null,
              p95: s.platform.ok ? (s.platform.value.http.latency?.p95_ms ?? null) : null,
            },
          ].slice(-MAX_SAMPLES),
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
  const latency = platform?.http.latency;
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
        {latency?.p95_ms != null && (
          <Row
            tone={latency.p95_ms >= LATENCY_SLOW_MS ? "amber" : "leaf"}
            name="API answer time"
            value={`p95 ${ms(latency.p95_ms)}`}
            note={`p80 ${ms(latency.p80_ms)} · last ${count(latency.window)} requests`}
            spark={samples.map((p) => p.p95)}
          />
        )}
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
export function MockPlatformNote() {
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

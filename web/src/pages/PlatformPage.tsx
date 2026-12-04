// Platform health (signature move 7, R13): how Sardar itself is doing.
// Reads GET /health (timed here), /ready, /platform, /settings and /incidents every 5 seconds. Each source can
// fail on its own, and its card then says so. The overall line is worked out on this page from the cards.

import { useRef } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Badge, type Tone } from "../components/ui";
import { useAsync } from "../data";
import { bstTime, count, sentence } from "../format";
import type { IncidentSummary, PlatformStatus, ReadyStatus, Settings } from "../types";

const POLL_MS = 5000;
const QUEUE_SLOW_S = 30;
const QUEUE_STALLED_S = 120;

type Result<T> = { ok: true; value: T } | { ok: false; error: string };

interface Snapshot {
  at: string;
  roundTripMs: number | null;
  health: Result<unknown>;
  ready: Result<ReadyStatus>;
  platform: Result<PlatformStatus>;
  settings: Result<Settings>;
  incidents: Result<IncidentSummary[]>;
}

function settle<T>(p: PromiseSettledResult<T>): Result<T> {
  if (p.status === "fulfilled") return { ok: true, value: p.value };
  const e = p.reason as { message?: string } | undefined;
  return { ok: false, error: e?.message ?? String(p.reason) };
}

/** /ready answers 503 with its own body (not the error shape) when this copy is not ready. */
async function readReady(): Promise<ReadyStatus> {
  const res = await fetch("/api/ready");
  const body = (await res.json().catch(() => null)) as ReadyStatus | null;
  if (!body || typeof body.ready !== "boolean") throw new Error(`/ready answered ${res.status}`);
  return body;
}

async function loadSnapshot(): Promise<Snapshot> {
  const started = performance.now();
  const timedHealth = api<unknown>("/health").then((v) => ({ v, ms: performance.now() - started }));
  const [health, ready, platform, settings, incidents] = await Promise.allSettled([
    timedHealth,
    readReady(),
    api<PlatformStatus>("/platform"),
    api<Settings>("/settings"),
    api<IncidentSummary[]>("/incidents"),
  ]);
  return {
    at: new Date().toISOString(),
    roundTripMs: health.status === "fulfilled" ? Math.round(health.value.ms) : null,
    health: settle(health),
    ready: settle(ready),
    platform: settle(platform),
    settings: settle(settings),
    incidents: settle(incidents),
  };
}

function duration(s: number): string {
  if (s < 90) return `${Math.round(s)} s`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  return `${(s / 3600).toFixed(1)} h`;
}

function bytes(n: number | null): string {
  if (n == null) return "–";
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

const notMeasured = (v: unknown) => v === null || v === undefined || v === "not_configured";

function Tile({
  title,
  tone,
  state,
  children,
}: {
  title: string;
  tone: Tone;
  state: string;
  children: React.ReactNode;
}) {
  return (
    <section className="rounded-xl border border-stone-200 bg-white shadow-sm">
      <header className="flex items-center justify-between gap-2 border-b border-stone-100 px-5 py-3">
        <h2 className="font-display text-lg text-leaf-900">{title}</h2>
        <Badge tone={tone}>{state}</Badge>
      </header>
      <div className="px-5 py-4 text-sm text-stone-700">{children}</div>
    </section>
  );
}

function Facts({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <dl className="tabular grid grid-cols-[minmax(0,10rem)_1fr] gap-x-4 gap-y-1.5">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-xs leading-5 text-stone-500">{k}</dt>
          <dd className="min-w-0 break-words text-stone-800">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function Failed({ what, error }: { what: string; error: string }) {
  return (
    <p className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-800">
      Could not read {what}: {error}
    </p>
  );
}

const Unmeasured = ({ why }: { why: string }) => <span className="text-xs text-stone-500">Not measured yet: {why}</span>;

const ADAPTER: Record<Settings["reasoning_adapter"], string> = {
  llm: "Claude",
  rules: "Rules only",
  fault: "Fault replay (test)",
};

export function PlatformPage() {
  const snap = useAsync(loadSnapshot, "platform-health", POLL_MS);
  const pids = useRef(new Set<number>());

  const s = snap.data;
  if (!s) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-leaf-950">Platform health</h1>
        <p className="text-sm text-stone-600">Checking the API, the database, the worker and the AI…</p>
      </div>
    );
  }

  const platform = s.platform.ok ? s.platform.value : null;
  const ready = s.ready.ok ? s.ready.value : null;
  const settings = s.settings.ok ? s.settings.value : null;
  const incidents = s.incidents.ok ? s.incidents.value : null;
  if (platform) pids.current.add(platform.api.pid);

  const apiUp = s.health.ok;
  const dbOk = platform?.db.ok ?? null;
  const wait = platform?.queue.oldest_queued_age_s ?? null;
  const queueTone: Tone =
    wait == null ? "leaf" : wait >= QUEUE_STALLED_S ? "red" : wait >= QUEUE_SLOW_S ? "amber" : "leaf";
  const heartbeat = ready?.checks.worker_heartbeat_age_s;
  const open = incidents?.filter((i) => i.status !== "RESOLVED") ?? [];
  const aiDown = open.filter((i) => i.flags?.ai_unavailable);
  const breaker = ready?.checks.llm_breaker;

  // The overall line: worked out here from the cards below, most serious first.
  const problems: string[] = [];
  if (!apiUp) problems.push("the API does not answer");
  if (dbOk === false) problems.push("the database is not reachable");
  if (ready && !ready.ready) problems.push("this API copy says it is not ready");
  if (queueTone !== "leaf" && wait != null)
    problems.push(`a run has waited ${duration(wait)} for the worker, which may be stopped`);
  if (aiDown.length) problems.push(`the AI was unavailable on ${aiDown.length} open incident(s), so the rules answered`);
  if (breaker === "open") problems.push("the AI breaker is open");
  if (!s.settings.ok || !s.incidents.ok || !s.platform.ok) problems.push("part of this page could not be read");
  const overall: { label: string; tone: Tone } = !apiUp
    ? { label: "API down", tone: "red" }
    : dbOk === false
      ? { label: "Database down", tone: "red" }
      : problems.length
        ? { label: "Degraded", tone: "amber" }
        : { label: "Normal", tone: "leaf" };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-3xl text-leaf-950">Platform health</h1>
        <p className="text-sm text-stone-600">How Sardar itself is doing. Checked every 5 seconds.</p>
      </div>

      <div
        className={`flex flex-wrap items-center gap-3 rounded-xl border px-5 py-4 shadow-sm ${
          overall.tone === "leaf"
            ? "border-leaf-200 bg-leaf-50"
            : overall.tone === "amber"
              ? "border-amber-200 bg-amber-50"
              : "border-red-200 bg-red-50"
        }`}
      >
        <span className="font-display text-2xl text-stone-900">{overall.label}</span>
        <span className="flex-1 text-sm text-stone-700">
          {problems.length ? `${problems.map(sentence).join(". ")}.` : "Every check below is green."}
        </span>
        <span className="text-xs text-stone-500">
          Last check {bstTime(s.at, true)}
          {snap.error != null && " (the last refresh failed)"}
        </span>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Tile title="API" tone={apiUp ? (ready?.ready === false ? "amber" : "leaf") : "red"} state={apiUp ? "Up" : "Down"}>
          {!apiUp && !s.health.ok && <Failed what="/health" error={s.health.error} />}
          <Facts
            rows={[
              ["Round trip", s.roundTripMs == null ? "–" : `${s.roundTripMs} ms`],
              ["Ready for work", ready ? (ready.ready ? "yes" : "no") : s.ready.ok ? "–" : `unknown (${s.ready.error})`],
              ["This copy", platform ? `process ${platform.api.pid}, version ${platform.api.version}` : "–"],
              ["Up for", platform ? duration(platform.api.uptime_s) : "–"],
              ["Copies seen", `${pids.current.size} (${[...pids.current].join(", ") || "none yet"})`],
            ]}
          />
        </Tile>

        <Tile
          title="Database"
          tone={dbOk == null ? "stone" : dbOk ? "leaf" : "red"}
          state={dbOk == null ? "Unknown" : dbOk ? "Reachable" : "Not reachable"}
        >
          {!s.platform.ok && <Failed what="/platform" error={s.platform.error} />}
          <Facts
            rows={[
              ["Ping", platform ? `${platform.db.ping_ms} ms` : "–"],
              ["Size on disk", platform ? bytes(platform.db.size_bytes) : "–"],
              ["When it is down", "Nothing can be read or changed. A read-only mode is planned, not built yet"],
            ]}
          />
        </Tile>

        <Tile
          title="Worker and queue"
          tone={platform ? queueTone : "stone"}
          state={!platform ? "Unknown" : queueTone === "red" ? "Stalled" : queueTone === "amber" ? "Slow" : "Keeping up"}
        >
          <Facts
            rows={[
              [
                "Runs",
                platform
                  ? `${count(platform.queue.queued)} waiting, ${count(platform.queue.running)} running, ${count(platform.queue.done)} done, ${count(platform.queue.failed)} failed`
                  : "–",
              ],
              ["Oldest waiting", wait == null ? "nothing is waiting" : duration(wait)],
              [
                "Heartbeat",
                notMeasured(heartbeat) ? (
                  <Unmeasured why="the worker writes no heartbeat yet" />
                ) : (
                  `${duration(Number(heartbeat))} ago`
                ),
              ],
            ]}
          />
          <p className="mt-2 text-xs text-stone-500">
            Amber when a run waits {QUEUE_SLOW_S} s, red at {QUEUE_STALLED_S} s. One AI analysis takes about 40 s, so a
            short wait behind it is normal.
          </p>
        </Tile>

        <Tile
          title="AI"
          tone={!settings ? "stone" : aiDown.length || breaker === "open" ? "amber" : "leaf"}
          state={!settings ? "Unknown" : aiDown.length ? "Rules answering" : ADAPTER[settings.reasoning_adapter]}
        >
          {!s.settings.ok && <Failed what="/settings" error={s.settings.error} />}
          <Facts
            rows={[
              ["Adapter", settings ? ADAPTER[settings.reasoning_adapter] : "–"],
              [
                "Unavailable on",
                incidents ? `${aiDown.length} of ${open.length} open incidents` : "–",
              ],
              ["Breaker", notMeasured(breaker) ? <Unmeasured why="the breaker is not built yet" /> : String(breaker)],
              ["When it is down", "The rules answer, and the incident is marked “AI unavailable”"],
            ]}
          />
        </Tile>

        <Tile
          title="Telemetry"
          tone={ready?.checks.fixtures === "ok" ? "leaf" : ready ? "red" : "stone"}
          state={ready?.checks.telemetry === "live" ? "Live" : "Recorded files"}
        >
          <Facts
            rows={[
              ["Source", ready?.checks.telemetry === "live" ? "Live stack" : "The organisers' recorded files (fixtures)"],
              ["Files", ready?.checks.fixtures ?? "–"],
              ["Live stack", "Prometheus, Loki and Tempo through the same three ports. Not built yet"],
            ]}
          />
        </Tile>

        <Tile
          title="Safety switches"
          tone={!settings ? "stone" : settings.kill_switch ? "red" : "leaf"}
          state={!settings ? "Unknown" : settings.kill_switch ? "Kill switch on" : "Kill switch off"}
        >
          <Facts
            rows={[
              ["Kill switch", settings ? (settings.kill_switch ? "On: no fix can run" : "Off") : "–"],
              ["Default autonomy", settings ? settings.autonomy_default : "–"],
              ["Open incidents", incidents ? count(open.length) : "–"],
            ]}
          />
          <p className="mt-2 text-xs">
            <Link to="/settings" className="text-leaf-800 underline">
              Change them on Settings
            </Link>
          </p>
        </Tile>
      </div>

      <section className="rounded-xl border border-stone-200 bg-white px-5 py-4 text-sm text-stone-700 shadow-sm">
        <h2 className="font-display text-lg text-leaf-900">Break it and watch this page</h2>
        <ol className="mt-2 list-decimal space-y-1.5 pl-5">
          <li>
            Stop the worker (Ctrl+C in its terminal), then load a scenario. The API keeps answering, the run waits, and the
            worker card turns amber after {QUEUE_SLOW_S} s. Start the worker again: it picks up the waiting run.
          </li>
          <li>
            Turn the kill switch on in{" "}
            <Link to="/settings" className="text-leaf-800 underline">
              Settings
            </Link>
            : approvals are refused, and the safety card turns red.
          </li>
          <li>
            Run R on{" "}
            <Link to="/scenarios" className="text-leaf-800 underline">
              Scenarios
            </Link>
            : the AI card shows Fault replay, and every bad answer is rejected by its guardrail.
          </li>
        </ol>
        <p className="mt-2 text-xs text-stone-500">Buttons that do this from the page are not built yet.</p>
      </section>
    </div>
  );
}

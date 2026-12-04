// Platform health (signature move 7, R13): how Sardar itself is doing.
// Reads GET /health (timed here), /ready, /platform, /settings and /incidents every 5 seconds. Each source can
// fail on its own, and its card then says so. The overall line is worked out on this page from the cards.

import { useRef } from "react";
import { Link } from "react-router-dom";
import { type Tone } from "../components/ui";
import { useAsync } from "../data";
import { bstTime, count, sentence } from "../format";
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
} from "../platformHealth";
import type { Settings } from "../types";
import { bytes, notMeasured, Tile, Facts, Failed, Unmeasured } from "./platform/parts";
import { AlertsCard } from "./platform/AlertsCard";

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
        <h1 className="text-[34px] leading-[1.1] font-medium tracking-[-0.025em] text-stone-950 sm:text-[44px]">Platform health</h1>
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
  const beatAge = typeof heartbeat === "number" ? heartbeat : null;
  const beatTone: Tone =
    beatAge == null ? "leaf" : beatAge >= BEAT_STOPPED_S ? "red" : beatAge >= BEAT_LATE_S ? "amber" : "leaf";
  const workerTone: Tone = [queueTone, beatTone].includes("red")
    ? "red"
    : [queueTone, beatTone].includes("amber")
      ? "amber"
      : "leaf";
  const open = incidents?.filter((i) => i.status !== "RESOLVED") ?? [];
  const aiDown = open.filter((i) => i.flags?.ai_unavailable);
  const breaker = ready?.checks.llm_breaker;

  // The overall line: worked out here from the cards below, most serious first.
  const problems: string[] = [];
  if (!apiUp) problems.push("the API does not answer");
  if (dbOk === false) problems.push("the database is not reachable");
  if (ready && !ready.ready) problems.push("this API copy says it is not ready");
  if (beatTone !== "leaf" && beatAge != null) problems.push(`no heartbeat from the worker for ${duration(beatAge)}`);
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
        <h1 className="text-[34px] leading-[1.1] font-medium tracking-[-0.025em] text-stone-950 sm:text-[44px]">Platform health</h1>
        <p className="text-sm text-stone-600">How Sardar itself is doing. Checked every 5 seconds.</p>
      </div>

      <div
        className={`flex flex-wrap items-center gap-3 rounded-[var(--radius-card)] border px-5 py-4 ${
          overall.tone === "leaf"
            ? "border-leaf-200 bg-leaf-50"
            : overall.tone === "amber"
              ? "border-amber-200 bg-amber-50"
              : "border-red-200 bg-red-50"
        }`}
      >
        <span className="font-display text-2xl font-medium tracking-[-0.02em] text-stone-900">{overall.label}</span>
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
              [
                "Answer time",
                platform?.http.latency?.p95_ms != null ? (
                  <span>
                    p80 {ms(platform.http.latency.p80_ms)} · <strong className="font-medium">p95 {ms(platform.http.latency.p95_ms)}</strong> ·
                    p99 {ms(platform.http.latency.p99_ms)}
                    <span className="block text-xs text-stone-500">
                      Inside the API, over its last {count(platform.http.latency.window)} requests. p95: 19 in 20 answered this
                      fast or faster.
                      {platform.http.latency.p95_ms >= LATENCY_SLOW_MS && ` Slow: over ${LATENCY_SLOW_MS} ms.`}
                    </span>
                  </span>
                ) : (
                  "–"
                ),
              ],
              [
                "Own error rate",
                platform && platform.http.requests
                  ? `${count(platform.http.server_errors)} server errors in ${count(platform.http.requests)} requests since it started`
                  : "–",
              ],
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
          tone={platform ? workerTone : "stone"}
          state={
            !platform
              ? "Unknown"
              : beatTone === "red"
                ? "Stopped"
                : workerTone === "red"
                  ? "Stalled"
                  : beatTone === "amber"
                    ? "Late"
                    : workerTone === "amber"
                      ? "Slow"
                      : "Keeping up"
          }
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
                beatAge == null ? (
                  <span className="text-xs text-stone-500">None yet: no worker has started on this database</span>
                ) : (
                  `${duration(beatAge)} ago (one every 2 s)`
                ),
              ],
            ]}
          />
          <p className="mt-2 text-xs text-stone-500">
            Amber when the heartbeat is {BEAT_LATE_S} s late or a run waits {QUEUE_SLOW_S} s. Red at {BEAT_STOPPED_S} s
            without a heartbeat or {QUEUE_STALLED_S} s of waiting. One AI analysis takes about 40 s, so a short wait
            behind it is normal.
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
              [
                "Breaker",
                notMeasured(breaker) ? (
                  <Unmeasured why="this API does not report it" />
                ) : breaker === "open" ? (
                  "Open: the AI is skipped and the rules answer at once, for 60 s"
                ) : breaker === "half_open" ? (
                  "Half open: the next call is a trial"
                ) : (
                  "Closed (opens after 3 failures in a row)"
                ),
              ],
              ["When it is down", "The rules answer, and the incident is marked “AI unavailable”"],
              [
                "Other guards",
                "At most 4 AI calls in flight (bulkhead). A timeout or server error is retried once, only while retries stay under 20% of the calls in the last minute (retry budget)",
              ],
            ]}
          />
        </Tile>

        <Tile
          title="Telemetry"
          tone={ready?.checks.fixtures === "ok" ? "leaf" : ready ? "red" : "stone"}
          state={
            ready?.checks.telemetry === "live"
              ? "Live"
              : ready?.checks.telemetry?.includes("unreachable")
                ? "Recorded files (live stack down)"
                : "Recorded files"
          }
        >
          <Facts
            rows={[
              [
                "Source",
                ready?.checks.telemetry === "live"
                  ? "Live stack: Prometheus, Loki and Tempo"
                  : ready?.checks.telemetry?.includes("unreachable")
                    ? "Live is on, but the stack did not answer, so the recorded files are used"
                    : "The organisers' recorded files (fixtures)",
              ],
              ["Files", ready?.checks.fixtures ?? "–"],
              ["Live stack", "72-hour runs read Prometheus, Loki and Tempo through the same three ports (Settings, Telemetry)"],
              [
                "Guards",
                "Each backend has its own breaker, bulkhead and retry budget. One that fails 3 reads in a row is skipped for 60 s, and the recorded files answer",
              ],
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

      <AlertsCard result={s.alerts} />

      <section className="rounded-[var(--radius-card)] border border-stone-200 bg-white px-5 py-4 text-sm text-stone-700">
        <h2 className="text-[17px] font-medium tracking-[-0.01em] text-stone-900">Break it and watch this page</h2>
        <ol className="mt-2 list-decimal space-y-1.5 pl-5">
          <li>
            Stop the worker (Ctrl+C in its terminal). Within {BEAT_LATE_S} s the worker card turns amber: no heartbeat.
            Load a scenario: the API keeps answering and the run waits. Start the worker again: it picks up the waiting
            run.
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

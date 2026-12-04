// The scenario runner (PLAN.md section 3.2): load any scenario file as a new run (POST /runs).
// Scenario ids come from GET /scenarios. The page never builds a file path itself.

import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Badge, ErrorBox, Loading } from "../components/ui";
import { useAsync } from "../data";
import type { ScenarioInfo, Settings } from "../types";

interface RunCreated {
  run_id: string;
  status: string;
}

type RowState = { busy: boolean; result?: RunCreated; error?: unknown };

const GROUPS: { part: string; title: string; note: string }[] = [
  { part: "part1", title: "Part I: scenarios A to H", note: "Five minutes of requests at 100 per second. Corrected is our default reading." },
  { part: "part2", title: "Part II: scenarios I to Q", note: "72 hours of counters, traces, logs and change events from four sources." },
  { part: "variant", title: "Variants", note: "Ten twists on the advanced data." },
  { part: "agentic", title: "Agentic faults", note: "Scenario R: replayed bad model outputs that every guardrail must reject." },
];

const ADAPTER_LABEL: Record<Settings["reasoning_adapter"], string> = {
  llm: "Claude",
  rules: "Rules",
  fault: "Fault replay",
};

/**
 * Scenario R is not a data file: the fault adapter replays bad model outputs on an ordinary run.
 * One click switches the reasoning adapter to Fault replay (PUT /settings) and loads the first Part I file.
 * Switching back is a second, separate click, after the worker has finished with the run.
 */
function FaultReplay({ base }: { base: ScenarioInfo | undefined }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [run, setRun] = useState<RunCreated | null>(null);
  const [previous, setPrevious] = useState<Settings["reasoning_adapter"] | null>(null);
  const [restored, setRestored] = useState(false);

  const setAdapter = async (adapter: Settings["reasoning_adapter"]) => {
    const current = await api<Settings>("/settings");
    if (current.reasoning_adapter !== adapter) {
      await api<Settings>("/settings", { method: "PUT", body: { ...current, reasoning_adapter: adapter } });
    }
    return current.reasoning_adapter;
  };

  const start = async () => {
    if (!base) return;
    setBusy(true);
    setError(null);
    setRestored(false);
    try {
      const before = await setAdapter("fault");
      setPrevious(before === "fault" ? (previous ?? "llm") : before);
      setRun(await api<RunCreated>("/runs", { method: "POST", body: { scenario: base.id, reading: base.reading } }));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const restore = async () => {
    if (!previous) return;
    setBusy(true);
    setError(null);
    try {
      await setAdapter(previous);
      setRestored(true);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="px-5 py-4 text-sm">
      <p className="text-stone-700">
        R is not a data file. The fault adapter feeds the agent bad answers on an ordinary run: broken JSON, made-up
        evidence, a forbidden action and the same plan again and again. Each one must be rejected by its named guardrail,
        and the step budget must stop the agent and escalate.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={busy || !base}
          onClick={start}
          className="rounded-md bg-leaf-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-leaf-800 disabled:opacity-50"
        >
          {busy && !run ? "Starting…" : `Run R: switch the AI to Fault replay and load ${base?.id ?? "a Part I file"}`}
        </button>
        {run && previous && !restored && (
          <button
            type="button"
            disabled={busy}
            onClick={restore}
            className="rounded-md border border-leaf-300 bg-white px-3 py-1.5 text-xs font-medium text-leaf-800 hover:bg-leaf-50 disabled:opacity-50"
          >
            Switch the AI back to {ADAPTER_LABEL[previous]}
          </button>
        )}
      </div>
      <p className="mt-1 text-xs text-stone-500">Changing the AI adapter needs the platform engineer role.</p>
      {run && (
        <p className="mt-2 text-leaf-800">
          <Badge tone="leaf">{run.status}</Badge> Loaded as <span className="font-mono">{run.run_id}</span> with Fault
          replay.{" "}
          <Link to="/" className="underline">
            Open the incident board
          </Link>
          .{" "}
          {!restored && (
            <span className="text-stone-600">
              Switch the AI back once that incident has stopped (Needs review or Escalated). Until then new runs also use
              Fault replay.
            </span>
          )}
        </p>
      )}
      {restored && previous && <p className="mt-2 text-leaf-800">The AI is back on {ADAPTER_LABEL[previous]}.</p>}
      {error != null && (
        <div className="mt-2">
          <ErrorBox error={error} />
        </div>
      )}
    </div>
  );
}

function readingLabel(reading: string | null): string {
  if (reading === "part1") return "original";
  return reading ?? "";
}

export function ScenarioRunner() {
  const scenarios = useAsync(() => api<ScenarioInfo[]>("/scenarios"), "scenarios");
  const [rows, setRows] = useState<Record<string, RowState>>({});

  const run = async (s: ScenarioInfo) => {
    setRows((r) => ({ ...r, [s.path]: { busy: true } }));
    try {
      const result = await api<RunCreated>("/runs", { method: "POST", body: { scenario: s.id, reading: s.reading } });
      setRows((r) => ({ ...r, [s.path]: { busy: false, result } }));
    } catch (error) {
      setRows((r) => ({ ...r, [s.path]: { busy: false, error } }));
    }
  };

  if (scenarios.loading && !scenarios.data) return <Loading what="scenarios" />;
  if (!scenarios.data) return <ErrorBox error={scenarios.error} onRetry={scenarios.reload} />;

  // R runs on the first corrected Part I file, chosen from the list, not by its letter.
  const faultBase = scenarios.data.find((s) => s.part === "part1" && s.reading === "corrected");

  // One row per scenario id, with a button per available reading.
  const byGroup = new Map<string, Map<string, ScenarioInfo[]>>();
  for (const s of scenarios.data) {
    const group = byGroup.get(s.part) ?? new Map<string, ScenarioInfo[]>();
    group.set(s.id, [...(group.get(s.id) ?? []), s]);
    byGroup.set(s.part, group);
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-[34px] leading-[1.1] font-medium tracking-[-0.025em] text-stone-950 sm:text-[44px]">Scenario runner</h1>
        <p className="text-sm text-stone-600">
          Each run loads one file as a new, separate run. Sardar analyses it and opens an incident when users are hurt.
        </p>
      </div>
      {GROUPS.filter((g) => byGroup.has(g.part)).map((g) => (
        <section key={g.part} className="rounded-[var(--radius-card)] border border-line bg-white">
          <header className="px-6 pt-5 pb-3">
            <h2 className="text-[17px] font-medium tracking-[-0.01em] text-stone-900">{g.title}</h2>
            <p className="text-xs text-stone-500">{g.note}</p>
          </header>
          {g.part === "agentic" ? (
            <FaultReplay base={faultBase} />
          ) : (
          <ul className="divide-y divide-stone-100">
            {[...(byGroup.get(g.part)?.entries() ?? [])].map(([id, files]) => (
              <li key={id} className="px-5 py-3">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="w-28 shrink-0 font-mono text-sm font-semibold text-leaf-900">{id}</span>
                  <span className="min-w-48 flex-1 text-sm text-stone-700">{files[0].title ?? ""}</span>
                  <div className="flex gap-2">
                    {[...files]
                      .sort((a) => (a.reading === "corrected" ? -1 : 1))
                      .map((s) => (
                        <button
                          key={s.path}
                          type="button"
                          disabled={rows[s.path]?.busy}
                          onClick={() => run(s)}
                          className={`rounded-md px-3 py-1.5 text-xs font-medium disabled:opacity-50 ${
                            s.reading === "part1"
                              ? "border border-leaf-300 bg-white text-leaf-800 hover:bg-leaf-50"
                              : "bg-leaf-700 text-white hover:bg-leaf-800"
                          }`}
                        >
                          {rows[s.path]?.busy ? "Loading…" : `Run ${readingLabel(s.reading)}`.trim()}
                        </button>
                      ))}
                  </div>
                </div>
                {files.map((s) => {
                  const row = rows[s.path];
                  if (!row || row.busy) return null;
                  return (
                    <div key={s.path} className="mt-2">
                      {row.result && (
                        <p className="text-sm text-leaf-800">
                          <Badge tone="leaf">{row.result.status}</Badge> Loaded{s.reading ? ` (${readingLabel(s.reading)} reading)` : ""} as{" "}
                          <span className="font-mono">{row.result.run_id}</span>.{" "}
                          <Link to="/" className="underline">
                            Open the incident board
                          </Link>
                        </p>
                      )}
                      {row.error != null && <ErrorBox error={row.error} />}
                    </div>
                  );
                })}
              </li>
            ))}
          </ul>
          )}
        </section>
      ))}
    </div>
  );
}

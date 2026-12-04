// The scenario runner (PLAN.md section 3.2): load any scenario file as a new run (POST /runs).
// Scenario ids come from GET /scenarios. The page never builds a file path itself.

import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Badge, ErrorBox, Loading } from "../components/ui";
import { useAsync } from "../data";
import type { ScenarioInfo } from "../types";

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
        <h1 className="font-display text-3xl text-leaf-950">Scenario runner</h1>
        <p className="text-sm text-stone-600">
          Each run loads one file as a new, separate run. Sardar analyses it and opens an incident when users are hurt.
        </p>
      </div>
      {GROUPS.filter((g) => byGroup.has(g.part)).map((g) => (
        <section key={g.part} className="rounded-xl border border-stone-200 bg-white shadow-sm">
          <header className="border-b border-stone-100 px-5 py-3">
            <h2 className="font-display text-lg text-leaf-900">{g.title}</h2>
            <p className="text-xs text-stone-500">{g.note}</p>
          </header>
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
        </section>
      ))}
    </div>
  );
}

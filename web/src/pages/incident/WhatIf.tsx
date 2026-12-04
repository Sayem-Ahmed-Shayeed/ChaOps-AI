// "What if we had just fixed it?" (signature move 4). POST /incidents/{id}/whatif runs the action on the
// simulator as a dry run and plays the outcome. Nothing is applied, and the result is labelled simulated.

import { useState } from "react";
import { api } from "../../api";
import { Badge, ErrorBox, HonestyChip, type Tone } from "../../components/ui";
import { useCommand } from "../../components/useCommand";
import { useSource } from "../../data";
import { percent, sentence } from "../../format";
import type { SimResult } from "../../types";

const VERDICT: Record<SimResult["verdict"], { tone: Tone; text: string; stroke: string }> = {
  recovers: { tone: "leaf", text: "Recovers", stroke: "var(--chart-leaf)" },
  flaps: { tone: "amber", text: "Flaps: fixed, then reverted", stroke: "var(--chart-amber)" },
  worse: { tone: "red", text: "Gets worse", stroke: "var(--chart-red)" },
  no_change: { tone: "stone", text: "No change", stroke: "var(--chart-stone-line)" },
};

const W = 560;
const H = 160;
const PAD = { left: 52, right: 12, top: 12, bottom: 28 };

function Chart({ result }: { result: SimResult }) {
  const points = [...result.timeline].sort((a, b) => a.t_offset_s - b.t_offset_s);
  if (points.length === 0) return null;
  const maxT = Math.max(...points.map((p) => p.t_offset_s), 1);
  const maxY = Math.max(...points.map((p) => p.error_rate), 0.01);
  const x = (t: number) => PAD.left + (t / maxT) * (W - PAD.left - PAD.right);
  const y = (r: number) => PAD.top + (1 - r / maxY) * (H - PAD.top - PAD.bottom);
  // A step line: the rate holds until the next point changes it.
  const path = points
    .map((p, i) => (i === 0 ? `M${x(p.t_offset_s)},${y(p.error_rate)}` : `H${x(p.t_offset_s)}V${y(p.error_rate)}`))
    .join("");
  const end = `H${x(maxT)}`;
  const stroke = VERDICT[result.verdict]?.stroke ?? "var(--chart-stone-line)";

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="mt-2 w-full max-w-xl" role="img" aria-label="Simulated error rate after the fix">
      <line x1={PAD.left} x2={W - PAD.right} y1={y(0)} y2={y(0)} stroke="var(--chart-axis)" />
      <line x1={PAD.left} x2={W - PAD.right} y1={y(maxY)} y2={y(maxY)} stroke="var(--chart-stone-fill)" />
      <text x={PAD.left - 6} y={y(maxY) + 4} textAnchor="end" className="fill-stone-500 text-[10px]">
        {percent(maxY)}
      </text>
      <text x={PAD.left - 6} y={y(0) + 4} textAnchor="end" className="fill-stone-500 text-[10px]">
        0%
      </text>
      <text x={PAD.left} y={H - 8} className="fill-stone-500 text-[10px]">
        0 s
      </text>
      <text x={W - PAD.right} y={H - 8} textAnchor="end" className="fill-stone-500 text-[10px]">
        {Math.round(maxT)} s after the fix
      </text>
      <path d={path + end} fill="none" stroke={stroke} strokeWidth={2} />
      {points.map((p, i) => (
        <circle key={i} cx={x(p.t_offset_s)} cy={y(p.error_rate)} r={3} fill={stroke}>
          <title>{`${Math.round(p.t_offset_s)} s: ${percent(p.error_rate)}${p.note ? `. ${p.note}` : ""}`}</title>
        </circle>
      ))}
    </svg>
  );
}

export function WhatIf({ incidentId, actionId }: { incidentId: string; actionId: string }) {
  const source = useSource();
  const { busy, error, send } = useCommand();
  const [result, setResult] = useState<SimResult | null>(null);
  const mock = source === "mock";

  const run = () =>
    send(async () => {
      const r = await api<SimResult>(`/incidents/${encodeURIComponent(incidentId)}/whatif`, {
        method: "POST",
        body: { action_id: actionId },
      });
      setResult(r);
    }, "");

  const v = result ? VERDICT[result.verdict] : null;
  return (
    <div className="mt-4 rounded-lg border border-sky-200 bg-sky-50/50 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm font-semibold text-sky-950">What if we run it?</p>
        <span className="text-xs text-stone-600">A dry run on the simulated cluster. Nothing is applied.</span>
        <button
          type="button"
          disabled={mock || busy}
          onClick={run}
          className="ml-auto rounded-md border border-sky-300 bg-white px-3 py-1 text-sm font-medium text-sky-900 hover:bg-sky-100 disabled:opacity-50"
        >
          {busy ? "Running…" : result ? "Run the dry run again" : "Dry run"}
        </button>
      </div>
      {mock && <p className="mt-1 text-xs text-chai-700">The dry run needs live data. Switch to Live in the top bar.</p>}
      {error != null && (
        <div className="mt-2">
          <ErrorBox error={error} />
        </div>
      )}
      {result && v && (
        <div className="mt-3">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={v.tone}>{v.text}</Badge>
            <span className="tabular text-sm text-stone-700">
              Error rate at the end: <span className="font-semibold">{percent(result.final_error_rate)}</span>
            </span>
            {result.reverted_by && <Badge tone="amber">Reverted by {result.reverted_by}</Badge>}
            <HonestyChip label="simulated" />
          </div>
          <p className="mt-1 text-sm text-stone-700">{sentence(result.explanation)}</p>
          <Chart result={result} />
        </div>
      )}
    </div>
  );
}

// Question 3: how bad is it? The victim versus culprit map (signature move 2), the routes hit,
// and internal versus user-visible errors (R3). The map is drawn from blast_radius.topology only.

import { NumberLink } from "../../components/SourceRows";
import { Badge, Card, type Tone } from "../../components/ui";
import { count, percent } from "../../format";
import type { BlastRadius, ServiceRole } from "../../types";

const ROLE: Record<ServiceRole, { label: string; tone: Tone; fill: string; stroke: string; text: string }> = {
  victim: { label: "victim: shows the errors", tone: "amber", fill: "var(--chart-amber-fill)", stroke: "var(--chart-amber)", text: "var(--chart-amber-ink)" },
  constrained: { label: "the broken limit is here", tone: "red", fill: "var(--chart-red-fill)", stroke: "var(--chart-red)", text: "var(--chart-red-ink)" },
  affected: { label: "affected", tone: "sky", fill: "var(--chart-sky-fill)", stroke: "var(--chart-sky)", text: "var(--chart-sky-ink)" },
  unaffected: { label: "unaffected", tone: "leaf", fill: "var(--chart-leaf-fill)", stroke: "var(--chart-leaf-line)", text: "var(--chart-leaf-ink)" },
  off_path: { label: "off the user path", tone: "stone", fill: "var(--chart-stone-fill)", stroke: "var(--chart-stone)", text: "var(--chart-stone-ink)" },
};

const NODE_W = 150;
const NODE_H = 54;

/** Places nodes in columns by their longest distance from a node with no callers. */
function layout(topology: BlastRadius["topology"]) {
  const depth = new Map(topology.nodes.map((n) => [n.id, 0]));
  for (let pass = 0; pass < topology.nodes.length; pass++) {
    for (const e of topology.edges) {
      const d = (depth.get(e.source) ?? 0) + 1;
      if (depth.has(e.target) && d > (depth.get(e.target) ?? 0)) depth.set(e.target, d);
    }
  }
  const columns: string[][] = [];
  for (const n of topology.nodes) {
    const d = depth.get(n.id) ?? 0;
    (columns[d] ??= []).push(n.id);
  }
  const cols = columns.filter(Boolean);
  const rows = Math.max(1, ...cols.map((c) => c.length));
  const gapX = 90;
  const gapY = 28;
  const width = cols.length * NODE_W + (cols.length - 1) * gapX + 20;
  const top = 44; // room for the pinned-object labels above the nodes
  const height = rows * NODE_H + (rows - 1) * gapY + top + 16;
  const pos = new Map<string, { x: number; y: number }>();
  cols.forEach((col, ci) => {
    const colHeight = col.length * NODE_H + (col.length - 1) * gapY;
    const y0 = top + (height - top - 16 - colHeight) / 2;
    col.forEach((id, ri) => pos.set(id, { x: 10 + ci * (NODE_W + gapX), y: y0 + ri * (NODE_H + gapY) }));
  });
  return { pos, width, height };
}

function TopologyMap({ blast }: { blast: BlastRadius }) {
  const { nodes, edges } = blast.topology;
  if (nodes.length === 0) return <p className="text-sm text-stone-500">No call graph for this incident.</p>;
  const { pos, width, height } = layout(blast.topology);
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="w-full" role="img" aria-label="Victim versus culprit map">
      <defs>
        <marker id="arrow-ok" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
          <path d="M0 0L10 5L0 10z" fill="var(--chart-leaf-line)" />
        </marker>
        <marker id="arrow-failing" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
          <path d="M0 0L10 5L0 10z" fill="var(--chart-red)" />
        </marker>
      </defs>
      {edges.map((e) => {
        const a = pos.get(e.source);
        const b = pos.get(e.target);
        if (!a || !b) return null;
        const x1 = a.x + NODE_W;
        const y1 = a.y + NODE_H / 2;
        const x2 = b.x - 2;
        const y2 = b.y + NODE_H / 2;
        const failing = e.state === "failing";
        return (
          <g key={`${e.source}>${e.target}`}>
            <line
              x1={x1}
              y1={y1}
              x2={x2}
              y2={y2}
              stroke={failing ? "var(--chart-red)" : "var(--chart-leaf-line)"}
              strokeWidth={failing ? 2.5 : 1.5}
              strokeDasharray={failing ? "6 4" : undefined}
              markerEnd={`url(#arrow-${failing ? "failing" : "ok"})`}
            />
          </g>
        );
      })}
      {nodes.map((n) => {
        const p = pos.get(n.id);
        if (!p) return null;
        const r = ROLE[n.role] ?? ROLE.affected;
        return (
          <g key={n.id}>
            <rect
              x={p.x}
              y={p.y}
              width={NODE_W}
              height={NODE_H}
              rx={8}
              fill={r.fill}
              stroke={r.stroke}
              strokeWidth={n.role === "constrained" || n.role === "victim" ? 2 : 1}
              strokeDasharray={n.role === "off_path" ? "4 3" : undefined}
            />
            <text x={p.x + NODE_W / 2} y={p.y + 23} textAnchor="middle" fontSize={13} fontWeight={600} fill={r.text}>
              {n.id}
            </text>
            <text x={p.x + NODE_W / 2} y={p.y + 40} textAnchor="middle" fontSize={10} fill={r.text}>
              {r.label}
            </text>
          </g>
        );
      })}
      {edges.map((e) => {
        const a = pos.get(e.source);
        const b = pos.get(e.target);
        if (!e.pinned_object || !a || !b) return null;
        const midX = (a.x + NODE_W + b.x) / 2;
        const y = Math.min(a.y, b.y) - 34;
        const w = e.pinned_object.length * 6.6 + 18;
        return (
          <g key={`pin:${e.source}>${e.target}`}>
            <line x1={midX} y1={y + 20} x2={midX} y2={(a.y + b.y) / 2 + NODE_H / 2} stroke="var(--chart-tag)" strokeWidth={1} />
            <rect x={midX - w / 2} y={y} width={w} height={20} rx={4} fill="var(--chart-tag)" />
            <text x={midX} y={y + 14} textAnchor="middle" fontSize={11} fill="var(--chart-tag-ink)" fontFamily="monospace">
              {e.pinned_object}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

export function BlastCard({ blast }: { blast: BlastRadius | null }) {
  if (!blast) {
    return (
      <Card step="3" title="How bad is it?">
        <p className="text-sm text-stone-600">Not computed yet.</p>
      </Card>
    );
  }
  const onMap = new Set(blast.topology.nodes.map((n) => n.id));
  const others = blast.services.filter((s) => !onMap.has(s.service));
  const amp = blast.amplification;

  return (
    <Card step="3" title="How bad is it?">
      <TopologyMap blast={blast} />
      {others.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {others.map((s) => (
            <Badge key={s.service} tone={ROLE[s.role]?.tone ?? "stone"}>
              {s.service}: {ROLE[s.role]?.label ?? s.role}
            </Badge>
          ))}
        </div>
      )}

      <dl className="tabular mt-4 grid grid-cols-2 gap-4 text-sm">
        <div className="rounded-lg bg-amber-50 px-3 py-2">
          <dt className="text-xs text-amber-800">User-visible (at the edge)</dt>
          <dd className="mt-0.5 font-medium text-amber-950">
            {percent(blast.user_visible.error_rate)} ·{" "}
            <NumberLink
              rows={{ kind: "requests", rule: "counted", outcome: "error", title: "Failed user requests at the edge", expected: blast.user_visible.errors }}
            >
              {count(blast.user_visible.errors)}
            </NumberLink>{" "}
            of{" "}
            <NumberLink rows={{ kind: "requests", rule: "counted", title: "User requests at the edge", expected: blast.user_visible.requests }}>
              {count(blast.user_visible.requests)}
            </NumberLink>{" "}
            requests
          </dd>
        </div>
        <div className="rounded-lg bg-stone-100 px-3 py-2">
          <dt className="text-xs text-stone-600">Internal (every attempt)</dt>
          {blast.internal.attempts === 0 && blast.internal.error_rate == null ? (
            <dd className="mt-0.5 text-xs text-stone-600">
              Not measured. This run has 1-minute counters, not single attempts, so retries cannot be counted apart.
            </dd>
          ) : (
          <dd className="mt-0.5 font-medium text-stone-900">
            {percent(blast.internal.error_rate)} ·{" "}
            <NumberLink
              rows={{ kind: "requests", outcome: "error", title: "Failed attempts, retries included", expected: blast.internal.failed_attempts }}
            >
              {count(blast.internal.failed_attempts)}
            </NumberLink>{" "}
            of{" "}
            <NumberLink rows={{ kind: "requests", title: "Every attempt, retries included", expected: blast.internal.attempts }}>
              {count(blast.internal.attempts)}
            </NumberLink>{" "}
            attempts
          </dd>
          )}
        </div>
      </dl>

      {amp && (
        <div className="mt-3 rounded-lg border border-stone-200 px-3 py-2 text-sm">
          <p className="font-medium text-stone-800">Retry amplification</p>
          <p className="tabular mt-1 text-stone-700">
            Original reading: internal / user-visible = {amp.part1_factor ?? "n/a"}. Corrected:{" "}
            {amp.attempts_per_failed_request ?? "n/a"} attempts per failed request, load ×{amp.load_amplification ?? "n/a"}.
          </p>
          {Object.keys(amp.counters).length > 0 && (
            <p className="tabular mt-1 font-mono text-xs text-stone-600">
              {Object.entries(amp.counters)
                .map(([k, v]) => `${k} = ${count(v)}`)
                .join("   ")}
            </p>
          )}
        </div>
      )}

      {blast.routes.length > 0 && (
        <table className="tabular mt-4 w-full text-sm">
          <thead>
            <tr className="border-b border-stone-200 text-left text-xs text-stone-500">
              <th className="py-1.5 pr-3 font-medium">Route</th>
              <th className="py-1.5 pr-3 text-right font-medium">Requests</th>
              <th className="py-1.5 pr-3 text-right font-medium">Errors</th>
              <th className="py-1.5 text-right font-medium">Error rate</th>
            </tr>
          </thead>
          <tbody>
            {blast.routes.map((r) => (
              <tr key={r.route} className="border-b border-stone-100">
                <td className="py-1.5 pr-3 font-mono text-xs">{r.route}</td>
                <td className="py-1.5 pr-3 text-right">{count(r.requests)}</td>
                <td className="py-1.5 pr-3 text-right">{count(r.errors)}</td>
                <td className="py-1.5 text-right">{percent(r.error_rate)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {blast.pods.length > 0 && (
        <p className="mt-3 text-sm text-stone-700">
          Pods: <span className="font-mono text-xs">{blast.pods.join(", ")}</span>
        </p>
      )}
      {blast.merchants.length > 0 && (
        <p className="mt-1 text-sm text-stone-700">
          Merchants: <span className="font-mono text-xs">{blast.merchants.join(", ")}</span>
        </p>
      )}
    </Card>
  );
}

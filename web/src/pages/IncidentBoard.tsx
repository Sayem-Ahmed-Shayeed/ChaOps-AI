// The incident board (PLAN.md section 3.2): every incident with severity, status, service and budget.

import { Link } from "react-router-dom";
import { Empty, ErrorBox, Loading, MockBanner, SeverityBadge, StatusPill } from "../components/ui";
import { loadIncidents, useAsync, useSource } from "../data";
import { bstDateTime, burnX, percent } from "../format";

export function IncidentBoard() {
  const source = useSource();
  const { data, error, loading, reload } = useAsync(
    () => loadIncidents(source),
    source,
    source === "live" ? 5000 : undefined,
  );

  return (
    <div className="space-y-4">
      {source === "mock" && <MockBanner />}
      <div className="flex items-end justify-between">
        <div>
          <h1 className="font-display text-3xl text-leaf-950">Incidents</h1>
          <p className="text-sm text-stone-600">Sardar investigates. The Malik approves and closes.</p>
        </div>
        <Link to="/scenarios" className="rounded-lg bg-leaf-700 px-3 py-2 text-sm font-medium text-white hover:bg-leaf-800">
          Run a scenario
        </Link>
      </div>

      {loading && !data && <Loading what="incidents" />}
      {error != null && !data && <ErrorBox error={error} onRetry={reload} />}
      {data && data.length === 0 && (
        <Empty title="No incidents yet">
          Load a scenario from the <Link to="/scenarios" className="text-leaf-700 underline">scenario runner</Link>.
        </Empty>
      )}
      {data && data.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-stone-200 bg-white shadow-sm">
          <table className="tabular w-full text-sm">
            <thead>
              <tr className="border-b border-stone-200 text-left text-xs text-stone-500">
                <th className="px-4 py-2 font-medium">Severity</th>
                <th className="px-4 py-2 font-medium">Incident</th>
                <th className="px-4 py-2 font-medium">Status</th>
                <th className="px-4 py-2 text-right font-medium">User errors</th>
                <th className="px-4 py-2 text-right font-medium">Burn</th>
                <th className="px-4 py-2 text-right font-medium">Budget left</th>
                <th className="px-4 py-2 font-medium">Opened</th>
              </tr>
            </thead>
            <tbody>
              {data.map((inc) => (
                <tr key={inc.id} className="border-b border-stone-100 last:border-0 hover:bg-leaf-50/50">
                  <td className="px-4 py-3">
                    <SeverityBadge level={inc.severity.level} reason={inc.severity.reason} />
                  </td>
                  <td className="px-4 py-3">
                    <Link to={`/incidents/${encodeURIComponent(inc.id)}`} className="font-medium text-leaf-900 hover:underline">
                      {inc.summary}
                    </Link>
                    <p className="text-xs text-stone-500">
                      <span className="font-mono">{inc.id}</span> · {inc.service} · {inc.reading} reading
                    </p>
                  </td>
                  <td className="px-4 py-3">
                    <StatusPill status={inc.status} />
                  </td>
                  <td className="px-4 py-3 text-right">{percent(inc.indicator?.user_visible.error_rate)}</td>
                  <td className="px-4 py-3 text-right">{burnX(inc.burn?.single_window.burn)}</td>
                  <td className="px-4 py-3 text-right">
                    {inc.burn?.budget ? percent(inc.burn.budget.remaining_fraction, 2) : "n/a"}
                  </td>
                  <td className="px-4 py-3 text-xs text-stone-600">{bstDateTime(inc.opened_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

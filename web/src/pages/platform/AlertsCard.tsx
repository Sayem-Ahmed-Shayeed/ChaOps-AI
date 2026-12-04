// The platform's own alerts (signature move 7): which ones fire now, and what each one watches.

import { Badge } from "../../components/ui";
import { bstTime } from "../../format";
import { type Result } from "../../platformHealth";
import type { AlertsResponse } from "../../types";
import { Failed } from "./parts";

const ALERT_NAME: Record<string, string> = {
  page_threshold_crossed: "Page threshold",
  worker_stalled: "Worker stalled",
  our_action_reverted: "Our action reverted",
};

export function AlertsCard({ result }: { result: Result<AlertsResponse> }) {
  const firing = result.ok ? result.value.alerts.filter((a) => a.firing).length : 0;
  return (
    <section className="rounded-[var(--radius-card)] border border-line bg-white">
      <header className="flex flex-wrap items-center justify-between gap-2 px-6 pt-5 pb-3">
        <h2 className="text-[17px] font-medium tracking-[-0.01em] text-stone-900">Alerts on the platform itself</h2>
        <span className="flex items-center gap-2 text-xs text-stone-500">
          <a href="/api/metrics" target="_blank" rel="noreferrer" className="text-leaf-800 underline">
            All of it in the Prometheus format
          </a>
          {result.ok && <Badge tone={firing ? "red" : "leaf"}>{firing ? `${firing} firing` : "None firing"}</Badge>}
        </span>
      </header>
      <div className="px-5 py-4 text-sm text-stone-700">
        {!result.ok && <Failed what="/alerts" error={result.error} />}
        {result.ok && (
          <>
            <ul className="space-y-2">
              {result.value.alerts.map((a) => (
                <li key={a.name} className="flex flex-wrap items-start gap-3">
                  <span className="w-16 shrink-0">
                    <Badge tone={a.firing ? "red" : "leaf"}>{a.firing ? "Firing" : "OK"}</Badge>
                  </span>
                  <span className="min-w-0 flex-1 break-words">
                    <span className="font-medium text-stone-800">{a.title}</span>
                    <span className="block text-xs text-stone-600">
                      {a.detail}
                      {a.since && ` · since ${bstTime(a.since, true)}`}
                    </span>
                  </span>
                </li>
              ))}
            </ul>
            <p className="mt-4 text-xs font-medium text-stone-600">Firing and clearing, newest first</p>
            {result.value.history.length === 0 ? (
              <p className="text-xs text-stone-500">Nothing has fired yet.</p>
            ) : (
              <ol className="tabular mt-1 space-y-0.5 text-xs text-stone-600">
                {result.value.history.slice(0, 10).map((h, i) => (
                  <li key={`${h.alert}-${h.at}-${i}`} className="break-words">
                    {bstTime(h.at, true)} · {ALERT_NAME[h.alert] ?? h.alert}{" "}
                    <span className={h.state === "firing" ? "font-medium text-red-700" : "text-leaf-800"}>{h.state}</span>
                    : {h.detail}
                  </li>
                ))}
              </ol>
            )}
            <p className="mt-3 text-xs text-stone-500">
              The worker checks these every 6 s, and this page checks them on every refresh. A stopped worker cannot
              report itself, so the API notices its old heartbeat: that is the dead-man's switch.
            </p>
          </>
        )}
      </div>
    </section>
  );
}

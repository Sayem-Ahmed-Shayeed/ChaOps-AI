// The incident's history events (GET /history/{id}), oldest first.

import { ErrorBox, Loading } from "../../components/ui";
import { bstTime, words } from "../../format";
import type { HistoryEvent } from "../../types";

function dotClass(type: string): string {
  if (/refused|escalated|rejected|failed|injection|timed_out/.test(type)) return "bg-red-500";
  if (/requested|severity|held/.test(type)) return "bg-amber-500";
  if (/attributed|verified|resolved|granted|executed|confirmed/.test(type)) return "bg-leaf-500";
  if (type === "agent_step") return "bg-chai-400";
  return "bg-stone-400";
}

export function Timeline({
  events,
  error,
  loading,
  onRetry,
}: {
  events: HistoryEvent[] | undefined;
  error: unknown;
  loading: boolean;
  onRetry: () => void;
}) {
  return (
    <section className="rounded-xl border border-stone-200 bg-white shadow-sm">
      <header className="border-b border-stone-100 px-5 py-3">
        <h2 className="font-display text-lg text-leaf-900">Timeline</h2>
      </header>
      <div className="px-5 py-4">
        {loading && !events && <Loading what="history" />}
        {error != null && !events && <ErrorBox error={error} onRetry={onRetry} />}
        {events && events.length === 0 && <p className="text-sm text-stone-500">No events yet.</p>}
        {events && events.length > 0 && (
          <ol className="relative space-y-4 border-l border-stone-200 pl-5">
            {[...events]
              .sort((x, y) => x.seq - y.seq)
              .map((e) => (
                <li key={e.seq} className="relative">
                  <span className={`absolute top-1.5 -left-[25px] size-2.5 rounded-full ring-2 ring-white ${dotClass(e.event_type)}`} />
                  <p className="flex flex-wrap items-baseline gap-x-2 text-sm">
                    <span className="font-medium text-stone-900">{words(e.event_type)}</span>
                    <span className="tabular text-xs text-stone-500">{bstTime(e.at, true)}</span>
                  </p>
                  {e.note && <p className="mt-0.5 text-sm text-stone-700">{e.note}</p>}
                  <p className="mt-0.5 text-xs text-stone-500">
                    {e.actor} ({words(e.role).toLowerCase()})
                  </p>
                </li>
              ))}
          </ol>
        )}
      </div>
    </section>
  );
}

// The incident's history events (GET /history/{id}), oldest first, with the time in a mono column.

import { ErrorBox, Loading } from "../../components/ui";
import { bstTime, words } from "../../format";
import type { HistoryEvent } from "../../types";

function dotClass(type: string): string {
  if (/refused|escalated|rejected|failed|injection|timed_out/.test(type)) return "bg-red-500";
  if (/requested|severity|held/.test(type)) return "bg-amber-500";
  if (/attributed|verified|resolved|granted|executed|confirmed/.test(type)) return "bg-leaf-600";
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
  const sorted = events ? [...events].sort((x, y) => x.seq - y.seq) : [];
  return (
    <section className="rounded-[var(--radius-card)] border border-line bg-white">
      <header className="flex items-baseline justify-between px-6 pt-5">
        <h2 className="text-[17px] font-medium tracking-[-0.01em]">What happened</h2>
        <span className="label-mono">Oldest first</span>
      </header>
      <div className="px-6 pt-4 pb-6">
        {loading && !events && <Loading what="history" />}
        {error != null && !events && <ErrorBox error={error} onRetry={onRetry} />}
        {events && events.length === 0 && <p className="text-sm text-stone-500">No events yet.</p>}
        {sorted.length > 0 && (
          <ol className="relative">
            {sorted.map((e, k) => (
              <li key={e.seq} className="relative grid grid-cols-[68px_14px_minmax(0,1fr)] gap-x-2 pb-5 last:pb-0">
                <span className="tabular pt-0.5 font-mono text-[12px] text-stone-500">
                  {bstTime(e.at, true).replace(" BST", "")}
                </span>
                <span className="relative flex justify-center">
                  {k < sorted.length - 1 && <span className="absolute top-3 -bottom-5 w-px bg-stone-200" aria-hidden />}
                  <span className={`relative mt-1.5 size-2 rounded-full ring-4 ring-white ${dotClass(e.event_type)}`} />
                </span>
                <div className="min-w-0">
                  <p className="text-[14.5px] leading-snug font-medium text-stone-900">{words(e.event_type)}</p>
                  {e.note && (
                    <p className="mt-1 rounded-xl bg-stone-50 px-3 py-2 text-[13.5px] leading-relaxed break-words text-stone-700">
                      {e.note}
                    </p>
                  )}
                  <p className="mt-1 text-[12.5px] text-stone-500">
                    {e.actor} · {words(e.role).toLowerCase()}
                  </p>
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}

// Every number is clickable and opens its source rows (PLAN.md section 3, cheap extras).
// A page provides the run, a NumberLink opens GET /observations for its filter, and the panel lists the rows.
// Row values come from fixtures, so they are shown as plain text only.

import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { loadObservations, useAsync, useSource } from "../data";
import { bstTime, count } from "../format";
import type { ObservationQuery } from "../types";
import { ErrorBox, Loading } from "./ui";

const PAGE = 50;

export interface RowsRequest extends ObservationQuery {
  /** What the clicked number means, in words. */
  title: string;
  /** The number that was clicked, to compare with the rows the API finds. */
  expected?: number | null;
  /** Shown above the rows, when they are not one row per counted item. */
  note?: string;
}

const OpenRowsContext = createContext<((req: RowsRequest) => void) | null>(null);

const COUNTERS_NOTE =
  "This run has 1-minute counters, not one row per request. These are the counter series behind the number, so the row count is not the number.";

/**
 * Gives every NumberLink inside it the run to read rows from, and shows the rows panel.
 * `countersOnly`: the run has 1-minute counters and no request rows (the 72-hour files), so a request
 * number opens the counter series it was summed from, and the row count is not compared with it.
 */
export function SourceRowsProvider({
  runId,
  countersOnly = false,
  children,
}: {
  runId: string;
  countersOnly?: boolean;
  children: ReactNode;
}) {
  const [req, setReq] = useState<RowsRequest | null>(null);
  const close = useCallback(() => setReq(null), []);
  const open = useCallback(
    (r: RowsRequest) =>
      setReq(
        countersOnly && r.kind === "requests"
          ? { kind: "counters", title: `${r.title}: the counters it is summed from`, note: COUNTERS_NOTE }
          : r,
      ),
    [countersOnly],
  );
  return (
    <OpenRowsContext.Provider value={open}>
      {children}
      {req && <RowsDrawer runId={runId} req={req} onClose={close} />}
    </OpenRowsContext.Provider>
  );
}

/** A number that opens the rows behind it. Outside a SourceRowsProvider it is plain text. */
export function NumberLink({ rows, children, className = "" }: { rows: RowsRequest; children: ReactNode; className?: string }) {
  const open = useContext(OpenRowsContext);
  if (!open) return <span className={className}>{children}</span>;
  return (
    <button
      type="button"
      onClick={() => open(rows)}
      title={`Open the rows: ${rows.title}`}
      className={`cursor-pointer underline decoration-stone-300 decoration-dotted underline-offset-4 hover:text-leaf-700 hover:decoration-leaf-600 ${className}`}
    >
      {children}
    </button>
  );
}

function queryText(runId: string, q: ObservationQuery): string {
  const params = new URLSearchParams({ run_id: runId, kind: q.kind });
  if (q.rule) params.set("rule", q.rule);
  if (q.outcome) params.set("outcome", q.outcome);
  return `GET /api/observations?${params}`;
}

function cell(key: string, value: unknown): string {
  if (value === null || value === undefined) return "–";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if ((key === "ts" || key === "at" || key.endsWith("_at")) && typeof value === "string") return bstTime(value, true);
  if (typeof value === "number") return Number.isInteger(value) ? count(value) : String(value);
  if (typeof value === "string") return value;
  // A 72-hour counter has 4,320 points: show its size, last value and gaps, not every point.
  if (Array.isArray(value) && value.length > 12 && value.every((v) => v === null || typeof v === "number")) {
    const points = value as (number | null)[];
    const gaps = points.filter((v) => v === null).length;
    const last = [...points].reverse().find((v) => v !== null);
    return `${count(points.length)} points, last ${last == null ? "–" : count(Math.round(last))}${gaps ? `, ${count(gaps)} gaps` : ""}`;
  }
  return JSON.stringify(value);
}

function RowsDrawer({ runId, req, onClose }: { runId: string; req: RowsRequest; onClose: () => void }) {
  const source = useSource();
  const [offset, setOffset] = useState(0);
  const query: ObservationQuery = { kind: req.kind, rule: req.rule, outcome: req.outcome };
  const key = `${source}|${queryText(runId, query)}|${offset}`;
  const { data, error, loading, reload } = useAsync(() => loadObservations(source, runId, query, PAGE, offset), key);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const items = data?.items ?? [];
  const columns = [...new Set(items.flatMap((row) => Object.keys(row)))];
  const total = data?.total ?? null;
  const hasNext = total === null ? items.length === PAGE : offset + items.length < total;
  const mismatch = total !== null && req.expected != null && total !== req.expected;

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/40" onClick={onClose}>
      <aside
        className="flex h-full w-full max-w-4xl flex-col bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
        aria-label={`Source rows: ${req.title}`}
      >
        <header className="flex items-start justify-between gap-4 border-b border-stone-200 px-5 py-3">
          <div className="min-w-0">
            <p className="text-xs text-stone-500">Source rows in {runId}</p>
            <p className="text-[17px] font-medium tracking-[-0.01em] text-stone-900">{req.title}</p>
            <p className="mt-1 truncate font-mono text-xs text-stone-500" title={queryText(runId, query)}>
              {queryText(runId, query)}
            </p>
          </div>
          <button type="button" onClick={onClose} className="rounded px-2 py-1 text-sm text-stone-600 hover:bg-stone-100">
            Close
          </button>
        </header>

        {source === "mock" && (
          <p className="border-b border-amber-200 bg-amber-50 px-5 py-2 text-xs text-amber-900">
            Mock rows, made up in this browser from the mock incident's counts so the totals match. Live mode reads the
            real rows from the API.
          </p>
        )}

        <div className="flex-1 overflow-auto px-5 py-4">
          {req.note && <p className="mb-3 rounded-lg bg-sky-50 px-3 py-2 text-xs text-sky-900">{req.note}</p>}
          {loading && !data && <Loading what="the rows" />}
          {error != null && !data && <ErrorBox error={error} onRetry={reload} />}
          {data && (
            <>
              <p className="tabular text-sm text-stone-700">
                {total === null
                  ? `${count(items.length)} rows on this page`
                  : `${count(total)} rows match`}
                {req.expected != null && <span className="text-stone-500">. The number you clicked: {count(req.expected)}</span>}
              </p>
              {mismatch && (
                <p className="mt-2 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-900">
                  The rows and the number differ. One of them is wrong, so this needs a look.
                </p>
              )}
              {items.length === 0 ? (
                <p className="mt-4 text-sm text-stone-500">No rows match this filter.</p>
              ) : (
                <div className="mt-3 overflow-x-auto rounded-lg border border-stone-200">
                  <table className="tabular w-full text-xs">
                    <thead className="bg-stone-50">
                      <tr className="text-left text-stone-500">
                        {columns.map((c) => (
                          <th key={c} className="px-2 py-1.5 font-medium whitespace-nowrap">
                            {c}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {items.map((row, i) => (
                        <tr key={String(row.id ?? i)} className="border-t border-stone-100">
                          {columns.map((c) => (
                            <td
                              key={c}
                              className={`px-2 py-1 whitespace-nowrap ${c === "id" ? "font-mono" : ""} ${
                                row[c] === "error" ? "text-red-700" : "text-stone-800"
                              }`}
                            >
                              {cell(c, row[c])}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </div>

        {data && items.length > 0 && (
          <footer className="flex items-center justify-between gap-3 border-t border-stone-200 px-5 py-2 text-sm">
            <span className="tabular text-stone-600">
              Rows {count(offset + 1)} to {count(offset + items.length)}
              {total !== null && ` of ${count(total)}`}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setOffset(Math.max(0, offset - PAGE))}
                disabled={offset === 0}
                className="rounded-md border border-stone-300 px-2.5 py-1 text-stone-700 hover:bg-stone-50 disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                onClick={() => setOffset(offset + PAGE)}
                disabled={!hasNext}
                className="rounded-md border border-stone-300 px-2.5 py-1 text-stone-700 hover:bg-stone-50 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </footer>
        )}
      </aside>
    </div>
  );
}

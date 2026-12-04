// Side panel that opens one evidence record (GET /evidence/{run_id}/{evidence_id}).
// The record is shown as plain text: text inside data is never rendered as markup or followed.

import { useEffect } from "react";
import { loadEvidence, useAsync, useSource } from "../data";
import { ErrorBox, Loading } from "./ui";

export function EvidenceDrawer({ runId, evidenceId, onClose }: { runId: string; evidenceId: string; onClose: () => void }) {
  const source = useSource();
  const { data, error, loading, reload } = useAsync(
    () => loadEvidence(source, runId, evidenceId),
    `${source}|${runId}|${evidenceId}`,
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-leaf-950/30" onClick={onClose}>
      <aside
        className="flex h-full w-full max-w-lg flex-col bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
        aria-label={`Evidence ${evidenceId}`}
      >
        <header className="flex items-center justify-between border-b border-stone-200 px-5 py-3">
          <div>
            <p className="text-xs text-stone-500">Evidence in {runId}</p>
            <p className="font-mono text-lg text-leaf-900">{evidenceId}</p>
          </div>
          <button type="button" onClick={onClose} className="rounded px-2 py-1 text-sm text-stone-600 hover:bg-stone-100">
            Close
          </button>
        </header>
        <div className="flex-1 overflow-auto px-5 py-4">
          {loading && <Loading what="the record" />}
          {!loading && error != null && <ErrorBox error={error} onRetry={reload} />}
          {!loading && error == null && data !== undefined && (
            <pre className="tabular rounded-lg bg-stone-50 p-4 font-mono text-xs leading-relaxed whitespace-pre-wrap text-stone-800">
              {JSON.stringify(data, null, 2)}
            </pre>
          )}
        </div>
      </aside>
    </div>
  );
}

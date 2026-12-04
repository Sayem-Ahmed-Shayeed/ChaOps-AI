// "Sardar explains": the incident in a few sentences, in English or Bangla (signature move 1).
// From GET /incidents/{id}/narrative, built from the checked incident data, never by the model.

import { Link } from "react-router-dom";
import { api } from "../../api";
import { ShimmerText } from "../../components/motion/shimmer-text";
import { ErrorBox } from "../../components/ui";
import { useAsync, useSource } from "../../data";
import { useLanguage, WORDS } from "../../language";

export function ExplainCard({ incidentId, version }: { incidentId: string; version: string }) {
  const source = useSource();
  const { lang } = useLanguage();
  const w = WORDS[lang];
  const text = useAsync(
    () =>
      source === "live"
        ? api<{ text: string }>(`/incidents/${incidentId}/narrative?lang=${lang}`)
        : Promise.resolve(null),
    `${source}|${incidentId}|${lang}|${version}`,
  );

  return (
    <section className="rounded-[var(--radius-card)] border border-leaf-200 bg-leaf-50/60 px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-[17px] font-medium tracking-[-0.01em] text-stone-900" lang={lang}>
          {w.explains}
        </h2>
        {source === "live" && (
          <Link
            to={`/incidents/${incidentId}/report`}
            className="rounded-md border border-leaf-300 bg-white px-3 py-1 text-xs font-medium text-leaf-800 hover:bg-leaf-50"
            lang={lang}
          >
            {w.open_report}
          </Link>
        )}
      </div>
      {source !== "live" ? (
        <p className="mt-2 text-sm text-stone-600" lang={lang}>
          {w.live_only}
        </p>
      ) : text.data ? (
        <p className="mt-2 text-[15px] leading-relaxed break-words text-stone-800" lang={lang}>
          {text.data.text}
        </p>
      ) : text.error != null ? (
        <div className="mt-2">
          <ErrorBox error={text.error} onRetry={text.reload} />
        </div>
      ) : (
        <p className="mt-2 text-sm">
          <ShimmerText text="Sardar is writing…" />
        </p>
      )}
      <p className="mt-2 text-xs text-stone-500" lang={lang}>
        {w.built_from}
      </p>
    </section>
  );
}

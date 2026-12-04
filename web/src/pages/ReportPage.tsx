// The one-click incident report, in English or Bangla, from GET /incidents/{id}/report.
// Download gives the Markdown file. Print uses the browser, which can also save a PDF.

import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { Markdown } from "../components/Markdown";
import { ErrorBox, Loading } from "../components/ui";
import { useAsync, useSource } from "../data";
import { type Lang, useLanguage, WORDS } from "../language";

interface Report {
  lang: Lang;
  filename: string;
  markdown: string;
}

export function ReportPage() {
  const { id = "" } = useParams();
  const source = useSource();
  const { lang, setLang } = useLanguage();
  const w = WORDS[lang];
  const report = useAsync(() => api<Report>(`/incidents/${id}/report?lang=${lang}`), `${id}|${lang}`);

  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <div className="flex flex-wrap items-center gap-2 print:hidden">
        <Link to={`/incidents/${id}`} className="text-sm text-leaf-700 hover:underline" lang={lang}>
          ← {w.back}
        </Link>
        <span className="flex-1" />
        <div className="flex overflow-hidden rounded-md ring-1 ring-leaf-300" role="group" aria-label="Report language">
          {(["en", "bn"] as Lang[]).map((l) => (
            <button
              key={l}
              type="button"
              onClick={() => setLang(l)}
              className={`px-3 py-1 text-xs ${lang === l ? "bg-leaf-700 text-white" : "bg-white text-leaf-800 hover:bg-leaf-50"}`}
            >
              {l === "en" ? "English" : "বাংলা"}
            </button>
          ))}
        </div>
        <a
          href={`/api/incidents/${id}/report?lang=${lang}&download=true`}
          className="rounded-md border border-leaf-300 bg-white px-3 py-1.5 text-xs font-medium text-leaf-800 hover:bg-leaf-50"
          lang={lang}
        >
          {w.download}
        </a>
        <button
          type="button"
          onClick={() => window.print()}
          className="rounded-md bg-leaf-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-leaf-800"
          lang={lang}
        >
          {w.print}
        </button>
      </div>
      {source !== "live" && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900 print:hidden" lang={lang}>
          {w.live_only}
        </p>
      )}
      {report.loading && !report.data && <Loading what={`the report for ${id}`} />}
      {!report.data && report.error != null && <ErrorBox error={report.error} onRetry={report.reload} />}
      {report.data && (
        <article className="rounded-[var(--radius-card)] border border-stone-200 bg-white px-8 py-6 print:border-0 print:px-0 print:shadow-none" lang={report.data.lang}>
          <Markdown text={report.data.markdown} />
        </article>
      )}
    </div>
  );
}

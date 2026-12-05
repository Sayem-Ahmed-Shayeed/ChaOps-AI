// The real change a fix made: the commit in the config repository, its diff, the GitHub commit or pull
// request, and the same change as one kubectl command for a live cluster. From the incident's history.

import { useState } from "react";
import { changedLines, DiffView } from "../../components/DiffView";
import { Badge, Card } from "../../components/ui";
import type { HistoryEvent } from "../../types";

interface GitChange {
  kind: "direct" | "pull_request";
  target: string;
  what?: string;
  kubectl?: string | null;
  repository?: string;
  path?: string;
  commit?: string;
  branch?: string;
  diff?: string;
  error?: string;
}

interface Published {
  repo?: string;
  pull_request?: string;
  commit_url?: string;
  branch_url?: string;
  error?: string;
}

// The fix proposed to the company's own config repository (config/gitops.yaml `remote`), from the worker.
interface CompanyPr {
  status: "opened" | "pushed" | "refused" | "not_published";
  remote: string;
  base: string;
  branch: string;
  pull_request?: string;
  reason?: string;
}

const BUTTON =
  "rounded-md border border-stone-300 bg-white px-3 py-1.5 text-sm font-medium text-stone-800 hover:bg-stone-50 disabled:opacity-50";

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/x-diff" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

/** The file on GitHub as of the fix's commit (the same commit as the local one), or null when not published. */
function fileUrl(published: Published | undefined, change: GitChange): string | null {
  if (!published?.commit_url || !change.commit || !change.path) return null;
  return published.commit_url.replace(/\/commit\/[0-9a-f]+$/, `/blob/${change.commit}/${change.path}`);
}

/** The file and the line numbers the fix changed, old value to new, each linked to its line on GitHub. */
function WhereItChanged({ diff, fileUrl }: { diff: string; fileUrl: string | null }) {
  const lines = changedLines(diff);
  if (!lines.length) return null;
  const files = [...new Set(lines.map((l) => l.file))];
  return (
    <div className="mt-3 rounded-md border border-line bg-stone-50 px-3 py-2.5">
      <p className="label-mono">Where it changed</p>
      {files.map((file) => (
        <div key={file} className="mt-1.5">
          <p className="font-mono text-[12.5px] font-medium text-stone-900">{file}</p>
          <ul className="mt-1 space-y-0.5">
            {lines
              .filter((l) => l.file === file)
              .map((l) => (
                <li key={`${l.line}-${l.field}`} className="flex flex-wrap items-baseline gap-x-2 text-[12.5px]">
                  {fileUrl ? (
                    <a
                      href={`${fileUrl}#L${l.line}`}
                      target="_blank"
                      rel="noreferrer"
                      className="w-16 shrink-0 font-mono text-leaf-800 underline underline-offset-2"
                      title="This line on GitHub, as of the fix"
                    >
                      line {l.line}
                    </a>
                  ) : (
                    <span className="w-16 shrink-0 font-mono text-stone-500">line {l.line}</span>
                  )}
                  <span className="font-mono text-stone-800">{l.field}</span>
                  <span className="font-mono">
                    {l.before !== null && <span className="text-red-700">{l.before}</span>}
                    {l.before !== null && l.after !== null && <span className="text-stone-400"> → </span>}
                    {l.after !== null && <span className="font-medium text-leaf-800">{l.after}</span>}
                    {l.after === null && <span className="text-stone-500"> (removed)</span>}
                  </span>
                </li>
              ))}
          </ul>
        </div>
      ))}
      <p className="mt-1.5 text-[11.5px] text-stone-500">
        These lines hold the broken setting. Line numbers are in the file after the fix
        {fileUrl ? ", and each opens that line on GitHub." : "."}
      </p>
    </div>
  );
}

export function GitChangeCard({ incidentId, events }: { incidentId: string; events: HistoryEvent[] | undefined }) {
  const [copied, setCopied] = useState(false);
  // the history is oldest first, so the last match is the newest
  const executed = events?.filter((e) => e.event_type === "action_executed" && e.data.git_change).at(-1);
  if (!executed) return null;
  const change = executed.data.git_change as GitChange;
  const published = events?.filter((e) => e.data.github && e.data.action_id === executed.data.action_id).at(-1)
    ?.data.github as Published | undefined;
  const company = events?.filter((e) => e.data.company_pr && e.data.action_id === executed.data.action_id).at(-1)
    ?.data.company_pr as CompanyPr | undefined;

  const copy = () => {
    if (!change.kubectl) return;
    void navigator.clipboard
      ?.writeText(change.kubectl)
      .then(() => setCopied(true))
      .catch(() => setCopied(false));
  };

  return (
    <Card
      title="The fix in Git"
      aside={
        change.commit ? (
          <Badge tone="leaf" title="A real commit in the config repository">
            real commit
          </Badge>
        ) : (
          <Badge tone="amber">not in Git</Badge>
        )
      }
    >
      {change.error ? (
        <p className="text-sm text-amber-800">{change.error}.</p>
      ) : (
        <>
          <p className="text-sm text-stone-700">
            {change.kind === "pull_request" ? (
              <>
                Pull request <span className="font-mono">{change.branch}</span>, merged after the approval and CI, as{" "}
              </>
            ) : (
              <>The direct fix was recorded on main as </>
            )}
            <span className="font-mono font-medium">{change.commit?.slice(0, 7)}</span>, changing{" "}
            <span className="font-mono">{change.path}</span>
            {change.what && <>: {change.what}</>}.
          </p>
          <p className="mt-1 text-xs text-stone-500">
            Local repository: <span className="font-mono">gitops/{change.repository}</span>, beside the database
          </p>
          {published?.pull_request || published?.commit_url ? (
            <p className="mt-2 flex flex-wrap gap-3 text-sm">
              {published.pull_request && (
                <a href={published.pull_request} target="_blank" rel="noreferrer" className="text-leaf-800 underline">
                  Pull request on GitHub
                </a>
              )}
              {published.commit_url && (
                <a href={published.commit_url} target="_blank" rel="noreferrer" className="text-leaf-800 underline">
                  Commit on GitHub
                </a>
              )}
              {published.branch_url && (
                <a href={published.branch_url} target="_blank" rel="noreferrer" className="text-leaf-800 underline">
                  The config after the fix
                </a>
              )}
            </p>
          ) : published?.error ? (
            <p className="mt-2 text-sm text-amber-800">
              Not on GitHub: {published.error}. The commit is in the local repository.
            </p>
          ) : null}
          {company && (
            <p className={`mt-2 text-sm ${company.status === "opened" || company.status === "pushed" ? "text-stone-700" : "text-amber-800"}`}>
              {company.status === "opened" && company.pull_request?.startsWith("https://") ? (
                <>
                  <a href={company.pull_request} target="_blank" rel="noreferrer" className="text-leaf-800 underline">
                    Pull request on {company.remote}
                  </a>{" "}
                  into <span className="font-mono">{company.base}</span>, waiting for a person to merge it and for the
                  GitOps controller to sync it.
                </>
              ) : company.status === "opened" || company.status === "pushed" ? (
                <>
                  Branch <span className="font-mono">{company.branch}</span> pushed to{" "}
                  <span className="font-mono">{company.remote}</span>, waiting for a person to merge it.
                </>
              ) : (
                <>
                  Not proposed to <span className="font-mono">{company.remote}</span>: {company.reason}. The local fix
                  stands.
                </>
              )}
            </p>
          )}
          {change.diff && <WhereItChanged diff={change.diff} fileUrl={fileUrl(published, change)} />}
          {change.diff && <DiffView diff={change.diff} />}
        </>
      )}
      {change.kubectl && (
        <div className="mt-3">
          <p className="text-sm font-medium text-stone-800">The same change on a live cluster</p>
          <p className="text-xs text-stone-500">
            The cluster in this demo is simulated. On a real one, run this with your kubectl context (add -n for the
            namespace).
          </p>
          <pre className="mt-1 overflow-x-auto rounded-lg bg-pine px-3 py-2 font-mono text-xs text-snow">
            {change.kubectl}
          </pre>
        </div>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        {change.kubectl && (
          <button type="button" onClick={copy} className={BUTTON}>
            {copied ? "Copied" : "Copy the command"}
          </button>
        )}
        {change.diff && (
          <button type="button" onClick={() => download(`${incidentId}-fix.patch`, change.diff ?? "")} className={BUTTON}>
            Download the patch
          </button>
        )}
      </div>
    </Card>
  );
}

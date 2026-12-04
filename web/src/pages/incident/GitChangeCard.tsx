// The real change a fix made: the commit in the config repository, its diff, the GitHub commit or pull
// request, and the same change as one kubectl command for a live cluster. From the incident's history.

import { useState } from "react";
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

const BUTTON = "rounded-md border border-stone-300 bg-white px-3 py-1.5 text-sm text-stone-800 hover:bg-stone-50";

function lineTone(line: string): string {
  if (line.startsWith("+++") || line.startsWith("---")) return "text-stone-500";
  if (line.startsWith("+")) return "bg-leaf-100 text-leaf-900";
  if (line.startsWith("-")) return "bg-red-50 text-red-800";
  if (line.startsWith("@@")) return "text-sky-700";
  return "text-stone-700";
}

function DiffView({ diff }: { diff: string }) {
  const lines = diff.split("\n").filter((l) => !l.startsWith("index ") && !l.startsWith("diff --git"));
  return (
    <pre className="mt-2 max-h-80 overflow-auto rounded-md border border-stone-200 bg-stone-50 py-2 text-xs leading-5">
      {lines.map((line, i) => (
        <div key={i} className={`px-3 font-mono whitespace-pre ${lineTone(line)}`}>
          {line || " "}
        </div>
      ))}
    </pre>
  );
}

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/x-diff" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

export function GitChangeCard({ incidentId, events }: { incidentId: string; events: HistoryEvent[] | undefined }) {
  const [copied, setCopied] = useState(false);
  // the history is oldest first, so the last match is the newest
  const executed = events?.filter((e) => e.event_type === "action_executed" && e.data.git_change).at(-1);
  if (!executed) return null;
  const change = executed.data.git_change as GitChange;
  const published = events?.filter((e) => e.data.github && e.data.action_id === executed.data.action_id).at(-1)
    ?.data.github as Published | undefined;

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
          <pre className="mt-1 overflow-x-auto rounded-md bg-leaf-950 px-3 py-2 font-mono text-xs text-leaf-100">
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

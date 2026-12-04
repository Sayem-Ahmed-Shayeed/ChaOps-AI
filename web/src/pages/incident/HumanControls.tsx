// The human can always step in (PLAN.md 10.3, statement section 7): reopen a resolved incident, take over
// from Sardar while it plans, waits or runs a fix, and hand an escalated incident back for a new plan.
// POST /incidents/{id}/reopen {reason}, /takeover {note}, /resume {note}. Each returns the updated incident.

import { useState } from "react";
import { api, getIdentity } from "../../api";
import { ErrorBox } from "../../components/ui";
import { OPERATOR_ROLES, useCommand } from "../../components/useCommand";
import { useSource } from "../../data";
import { words } from "../../format";
import type { IncidentStatus } from "../../types";

interface Control {
  path: "reopen" | "takeover" | "resume";
  field: "reason" | "note";
  title: string;
  button: string;
  explains: string;
  placeholder: string;
  tone: "leaf" | "chai";
}

const REOPEN: Control = {
  path: "reopen",
  field: "reason",
  title: "Did it come back?",
  button: "Reopen",
  explains: "Reopening sends the incident back to Needs review, so a human confirms the cause again. The first closure is kept.",
  placeholder: "Why reopen: what you see now",
  tone: "chai",
};
const TAKEOVER: Control = {
  path: "takeover",
  field: "note",
  title: "Take over from Sardar?",
  button: "Take over",
  explains: "",
  placeholder: "What you will do instead",
  tone: "chai",
};
const RESUME: Control = {
  path: "resume",
  field: "note",
  title: "Hand it back to Sardar?",
  button: "Resume",
  explains: "Sardar makes a new plan, with new keys. An approval of the old plan does not count, and nothing runs by itself.",
  placeholder: "What changed, so Sardar can plan again",
  tone: "leaf",
};

export function controlFor(status: IncidentStatus): Control | null {
  if (status === "RESOLVED") return REOPEN;
  if (status === "AWAITING_APPROVAL")
    return { ...TAKEOVER, explains: "The incident goes to Needs review, and the waiting fix is not run." };
  if (status === "PLANNING" || status === "EXECUTING")
    return {
      ...TAKEOVER,
      explains: "The incident is escalated to you, and a fix that is queued but not yet run is cancelled.",
    };
  if (status === "ESCALATED") return RESUME;
  return null;
}

export function HumanControls({
  incidentId,
  status,
  onChanged,
  bare = false,
}: {
  incidentId: string;
  status: IncidentStatus;
  onChanged: () => void;
  /** Inside the "Your move" panel: no box and no heading of its own. */
  bare?: boolean;
}) {
  const source = useSource();
  const role = getIdentity().role;
  const [text, setText] = useState("");
  const { busy, error, done, send, setError } = useCommand();
  const control = controlFor(status);
  if (!control || source === "mock") return null;

  const submit = () => {
    if (!text.trim()) {
      setError(new Error(`Write a ${control.field} first. It is recorded with your name and role.`));
      return;
    }
    void send(async () => {
      await api(`/incidents/${encodeURIComponent(incidentId)}/${control.path}`, {
        method: "POST",
        body: { [control.field]: text },
      });
      setText("");
      onChanged();
    }, `${control.button}: recorded.`);
  };

  const box = control.tone === "leaf" ? "border-leaf-200 bg-leaf-50/60" : "border-chai-200 bg-chai-50/60";
  const btn =
    control.tone === "leaf" ? "bg-leaf-700 hover:bg-leaf-800" : "bg-chai-600 hover:bg-chai-700";
  return (
    <section className={bare ? "" : `rounded-[var(--radius-card)] border px-5 py-4 ${box}`} aria-label="Human controls">
      {!bare && <p className="text-sm font-semibold text-stone-900">{control.title}</p>}
      <p className="mt-0.5 text-xs text-stone-600">{control.explains}</p>
      {!OPERATOR_ROLES.includes(role) && (
        <p className="mt-1 text-xs text-stone-600">
          Your role ({words(role).toLowerCase()}) cannot do this. The API will refuse it. Switch to SRE on call or
          platform engineer.
        </p>
      )}
      <div className={`mt-2 flex flex-col gap-2 ${bare ? "items-start" : "sm:flex-row sm:items-start"}`}>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={control.placeholder}
          aria-label={control.placeholder}
          rows={bare ? 2 : 1}
          disabled={busy}
          className="w-full min-w-0 flex-1 rounded-md border border-stone-300 bg-white px-3 py-2 text-sm disabled:bg-stone-100"
        />
        <button
          type="button"
          disabled={busy}
          onClick={submit}
          className={`rounded-md px-3 py-2 text-sm font-medium text-white disabled:opacity-50 ${btn}`}
        >
          {busy ? "Sending…" : control.button}
        </button>
      </div>
      {done && <p className="mt-2 text-sm text-leaf-800">{done}</p>}
      {error != null && (
        <div className="mt-2">
          <ErrorBox error={error} />
        </div>
      )}
    </section>
  );
}

// Question 5: did it work? The recovery check after the fix (R6), then the human close.
// POST /incidents/{id}/closure is refused until a verification records a recovery.

import { useState } from "react";
import { api, getIdentity } from "../../api";
import { Badge, Card, DecisionAtTop, ErrorBox, HonestyChip, Stat } from "../../components/ui";
import { OPERATOR_ROLES, useCommand } from "../../components/useCommand";
import { useSource } from "../../data";
import { bstDateTime, bstTime, burnX, percent, sentence, words } from "../../format";
import type { Closure, IncidentStatus, Verification } from "../../types";

export function Check({ ok, yes, no }: { ok: boolean; yes: string; no: string }) {
  return (
    <li className={`flex items-start gap-2 text-sm ${ok ? "text-leaf-900" : "text-red-800"}`}>
      <span aria-hidden="true" className="font-semibold">
        {ok ? "✓" : "✗"}
      </span>
      {ok ? yes : no}
    </li>
  );
}

export function ClosePanel({
  incidentId,
  onChanged,
  bare = false,
}: {
  incidentId: string;
  onChanged: () => void;
  /** Inside the "Your move" panel: no box and no heading of its own. */
  bare?: boolean;
}) {
  const source = useSource();
  const role = getIdentity().role;
  const [note, setNote] = useState("");
  const { busy, error, done, send, setError } = useCommand();
  const mock = source === "mock";

  const close = () => {
    if (!note.trim()) {
      setError(new Error("Write a recovery note first. It is stored with the closure."));
      return;
    }
    void send(async () => {
      await api(`/incidents/${encodeURIComponent(incidentId)}/closure`, { method: "POST", body: { recovery_note: note } });
      onChanged();
    }, "Closed.");
  };

  return (
    <div className={bare ? "" : "mt-4 rounded-lg border border-leaf-200 bg-leaf-50/60 p-4"}>
      {!bare && <p className="text-sm font-semibold text-leaf-900">Close the incident?</p>}
      {!bare && <p className="mt-0.5 text-xs text-stone-600">A human closes it. The note and the error budget used are recorded.</p>}
      {mock && <p className="mt-1 text-xs text-chai-700">Closing needs live data. Switch to Live in the top bar.</p>}
      {!mock && !OPERATOR_ROLES.includes(role) && (
        <p className="mt-1 text-xs text-stone-600">
          Your role ({words(role).toLowerCase()}) cannot close. The API will refuse it. Switch to SRE on call or platform
          engineer.
        </p>
      )}
      <textarea
        value={note}
        onChange={(e) => setNote(e.target.value)}
        placeholder="Recovery note: what was done and what is left"
        aria-label="Recovery note"
        rows={2}
        disabled={mock || busy}
        className="mt-2 w-full rounded-md border border-stone-300 bg-white px-3 py-2 text-sm disabled:bg-stone-100"
      />
      <button
        type="button"
        disabled={mock || busy}
        onClick={close}
        className="mt-2 rounded-md bg-leaf-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-leaf-800 disabled:opacity-50"
      >
        Close incident
      </button>
      {done && <p className="mt-2 text-sm text-leaf-800">{done}</p>}
      {error != null && (
        <div className="mt-2">
          <ErrorBox error={error} />
        </div>
      )}
    </div>
  );
}

function ClosureBox({ closure, earlier = false }: { closure: Closure; earlier?: boolean }) {
  return (
    <div className="mt-4 rounded-lg bg-stone-50 px-4 py-3 text-sm">
      {earlier && <p className="text-xs font-semibold tracking-wide text-chai-700 uppercase">Closed earlier, then reopened</p>}
      <p className="font-semibold text-stone-900">
        Closed by {closure.closed_by} ({words(closure.role).toLowerCase()}){closure.at && `, ${bstDateTime(closure.at)}`}
      </p>
      <p className="mt-1 text-stone-700">{sentence(closure.recovery_note)}</p>
      {closure.budget_consumed_fraction != null && (
        <p className="tabular mt-1 text-xs text-stone-500">
          Error budget used by this incident: {percent(closure.budget_consumed_fraction)}
        </p>
      )}
    </div>
  );
}

export function VerifyCard({
  incidentId,
  status,
  running,
  verification,
  closure,
  onChanged,
}: {
  incidentId: string;
  status: IncidentStatus;
  /** A fix of this plan is queued or running. EXECUTING alone also covers "approved, not run yet". */
  running: boolean;
  verification: Verification | null;
  closure: Closure | null;
  onChanged: () => void;
}) {
  // After a reopen the first closure is kept and the verification starts again (Tomal, PLAN.md 10.3).
  const current = closure != null && status === "RESOLVED";
  if (!verification) {
    const text =
      status === "EXECUTING" && running
        ? "The fix is running. The check starts when it finishes."
        : status === "EXECUTING"
          ? "Approved. Nothing has run yet: press Run this fix once, at the top of the page."
          : "Nothing to check yet. The recovery is measured after a fix runs.";
    return (
      <Card id="verify" step="5" title="Did it work?">
        <p className="text-sm text-stone-600">{text}</p>
        {closure && <ClosureBox closure={closure} earlier={!current} />}
      </Card>
    );
  }

  const v = verification;
  return (
    <Card
      id="verify"
      step="5"
      title="Did it work?"
      aside={
        <>
          <Badge tone={v.recovered ? "leaf" : "red"}>{v.recovered ? "Recovered" : "Not recovered"}</Badge>
          {v.simulated && <HonestyChip label="simulated" />}
        </>
      }
    >
      <ul className="space-y-1">
        <Check ok={v.cause_removed} yes="The cause is removed" no="The cause is still there" />
        <Check
          ok={v.symptom_resolved}
          yes="Users are fine again: the burn is back under the limit"
          no="Users still see errors: the burn is over the limit"
        />
      </ul>
      <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-3">
        <Stat label="Burn after the fix">{burnX(v.burn_after)}</Stat>
        <Stat label="Error rate after the fix">{percent(v.error_rate_after)}</Stat>
        <Stat label="Checked over">{v.window ? `${bstTime(v.window.start)} to ${bstTime(v.window.end)}` : "unknown"}</Stat>
      </dl>
      {v.note && <p className="mt-3 text-sm text-stone-700">{sentence(v.note)}</p>}

      {closure && <ClosureBox closure={closure} earlier={!current} />}
      {current ? null : status === "VERIFYING" && v.recovered ? (
        <DecisionAtTop what="Close the incident" />
      ) : !v.recovered ? (
        <p className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-900">
          Not recovered, so it cannot be closed. The incident goes back to a human.
        </p>
      ) : null}
    </Card>
  );
}

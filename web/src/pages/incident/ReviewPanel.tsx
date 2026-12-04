// The reviewer's decision on the proposed cause: confirm or decline it, with a note (R14 keeps it as a correction).

import { useState } from "react";
import { api, getIdentity } from "../../api";
import { ErrorBox } from "../../components/ui";
import { OPERATOR_ROLES, useCommand } from "../../components/useCommand";
import { useSource } from "../../data";
import { words } from "../../format";
import type { IncidentStatus } from "../../types";

/** A human confirms or declines the proposed cause (POST /incidents/{id}/attribution). */
export function ReviewPanel({
  incidentId,
  status,
  hasCause,
  aiUnavailable,
  onChanged,
  bare = false,
}: {
  incidentId: string;
  status: IncidentStatus;
  hasCause: boolean;
  aiUnavailable: boolean;
  onChanged: () => void;
  /** Inside the "Your move" panel: no box and no heading of its own. */
  bare?: boolean;
}) {
  const source = useSource();
  const role = getIdentity().role;
  const [note, setNote] = useState("");
  const { busy, error, done, send } = useCommand();
  const mock = source === "mock";

  const decide = (decision: "confirm" | "decline") =>
    void send(async () => {
      await api(`/incidents/${encodeURIComponent(incidentId)}/attribution`, { method: "POST", body: { decision, note } });
      onChanged();
    }, decision === "confirm" ? "Cause confirmed. Sardar plans a fix next." : "Cause declined.");

  return (
    <div className={bare ? "" : "mb-4 rounded-lg border border-violet-200 bg-violet-50/70 p-4"}>
      {!bare && (
        <p className="text-sm font-semibold text-violet-950">
          {status === "NEEDS_REVIEW" ? "Needs your review: is this the cause?" : "Confirm the cause?"}
        </p>
      )}
      <p className={bare ? "hidden" : "mt-0.5 text-xs text-stone-600"}>
        {aiUnavailable
          ? "The AI was unavailable, so the rules produced this result. A human checks it before any fix is planned."
          : "A human checks the cause before any fix is planned. The decision is recorded with your name and role."}
      </p>
      {mock && <p className="mt-1 text-xs text-chai-700">Reviewing needs live data. Switch to Live in the top bar.</p>}
      {!mock && !OPERATOR_ROLES.includes(role) && (
        <p className="mt-1 text-xs text-stone-600">
          Your role ({words(role).toLowerCase()}) cannot decide this. The API will refuse it. Switch to SRE on call or
          platform engineer.
        </p>
      )}
      <textarea
        value={note}
        onChange={(e) => setNote(e.target.value)}
        placeholder="Note, recorded with your name, role and time (optional)"
        aria-label="Note on the cause (optional)"
        rows={2}
        disabled={mock || busy}
        className="mt-2 w-full rounded-md border border-stone-300 bg-white px-3 py-2 text-sm disabled:bg-stone-100"
      />
      <div className="mt-2 flex flex-wrap gap-2">
        <button
          type="button"
          disabled={mock || busy || !hasCause}
          title={hasCause ? undefined : "There is no proposed cause to confirm"}
          onClick={() => decide("confirm")}
          className="rounded-md bg-leaf-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-leaf-800 disabled:opacity-50"
        >
          Confirm cause
        </button>
        <button
          type="button"
          disabled={mock || busy}
          onClick={() => decide("decline")}
          className="rounded-md border border-stone-300 bg-white px-3 py-1.5 text-sm font-medium text-stone-800 hover:bg-stone-50 disabled:opacity-50"
        >
          Decline
        </button>
      </div>
      {done && <p className="mt-2 text-sm text-leaf-800">{done}</p>}
      {error != null && (
        <div className="mt-2">
          <ErrorBox error={error} />
        </div>
      )}
    </div>
  );
}

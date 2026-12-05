// The decision on one action: approve, reject or escalate it with a reason, then run it once. The "Your move"
// panel at the top of the incident page shows it.

import { HoldToConfirm } from "../../components/motion/hold-to-confirm";
import { useState } from "react";
import { api, getIdentity } from "../../api";
import { ErrorBox } from "../../components/ui";
import { useSource } from "../../data";
import { words } from "../../format";
import type { Plan, PlanAction } from "../../types";

const APPROVER_ROLES = ["sre", "platform_engineer"];

/** The action waiting for a human approval, else the approved one waiting to be run. */
export function pendingAction(plan: Plan | null): { action: PlanAction; awaiting: boolean } | null {
  for (const action of plan?.actions ?? []) {
    if (action.decision === "held" && (action.state === "held" || action.state === "proposed")) return { action, awaiting: true };
  }
  for (const action of plan?.actions ?? []) {
    if (action.state === "approved" || (action.decision === "ready" && action.state === "proposed")) return { action, awaiting: false };
  }
  return null;
}

export function DecisionPanel({
  incidentId,
  plan,
  action,
  onChanged,
  bare = false,
}: {
  incidentId: string;
  plan: Plan;
  action: PlanAction;
  onChanged: () => void;
  /** Inside the "Your move" panel: no box and no heading of its own. */
  bare?: boolean;
}) {
  const source = useSource();
  const role = getIdentity().role;
  const [rationale, setRationale] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState<string | null>(null);

  const awaiting = action.decision === "held" && (action.state === "held" || action.state === "proposed");
  const canRun = action.state === "approved" || (action.decision === "ready" && action.state === "proposed");
  if (!awaiting && !canRun) return null;

  const mock = source === "mock";
  /** Records the decision. Resolves to false when nothing was recorded, so the hold button does not say "Approved". */
  const submit = async (decision: "approve" | "reject" | "escalate"): Promise<boolean> => {
    if (!rationale.trim()) {
      setError(new Error("Write a reason first. It is recorded with your name and role."));
      return false;
    }
    setBusy(true);
    setError(null);
    try {
      await api(`/incidents/${encodeURIComponent(incidentId)}/approvals`, {
        method: "POST",
        body: { plan_id: plan.id, action_id: action.id, decision, action_hash: action.action_hash, rationale },
      });
      setDone(`${words(decision)} recorded.`);
      onChanged();
      return true;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/incidents/${encodeURIComponent(incidentId)}/actions`, {
        method: "POST",
        body: { plan_id: plan.id, action_id: action.id, idempotency_key: action.idempotency_key },
      });
      setDone("Queued. The worker applies it once.");
      onChanged();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={bare ? "" : "mt-4 rounded-lg border border-leaf-200 bg-leaf-50/60 p-4"}>
      {!bare && (
        <p className="text-sm font-semibold text-leaf-900">
          {awaiting ? "Malik's decision: approve this exact action?" : "Approved. Run the fix?"}
        </p>
      )}
      {mock && <p className="mt-1 text-xs text-chai-700">Decisions need live data. Switch to Live in the top bar.</p>}
      {!mock && awaiting && !APPROVER_ROLES.includes(role) && (
        <p className="mt-1 text-xs text-stone-600">
          Your role ({words(role).toLowerCase()}) cannot approve. The API will refuse it. Switch to SRE on call or
          platform engineer.
        </p>
      )}
      {awaiting && (
        <>
          <textarea
            value={rationale}
            onChange={(e) => setRationale(e.target.value)}
            placeholder="Reason, recorded with your name, role and time"
            aria-label="Reason for the decision"
            rows={2}
            disabled={mock || busy}
            className="mt-2 w-full rounded-md border border-stone-300 bg-white px-3 py-2 text-sm disabled:bg-stone-100"
          />
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <HoldToConfirm
              disabled={mock || busy}
              onConfirm={() => submit("approve")}
              icon={null}
              duration={900}
              confirmedLabel="Approved"
              fillClassName="bg-leaf-900"
              className="border border-leaf-900"
              title="Press and hold to approve this exact action"
            >
              Hold to approve
            </HoldToConfirm>
            <button
              type="button"
              disabled={mock || busy}
              onClick={() => submit("reject")}
              className="rounded-md border border-stone-300 bg-white px-3 py-1.5 text-sm font-medium text-stone-800 hover:bg-stone-50 disabled:opacity-50"
            >
              Reject
            </button>
            <button
              type="button"
              disabled={mock || busy}
              onClick={() => submit("escalate")}
              className="rounded-md border border-red-200 bg-white px-3 py-1.5 text-sm font-medium text-red-800 hover:bg-red-50 disabled:opacity-50"
            >
              Escalate
            </button>
          </div>
          <p className="mt-1 text-[11px] text-stone-500">
            The approval covers hash <span className="font-mono break-all">{action.action_hash}</span>. An edited plan needs a new
            approval.
          </p>
        </>
      )}
      {canRun && (
        <button
          type="button"
          disabled={mock || busy}
          onClick={run}
          className="mt-2 rounded-md bg-chai-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-chai-700 disabled:opacity-50"
        >
          Run this fix once
        </button>
      )}
      {done && <p className="mt-2 text-sm text-leaf-800">{done}</p>}
      {error != null && (
        <div className="mt-2">
          <ErrorBox error={error} />
        </div>
      )}
    </div>
  );
}

// Question 4: what fix is safe? The plan, its place on the recovery ladder, the safety gates strip
// (signature move 3) and the human decision. Nothing runs inside the browser: the API and worker decide.

import { HoldToConfirm } from "../../components/motion/hold-to-confirm";
import { useState } from "react";
import { api, getIdentity } from "../../api";
import { Badge, Card, DecisionAtTop, ErrorBox, HonestyChip, type Tone } from "../../components/ui";
import { useSource } from "../../data";
import { words } from "../../format";
import type { ActionState, GateResult, HonestyLabel, IncidentStatus, LadderLevel, Plan, PlanAction } from "../../types";
import { WhatIf } from "./WhatIf";

const LADDER: LadderLevel[] = [
  "retry_with_backoff",
  "refresh",
  "circuit_break",
  "fall_back",
  "roll_back",
  "quarantine",
  "escalate",
];

const APPROVER_ROLES = ["sre", "platform_engineer"];

// Once an action has run or was stopped, "Ready to run" or "Held" no longer describes it: only its state does.
const FINISHED: ActionState[] = ["executing", "executed", "failed", "refused", "rejected", "compensated"];

const VERDICT_STYLE: Record<GateResult["verdict"], string> = {
  pass: "border-leaf-300 bg-leaf-50 text-leaf-800",
  hold: "border-amber-300 bg-amber-50 text-amber-900",
  refuse: "border-red-300 bg-red-50 text-red-800",
};

const DECISION: Record<PlanAction["decision"], { tone: Tone; text: string }> = {
  ready: { tone: "leaf", text: "Ready to run" },
  held: { tone: "amber", text: "Held for a human" },
  refused: { tone: "red", text: "Refused" },
};

function LadderStrip({ plan }: { plan: Plan }) {
  const chosen = new Set(plan.actions.map((a) => a.ladder_level));
  const setAside = new Map(plan.considered.map((c) => [c.ladder_level, c.reason]));
  return (
    <div>
      <p className="text-xs text-stone-500">Recovery ladder, least to most invasive</p>
      <ol className="mt-1 flex flex-wrap items-center gap-1 text-xs">
        {LADDER.map((level, i) => {
          const cls = chosen.has(level)
            ? "bg-leaf-700 text-white"
            : setAside.has(level)
              ? "bg-stone-200 text-stone-500 line-through"
              : "bg-stone-100 text-stone-400";
          return (
            <li key={level} className="flex items-center gap-1">
              <span className={`rounded px-2 py-0.5 ${cls}`} title={setAside.get(level)}>
                {words(level)}
              </span>
              {i < LADDER.length - 1 && <span className="text-stone-300">›</span>}
            </li>
          );
        })}
      </ol>
      {plan.considered.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-xs text-stone-600">
          {plan.considered.map((c, i) => (
            <li key={`${c.ladder_level}-${i}`}>
              <span className="font-medium">{words(c.ladder_level)}</span> set aside: {c.reason}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Every gate in order. The first one that did not pass is ringed. */
export function GatesStrip({ action }: { action: PlanAction }) {
  const stopped = action.gates.find((g) => g.gate === action.stopped_at);
  return (
    <div>
      <ol className="grid grid-cols-3 gap-1.5 sm:grid-cols-5 xl:grid-cols-9">
        {action.gates.map((g, i) => (
          <li
            key={g.gate}
            title={g.reason}
            className={`rounded-md border px-1 py-1.5 text-center ${VERDICT_STYLE[g.verdict]} ${
              g.gate === action.stopped_at ? "ring-2 ring-offset-1 ring-chai-500" : ""
            }`}
          >
            <span className="block text-[10px] text-stone-500">{i}</span>
            <span className="block text-[11px] leading-tight font-medium">{g.gate}</span>
            <span className="mt-0.5 block text-[10px] font-semibold tracking-wide uppercase">{g.verdict}</span>
          </li>
        ))}
      </ol>
      {stopped && (
        <p className="mt-2 text-sm text-stone-800">
          Stopped at <span className="font-mono text-xs break-all">{stopped.gate}</span>: {stopped.reason}
        </p>
      )}
      <details className="mt-1 text-xs text-stone-600">
        <summary className="cursor-pointer select-none">Every gate's reason</summary>
        <ul className="mt-1 space-y-0.5">
          {action.gates.map((g) => (
            <li key={g.gate}>
              <span className="font-mono">{g.gate}</span> ({g.verdict}): {g.reason}
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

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

function ActionBlock({
  incidentId,
  plan,
  action,
  onChanged,
}: {
  incidentId: string;
  plan: Plan;
  action: PlanAction;
  onChanged: () => void;
}) {
  const decision = DECISION[action.decision];
  const finished = FINISHED.includes(action.state);
  return (
    <div className="mt-4 rounded-lg border border-stone-200 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="leaf">{words(action.ladder_level)}</Badge>
        <span className="font-mono text-sm text-stone-900">{action.target}</span>
        <span className="ml-auto flex items-center gap-2">
          {!finished && <Badge tone={decision.tone}>{decision.text}</Badge>}
          <Badge tone={action.state === "executed" ? "leaf" : action.state === "failed" ? "red" : "stone"}>
            {words(action.state)}
          </Badge>
        </span>
      </div>
      <p className="mt-1 text-xs text-stone-500">
        <span className="font-mono">{action.action}</span>
        {action.params.revert_of && <> · undoes {action.params.revert_of}</>} · {action.id}
      </p>
      {action.params.set.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-sm">
          {action.params.set.map((s) => (
            <li key={s.field}>
              set <span className="font-mono text-xs break-all">{s.field}</span> to{" "}
              <span className="font-semibold">{s.to_value}</span>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3 flex flex-wrap gap-2 text-xs">
        <Badge tone={action.idempotency_class === "idempotent" ? "leaf" : "amber"}>{words(action.idempotency_class)}</Badge>
        <Badge tone={action.reversibility.reversible ? "leaf" : "red"} title={action.reversibility.how}>
          {action.reversibility.reversible ? "Reversible" : "Not reversible"}
        </Badge>
        <Badge tone="sky" title="Blast radius of this action">
          {action.blast_radius}
        </Badge>
      </div>
      {action.reversibility.how && <p className="mt-1 text-xs text-stone-500">Undo: {action.reversibility.how}</p>}

      <h3 className="mt-4 mb-2 text-sm font-semibold text-stone-800">Safety gates</h3>
      <GatesStrip action={action} />
      {!finished && <WhatIf incidentId={incidentId} actionId={action.id} />}
      {pendingAction(plan)?.action.id === action.id && (
        <DecisionAtTop what={pendingAction(plan)?.awaiting ? "Approve, reject or escalate this action" : "Run this fix"} />
      )}
      <SendAgain incidentId={incidentId} plan={plan} action={action} onChanged={onChanged} />
    </div>
  );
}

// States in which this action's idempotency key has already been used.
const SENT: ActionState[] = ["queued", "executing", "executed", "failed", "compensated"];

/** R5 on screen: send the exact same request again, with the same key. The server answers from its record. */
function SendAgain({
  incidentId,
  plan,
  action,
  onChanged,
}: {
  incidentId: string;
  plan: Plan;
  action: PlanAction;
  onChanged: () => void;
}) {
  const source = useSource();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [answer, setAnswer] = useState<{ state: string; replayed?: boolean } | null>(null);
  if (!SENT.includes(action.state) || source === "mock") return null;

  const again = async () => {
    setBusy(true);
    setError(null);
    try {
      setAnswer(
        await api<{ state: string; replayed?: boolean }>(`/incidents/${encodeURIComponent(incidentId)}/actions`, {
          method: "POST",
          body: { plan_id: plan.id, action_id: action.id, idempotency_key: action.idempotency_key },
        }),
      );
      onChanged();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mt-4 rounded-lg border border-stone-200 bg-stone-50 p-4">
      <p className="text-sm font-semibold text-stone-800">Sent twice by mistake?</p>
      <p className="mt-1 text-xs text-stone-600">
        Sends this exact request again, with the same key{" "}
        <span className="font-mono break-all">{action.idempotency_key}</span>. The fix must not run a second time.
      </p>
      <button
        type="button"
        disabled={busy}
        onClick={again}
        className="mt-2 rounded-md border border-stone-300 bg-white px-3 py-1.5 text-sm font-medium text-stone-800 hover:bg-stone-100 disabled:opacity-50"
      >
        {busy ? "Sending…" : "Send the same request again"}
      </button>
      {answer && (
        <p className="mt-2 text-sm text-leaf-800">
          {answer.replayed
            ? `Replayed, nothing ran again. The server answered from its record (state: ${words(answer.state)}), and the timeline shows "Action replayed".`
            : `The server answered: ${words(answer.state)}.`}
        </p>
      )}
      {error != null && (
        <div className="mt-2">
          <ErrorBox error={error} />
        </div>
      )}
    </div>
  );
}

export function PlanCard({
  incidentId,
  plan,
  status,
  label,
  onChanged,
}: {
  incidentId: string;
  plan: Plan | null;
  status: IncidentStatus;
  label?: HonestyLabel;
  onChanged: () => void;
}) {
  if (!plan) {
    const why =
      status === "DETECTED" || status === "ATTRIBUTING"
        ? "No plan yet. Planning starts once the cause is named."
        : status === "NEEDS_REVIEW"
          ? "No plan on this incident. It is waiting for a human review."
          : status === "ESCALATED"
            ? "No plan. The incident was escalated to a human."
            : "No plan on this incident.";
    return (
      <Card id="plan" step="4" title="What fix is safe?">
        <p className="text-sm text-stone-600">{why}</p>
      </Card>
    );
  }
  return (
    <Card
      id="plan"
      step="4"
      title="What fix is safe?"
      aside={
        <>
          <Badge>by {plan.created_by === "ai" ? "Sardar (AI)" : plan.created_by}</Badge>
          {plan.edited_from && <Badge tone="violet">edited from {plan.edited_from}</Badge>}
          <HonestyChip label={label} />
        </>
      }
    >
      <LadderStrip plan={plan} />
      {plan.actions.map((a) => (
        <ActionBlock key={a.id} incidentId={incidentId} plan={plan} action={a} onChanged={onChanged} />
      ))}
    </Card>
  );
}

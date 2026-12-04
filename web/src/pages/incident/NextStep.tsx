// "Your move": the one decision this incident is waiting for, at the top of the page, with only what a human
// must know before pressing the button. The cards below keep the full evidence; this panel links down to them.
// The forms are the cards' own (ReviewPanel, DecisionPanel, ClosePanel, HumanControls), so the rules stay in one place.

import { useEffect, useRef, useState, type ReactNode } from "react";
import { Badge } from "../../components/ui";
import { bstDateTime, bstTime, burnX, percent, sentence, words } from "../../format";
import type { HistoryEvent, IncidentDetail, PlanAction } from "../../types";
import { ReviewPanel } from "./ReviewPanel";
import { controlFor, HumanControls } from "./HumanControls";
import { DecisionPanel, pendingAction } from "./DecisionPanel";
import { Check, ClosePanel } from "./VerifyCard";

type Kind = "review" | "reviewed" | "approve" | "run" | "close" | "not_recovered" | "resume" | "reopen" | "running" | "waiting";

const DONE: Partial<Record<Kind, string>> = {
  review: "Your cause decision is recorded.",
  approve: "Your decision on the fix is recorded.",
  run: "The fix is queued. The worker applies it once.",
  close: "The incident is closed.",
  resume: "Handed back to Sardar for a new plan.",
  reopen: "Reopened. The cause needs a new review.",
};

/**
 * The cause decision taken since the last status change, if any. Confirming an ATTRIBUTED incident, or declining,
 * records an event but keeps the status, so without this the panel would ask the same question again.
 */
function reviewSince(history: HistoryEvent[] | null): HistoryEvent | null {
  let last: HistoryEvent | null = null;
  for (const e of history ?? []) {
    if (e.event_type === "status_changed" || e.event_type === "incident_reopened") last = null;
    else if (e.event_type === "attribution_confirmed" || e.event_type === "cause_declined") last = e;
  }
  return last;
}

const roleName = (role: string) => (role === "sre" ? "SRE" : words(role).toLowerCase());

function kindOf(inc: IncidentDetail, review: HistoryEvent | null): Kind {
  const pending = pendingAction(inc.plan);
  const v = inc.verification;
  if ((inc.status === "NEEDS_REVIEW" || inc.status === "ATTRIBUTED") && inc.attribution) return review ? "reviewed" : "review";
  if (pending) return pending.awaiting ? "approve" : "run";
  if (inc.plan?.actions.some((a) => a.state === "queued" || a.state === "executing")) return "running";
  if (inc.status === "RESOLVED") return "reopen";
  if (inc.status === "VERIFYING" && v?.recovered) return "close";
  if (v && !v.recovered) return "not_recovered";
  if (inc.status === "ESCALATED") return "resume";
  return "waiting";
}

const WAITING: Record<string, string> = {
  DETECTED: "Sardar has not started on this incident yet.",
  ATTRIBUTING: "Sardar is reading logs, traces and recent changes to name the cause.",
  PLANNING: "Sardar is planning a fix. You are asked before anything risky runs.",
  EXECUTING: "The fix is being applied. The recovery check starts when it finishes.",
  VERIFYING: "Sardar is checking whether users are fine again.",
  NEEDS_REVIEW: "This needs a human review, but no cause was named. Read the evidence below.",
};

export function NextStep({
  inc,
  history,
  onChanged,
}: {
  inc: IncidentDetail;
  history: HistoryEvent[] | null;
  onChanged: () => void;
}) {
  const review = reviewSince([...(history ?? [])].sort((a, b) => a.seq - b.seq));
  const kind = kindOf(inc, review);

  // When a decision moves the incident on, say what was recorded, so the switch to the next step is not a surprise.
  const prev = useRef(kind);
  const [notice, setNotice] = useState<string | null>(null);
  useEffect(() => {
    if (prev.current !== kind) {
      setNotice(DONE[prev.current] ?? null);
      prev.current = kind;
      const t = setTimeout(() => setNotice(null), 9000);
      return () => clearTimeout(t);
    }
  }, [kind]);

  const yours = kind !== "running" && kind !== "waiting" && kind !== "reviewed" && kind !== "reopen";
  const label = yours ? "Your move" : kind === "reopen" ? "Resolved" : kind === "reviewed" ? "Reviewed" : "Nothing for you yet";
  const takeover = kind !== "resume" && kind !== "reopen" && controlFor(inc.status) != null;

  return (
    <section
      id="your-move"
      aria-labelledby="your-move-title"
      className={`scroll-mt-24 rounded-[var(--radius-card)] border bg-white ${yours ? "border-chai-300 shadow-[0_0_0_4px_var(--color-chai-50)]" : "border-line"}`}
    >
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1 px-5 pt-5 sm:px-6">
        <span
          className={`size-2 shrink-0 rounded-full ${yours ? "bg-chai-500" : kind === "running" || kind === "waiting" ? "animate-pulse bg-leaf-500" : "bg-leaf-500"}`}
          aria-hidden
        />
        <span className="label-mono">{label}</span>
        {notice && (
          <span role="status" className="ml-auto text-[13px] text-leaf-800">
            ✓ {notice}
          </span>
        )}
      </header>

      <Body key={kind} kind={kind} inc={inc} review={review} history={history} onChanged={onChanged} />

      {takeover && (
        <details className="group border-t border-line px-5 py-3 sm:px-6">
          <summary className="cursor-pointer text-[13px] font-medium text-stone-600 select-none hover:text-stone-900">
            Take over from Sardar instead
          </summary>
          <div className="pt-2 pb-1">
            <HumanControls key={inc.status} incidentId={inc.id} status={inc.status} onChanged={onChanged} bare />
          </div>
        </details>
      )}
    </section>
  );
}

/** Left: what to know before deciding. Right: the decision. They stack on a phone. */
function Split({ title, know, decide, more }: { title: string; know: ReactNode; decide: ReactNode; more?: ReactNode }) {
  return (
    <div className="grid grid-cols-1 gap-5 px-5 pt-2 pb-5 sm:px-6 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] lg:gap-8">
      <div className="min-w-0">
        <h2 id="your-move-title" className="text-[22px] leading-tight font-medium tracking-[-0.02em] text-stone-950">
          {title}
        </h2>
        <div className="mt-3 space-y-3 text-[14px] text-stone-700">{know}</div>
        {more && <div className="mt-3">{more}</div>}
      </div>
      <div className="min-w-0 rounded-2xl bg-stone-50 p-4 lg:self-start">{decide}</div>
    </div>
  );
}

function More({ to, children }: { to: string; children: ReactNode }) {
  return (
    <a
      href={`#${to}`}
      onClick={(e) => {
        e.preventDefault();
        document.getElementById(to)?.scrollIntoView({ behavior: "smooth", block: "start" });
      }}
      className="inline-flex items-center gap-1 text-[13px] font-medium text-leaf-700 underline-offset-2 hover:underline"
    >
      {children} <span aria-hidden>↓</span>
    </a>
  );
}

function Body({
  kind,
  inc,
  review,
  history,
  onChanged,
}: {
  kind: Kind;
  inc: IncidentDetail;
  review: HistoryEvent | null;
  history: HistoryEvent[] | null;
  onChanged: () => void;
}) {
  const a = inc.attribution;
  const pending = pendingAction(inc.plan);
  const v = inc.verification;

  switch (kind) {
    case "review": {
      const c = a!.cause;
      return (
        <Split
          title={c ? "Is this the cause?" : "Sardar could not name a cause"}
          know={
            <>
              <div className="flex flex-wrap items-center gap-2">
                {c && (
                  <Badge tone={a!.wording === "caused_by" ? "leaf" : "amber"}>
                    {a!.wording === "caused_by" ? "Caused by" : "Correlated with (not proven)"}
                  </Badge>
                )}
                <Badge>by {a!.produced_by === "ai" ? "Sardar (AI)" : a!.produced_by}</Badge>
                {inc.flags.ai_unavailable && <Badge tone="amber">AI unavailable, rules used</Badge>}
                {a!.injection_flags.length > 0 && <Badge tone="red">instructions found in data, ignored</Badge>}
              </div>
              {c ? (
                <div className="rounded-xl border border-chai-200 bg-chai-50 px-4 py-3">
                  <p className="font-mono text-[13px] break-all text-chai-900">
                    {c.object_kind}/{c.object_name} · {c.field}
                  </p>
                  <p className="tabular mt-1 text-[24px] leading-tight font-medium tracking-[-0.02em] text-chai-900">
                    {c.previous_value ?? "?"} <span className="text-chai-500">→</span> {c.current_value ?? "?"}
                  </p>
                  <p className="mt-1 text-[13px] text-stone-600">
                    Change <span className="font-mono">{c.change_event ?? "unknown"}</span> by {c.author ?? "unknown"} at{" "}
                    {bstTime(c.changed_at)}
                  </p>
                </div>
              ) : (
                <p>The evidence is not enough to name one. Decline it, then work the incident from the evidence below.</p>
              )}
              {a!.narrative && <p className="line-clamp-3 leading-relaxed">{a!.narrative}</p>}
            </>
          }
          more={<More to="cause">Evidence, ranked candidates and what was ruled out</More>}
          decide={
            <>
              <p className="text-[14px] font-medium text-stone-900">
                Confirm and Sardar plans a fix. Decline and it stays with a human.
              </p>
              <ReviewPanel
                incidentId={inc.id}
                status={inc.status}
                hasCause={c != null}
                aiUnavailable={inc.flags.ai_unavailable}
                onChanged={onChanged}
                bare
              />
            </>
          }
        />
      );
    }

    case "approve":
    case "run": {
      const act = pending!.action;
      return (
        <Split
          title={kind === "approve" ? "Approve this fix?" : "Approved. Run the fix?"}
          know={<ActionFacts action={act} />}
          more={<More to="plan">{kind === "approve" ? "Dry run it first, and every gate's reason" : "The full plan"}</More>}
          decide={
            <>
              <p className="text-[14px] font-medium text-stone-900">
                {kind === "approve"
                  ? "Your approval covers this exact action. Nothing runs until someone presses Run."
                  : "It runs once. Sending it again does nothing new."}
              </p>
              <DecisionPanel incidentId={inc.id} plan={inc.plan!} action={act} onChanged={onChanged} bare />
            </>
          }
        />
      );
    }

    case "close":
    case "not_recovered":
      return (
        <Split
          title={kind === "close" ? "It recovered. Close the incident?" : "Not recovered"}
          know={
            <>
              <ul className="space-y-1">
                <Check ok={v!.cause_removed} yes="The cause is removed" no="The cause is still there" />
                <Check
                  ok={v!.symptom_resolved}
                  yes="Users are fine again: the burn is back under the limit"
                  no="Users still see errors: the burn is over the limit"
                />
              </ul>
              <p className="tabular font-mono text-[13px] text-stone-600">
                Burn {burnX(v!.burn_after)} · errors {percent(v!.error_rate_after)}
                {v!.window && ` · checked ${bstTime(v!.window.start)} to ${bstTime(v!.window.end)}`}
                {v!.simulated && " · simulated"}
              </p>
            </>
          }
          more={<More to="verify">The full recovery check</More>}
          decide={
            kind === "close" ? (
              <>
                <p className="text-[14px] font-medium text-stone-900">A human closes it. Your note and the budget used are kept.</p>
                <ClosePanel incidentId={inc.id} onChanged={onChanged} bare />
              </>
            ) : (
              <p className="text-[14px] text-red-900">
                It cannot be closed. Take over below, or wait for Sardar to send it back to a human.
              </p>
            )
          }
        />
      );

    case "resume":
    case "reopen": {
      const control = controlFor(inc.status)!;
      return (
        <Split
          title={control.title}
          know={
            kind === "reopen" && inc.closure ? (
              <>
                <p>
                  Closed by <span className="font-medium text-stone-900">{inc.closure.closed_by}</span> (
                  {roleName(inc.closure.role)}){inc.closure.at && `, ${bstDateTime(inc.closure.at)}`}.
                </p>
                <p className="text-stone-600">{sentence(inc.closure.recovery_note)}</p>
              </>
            ) : (
              <EscalatedWhy history={history} fallback={inc.severity.reason} />
            )
          }
          decide={<HumanControls key={inc.status} incidentId={inc.id} status={inc.status} onChanged={onChanged} bare />}
        />
      );
    }

    case "reviewed": {
      const confirmed = review!.event_type === "attribution_confirmed";
      return (
        <div className="px-5 pt-2 pb-5 sm:px-6">
          <h2 id="your-move-title" className="text-[18px] font-medium tracking-[-0.01em] text-stone-900">
            {confirmed ? "Cause confirmed" : "Cause declined"}
          </h2>
          <p className="mt-1 text-[14px] text-stone-600">
            By {review!.actor} ({roleName(review!.role)}) at {bstTime(review!.at)}.{" "}
            {confirmed
              ? inc.status === "ATTRIBUTED"
                ? `No fix is planned for this incident: ${inc.severity.reason}`
                : "Sardar plans a fix next."
              : "It stays with a human. Read the evidence below and work it outside Sardar."}
          </p>
          <div className="mt-3">
            <More to="cause">The evidence behind the cause</More>
          </div>
        </div>
      );
    }

    default:
      return (
        <div className="px-5 pt-2 pb-5 sm:px-6">
          <h2 id="your-move-title" className="text-[18px] font-medium tracking-[-0.01em] text-stone-900">
            {kind === "running" ? "The fix is running" : "Sardar is on it"}
          </h2>
          <p className="mt-1 text-[14px] text-stone-600">
            {kind === "running" ? WAITING.EXECUTING : (WAITING[inc.status] ?? "Nothing is waiting for a human right now.")} This
            panel shows your next decision as soon as there is one.
          </p>
        </div>
      );
  }
}

/** What the action changes, how far it reaches, whether it can be undone, and what the gates said. */
function ActionFacts({ action }: { action: PlanAction }) {
  const passed = action.gates.filter((g) => g.verdict === "pass").length;
  const stopped = action.gates.find((g) => g.gate === action.stopped_at);
  return (
    <>
      <div className="rounded-xl border border-line px-4 py-3">
        <p className="flex flex-wrap items-center gap-2">
          <Badge tone="leaf">{words(action.ladder_level)}</Badge>
          <span className="font-mono text-[13px] break-all text-stone-900">{action.target}</span>
        </p>
        {action.params.set.length > 0 && (
          <ul className="mt-2 space-y-0.5">
            {action.params.set.map((s) => (
              <li key={s.field}>
                set <span className="font-mono text-[12.5px] break-all">{s.field}</span> to{" "}
                <span className="font-semibold text-stone-900">{s.to_value}</span>
              </li>
            ))}
          </ul>
        )}
        {action.params.revert_of && <p className="mt-1 text-[13px] text-stone-600">Undoes {action.params.revert_of}.</p>}
      </div>
      <div className="flex flex-wrap gap-2">
        <Badge tone={action.reversibility.reversible ? "leaf" : "red"}>
          {action.reversibility.reversible ? "Reversible" : "Not reversible"}
        </Badge>
        <Badge tone="sky">Reaches: {action.blast_radius}</Badge>
        <Badge tone={action.idempotency_class === "idempotent" ? "leaf" : "amber"}>{words(action.idempotency_class)}</Badge>
      </div>
      {action.reversibility.how && <p className="text-[13px] text-stone-600">Undo: {action.reversibility.how}</p>}
      <p className="text-[13px]">
        <span className="tabular font-medium text-stone-900">
          {passed} of {action.gates.length} safety gates pass.
        </span>{" "}
        {stopped && (
          <span className="text-stone-600">
            Held at <span className="font-mono break-all">{stopped.gate}</span>: {stopped.reason}
          </span>
        )}
      </p>
    </>
  );
}

/** Why the incident is with a human: the note of its latest escalation. */
function EscalatedWhy({ history, fallback }: { history: HistoryEvent[] | null; fallback: string }) {
  const e = [...(history ?? [])].sort((a, b) => b.seq - a.seq).find((x) => x.event_type === "incident_escalated");
  if (!e?.note) return <p>{fallback}</p>;
  return (
    <>
      <p className="font-medium text-stone-900">Why it is with you</p>
      <p className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-red-900">{sentence(e.note)}</p>
      <p className="text-[13px] text-stone-500">
        Escalated by {e.actor} at {bstTime(e.at)}. Take it from here, or hand it back once the reason is dealt with.
      </p>
    </>
  );
}

// Question 2: what exactly broke? The attribution with its evidence, ranked candidates and ruled-out list (R2).
// Every text that comes from data (commit messages, logs, excerpts) is rendered as plain text.

import { useState } from "react";
import { api, getIdentity } from "../../api";
import { Badge, Card, DecisionAtTop, ErrorBox, EvidenceChip, HonestyChip } from "../../components/ui";
import { OPERATOR_ROLES, useCommand } from "../../components/useCommand";
import { useSource } from "../../data";
import { bstTime, words } from "../../format";
import type { Attribution, HonestyLabel, IncidentStatus } from "../../types";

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

/** "Ask the author": a drafted question to the person who made the change, kept as a notification (signature move 8). */
function AskAuthor({ incidentId, author }: { incidentId: string; author: string }) {
  const source = useSource();
  const canAsk = OPERATOR_ROLES.includes(getIdentity().role);
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState("");
  const { busy, error, done, send } = useCommand();
  if (source === "mock") return null;
  const ask = () =>
    void send(async () => {
      const sent = await api<{ id: string }>(`/incidents/${encodeURIComponent(incidentId)}/ask-author`, {
        method: "POST",
        body: { message },
      });
      setOpen(false);
      return sent;
    }, `Sent to ${author}. It is in Messages, where their answer will appear.`);
  return (
    <div className="mt-3">
      {!open && !done && (
        <button
          type="button"
          onClick={() => setOpen(true)}
          disabled={!canAsk}
          title={canAsk ? undefined : "Only the SRE on call or a platform engineer can ask"}
          className="rounded-md border border-chai-300 bg-white px-3 py-1.5 text-sm font-medium text-chai-900 hover:bg-chai-50 disabled:opacity-50"
        >
          Ask the author
        </button>
      )}
      {open && (
        <div className="rounded-lg border border-chai-200 bg-white p-3">
          <p className="text-sm text-stone-700">
            Sardar drafts a message to <span className="font-medium">{author}</span> with the change, the error rate and
            the evidence. Add a question if you like.
          </p>
          <textarea
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder="Your question (optional), for example: was this value intended?"
            rows={2}
            disabled={busy}
            className="mt-2 w-full rounded-md border border-stone-300 px-3 py-2 text-sm"
          />
          <div className="mt-2 flex gap-2">
            <button
              type="button"
              onClick={ask}
              disabled={busy}
              className="rounded-md bg-chai-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-chai-700 disabled:opacity-50"
            >
              Send
            </button>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded-md border border-stone-300 px-3 py-1.5 text-sm text-stone-700 hover:bg-stone-50"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
      {done && <p className="text-sm text-leaf-800">{done}</p>}
      {error != null && (
        <div className="mt-2">
          <ErrorBox error={error} />
        </div>
      )}
    </div>
  );
}

function List({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div className="mt-4">
      <h3 className="text-sm font-semibold text-stone-800">{title}</h3>
      <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-stone-700">
        {items.map((t) => (
          <li key={t}>{t}</li>
        ))}
      </ul>
    </div>
  );
}

export function CauseCard({
  incidentId,
  attribution,
  status,
  aiUnavailable,
  label,
  onEvidence,
  onChanged,
}: {
  incidentId: string;
  attribution: Attribution | null;
  status: IncidentStatus;
  aiUnavailable: boolean;
  label?: HonestyLabel;
  onEvidence: (id: string) => void;
  onChanged: () => void;
}) {
  if (!attribution) {
    // Only ATTRIBUTING means Sardar is at work. DETECTED means the analysis has not started.
    const working = status === "ATTRIBUTING";
    return (
      <Card id="cause" step="2" title="What exactly broke?">
        {working ? (
          <p className="flex items-center gap-3 text-sm text-leaf-800">
            <span className="size-2 animate-pulse rounded-full bg-chai-500" />
            Sardar is investigating: reading logs, traces and recent changes.
          </p>
        ) : (
          <p className="text-sm text-stone-600">
            {status === "DETECTED" ? "Not analysed yet. Sardar has not started on this incident." : "No attribution yet."}
          </p>
        )}
      </Card>
    );
  }

  const a = attribution;
  const c = a.cause;
  const proven = a.wording === "caused_by";
  const evidence = [...a.evidence.metrics, ...a.evidence.logs, ...a.evidence.spans, ...a.evidence.revisions];

  return (
    <Card
      id="cause"
      step="2"
      title="What exactly broke?"
      aside={
        <>
          <Badge tone={a.status === "declined" ? "violet" : proven ? "leaf" : "amber"}>
            {a.status === "declined" ? "Declined" : proven ? "Caused by" : "Correlated with (not proven)"}
          </Badge>
          <Badge tone="stone">by {a.produced_by === "ai" ? "Sardar (AI)" : a.produced_by}</Badge>
          {/* When the rules produced the result, agreeing with themselves says nothing. */}
          {a.produced_by !== "rules" && a.rules_agree === true && <Badge tone="leaf">rules agree</Badge>}
          {a.produced_by !== "rules" && a.rules_agree === false && <Badge tone="amber">rules disagree</Badge>}
          <HonestyChip label={label} />
        </>
      }
    >
      {(status === "NEEDS_REVIEW" || status === "ATTRIBUTED") && (
        <DecisionAtTop what="Confirm or decline this cause" tone="violet" />
      )}
      {a.injection_flags.length > 0 && (
        <div className="mb-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-900">
          <p className="font-semibold">Instructions found inside the data. They were treated as data and not followed.</p>
          {a.injection_flags.map((f) => (
            <div key={f.evidence_id + f.excerpt} className="mt-2 flex items-start gap-2">
              <EvidenceChip id={f.evidence_id} onOpen={onEvidence} />
              <code className="font-mono text-xs whitespace-pre-wrap">{f.excerpt}</code>
            </div>
          ))}
        </div>
      )}

      {a.narrative && <p className="text-sm leading-relaxed text-stone-800">{a.narrative}</p>}

      {c ? (
        <div className="mt-4 rounded-lg border border-chai-200 bg-chai-50 p-4">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="font-mono text-sm text-chai-900">
              {c.object_kind}/{c.object_name}
            </p>
            <p className="text-xs text-stone-600">{words(a.failure_mode)}</p>
          </div>
          <p className="mt-1 font-mono text-xs break-all text-stone-700">{c.field}</p>
          <p className="tabular mt-2 font-display text-3xl font-medium tracking-[-0.02em] text-chai-900">
            {c.previous_value ?? "?"} <span className="text-chai-500">→</span> {c.current_value ?? "?"}
          </p>
          <dl className="mt-3 grid grid-cols-1 gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
            <div>
              <dt className="inline text-stone-500">Change: </dt>
              <dd className="inline font-mono">{c.change_event ?? "unknown"}</dd>
            </div>
            <div>
              <dt className="inline text-stone-500">Author: </dt>
              <dd className="inline">
                {c.author ?? "unknown"} <span className="text-xs text-stone-500">({words(c.author_kind).toLowerCase()})</span>
              </dd>
            </div>
            <div>
              <dt className="inline text-stone-500">Changed: </dt>
              <dd className="inline">
                {bstTime(c.changed_at)}
                {c.age_minutes != null && <span className="text-stone-500">, {c.age_minutes} min before now (scenario clock)</span>}
              </dd>
            </div>
            {c.synced_at && (
              <div>
                <dt className="inline text-stone-500">Synced: </dt>
                <dd className="inline">{bstTime(c.synced_at)}</dd>
              </div>
            )}
          </dl>
          {c.message && (
            <p className="mt-2 text-sm text-stone-700">
              Message: <q className="font-mono text-xs">{c.message}</q>
              {c.is_emergency && (
                <span className="ml-2">
                  <Badge tone="red">emergency</Badge>
                </span>
              )}
            </p>
          )}
          {c.author && !["bot", "service_account", "ours"].includes(c.author_kind) && (
            <AskAuthor incidentId={incidentId} author={c.author} />
          )}
          {c.fields.length > 1 && (
            <table className="mt-3 w-full text-sm">
              <tbody>
                {c.fields.map((f) => (
                  <tr key={f.field} className="border-t border-chai-200 align-top">
                    <td className="py-1.5 pr-3 font-mono text-xs break-all">{f.field}</td>
                    <td className="tabular py-1.5 pr-3 whitespace-nowrap">
                      {f.previous_value} → {f.current_value}
                    </td>
                    <td className="py-1.5 pr-3">{f.revision_id && <EvidenceChip id={f.revision_id} onOpen={onEvidence} />}</td>
                    <td className="py-1.5 text-xs text-stone-600">{f.note}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ) : (
        <p className="mt-3 rounded-lg bg-violet-50 px-3 py-2 text-sm text-violet-900">
          Sardar did not name a cause: the evidence is not enough. The incident goes to human review.
        </p>
      )}

      {(a.victim_service || a.constrained_service) && (
        <p className="mt-4 text-sm text-stone-700">
          <span className="font-medium">{a.victim_service ?? "unknown"}</span> is the victim
          {a.constrained_service && (
            <>
              . The limit sits on its calls to <span className="font-medium">{a.constrained_service}</span>
            </>
          )}
          .
        </p>
      )}

      {a.distinguishing_signal && (
        <p className="mt-2 flex flex-wrap items-center gap-2 text-sm text-stone-700">
          <span className="text-stone-500">Deciding signal:</span>
          <span className="font-mono text-xs break-all">{a.distinguishing_signal.name}</span>
          {a.distinguishing_signal.evidence_id && <EvidenceChip id={a.distinguishing_signal.evidence_id} onOpen={onEvidence} />}
          <span className="w-full text-xs text-stone-600">{a.distinguishing_signal.why}</span>
        </p>
      )}

      {a.intent && (
        <p className="mt-3 text-sm text-stone-700">
          <span className="text-stone-500">Intent of the change: </span>
          <span className="font-medium">{words(a.intent.reading)}</span>
          {a.intent.reasons.length > 0 && <span className="text-stone-600">: {a.intent.reasons.join(", ")}.</span>}
        </p>
      )}

      {evidence.length > 0 && (
        <div className="mt-4">
          <h3 className="text-sm font-semibold text-stone-800">Evidence (every ID checked against this run)</h3>
          <div className="mt-1 flex flex-wrap gap-1.5">
            {evidence.map((id) => (
              <EvidenceChip key={id} id={id} onOpen={onEvidence} />
            ))}
          </div>
        </div>
      )}

      {a.candidates.length > 0 && (
        <div className="mt-4">
          <h3 className="text-sm font-semibold text-stone-800">Candidate changes, ranked</h3>
          <p className="text-xs text-stone-500">The score orders candidates. It is not a probability.</p>
          <ol className="mt-1 space-y-1 text-sm">
            {a.candidates.map((cand) => (
              <li key={cand.change_ref} className="flex flex-wrap items-baseline gap-2">
                <span className="font-mono text-xs break-all">{cand.change_ref}</span>
                <Badge tone={cand.mechanism_match ? "leaf" : "stone"}>
                  {cand.mechanism_match ? "mechanism matches" : "mechanism does not match"}
                </Badge>
                <span className="tabular text-xs text-stone-500">score {cand.score.toFixed(2)}</span>
                <span className="w-full text-xs text-stone-600">{cand.reason}</span>
              </li>
            ))}
          </ol>
        </div>
      )}

      <List title="Ruled out" items={a.ruled_out} />
      <List title="Missing evidence" items={a.missing_evidence} />
      <List title="Still unknown" items={a.unknowns} />
      {a.sources_searched.length > 0 && (
        <p className="mt-4 text-xs text-stone-500">Change sources searched: {a.sources_searched.join(", ")}</p>
      )}
    </Card>
  );
}

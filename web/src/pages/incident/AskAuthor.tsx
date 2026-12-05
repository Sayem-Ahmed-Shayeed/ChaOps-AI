// "Ask the author" on the cause card: Sardar drafts the question to the person who made the change (signature move 8).

import { useState } from "react";
import { api, getIdentity } from "../../api";
import { ErrorBox } from "../../components/ui";
import { OPERATOR_ROLES, useCommand } from "../../components/useCommand";
import { useSource } from "../../data";

/** "Ask the author": a drafted question to the person who made the change, kept as a notification (signature move 8). */
export function AskAuthor({ incidentId, author }: { incidentId: string; author: string }) {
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

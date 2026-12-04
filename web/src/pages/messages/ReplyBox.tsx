// Answer one message: the author's answer to a question, or an acknowledgement of anything else.

import { useState } from "react";
import { api, getIdentity } from "../../api";
import { ErrorBox } from "../../components/ui";
import { useCommand } from "../../components/useCommand";
import { words } from "../../format";
import type { Notification } from "../../notifications";

export function ReplyBox({ item, onDone }: { item: Notification; onDone: () => void }) {
  const [text, setText] = useState("");
  const { busy, error, send } = useCommand();
  const asAuthor = item.kind === "ask_author";
  const submit = () =>
    void send(async () => {
      await api(`/notifications/${encodeURIComponent(item.id)}/reply`, { method: "POST", body: { text } });
      onDone();
    }, "Sent.");
  return (
    <div className="mt-4">
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={2}
        disabled={busy}
        aria-label={asAuthor ? "The author's answer" : "Acknowledgement note"}
        placeholder={
          asAuthor
            ? `The author's answer (you are acting as ${words(getIdentity().role).toLowerCase()})`
            : "Acknowledge, with a short note"
        }
        className="w-full rounded-md border border-stone-300 bg-white px-3 py-2 text-sm disabled:bg-stone-100"
      />
      <button
        type="button"
        onClick={submit}
        disabled={busy || !text.trim()}
        className="mt-2 rounded-md bg-leaf-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-leaf-800 disabled:opacity-50"
      >
        {asAuthor ? "Send the answer" : "Acknowledge"}
      </button>
      {error != null && (
        <div className="mt-2">
          <ErrorBox error={error} />
        </div>
      )}
    </div>
  );
}

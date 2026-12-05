// The box at the bottom of a conversation. It answers the question to the author when one waits, or else
// acknowledges the newest message that still waits. Enter sends, Shift+Enter starts a new line.

import { useState } from "react";
import { api, getIdentity } from "../../api";
import { ErrorBox } from "../../components/ui";
import { useCommand } from "../../components/useCommand";
import { words } from "../../format";
import type { Notification } from "../../notifications";

export function Composer({
  target,
  stillWaiting,
  onSent,
}: {
  target: Notification | null;
  stillWaiting: boolean; // a message waits for a decision on the incident page, not for a reply
  onSent: () => void;
}) {
  const [text, setText] = useState("");
  const { busy, error, send } = useCommand();
  if (!target) {
    return (
      <p className="border-t border-line bg-white px-5 py-4 text-sm text-stone-500">
        {stillWaiting
          ? "Acknowledged. The incident still waits for a decision: approve, decline or escalate it on its page."
          : "Nothing here waits for a reply."}
      </p>
    );
  }
  const asAuthor = target.kind === "ask_author";
  const role = words(getIdentity().role).toLowerCase();
  const submit = () => {
    if (busy || !text.trim()) return;
    void send(async () => {
      await api(`/notifications/${encodeURIComponent(target.id)}/reply`, { method: "POST", body: { text } });
      setText("");
      onSent();
    }, "Sent.");
  };
  return (
    <form
      className="border-t border-line bg-white px-5 py-4"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <p className="label-mono !text-[11px]">
        {asAuthor ? "Answering" : "Acknowledging"} as {role}: {target.title}
      </p>
      <div className="mt-2 flex items-end gap-2">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
          rows={1}
          disabled={busy}
          aria-label={asAuthor ? "The author's answer" : "Acknowledgement note"}
          placeholder={asAuthor ? "Write the author's answer…" : "Write a short note…"}
          className="field-sizing-content max-h-40 min-h-11 flex-1 resize-none overflow-y-auto rounded-2xl border border-stone-300 bg-white px-4 py-2.5 text-sm leading-6 disabled:bg-stone-100"
        />
        <button
          type="submit"
          disabled={busy || !text.trim()}
          className="h-11 shrink-0 rounded-full bg-leaf-700 px-5 text-sm font-medium text-white hover:bg-leaf-800 disabled:opacity-50"
        >
          {asAuthor ? "Send answer" : "Send"}
        </button>
      </div>
      {error != null && (
        <div className="mt-2">
          <ErrorBox error={error} />
        </div>
      )}
    </form>
  );
}

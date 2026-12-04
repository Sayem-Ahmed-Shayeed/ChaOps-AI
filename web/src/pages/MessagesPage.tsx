// Messages for a person (signature move 8): what needs a human, "Ask the author" questions and their answers.
// The notifier writes them from the event history (GET /api/notifications). The phone reads the same list.

import { useState } from "react";
import { Link } from "react-router-dom";
import { api, getIdentity } from "../api";
import { Badge, Empty, ErrorBox, Loading, type Tone } from "../components/ui";
import { useCommand } from "../components/useCommand";
import { useAsync, useSource } from "../data";
import { bstTime, words } from "../format";

export interface Notification {
  id: string;
  seq: number;
  incident_id: string;
  kind: "approval" | "escalated" | "review" | "ask_author" | "author_replied";
  title: string;
  body: string;
  data: Record<string, unknown>;
  at: string;
  reply: { text: string; actor: string; role: string; at: string } | null;
}

const KIND: Record<Notification["kind"], { label: string; tone: Tone }> = {
  approval: { label: "Approval needed", tone: "amber" },
  escalated: { label: "Escalated", tone: "red" },
  review: { label: "Review needed", tone: "violet" },
  ask_author: { label: "Question to the author", tone: "chai" },
  author_replied: { label: "The author answered", tone: "leaf" },
};

export function loadNotifications(): Promise<Notification[]> {
  return api<Notification[]>("/notifications?limit=500");
}

/** Still waits for a person: not answered yet, and not itself an answer. */
export function needsAnswer(n: Notification): boolean {
  return !n.reply && n.kind !== "author_replied";
}

function ReplyBox({ item, onDone }: { item: Notification; onDone: () => void }) {
  const [text, setText] = useState("");
  const { busy, error, send } = useCommand();
  const asAuthor = item.kind === "ask_author";
  const submit = () =>
    void send(async () => {
      await api(`/notifications/${encodeURIComponent(item.id)}/reply`, { method: "POST", body: { text } });
      onDone();
    }, "Sent.");
  return (
    <div className="mt-3">
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={2}
        disabled={busy}
        placeholder={
          asAuthor
            ? `The author's answer (you are acting as ${words(getIdentity().role).toLowerCase()})`
            : "Acknowledge, with a short note"
        }
        className="w-full rounded-md border border-stone-300 px-3 py-2 text-sm"
      />
      <button
        type="button"
        onClick={submit}
        disabled={busy || !text.trim()}
        className="mt-1 rounded-md bg-leaf-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-leaf-800 disabled:opacity-50"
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

export function MessagesPage() {
  const source = useSource();
  const list = useAsync(loadNotifications, `notifications-${source}`, source === "live" ? 5000 : undefined);

  if (source === "mock") {
    return <Empty title="Messages need live data">Switch to Live in the top bar.</Empty>;
  }
  const items = [...(list.data ?? [])].reverse();
  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-3xl text-leaf-950">Messages</h1>
        <p className="text-sm text-stone-600">
          What needs a person, newest first. Sardar writes one when an incident waits for approval, needs a review or is
          escalated, and for every "Ask the author" question and its answer. The on-call phone reads the same list.
          Nothing is sent off this machine. Checked every 5 seconds.
        </p>
      </div>
      {list.error != null && !list.data && <ErrorBox error={list.error} onRetry={list.reload} />}
      {list.loading && !list.data && <Loading what="messages" />}
      {list.data && items.length === 0 && (
        <Empty title="No messages yet">Load a scenario: an incident that waits for approval writes the first one.</Empty>
      )}
      <ul className="space-y-3">
        {items.map((n) => (
          <li key={n.id} className="rounded-xl border border-stone-200 bg-white px-5 py-4 shadow-sm">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={KIND[n.kind]?.tone ?? "stone"}>{KIND[n.kind]?.label ?? n.kind}</Badge>
              <span className="font-medium text-stone-900">{n.title}</span>
              <span className="ml-auto text-xs text-stone-500">
                {n.id}, {bstTime(n.at, true)}
              </span>
            </div>
            {typeof n.data.to === "string" && <p className="mt-1 text-xs text-stone-500">To: {n.data.to}</p>}
            <p className="mt-2 text-sm whitespace-pre-wrap text-stone-700">{n.body}</p>
            <p className="mt-2 text-xs">
              <Link to={`/incidents/${encodeURIComponent(n.incident_id)}`} className="text-leaf-800 underline">
                Open {n.incident_id}
              </Link>
            </p>
            {n.reply ? (
              <p className="mt-2 rounded-md bg-leaf-50 px-3 py-2 text-sm text-leaf-900">
                {n.kind === "ask_author" ? "Answer" : "Acknowledged"} by {n.reply.actor} ({words(n.reply.role).toLowerCase()}),{" "}
                {bstTime(n.reply.at, true)}: {n.reply.text}
              </p>
            ) : needsAnswer(n) ? (
              <ReplyBox item={n} onDone={list.reload} />
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

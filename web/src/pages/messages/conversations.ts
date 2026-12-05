// Messages grouped as a chat shows them: one conversation per incident, each a thread in time order.

import { needsAnswer, type Notification } from "../../notifications";

type Reply = NonNullable<Notification["reply"]>;

export type Entry =
  | { from: "sardar"; at: string; item: Notification }
  | { from: "person"; at: string; item: Notification; reply: Reply };

export interface Conversation {
  incidentId: string;
  messages: Notification[]; // oldest first
  entries: Entry[];
  lastAt: string;
  preview: string;
  waiting: number;
}

/** The thread in time order: each message from Sardar, and each person's reply at the time it was sent. */
export function thread(messages: Notification[]): Entry[] {
  const entries: Entry[] = [];
  for (const item of messages) {
    entries.push({ from: "sardar", at: item.at, item });
    if (item.reply) entries.push({ from: "person", at: item.reply.at, item, reply: item.reply });
  }
  return entries.sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
}

/** One conversation per incident, the most recent activity first. */
export function conversations(items: Notification[]): Conversation[] {
  const byIncident = new Map<string, Notification[]>();
  for (const n of [...items].sort((a, b) => a.seq - b.seq)) {
    byIncident.set(n.incident_id, [...(byIncident.get(n.incident_id) ?? []), n]);
  }
  return [...byIncident.entries()]
    .map(([incidentId, messages]) => {
      const entries = thread(messages);
      const last = entries[entries.length - 1];
      return {
        incidentId,
        messages,
        entries,
        lastAt: last.at,
        preview: last.from === "person" ? `${last.reply.actor}: ${last.reply.text}` : last.item.title,
        waiting: messages.filter(needsAnswer).length,
      };
    })
    .sort((a, b) => Date.parse(b.lastAt) - Date.parse(a.lastAt));
}

/** What the box at the bottom answers: a question to the author first, else the newest message still waiting
 * that nobody has replied to. */
export function replyTarget(messages: Notification[]): Notification | null {
  const open = messages.filter((n) => needsAnswer(n) && !n.reply);
  return open.find((n) => n.kind === "ask_author") ?? open[open.length - 1] ?? null;
}

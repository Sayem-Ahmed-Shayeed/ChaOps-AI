// Messages for a person (signature move 8), as GET /api/notifications returns them. The notifier writes
// them from the event history. The web's Messages page, the sidebar count and the phone read the same list.

import { api } from "./api";
import type { Tone } from "./components/ui";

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
  /** Why it no longer needs anyone (its incident moved on), or null while it still does. */
  settled?: string | null;
  /** Still needs a person, as the API decides it. An acknowledgement does not end an approval's wait. */
  waiting?: boolean;
}

export const KIND: Record<Notification["kind"], { label: string; tone: Tone }> = {
  approval: { label: "Approval needed", tone: "amber" },
  escalated: { label: "Escalated", tone: "red" },
  review: { label: "Review needed", tone: "violet" },
  ask_author: { label: "Question to the author", tone: "chai" },
  author_replied: { label: "The author answered", tone: "leaf" },
};

export function loadNotifications(): Promise<Notification[]> {
  return api<Notification[]>("/notifications?limit=500");
}

/** Still waits for a person: the API's `waiting`. Without it, not answered, not settled by its incident moving on,
 * and not itself an answer. */
export function needsAnswer(n: Notification): boolean {
  return n.waiting ?? (!n.reply && !n.settled && n.kind !== "author_replied");
}

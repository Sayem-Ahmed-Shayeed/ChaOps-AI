// "Ask Sardar" (POST /api/incidents/{id}/chat): a read-only answer about one incident, drawn only from its
// checked, stored data, with the evidence IDs it rests on. Claude answers when the AI is on, the rules otherwise.

import { api } from "./api";
import type { Lang } from "./language";

export const MAX_QUESTION = 500;
const MAX_HISTORY = 6;
const MAX_TURN_TEXT = 2000;

export interface ChatTurn {
  role: "user" | "sardar";
  text: string;
}

export interface ChatAnswer {
  answer: string;
  source: "claude" | "rules";
  evidence_ids: string[];
  note: string | null;
}

/** Sends the question with the last six turns of the conversation. */
export function askSardar(incidentId: string, question: string, history: ChatTurn[], lang: Lang): Promise<ChatAnswer> {
  return api<ChatAnswer>(`/incidents/${encodeURIComponent(incidentId)}/chat`, {
    method: "POST",
    body: {
      question,
      history: history.slice(-MAX_HISTORY).map((t) => ({ role: t.role, text: t.text.slice(0, MAX_TURN_TEXT) })),
      lang,
    },
  });
}

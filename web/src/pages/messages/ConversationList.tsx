// The conversations, one per incident: the latest line, its time, and how many messages wait for a person.

import { bstTime } from "../../format";
import type { Conversation } from "./conversations";

export function ConversationList({
  items,
  selected,
  onSelect,
}: {
  items: Conversation[];
  selected: string;
  onSelect: (incidentId: string) => void;
}) {
  return (
    <ul
      aria-label="Conversations"
      className="max-h-[70vh] divide-y divide-line self-start overflow-y-auto rounded-[var(--radius-card)] border border-line bg-white"
    >
      {items.map((c) => {
        const active = c.incidentId === selected;
        return (
          <li key={c.incidentId}>
            <button
              type="button"
              onClick={() => onSelect(c.incidentId)}
              aria-current={active ? "true" : undefined}
              className={`flex w-full items-start gap-3 px-4 py-3 text-left transition-colors ${
                active ? "bg-leaf-50" : "hover:bg-stone-50"
              }`}
            >
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2">
                  <span className="label-mono tabular !text-[12px] !text-stone-900">{c.incidentId}</span>
                  <span className="label-mono tabular ml-auto !text-[11px]">{bstTime(c.lastAt)}</span>
                </span>
                <span
                  className={`mt-0.5 block truncate text-sm ${c.waiting ? "font-medium text-stone-900" : "text-stone-600"}`}
                >
                  {c.preview}
                </span>
              </span>
              {c.waiting > 0 && (
                <span
                  aria-label={`${c.waiting} waiting`}
                  className="mt-1 grid h-5 min-w-5 place-items-center rounded-full bg-amber-500 px-1.5 text-[11px] font-medium text-white"
                >
                  {c.waiting}
                </span>
              )}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

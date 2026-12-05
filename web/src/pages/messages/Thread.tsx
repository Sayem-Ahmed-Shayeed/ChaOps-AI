// One conversation as a chat: Sardar's messages on the left, people's replies on the right, oldest at the top.
// Message text is data: it is shown as plain text.

import { useEffect, useRef } from "react";
import { Badge } from "../../components/ui";
import { bstTime, words } from "../../format";
import { KIND, needsAnswer, type Notification } from "../../notifications";
import type { Entry } from "./conversations";

export function Thread({ entries }: { entries: Entry[] }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current;
    if (el) el.scrollTop = el.scrollHeight; // the newest message is in view
  }, [entries.length]);
  return (
    <div ref={box} aria-live="polite" className="max-h-[60vh] min-h-64 flex-1 space-y-5 overflow-y-auto px-5 py-5">
      {entries.map((e) =>
        e.from === "sardar" ? (
          <SardarBubble key={`s-${e.item.id}`} item={e.item} />
        ) : (
          <PersonBubble key={`p-${e.item.id}`} item={e.item} reply={e.reply} />
        ),
      )}
    </div>
  );
}

function SardarBubble({ item }: { item: Notification }) {
  const kind = KIND[item.kind];
  return (
    <div className="flex max-w-[85%] items-start gap-2.5">
      <span
        aria-hidden
        className="grid size-8 shrink-0 place-items-center rounded-full bg-leaf-700 text-[12px] font-medium text-white"
      >
        S
      </span>
      <div className="min-w-0">
        <div className="rounded-2xl rounded-bl-sm border border-line bg-white px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="label-mono">Sardar</span>
            <Badge tone={kind?.tone ?? "stone"}>{kind?.label ?? item.kind}</Badge>
            {needsAnswer(item) && <Badge tone="amber">Waiting</Badge>}
          </div>
          <p className="mt-1.5 text-[15px] font-medium text-stone-900">{item.title}</p>
          {typeof item.data.to === "string" && <p className="text-xs text-stone-500">To: {item.data.to}</p>}
          <p className="mt-1 text-sm whitespace-pre-wrap break-words text-stone-700">{item.body}</p>
        </div>
        <p className="label-mono tabular mt-1 !text-[11px]">
          {item.id} · {bstTime(item.at, true)}
        </p>
        {item.settled && <p className="mt-0.5 text-xs text-stone-500">✓ {item.settled}</p>}
      </div>
    </div>
  );
}

function PersonBubble({ item, reply }: { item: Notification; reply: NonNullable<Notification["reply"]> }) {
  return (
    <div className="ml-auto flex max-w-[85%] flex-col items-end">
      <div className="rounded-2xl rounded-br-sm bg-leaf-700 px-4 py-3 text-white">
        <p className="text-[11px] font-medium tracking-wide text-leaf-100">
          {reply.actor} · {words(reply.role).toLowerCase()}
        </p>
        <p className="mt-1 text-sm whitespace-pre-wrap break-words">{reply.text}</p>
      </div>
      <p className="label-mono tabular mt-1 !text-[11px]">
        {item.kind === "ask_author" ? "Answer" : "Acknowledged"} · {bstTime(reply.at, true)}
      </p>
    </div>
  );
}

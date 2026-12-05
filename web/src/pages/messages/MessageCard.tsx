// One message: its kind, the incident it is about, the text, and its answer or a box to answer it.

import { Link } from "react-router-dom";
import { Badge } from "../../components/ui";
import { bstTime, words } from "../../format";
import { KIND, needsAnswer, type Notification } from "../../notifications";
import { ReplyBox } from "./ReplyBox";

export function MessageCard({ item, onChanged }: { item: Notification; onChanged: () => void }) {
  const kind = KIND[item.kind];
  return (
    <li className="rounded-[var(--radius-card)] border border-line bg-white px-6 py-5">
      <div className="flex flex-wrap items-center gap-2.5">
        <Badge tone={kind?.tone ?? "stone"}>{kind?.label ?? item.kind}</Badge>
        <span className="text-[16px] font-medium text-stone-900">{item.title}</span>
        <span className="label-mono tabular ml-auto !text-[12px]">
          {item.id} · {bstTime(item.at, true)}
        </span>
      </div>
      {typeof item.data.to === "string" && <p className="mt-1 text-xs text-stone-500">To: {item.data.to}</p>}
      <p className="mt-3 text-sm whitespace-pre-wrap text-stone-700">{item.body}</p>
      <p className="mt-3 text-sm">
        <Link to={`/incidents/${encodeURIComponent(item.incident_id)}`} className="text-leaf-800 underline">
          Open {item.incident_id}
        </Link>
      </p>
      {item.reply && (
        <p className="mt-3 rounded-lg border border-leaf-200 bg-leaf-50/60 px-4 py-3 text-sm text-leaf-900">
          {item.kind === "ask_author" ? "Answer" : "Acknowledged"} by {item.reply.actor} (
          {words(item.reply.role).toLowerCase()}), {bstTime(item.reply.at, true)}: {item.reply.text}
        </p>
      )}
      {item.settled ? (
        <p className="mt-3 rounded-lg border border-line bg-stone-50 px-4 py-3 text-sm text-stone-600">{item.settled}</p>
      ) : !item.reply && needsAnswer(item) ? (
        <ReplyBox item={item} onDone={onChanged} />
      ) : null}
    </li>
  );
}

// Messages for a person (signature move 8) as a chat: one conversation per incident, Sardar's messages on the
// left, people's answers on the right, and a box to answer what still waits.

import { Link, useSearchParams } from "react-router-dom";
import { Empty, ErrorBox, Loading, PageHeader } from "../../components/ui";
import { useAsync, useSource } from "../../data";
import { loadNotifications, needsAnswer } from "../../notifications";
import { Composer } from "./Composer";
import { ConversationList } from "./ConversationList";
import { conversations, replyTarget } from "./conversations";
import { Thread } from "./Thread";

export function MessagesPage() {
  const source = useSource();
  const list = useAsync(loadNotifications, `notifications-${source}`, source === "live" ? 5000 : undefined);
  const [params, setParams] = useSearchParams();

  if (source === "mock") {
    return <Empty title="Messages need live data">Switch to Live in the top bar.</Empty>;
  }
  const items = list.data ?? [];
  const chats = conversations(items);
  const waiting = items.filter(needsAnswer).length;
  const open = chats.find((c) => c.incidentId === params.get("incident")) ?? chats[0];
  const target = open ? replyTarget(open.messages) : null;
  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow={list.data ? `${waiting} waiting for an answer · checked every 5 s` : "On call"}
        title="Messages"
        sub={
          <>
            Sardar writes here when an incident waits for approval, needs a review or is escalated, and for every
            "Ask the author" question and its answer. Answer in the box at the bottom of a conversation. The on-call
            phone reads the same messages. Nothing is sent off this machine.
          </>
        }
      />
      {list.error != null && !list.data && <ErrorBox error={list.error} onRetry={list.reload} />}
      {list.loading && !list.data && <Loading what="messages" />}
      {list.data && chats.length === 0 && (
        <Empty title="No messages yet">Load a scenario: an incident that waits for approval writes the first one.</Empty>
      )}
      {open && (
        <div className="grid gap-4 md:grid-cols-[17rem_minmax(0,1fr)]">
          <ConversationList
            items={chats}
            selected={open.incidentId}
            onSelect={(id) => setParams({ incident: id }, { replace: true })}
          />
          <section
            aria-label={`Conversation about ${open.incidentId}`}
            className="flex flex-col overflow-hidden rounded-[var(--radius-card)] border border-line bg-stone-50/60"
          >
            <header className="flex items-center gap-3 border-b border-line bg-white px-5 py-3">
              <span
                aria-hidden
                className="grid size-9 shrink-0 place-items-center rounded-full bg-leaf-700 text-[13px] font-medium text-white"
              >
                S
              </span>
              <div className="min-w-0">
                <p className="text-[15px] font-medium text-stone-900">Sardar · {open.incidentId}</p>
                <p className="text-xs text-stone-500">
                  {open.waiting ? `${open.waiting} waiting for a person` : "Nothing waiting"}
                </p>
              </div>
              <Link
                to={`/incidents/${encodeURIComponent(open.incidentId)}`}
                className="ml-auto text-sm text-leaf-800 underline"
              >
                Open {open.incidentId}
              </Link>
            </header>
            <Thread entries={open.entries} />
            <Composer
              key={target?.id ?? "none"}
              target={target}
              stillWaiting={open.waiting > 0}
              onSent={list.reload}
            />
          </section>
        </div>
      )}
    </div>
  );
}

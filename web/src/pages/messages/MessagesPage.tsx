// Messages for a person (signature move 8): what needs a human, "Ask the author" questions and their answers.

import { Empty, ErrorBox, Loading, PageHeader } from "../../components/ui";
import { useAsync, useSource } from "../../data";
import { loadNotifications, needsAnswer } from "../../notifications";
import { MessageCard } from "./MessageCard";

export function MessagesPage() {
  const source = useSource();
  const list = useAsync(loadNotifications, `notifications-${source}`, source === "live" ? 5000 : undefined);

  if (source === "mock") {
    return <Empty title="Messages need live data">Switch to Live in the top bar.</Empty>;
  }
  const items = [...(list.data ?? [])].reverse();
  const waiting = items.filter(needsAnswer).length;
  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow={list.data ? `${waiting} waiting for an answer · checked every 5 s` : "On call"}
        title="Messages"
        sub={
          <>
            What needs a person, newest first. Sardar writes one when an incident waits for approval, needs a review or
            is escalated, and for every "Ask the author" question and its answer. The on-call phone reads the same
            list. Nothing is sent off this machine.
          </>
        }
      />
      {list.error != null && !list.data && <ErrorBox error={list.error} onRetry={list.reload} />}
      {list.loading && !list.data && <Loading what="messages" />}
      {list.data && items.length === 0 && (
        <Empty title="No messages yet">Load a scenario: an incident that waits for approval writes the first one.</Empty>
      )}
      <ul className="space-y-4">
        {items.map((n) => (
          <MessageCard key={n.id} item={n} onChanged={list.reload} />
        ))}
      </ul>
    </div>
  );
}

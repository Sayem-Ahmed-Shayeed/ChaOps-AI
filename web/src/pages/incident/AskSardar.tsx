// "Ask Sardar": a read-only chat about this incident. Each answer comes from the incident's checked, stored
// data (Claude when the AI is on, the rules otherwise), with the evidence IDs it rests on. It never acts:
// approving or running a fix stays with the buttons on this page.

import { type ReactNode, useEffect, useRef, useState } from "react";
import { askSardar, MAX_QUESTION, type ChatAnswer, type ChatTurn } from "../../chat";
import { Badge, Card, ErrorBox, EvidenceChip } from "../../components/ui";
import { bstTime } from "../../format";
import { useSource } from "../../data";
import { useLanguage } from "../../language";

const SUGGESTIONS = ["Why did this break?", "Who changed it?", "Is the fix safe?", "What happens if we do nothing?"];

const CHIP =
  "rounded-full border border-leaf-200 bg-white px-3 py-1 text-xs font-medium text-leaf-800 hover:bg-leaf-50 disabled:opacity-50";

interface Exchange {
  question: string;
  askedAt: string;
  answer: ChatAnswer;
  answeredAt: string;
}

function turns(log: Exchange[]): ChatTurn[] {
  return log.flatMap((x) => [
    { role: "user" as const, text: x.question },
    { role: "sardar" as const, text: x.answer.answer },
  ]);
}

export function AskSardar({ incidentId, onEvidence }: { incidentId: string; onEvidence: (id: string) => void }) {
  const source = useSource();
  const { lang } = useLanguage();
  const [text, setText] = useState("");
  const [log, setLog] = useState<Exchange[]>([]);
  const [pending, setPending] = useState<{ question: string; at: string } | null>(null);
  const [failed, setFailed] = useState<{ question: string; error: unknown } | null>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = box.current;
    if (el) el.scrollTop = el.scrollHeight; // the newest bubble is in view
  }, [log.length, pending]);

  const ask = async (raw: string) => {
    const question = raw.trim();
    if (!question || question.length > MAX_QUESTION || pending) return;
    const askedAt = new Date().toISOString();
    setPending({ question, at: askedAt });
    setFailed(null);
    try {
      const answer = await askSardar(incidentId, question, turns(log), lang);
      setLog((before) => [...before, { question, askedAt, answer, answeredAt: new Date().toISOString() }]);
      setText((current) => (current.trim() === question ? "" : current));
    } catch (error) {
      setFailed({ question, error });
    } finally {
      setPending(null);
    }
  };

  const left = MAX_QUESTION - text.length;

  return (
    <Card
      title="Ask Sardar"
      aside={
        <div className="flex items-center gap-2">
          {log.length > 0 && (
            <button
              type="button"
              className="text-xs font-medium text-stone-500 underline hover:text-stone-800 disabled:opacity-50"
              disabled={pending !== null}
              onClick={() => {
                setLog([]);
                setFailed(null);
              }}
            >
              Clear chat
            </button>
          )}
          <Badge tone="stone" title="Sardar answers from this incident's record and cannot change anything">
            read only
          </Badge>
        </div>
      }
    >
      {source !== "live" ? (
        <p className="text-sm text-stone-600">
          Ask Sardar needs Live data. Set the Mock / Live switch in the top bar to Live.
        </p>
      ) : (
        <div className="overflow-hidden rounded-2xl border border-line bg-stone-50/70">
          <div ref={box} aria-live="polite" className="max-h-[28rem] min-h-40 space-y-4 overflow-y-auto px-4 py-4">
            <SardarBubble>
              <p className="text-[14.5px] leading-relaxed text-stone-800">
                Hi, ask me anything about {incidentId}. I answer only from its checked record, and I cannot approve
                or run anything: the buttons on this page do that.
              </p>
            </SardarBubble>
            {log.map((x, i) => (
              <div key={i} className="space-y-4">
                <UserBubble text={x.question} at={x.askedAt} />
                <Answer answer={x.answer} at={x.answeredAt} lang={lang} onEvidence={onEvidence} />
              </div>
            ))}
            {pending && (
              <>
                <UserBubble text={pending.question} at={pending.at} />
                <SardarBubble>
                  <span className="flex items-center gap-1 py-1.5" role="status" aria-label="Sardar is reading the record">
                    {[0, 150, 300].map((delay) => (
                      <span
                        key={delay}
                        className="size-2 rounded-full bg-stone-400 motion-safe:animate-bounce"
                        style={{ animationDelay: `${delay}ms` }}
                      />
                    ))}
                  </span>
                </SardarBubble>
              </>
            )}
          </div>

          {failed && (
            <div className="px-4 pb-3">
              <ErrorBox error={failed.error} onRetry={() => void ask(failed.question)} />
            </div>
          )}

          <div className="border-t border-line bg-white px-3 pt-3 pb-3">
            <div className="flex gap-2 overflow-x-auto pb-2">
              {SUGGESTIONS.map((s) => (
                <button
                  key={s}
                  type="button"
                  className={`${CHIP} shrink-0`}
                  disabled={pending !== null}
                  onClick={() => void ask(s)}
                >
                  {s}
                </button>
              ))}
            </div>
            <form
              className="flex items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                void ask(text);
              }}
            >
              <label htmlFor={`ask-sardar-${incidentId}`} className="sr-only">
                Your question
              </label>
              <textarea
                id={`ask-sardar-${incidentId}`}
                value={text}
                onChange={(e) => setText(e.target.value.slice(0, MAX_QUESTION))}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    void ask(text);
                  }
                }}
                rows={1}
                maxLength={MAX_QUESTION}
                disabled={pending !== null}
                placeholder="Ask about this incident…"
                className="field-sizing-content max-h-40 min-h-11 flex-1 resize-none overflow-y-auto rounded-3xl border border-stone-300 bg-stone-50 px-4 py-2.5 text-sm leading-6 disabled:bg-stone-100"
              />
              <button
                type="submit"
                aria-label={pending ? "Asking" : "Send"}
                disabled={pending !== null || !text.trim()}
                className="grid size-11 shrink-0 place-items-center rounded-full bg-leaf-700 text-white hover:bg-leaf-800 disabled:opacity-40"
              >
                <svg viewBox="0 0 24 24" aria-hidden className="size-5" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M5 12h13M13 6l6 6-6 6" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </button>
            </form>
            {left < 100 && (
              <p className={`mt-1 px-2 font-mono text-xs ${left < 50 ? "text-amber-800" : "text-stone-500"}`}>
                {text.length}/{MAX_QUESTION}
              </p>
            )}
          </div>
        </div>
      )}
    </Card>
  );
}

function SardarBubble({ children, meta }: { children: ReactNode; meta?: ReactNode }) {
  return (
    <div className="flex max-w-[92%] items-start gap-2.5">
      <span
        aria-hidden
        className="grid size-8 shrink-0 place-items-center rounded-full bg-leaf-700 text-[12px] font-medium text-white"
      >
        S
      </span>
      <div className="min-w-0">
        <div className="rounded-2xl rounded-tl-sm border border-line bg-white px-4 py-2.5">{children}</div>
        {meta && <div className="mt-1 px-1">{meta}</div>}
      </div>
    </div>
  );
}

function UserBubble({ text, at }: { text: string; at: string }) {
  return (
    <div className="ml-auto flex max-w-[85%] flex-col items-end">
      <p className="rounded-2xl rounded-br-sm bg-leaf-700 px-4 py-2.5 text-sm whitespace-pre-wrap break-words text-white">
        {text}
      </p>
      <p className="label-mono tabular mt-1 px-1 !text-[11px]">You · {bstTime(at)}</p>
    </div>
  );
}

function Answer({
  answer,
  at,
  lang,
  onEvidence,
}: {
  answer: ChatAnswer;
  at: string;
  lang: string;
  onEvidence: (id: string) => void;
}) {
  const claude = answer.source === "claude";
  return (
    <SardarBubble
      meta={
        <span className="flex flex-wrap items-center gap-2">
          <span className="label-mono tabular !text-[11px]">Sardar · {bstTime(at)}</span>
          <Badge
            tone={claude ? "sky" : "stone"}
            title={claude ? "Written by Claude from the incident's record" : "Built by the rules from the stored fields"}
          >
            {claude ? "Claude" : "Rules"}
          </Badge>
        </span>
      }
    >
      {/* plain text, never HTML */}
      <p className="text-[14.5px] leading-relaxed whitespace-pre-wrap break-words text-stone-800" lang={lang}>
        {answer.answer}
      </p>
      {answer.evidence_ids.length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <span className="label-mono !text-[10px]">Evidence</span>
          {answer.evidence_ids.map((id) => (
            <EvidenceChip key={id} id={id} onOpen={onEvidence} />
          ))}
        </div>
      )}
      {answer.note && <p className="mt-2 text-xs text-amber-800">{answer.note}</p>}
    </SardarBubble>
  );
}

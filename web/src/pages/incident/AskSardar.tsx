// "Ask Sardar": a read-only chat about this incident. Each answer comes from the incident's checked, stored
// data (Claude when the AI is on, the rules otherwise), with the evidence IDs it rests on. It never acts:
// approving or running a fix stays with the buttons on this page.

import { useEffect, useRef, useState } from "react";
import { askSardar, MAX_QUESTION, type ChatAnswer, type ChatTurn } from "../../chat";
import { ShimmerText } from "../../components/motion/shimmer-text";
import { Badge, Card, ErrorBox, EvidenceChip } from "../../components/ui";
import { useSource } from "../../data";
import { useLanguage } from "../../language";

const SUGGESTIONS = ["Why did this break?", "Who changed it?", "Is the fix safe?", "What happens if we do nothing?"];

const SEND =
  "rounded-md bg-leaf-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-leaf-800 disabled:opacity-50";
const SECONDARY =
  "rounded-md border border-stone-300 bg-white px-3 py-1.5 text-sm font-medium text-stone-800 hover:bg-stone-50 disabled:opacity-50";
const CHIP =
  "rounded-md border border-stone-300 bg-white px-2.5 py-1 text-xs font-medium text-stone-700 hover:bg-stone-50 disabled:opacity-50";

interface Exchange {
  question: string;
  answer: ChatAnswer;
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
  const [pending, setPending] = useState<string | null>(null);
  const [failed, setFailed] = useState<{ question: string; error: unknown } | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [log.length, pending]);

  const ask = async (raw: string) => {
    const question = raw.trim();
    if (!question || question.length > MAX_QUESTION || pending) return;
    setPending(question);
    setFailed(null);
    try {
      const answer = await askSardar(incidentId, question, turns(log), lang);
      setLog((before) => [...before, { question, answer }]);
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
        <Badge tone="stone" title="Sardar answers from this incident's record and cannot change anything">
          read only
        </Badge>
      }
    >
      {source !== "live" ? (
        <p className="text-sm text-stone-600">
          Ask Sardar needs Live data. Set the Mock / Live switch in the top bar to Live.
        </p>
      ) : (
        <>
          <p className="text-sm text-stone-600">
            Questions about this incident, answered only from its checked record. Sardar cannot approve or run
            anything: use the buttons on this page for that.
          </p>

          <div className="mt-3 flex flex-wrap gap-2">
            {SUGGESTIONS.map((s) => (
              <button key={s} type="button" className={CHIP} disabled={pending !== null} onClick={() => void ask(s)}>
                {s}
              </button>
            ))}
          </div>

          {(log.length > 0 || pending) && (
            <div className="mt-4 max-h-[28rem] space-y-3 overflow-y-auto pr-1" aria-live="polite">
              {log.map((x, i) => (
                <div key={i} className="space-y-2">
                  <Question text={x.question} />
                  <Answer answer={x.answer} lang={lang} onEvidence={onEvidence} />
                </div>
              ))}
              {pending && (
                <div className="space-y-2">
                  <Question text={pending} />
                  <p className="rounded-lg border border-leaf-200 bg-leaf-50/60 px-3 py-2 text-sm">
                    <ShimmerText text="Sardar is reading the record…" />
                  </p>
                </div>
              )}
              <div ref={end} />
            </div>
          )}

          {failed && (
            <div className="mt-3">
              <ErrorBox error={failed.error} onRetry={() => void ask(failed.question)} />
            </div>
          )}

          <form
            className="mt-4"
            onSubmit={(e) => {
              e.preventDefault();
              void ask(text);
            }}
          >
            <label htmlFor={`ask-sardar-${incidentId}`} className="label-mono">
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
              rows={2}
              maxLength={MAX_QUESTION}
              disabled={pending !== null}
              placeholder="Ask about this incident. Enter sends, Shift+Enter adds a line."
              className="mt-1 w-full rounded-md border border-stone-300 bg-white px-3 py-2 text-sm disabled:bg-stone-100"
            />
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
              <span className={`font-mono text-xs ${left < 50 ? "text-amber-800" : "text-stone-500"}`}>
                {text.length}/{MAX_QUESTION}
              </span>
              <div className="flex gap-2">
                {log.length > 0 && (
                  <button
                    type="button"
                    className={SECONDARY}
                    disabled={pending !== null}
                    onClick={() => {
                      setLog([]);
                      setFailed(null);
                    }}
                  >
                    Clear
                  </button>
                )}
                <button type="submit" className={SEND} disabled={pending !== null || !text.trim()}>
                  {pending ? "Asking…" : "Send"}
                </button>
              </div>
            </div>
          </form>
        </>
      )}
    </Card>
  );
}

function Question({ text }: { text: string }) {
  return (
    <div className="ml-auto max-w-[85%] rounded-lg bg-stone-100 px-3 py-2">
      <p className="label-mono">You</p>
      <p className="mt-0.5 text-sm whitespace-pre-wrap break-words text-stone-800">{text}</p>
    </div>
  );
}

function Answer({ answer, lang, onEvidence }: { answer: ChatAnswer; lang: string; onEvidence: (id: string) => void }) {
  const claude = answer.source === "claude";
  return (
    <div className="max-w-[92%] rounded-lg border border-leaf-200 bg-leaf-50/60 px-3 py-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="label-mono">Sardar</span>
        <Badge
          tone={claude ? "sky" : "stone"}
          title={claude ? "Written by Claude from the incident's record" : "Built by the rules from the stored fields"}
        >
          {claude ? "Claude" : "Rules"}
        </Badge>
      </div>
      {/* plain text, never HTML */}
      <p className="mt-1 text-[14.5px] leading-relaxed whitespace-pre-wrap break-words text-stone-800" lang={lang}>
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
    </div>
  );
}

"""Ask Sardar without the model: a short answer to a question about one incident, from its stored fields.

The question's intent is matched by keywords, never by an incident ID, a file name or a scenario.
Each answer is built from the checked incident only, so it cannot invent a number or a cause, and
it works with the AI down. English always; Bangla where the narrative's own sentences already exist.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from cha_bagan.core.models import AttributionStatus, IncidentDetail, IncidentState

from .narrative import cause_sentences, impact_sentence, plan_sentence, severity_sentence
from .words import bst, burn_x, count, label, pct

INTENTS = ("cause", "impact", "fix", "status", "nothing", "help")

# English patterns match at a word start. Bangla words are matched as plain substrings, because a
# Bangla vowel sign is not a word character for the regex engine.
_KEYWORDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "nothing": (
        (r"nothing", r"no action", r"ignore it", r"leave it", r"wait\b", r"budget", r"burn", r"how long",
         r"worse", r"slo\b", r"nobody", r"no one", r"don'?t act", r"not act"),
        ("কিছু না", "বাজেট", "অপেক্ষা করলে"),
    ),
    "fix": (
        (r"fix", r"safe", r"gate", r"approv", r"plan\b", r"roll ?back", r"revert", r"remed", r"undo", r"repair",
         r"solution", r"resolve", r"risk"),
        ("সমাধান", "নিরাপদ", "অনুমোদন", "রোলব্যাক"),
    ),
    "impact": (
        (r"hurt", r"affect", r"impact", r"users?\b", r"customer", r"error rate", r"how bad", r"how many",
         r"requests?\b", r"blast", r"routes?\b", r"severity", r"serious", r"sev\b"),
        ("ব্যবহারকারী", "ক্ষতি", "প্রভাব", "কতজন"),
    ),
    "cause": (
        (r"why", r"cause", r"broke", r"break", r"root", r"what happened", r"chang", r"config", r"setting",
         r"field", r"who\b", r"author", r"commit", r"when\b", r"wrong"),
        ("কেন", "কারণ", "কে ", "পরিবর্তন"),
    ),
    "status": (
        (r"status", r"state\b", r"next", r"now\b", r"progress", r"waiting", r"where are we", r"what should",
         r"to ?do\b", r"steps?\b", r"stage"),
        ("অবস্থা", "পরের", "পরবর্তী", "এখন"),
    ),
}
_TIE_ORDER = ("nothing", "fix", "impact", "cause", "status")  # a tie goes to the earlier one
_ACT = re.compile(
    r"(^|\b(?:and|please|just|now|then)\s+)(approve|reject|run|execute|apply|close|reopen|roll ?back|revert|"
    r"restart|deploy)\b",
    re.IGNORECASE,
)

_EN_ONLY = "Bangla is not available for this answer yet, so it is in English."
_READ_ONLY = {
    "en": "Sardar only reads this incident: it cannot approve, run or change anything. "
    "Use the buttons on this page for that.",
    "bn": "সর্দার শুধু এই ইনসিডেন্ট পড়ে: কিছু অনুমোদন, চালু বা পরিবর্তন করতে পারে না। এর জন্য এই পেজের বোতামগুলো ব্যবহার করুন।",
}
_HELP = (
    "Sardar answers from this incident's stored record. Try: why did this break? Who changed it? "
    "Who is hurt? Is the fix safe? What happens if we do nothing? What is the next step?"
)


@dataclass
class RulesAnswer:
    text: str
    evidence_ids: list[str] = field(default_factory=list)
    note: str | None = None
    intent: str = "help"


def intent_of(question: str) -> str:
    """The question's intent by keywords: cause, impact, fix, status, nothing, or help when none match."""
    text = question.lower()
    scores = {
        intent: sum(1 for p in english if re.search(r"\b" + p, text)) + sum(1 for w in bangla if w in text)
        for intent, (english, bangla) in _KEYWORDS.items()
    }
    best = max(scores.values())
    if best == 0:
        return "help"
    return next(intent for intent in _TIE_ORDER if scores[intent] == best)


def asks_to_act(question: str) -> bool:
    """The person asks Sardar to do something ("approve the fix"), which it never does."""
    return bool(_ACT.search(question.strip()))


def _unique(ids: list[str | None], limit: int = 8) -> list[str]:
    out: list[str] = []
    for i in ids:
        if i and i not in out:
            out.append(i)
    return out[:limit]


def _cause(detail: IncidentDetail, lang: str) -> tuple[list[str], list[str]]:
    a = detail.attribution
    if a is None:
        return [f"Sardar has not named a cause yet. The incident is {label(detail.status)}."], []
    parts = cause_sentences(detail, lang)
    ids: list[str | None] = []
    if a.status != AttributionStatus.DECLINED and a.cause is not None:
        c = a.cause
        ids += [c.change_event, *(f.revision_id for f in c.fields)]
        if lang == "en":
            if c.changed_at is not None:
                parts.append(f"The change was made at {bst(c.changed_at, with_date=True)} BST ({c.author_kind.value}).")
            others = [f for f in c.fields if f.field != c.field]
            if others:
                parts.append(
                    "The same change also set "
                    + ", ".join(f"{f.field} from {f.previous_value} to {f.current_value}" for f in others)
                    + "."
                )
    if a.distinguishing_signal is not None:
        ids.append(a.distinguishing_signal.evidence_id)
    ids += [*a.evidence.revisions, *a.evidence.metrics, *a.evidence.logs, *a.evidence.spans]
    if lang == "en" and a.unknowns:
        parts.append("Not known from the record: " + "; ".join(a.unknowns) + ".")
    return parts, _unique(ids)


def _impact(detail: IncidentDetail, lang: str) -> tuple[list[str], list[str]]:
    parts = [impact_sentence(detail, lang) or "", severity_sentence(detail, lang)]
    ind = detail.indicator
    ids: list[str | None] = []
    if ind is not None:
        ids += [*ind.evidence_ids, *(ind.metrics_path.evidence_ids if ind.metrics_path else [])]
    blast = detail.blast_radius
    if lang == "en" and blast is not None:
        hurt = [f"{s.service} ({label(s.role)})" for s in blast.services if s.role.value in ("victim", "affected", "constrained")]
        if hurt:
            parts.append("Services involved: " + ", ".join(hurt) + ".")
        routes = sorted(blast.routes, key=lambda r: r.errors, reverse=True)[:3]
        if routes:
            parts.append(
                "Worst routes: "
                + ", ".join(f"{r.route} {pct(r.error_rate)} ({count(r.errors)} of {count(r.requests)})" for r in routes)
                + "."
            )
    return [p for p in parts if p and p != "—"], _unique(ids)


def _waits_for_person(detail: IncidentDetail) -> bool:
    action = detail.plan.actions[0] if detail.plan and detail.plan.actions else None
    return action is not None and action.requires_approval and action.state.value in ("proposed", "held")


def _fix(detail: IncidentDetail, lang: str) -> tuple[list[str], list[str]]:
    if detail.plan is None or not detail.plan.actions:
        return [f"There is no proposed fix yet. The incident is {label(detail.status)}."], []
    action = detail.plan.actions[0]
    parts = [plan_sentence(detail, lang) or ""]
    ids = [e for gate in action.gates for e in gate.evidence]
    if lang == "en":
        if action.params.set:
            parts.append("It sets " + ", ".join(f"{s.field} to {s.to_value}" for s in action.params.set) + ".")
        how = action.reversibility.how
        parts.append(f"Reversible: {'yes, ' + how if action.reversibility.reversible else 'no'}. Blast radius: {action.blast_radius}.")
        passed = sum(1 for g in action.gates if g.verdict.value == "pass")
        stops = [f"{g.gate} ({g.verdict.value}: {g.reason})" for g in action.gates if g.verdict.value != "pass"]
        line = f"Safety gates: {passed} of {len(action.gates)} pass."
        if stops:
            line += " Not passed: " + "; ".join(stops[:4]) + "."
        parts.append(line)
        if _waits_for_person(detail):
            parts.append(
                "It waits for a person: an SRE or platform engineer approves or rejects it with the buttons at the "
                "top of this page."
            )
    return [p for p in parts if p], _unique(ids)


def _next_step(detail: IncidentDetail) -> str:
    status = detail.status
    action = detail.plan.actions[0] if detail.plan and detail.plan.actions else None
    state = action.state.value if action else None
    v = detail.verification
    if status in (IncidentState.NEEDS_REVIEW, IncidentState.ATTRIBUTED) and detail.attribution is not None:
        return "Next: a person confirms or corrects the cause with the buttons at the top of this page."
    if _waits_for_person(detail):
        return "Next: an SRE or platform engineer approves or rejects the fix at the top of this page."
    if state == "approved":
        return "Next: the fix is approved and waits to be run from the top of this page."
    if state in ("queued", "executing"):
        return "Next: the fix is running. The recovery check starts when it finishes."
    if status == IncidentState.RESOLVED:
        return "Next: nothing. It is resolved, and can be reopened if it comes back."
    if status == IncidentState.VERIFYING and v is not None and v.recovered:
        return "Next: users look fine again, so a person can close the incident."
    if v is not None and not v.recovered:
        return "Next: the fix did not bring users back. Read the verification card and escalate."
    if status == IncidentState.ESCALATED:
        return "Next: a person takes over. Resume from the top of this page."
    return "Next: Sardar is still working on it. Nothing waits for a person yet."


def _status(detail: IncidentDetail) -> tuple[list[str], list[str]]:
    parts = [f"Status: {label(detail.status)}."]
    plan = plan_sentence(detail, "en")
    if plan:
        parts.append(plan)
    parts.append(_next_step(detail))
    return parts, []


def _nothing(detail: IncidentDetail) -> tuple[list[str], list[str]]:
    ind, burn = detail.indicator, detail.burn
    ids = [*(ind.evidence_ids if ind else []), *(ind.metrics_path.evidence_ids if ind and ind.metrics_path else [])]
    if detail.status == IncidentState.RESOLVED:
        return ["The incident is resolved, so nothing is burning the budget because of it now."], _unique(ids)
    parts: list[str] = []
    rate = ind.user_visible.error_rate if ind is not None and not ind.no_data else None
    if rate is not None:
        parts.append(f"If nobody acts, about {pct(rate)} of user requests to {detail.service} keep failing.")
    rate_now = burn.single_window.burn if burn is not None else None
    if burn is None or rate_now is None:
        parts.append("The record has no burn rate, so Sardar cannot say how fast the error budget runs out.")
    else:
        line = (
            f"The error budget burns {burn_x(rate_now)}x as fast as allowed "
            f"(objective {pct(burn.objective)} over {burn.window_days} days)."
        )
        if burn.budget is not None:
            left = burn.budget.remaining_fraction
            line += f" {pct(left)} of the budget is left."
            if left > 0 and rate_now > 0:
                hours = left * burn.window_days * 24 / rate_now
                line += f" At this rate it runs out in about {hours:.1f} hours."
            elif left <= 0:
                line += " It is already spent."
        parts.append(line)
    if _waits_for_person(detail):
        parts.append("Nothing fixes itself here: the proposed fix waits for a person to approve it.")
    return parts, _unique(ids)


def rules_answer(detail: IncidentDetail, question: str, lang: str = "en") -> RulesAnswer:
    """The answer from the stored fields alone. English always; Bangla where the narrative's sentences exist."""
    intent = intent_of(question)
    note = None
    if intent == "cause":
        parts, ids = _cause(detail, lang)
    elif intent == "impact":
        parts, ids = _impact(detail, lang)
    elif intent == "fix":
        parts, ids = _fix(detail, lang)
    elif intent == "status":
        parts, ids = _status(detail)
    elif intent == "nothing":
        parts, ids = _nothing(detail)
    else:
        parts, ids = [_HELP], []
    if lang == "bn" and intent in ("status", "nothing", "help"):
        note = _EN_ONLY
    if lang == "bn" and intent in ("cause", "impact", "fix") and not any(_has_bangla(p) for p in parts):
        note = _EN_ONLY  # the Bangla sentence was missing, so only English text was found
    if asks_to_act(question):
        parts.insert(0, _READ_ONLY[lang if lang in _READ_ONLY else "en"])
    text = " ".join(p if p.rstrip().endswith((".", "!", "?", "।")) else p.rstrip() + "." for p in parts if p)
    return RulesAnswer(text=text, evidence_ids=ids, note=note, intent=intent)


def _has_bangla(text: str) -> bool:
    return any("ঀ" <= ch <= "৿" for ch in text)



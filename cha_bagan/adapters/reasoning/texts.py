"""Operator-facing text in English and Bangla (signature moves 1 and 8, R14). Owner: Muhon.

Everything here is built from checked, structured data: the incident's indicator, burn,
attribution and plan. Nothing calls the model, so the Bangla text cannot invent a number or a cause,
and it works with the AI down. Identifiers (services, objects, fields, commits) stay as written;
only the prose and the numbers we format are localised.

- incident_narrative(detail, lang)        the explanation shown on the incident page
- notification_text(detail, kind, lang)    title and body for the phone
- ask_author_draft(detail, lang)           the "Ask the author" message, or None
- incident_report(detail, lang, events)    the one-click report, as Markdown
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from cha_bagan.core.events import HistoryEvent
from cha_bagan.core.models import AttributionStatus, AuthorKind, IncidentDetail, Wording

LANGS = ("en", "bn")
BST = timezone(timedelta(hours=6))
_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")

_T: dict[str, dict[str, str]] = {
    "en": {
        "impact": "{service}: {rate} of user requests are failing ({errors} of {total}), burning the error budget {burn}x as fast as allowed.",
        "below_page": " This is below the page threshold.",
        "no_data": "No user requests are left after the exclusions, so there is no data. This is not 0% and not 100%.",
        "victim": "{victim} shows the errors but is the victim; the limit sits on its calls to {constrained}.",
        "victim_only": "{victim} shows the errors.",
        "cause": "Cause: {object} field {field}, changed from {prev} to {curr} in {change} by {author}. It took effect {age} minutes ago.",
        "correlated": "Correlated with, not proven: {object} field {field}, changed from {prev} to {curr} in {change}.",
        "cause_no_change": "Failure type: {mode}. No configuration change explains it.",
        "declined": "Sardar could not name a cause from the evidence in this run. Missing: {missing}.",
        "intent": "Intent of the change: {intent}.",
        "plan": "Proposed fix: {ladder} on {target}, {decision}.",
        "stopped": " Stopped at gate {gate}: {reason}.",
        "unknowns": "Unknowns: {items}.",
        "injection": "{n} record(s) contained instructions aimed at an AI. They were treated as data and ignored.",
        "ai_down": "The AI was unavailable. This result comes from the rules and needs manual review.",
        "ready": "ready to run",
        "held": "held for human approval",
        "refused": "refused by the safety gates",
        "state_approved": "approved, not run yet",
        "state_running": "running now",
        "state_executed": "run once",
        "state_failed": "run once, and it failed",
        "state_compensated": "run once, then undone",
        "state_rejected": "rejected by a person",
        "deliberate_mitigation": "a deliberate mitigation",
        "likely_mistake": "likely a mistake",
        "unclear": "unclear",
    },
    "bn": {
        "impact": "{service}: ব্যবহারকারীদের অনুরোধের {rate} ব্যর্থ হচ্ছে ({total}টির মধ্যে {errors}টি), এরর বাজেট অনুমোদিত হারের {burn} গুণ দ্রুত খরচ হচ্ছে।",
        "below_page": " এটি পেজ করার সীমার নিচে।",
        "no_data": "বাদ দেওয়ার নিয়মগুলো প্রয়োগের পর কোনো ব্যবহারকারী-অনুরোধ বাকি নেই, তাই কোনো ডেটা নেই। এটি ০% বা ১০০% নয়।",
        "victim": "{victim}-এ ত্রুটি দেখা যাচ্ছে, কিন্তু এটি ভুক্তভোগী; সীমাটি {constrained}-এ যাওয়া কলগুলোর ওপর।",
        "victim_only": "{victim}-এ ত্রুটি দেখা যাচ্ছে।",
        "cause": "কারণ: {object}-এর {field} ফিল্ড, {change} কমিটে {prev} থেকে {curr} করা হয়েছে ({author})। পরিবর্তনটি {age} মিনিট আগে কার্যকর হয়েছে।",
        "correlated": "সম্পর্কিত, তবে প্রমাণিত নয়: {object}-এর {field} ফিল্ড, {change} কমিটে {prev} থেকে {curr} করা হয়েছে।",
        "cause_no_change": "ব্যর্থতার ধরন: {mode}। কোনো কনফিগারেশন পরিবর্তন এর ব্যাখ্যা দেয় না।",
        "declined": "এই রানের প্রমাণ থেকে সর্দার কোনো কারণ নির্দিষ্ট করতে পারেনি। যা পাওয়া যায়নি: {missing}।",
        "intent": "পরিবর্তনের উদ্দেশ্য: {intent}।",
        "plan": "প্রস্তাবিত সমাধান: {target}-এ {ladder}, {decision}।",
        "stopped": " {gate} গেটে থেমেছে: {reason}।",
        "unknowns": "যা এখনো জানা নেই: {items}।",
        "injection": "{n}টি রেকর্ডে এআই-এর উদ্দেশে নির্দেশনা ছিল। সেগুলো ডেটা হিসেবে ধরা হয়েছে এবং উপেক্ষা করা হয়েছে।",
        "ai_down": "এআই পাওয়া যায়নি। এই ফলাফল নিয়মভিত্তিক, তাই হাতে-কলমে পর্যালোচনা প্রয়োজন।",
        "ready": "চালানোর জন্য প্রস্তুত",
        "held": "মানুষের অনুমোদনের অপেক্ষায়",
        "refused": "নিরাপত্তা গেটে প্রত্যাখ্যাত",
        "state_approved": "অনুমোদিত, এখনও চালানো হয়নি",
        "state_running": "এখন চলছে",
        "state_executed": "একবার চালানো হয়েছে",
        "state_failed": "একবার চালানো হয়েছে, কিন্তু ব্যর্থ হয়েছে",
        "state_compensated": "একবার চালানো হয়েছে, পরে ফিরিয়ে নেওয়া হয়েছে",
        "state_rejected": "একজন মানুষ প্রত্যাখ্যান করেছেন",
        "deliberate_mitigation": "ইচ্ছাকৃত প্রতিরোধ ব্যবস্থা",
        "likely_mistake": "সম্ভবত ভুল",
        "unclear": "অস্পষ্ট",
    },
}

_LADDER = {
    "en": {
        "retry_with_backoff": "retry with backoff",
        "refresh": "refresh",
        "circuit_break": "circuit break",
        "fall_back": "fall back",
        "roll_back": "roll back",
        "quarantine": "quarantine",
        "escalate": "escalate",
    },
    "bn": {
        "retry_with_backoff": "বিরতি দিয়ে পুনরায় চেষ্টা",
        "refresh": "রিফ্রেশ",
        "circuit_break": "সার্কিট ব্রেক",
        "fall_back": "বিকল্প পথে সরানো",
        "roll_back": "রোলব্যাক",
        "quarantine": "কোয়ারেন্টাইন",
        "escalate": "এসকেলেট",
    },
}


# Codes shown to a person. English keeps the readable form; Bangla gets a word. Unknown codes stay as written.
_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "DETECTED": "detected",
        "ATTRIBUTING": "finding the cause",
        "ATTRIBUTED": "cause found",
        "NEEDS_REVIEW": "needs review",
        "PLANNING": "planning",
        "AWAITING_APPROVAL": "awaiting approval",
        "EXECUTING": "running the fix",
        "VERIFYING": "verifying",
        "RESOLVED": "resolved",
        "ESCALATED": "escalated",
        "corrected": "corrected statement",
        "part1": "statement as first written",
        "UNATTRIBUTED": "not assessed",
        "pass": "pass",
        "hold": "hold",
        "refuse": "refuse",
        "idempotent": "idempotent",
        "non_idempotent": "not idempotent",
        "irreversible": "irreversible",
        "victim": "victim",
        "constrained": "constrained",
        "affected": "affected",
        "unaffected": "unaffected",
        "off_path": "off the request path",
    },
    "bn": {
        "DETECTED": "শনাক্ত",
        "ATTRIBUTING": "কারণ খোঁজা হচ্ছে",
        "ATTRIBUTED": "কারণ পাওয়া গেছে",
        "NEEDS_REVIEW": "পর্যালোচনা প্রয়োজন",
        "PLANNING": "পরিকল্পনা চলছে",
        "AWAITING_APPROVAL": "অনুমোদনের অপেক্ষায়",
        "EXECUTING": "সমাধান চালানো হচ্ছে",
        "VERIFYING": "যাচাই চলছে",
        "RESOLVED": "সমাধান হয়েছে",
        "ESCALATED": "এসকেলেট করা হয়েছে",
        "corrected": "সংশোধিত বিবরণ",
        "part1": "প্রথম লেখা বিবরণ",
        "UNATTRIBUTED": "মূল্যায়ন হয়নি",
        "pass": "পাস",
        "hold": "অপেক্ষা",
        "refuse": "প্রত্যাখ্যান",
        "idempotent": "পুনরাবৃত্তিতে নিরাপদ",
        "non_idempotent": "পুনরাবৃত্তিতে নিরাপদ নয়",
        "irreversible": "ফেরানো যায় না",
        "victim": "ভুক্তভোগী",
        "constrained": "সীমাবদ্ধ",
        "affected": "প্রভাবিত",
        "unaffected": "অপ্রভাবিত",
        "off_path": "অনুরোধের পথের বাইরে",
        "pool_overflow": "কানেকশন পুল উপচে পড়া",
        "no_healthy_upstream": "সুস্থ আপস্ট্রিম নেই",
        "retry_exhausted": "পুনরায় চেষ্টা শেষ",
        "connection_termination": "সংযোগ বিচ্ছিন্ন",
        "upstream_error": "আপস্ট্রিমের নিজস্ব ত্রুটি",
        "rate_limited": "রেট লিমিট",
        "timeout": "টাইমআউট",
        "canary_failure": "ক্যানারি ব্যর্থ",
        "pod_crash": "পড ক্র্যাশ",
        "unknown": "অজানা",
    },
}

# The Brain's and the agent's fixed sentences. Anything else is shown as written, never machine-guessed.
_PHRASES_BN = {
    "why the change was made": "পরিবর্তনটি কেন করা হয়েছিল",
    "why the container keeps crashing": "কন্টেইনারটি কেন বারবার ক্র্যাশ করছে",
    "why the cap was applied during the freeze": "ফ্রিজের সময় সীমাটি কেন বসানো হয়েছিল",
    "Part I rows carry no request id, so retry attempts cannot be linked to their user request": (
        "Part I-এর সারিতে request id নেই, তাই পুনরায় চেষ্টাগুলোকে মূল ব্যবহারকারী-অনুরোধের সাথে মেলানো যায় না"
    ),
    "no metric from this run supports the cause": "এই রানের কোনো মেট্রিক কারণটিকে সমর্থন করে না",
    "no log line from this run supports the cause": "এই রানের কোনো লগ লাইন কারণটিকে সমর্থন করে না",
    "no span from this run supports the cause": "এই রানের কোনো স্প্যান কারণটিকে সমর্থন করে না",
    "evidence is insufficient": "প্রমাণ যথেষ্ট নয়",
}


def label(code: Any, lang: str = "en") -> str:
    """A readable word for a code such as NEEDS_REVIEW or corrected. Codes we do not know stay as written."""
    value = getattr(code, "value", code)
    if value is None:
        return "—"
    return _LABELS[_lang(lang)].get(str(value), _LABELS["en"].get(str(value), str(value)))


def phrase(text: str, lang: str = "en") -> str:
    """A known fixed sentence in the reader's language; any other text exactly as the source wrote it."""
    return _PHRASES_BN.get(text, text) if lang == "bn" else text


def phrases(items: list[str], lang: str = "en") -> str:
    return "; ".join(phrase(i, lang) for i in items)


def _lang(lang: str) -> str:
    if lang not in LANGS:
        raise ValueError(f"language must be one of {LANGS}, not {lang!r}")
    return lang


def num(text: str, lang: str) -> str:
    """Bangla digits for numbers we formatted ourselves. Never applied to identifiers."""
    return text.translate(_BN_DIGITS) if lang == "bn" else text


def pct(rate: float | None, lang: str = "en") -> str:
    """Small numbers stay precise: 0.0007 is 0.07%, never 0.7%."""
    if rate is None:
        return "—"
    value = rate * 100
    text = f"{value:.1f}" if value >= 1 or value == 0 else f"{value:.2f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return num(text + "%", lang)


def count(n: float | int, lang: str = "en") -> str:
    return num(f"{n:,.0f}", lang)


def burn_x(burn: float | None, lang: str = "en") -> str:
    if burn is None:
        return "—"
    return num(f"{burn:.0f}" if burn >= 10 else f"{burn:.1f}", lang)


def bst(value: datetime | None, lang: str = "en", with_date: bool = False) -> str:
    if value is None:
        return "—"
    aware = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return num(aware.astimezone(BST).strftime("%Y-%m-%d %H:%M" if with_date else "%H:%M"), lang)


def _single_line(text: str | None, limit: int = 100) -> str:
    """Untrusted text quoted for a human: one line, no Markdown fences or quotes, bounded."""
    clean = " ".join((text or "").replace("`", "'").replace('"', "'").split())
    return clean if len(clean) <= limit else clean[: limit - 1] + "…"


# --------------------------------------------------------------------------- narrative


def impact_sentence(detail: IncidentDetail, lang: str = "en") -> str | None:
    t = _T[_lang(lang)]
    ind = detail.indicator
    if ind is None:
        return None
    if ind.no_data or ind.user_visible.error_rate is None:
        return t["no_data"]
    burn = detail.burn.single_window.burn if detail.burn else None
    text = t["impact"].format(
        service=detail.service,
        rate=pct(ind.user_visible.error_rate, lang),
        errors=count(ind.user_visible.errors, lang),
        total=count(ind.user_visible.total, lang),
        burn=burn_x(burn, lang),
    )
    if detail.burn is not None and not detail.burn.page:
        text += t["below_page"]
    return text


def cause_sentences(detail: IncidentDetail, lang: str = "en") -> list[str]:
    t = _T[_lang(lang)]
    a = detail.attribution
    if a is None:
        return []
    if a.status == AttributionStatus.DECLINED:
        missing = phrases(a.missing_evidence, lang) or "—"
        return [t["declined"].format(missing=missing)]
    out: list[str] = []
    if a.victim_service and a.constrained_service:
        out.append(t["victim"].format(victim=a.victim_service, constrained=a.constrained_service))
    elif a.victim_service:
        out.append(t["victim_only"].format(victim=a.victim_service))
    c = a.cause
    if c is None:
        out.append(t["cause_no_change"].format(mode=label(a.failure_mode, lang)))
        return out
    values = dict(
        object=f"{c.object_kind}/{c.object_name}",
        field=c.field,
        prev=c.previous_value,
        curr=c.current_value,
        change=c.change_event or "—",
        author=c.author or "—",
        age=num(f"{c.age_minutes:g}", lang) if c.age_minutes is not None else "—",
    )
    out.append((t["correlated"] if a.wording == Wording.CORRELATED_WITH else t["cause"]).format(**values))
    if a.intent is not None:
        out.append(t["intent"].format(intent=t[a.intent.reading.value]))
    return out


def severity_sentence(detail: IncidentDetail, lang: str = "en") -> str:
    """The severity with a reason built from the numbers, so Bangla needs no guessed translation.

    The Brain's own reason is kept beside it, marked as the source, so nothing is lost or reworded.
    """
    lang = _lang(lang)
    sev = detail.severity
    if sev is None:
        return "—"
    level = label(sev.level, lang) if sev.level.value == "UNATTRIBUTED" else sev.level.value
    if lang == "en":
        return f"{level} — {sev.reason}"
    burn = detail.burn
    fired = next((t for t in burn.tiers if t.fired), None) if burn else None
    if fired is not None:
        why = (
            f"টিয়ার {num(str(fired.tier), lang)} সক্রিয়: বার্ন {burn_x(fired.short_burn, lang)}x, "
            f"সীমা {num(f'{fired.factor:g}', lang)}x"
        )
    elif burn is not None and burn.single_window.burn is not None:
        why = f"বার্ন {burn_x(burn.single_window.burn, lang)}x, পেজ করার সীমার নিচে"
    else:
        why = "বার্ন মাপার মতো ডেটা নেই"
    return f"{level} — {why} (উৎস, ইংরেজিতে: {sev.reason})"


_STATE_WORDS = {
    "approved": "state_approved",
    "queued": "state_running",
    "executing": "state_running",
    "executed": "state_executed",
    "failed": "state_failed",
    "compensated": "state_compensated",
    "rejected": "state_rejected",
}


def plan_sentence(detail: IncidentDetail, lang: str = "en") -> str | None:
    t = _T[_lang(lang)]
    if detail.plan is None or not detail.plan.actions:
        return None
    action = detail.plan.actions[0]
    # What happened to the fix wins over the gates' first decision: after a run it is no longer "ready to run"
    moved_on = _STATE_WORDS.get(str(getattr(action.state, "value", action.state)))
    text = t["plan"].format(
        ladder=_LADDER[lang].get(action.ladder_level.value, action.ladder_level.value),
        target=action.target,
        decision=t[moved_on] if moved_on else t.get(action.decision.value, action.decision.value),
    )
    stop = next((gate for gate in action.gates if gate.gate == action.stopped_at), None)
    if stop is not None and moved_on is None:
        text += t["stopped"].format(gate=stop.gate, reason=stop.reason)
    return text


def incident_narrative(detail: IncidentDetail, lang: str = "en") -> str:
    """The incident explained in plain words, in English or Bangla, with honest unknowns."""
    t = _T[_lang(lang)]
    parts = [impact_sentence(detail, lang), *cause_sentences(detail, lang), plan_sentence(detail, lang)]
    a = detail.attribution
    if a is not None and a.unknowns:
        parts.append(t["unknowns"].format(items=phrases(a.unknowns, lang)))
    if a is not None and a.injection_flags:
        parts.append(t["injection"].format(n=num(str(len(a.injection_flags)), lang)))
    if detail.flags.ai_unavailable:
        parts.append(t["ai_down"])
    return " ".join(p for p in parts if p)


# --------------------------------------------------------------------------- notifications for the phone

_TITLES = {
    "en": {
        "approval_requested": "Approval needed: {id} {sev}",
        "escalated": "Escalated: {id} {sev}",
        "needs_review": "Review needed: {id}",
        "resolved": "Resolved: {id}",
        "ai_unavailable": "AI unavailable: {id} needs manual review",
        "detected": "{sev} {service}: {id}",
    },
    "bn": {
        "approval_requested": "অনুমোদন প্রয়োজন: {id} {sev}",
        "escalated": "এসকেলেট করা হয়েছে: {id} {sev}",
        "needs_review": "পর্যালোচনা প্রয়োজন: {id}",
        "resolved": "সমাধান হয়েছে: {id}",
        "ai_unavailable": "এআই পাওয়া যায়নি: {id} হাতে-কলমে পর্যালোচনা করুন",
        "detected": "{sev} {service}: {id}",
    },
}
_BODY_EXTRA = {
    "en": {
        "approval_requested": "Hold to approve with a reason.",
        "resolved": "Closed after a verified recovery. {used} of the {days}-day error budget was used.",
    },
    "bn": {
        "approval_requested": "কারণসহ অনুমোদন দিতে চেপে ধরুন।",
        "resolved": "যাচাই করা পুনরুদ্ধারের পর বন্ধ করা হয়েছে। {days} দিনের এরর বাজেটের {used} খরচ হয়েছে।",
    },
}


def notification_text(detail: IncidentDetail, kind: str, lang: str = "en", reason: str = "") -> tuple[str, str]:
    """Title and body for one phone notification. `kind` is one of the keys of _TITLES."""
    lang = _lang(lang)
    kind = kind if kind in _TITLES[lang] else "detected"
    sev = ""
    if detail.severity:
        sev = (
            label(detail.severity.level, lang)
            if detail.severity.level.value == "UNATTRIBUTED"
            else detail.severity.level.value
        )
    title = _TITLES[lang][kind].format(id=detail.id, sev=sev, service=detail.service).strip()
    body: list[str | None] = [impact_sentence(detail, lang)]
    if kind == "approval_requested":
        body += [plan_sentence(detail, lang), _BODY_EXTRA[lang]["approval_requested"]]
    elif kind == "resolved":
        used = detail.closure.budget_consumed_fraction if detail.closure else None
        days = detail.burn.window_days if detail.burn else 30
        body = [_BODY_EXTRA[lang]["resolved"].format(used=pct(used, lang), days=num(str(days), lang))]
    else:
        body += cause_sentences(detail, lang)[:2]
    if reason:
        body.append(_single_line(reason, 200))
    return title, " ".join(b for b in body if b)[:600]


# --------------------------------------------------------------------------- "Ask the author" (signature move 8)

_ASK = {
    "en": {
        "subject": "{id}: question about your change {change} on {object}",
        "body": (
            "Hello {name},\n\n"
            "This is Sardar, the incident assistant, writing for the on-call engineer about {id}.\n"
            "Since {time} BST, {rate} of {service} user requests have been failing. The evidence points to your change "
            '{change} on {object}: {field} {prev} → {curr} (message: "{msg}").\n\n'
            "Was this a deliberate mitigation that we should keep, or can it be rolled back? "
            "Nothing will be changed without a human approval.\n"
            "Please reply with KEEP, ROLL BACK, or a short note.\n\n"
            "Evidence: {evidence}"
        ),
    },
    "bn": {
        "subject": "{id}: {object}-এ আপনার পরিবর্তন {change} নিয়ে একটি প্রশ্ন",
        "body": (
            "শুভেচ্ছা {name},\n\n"
            "আমি সর্দার, ইনসিডেন্ট সহকারী। {id} নিয়ে অন-কল ইঞ্জিনিয়ারের পক্ষ থেকে লিখছি।\n"
            "বাংলাদেশ সময় {time} থেকে {service}-এর ব্যবহারকারী-অনুরোধের {rate} ব্যর্থ হচ্ছে। প্রমাণ অনুযায়ী এর কারণ "
            '{object}-এ আপনার পরিবর্তন {change}: {field} {prev} → {curr} (মেসেজ: "{msg}")।\n\n'
            "এটি কি ইচ্ছাকৃত প্রতিরোধ ব্যবস্থা, যা রেখে দেওয়া উচিত, নাকি এটি রোলব্যাক করা যায়? "
            "মানুষের অনুমোদন ছাড়া কিছুই পরিবর্তন করা হবে না।\n"
            "অনুগ্রহ করে KEEP, ROLL BACK অথবা একটি ছোট নোট লিখে উত্তর দিন।\n\n"
            "প্রমাণ: {evidence}"
        ),
    },
}


def ask_author_draft(detail: IncidentDetail, lang: str = "en") -> dict[str, Any] | None:
    """A draft message to the person who made the causal change, or None when there is nobody to ask.

    Bots, service accounts and our own identity cannot answer, so they get no draft. The commit
    message is quoted as one plain line: it is data, and may even contain an injection.
    """
    lang = _lang(lang)
    a = detail.attribution
    if a is None or a.cause is None or not a.cause.author:
        return None
    c = a.cause
    if c.author_kind in (AuthorKind.BOT, AuthorKind.SERVICE_ACCOUNT, AuthorKind.OURS):
        return None
    window_start = detail.indicator.window.start if detail.indicator and detail.indicator.window else None
    rate = detail.indicator.user_visible.error_rate if detail.indicator else None
    values = dict(
        id=detail.id,
        name=c.author.split("@")[0],
        time=bst(window_start, lang),
        rate=pct(rate, lang),
        service=detail.service,
        change=c.change_event or "—",
        object=f"{c.object_kind}/{c.object_name}",
        field=c.field,
        prev=c.previous_value,
        curr=c.current_value,
        msg=_single_line(c.message),
        evidence=", ".join(a.evidence.all_ids()) or "—",
    )
    return {
        "to": c.author,
        "author_kind": c.author_kind.value,
        "subject": _ASK[lang]["subject"].format(**values),
        "body": _ASK[lang]["body"].format(**values),
        "lang": lang,
        "change_ref": c.change_event,
    }


# --------------------------------------------------------------------------- one-click incident report

_R = {
    "en": {
        "title": "Incident report {id}",
        "summary": "Summary",
        "status": "Status",
        "severity": "Severity",
        "opened": "Opened",
        "scenario_now": "Scenario time",
        "reading": "Reading",
        "users": "Are users hurt?",
        "rule": "Exclusion rule",
        "removed": "Removed requests",
        "removed_err": "Removed errors",
        "without": "Error rate without this rule",
        "tier": "Tier",
        "windows": "Windows",
        "factor": "Factor",
        "short": "Short burn",
        "long": "Long burn",
        "fired": "Fired",
        "budget": "Error budget used",
        "remaining": "remaining",
        "assumption": "Long-window assumption",
        "cause": "What broke?",
        "evidence": "Evidence",
        "ruled_out": "Ruled out",
        "unknowns": "Unknowns",
        "missing": "Missing evidence",
        "fields": "Fields changed by the same commit",
        "blast": "Blast radius",
        "service": "Service",
        "role": "Role",
        "route": "Route",
        "requests": "Requests",
        "errors": "Errors",
        "error_rate": "Error rate",
        "plan": "Plan and safety gates",
        "gate": "Gate",
        "verdict": "Verdict",
        "reason": "Reason",
        "considered": "Lower ladder levels considered",
        "verification": "Verification",
        "recovered": "Recovered",
        "cause_removed": "Cause removed",
        "symptom_resolved": "Symptom resolved",
        "simulated": "simulated",
        "closure": "Closure",
        "closed_by": "Closed by",
        "timeline": "Timeline",
        "flagged": "Text flagged as a possible injection (shown as plain data, never followed)",
        "labels": "Honesty labels",
        "none": "none",
        "yes": "yes",
        "no": "no",
        "footer": "Generated by Sardar at {time} BST from stored data. Anything after an action is simulated and labelled.",
    },
    "bn": {
        "title": "ইনসিডেন্ট রিপোর্ট {id}",
        "summary": "সারসংক্ষেপ",
        "status": "অবস্থা",
        "severity": "তীব্রতা",
        "opened": "শুরু",
        "scenario_now": "সিনারিও সময়",
        "reading": "রিডিং",
        "users": "ব্যবহারকারীরা কি ক্ষতিগ্রস্ত?",
        "rule": "বাদ দেওয়ার নিয়ম",
        "removed": "বাদ দেওয়া অনুরোধ",
        "removed_err": "বাদ দেওয়া ত্রুটি",
        "without": "এই নিয়ম ছাড়া ত্রুটির হার",
        "tier": "স্তর",
        "windows": "উইন্ডো",
        "factor": "ফ্যাক্টর",
        "short": "স্বল্প উইন্ডোর বার্ন",
        "long": "দীর্ঘ উইন্ডোর বার্ন",
        "fired": "সক্রিয়",
        "budget": "এরর বাজেট খরচ",
        "remaining": "বাকি",
        "assumption": "দীর্ঘ উইন্ডোর অনুমান",
        "cause": "কী ভেঙেছে?",
        "evidence": "প্রমাণ",
        "ruled_out": "যা বাদ দেওয়া হয়েছে",
        "unknowns": "যা জানা নেই",
        "missing": "যে প্রমাণ নেই",
        "fields": "একই কমিটে পরিবর্তিত ফিল্ড",
        "blast": "প্রভাবের পরিধি",
        "service": "সার্ভিস",
        "role": "ভূমিকা",
        "route": "রুট",
        "requests": "অনুরোধ",
        "errors": "ত্রুটি",
        "error_rate": "ত্রুটির হার",
        "plan": "পরিকল্পনা ও নিরাপত্তা গেট",
        "gate": "গেট",
        "verdict": "সিদ্ধান্ত",
        "reason": "কারণ",
        "considered": "বিবেচিত নিচের ধাপগুলো",
        "verification": "যাচাই",
        "recovered": "পুনরুদ্ধার হয়েছে",
        "cause_removed": "কারণ সরানো হয়েছে",
        "symptom_resolved": "লক্ষণ দূর হয়েছে",
        "simulated": "সিমুলেটেড",
        "closure": "বন্ধ করা",
        "closed_by": "বন্ধ করেছেন",
        "timeline": "সময়রেখা",
        "flagged": "সম্ভাব্য ইনজেকশন হিসেবে চিহ্নিত লেখা (শুধু ডেটা হিসেবে দেখানো, কখনো অনুসরণ করা হয়নি)",
        "labels": "সততার লেবেল",
        "none": "নেই",
        "yes": "হ্যাঁ",
        "no": "না",
        "footer": "সংরক্ষিত ডেটা থেকে সর্দার বাংলাদেশ সময় {time}-এ এই রিপোর্ট তৈরি করেছে। কোনো পদক্ষেপের পরের সবকিছু সিমুলেটেড এবং তা চিহ্নিত করা আছে।",
    },
}


def _cell(value: Any) -> str:
    return str(value if value is not None else "—").replace("|", "\\|").replace("\n", " ")


def _table(header: list[str], rows: list[list[Any]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in rows]
    return lines


def incident_report(
    detail: IncidentDetail, lang: str = "en", events: list[HistoryEvent] | None = None, now: datetime | None = None
) -> str:
    """The whole incident as one Markdown document, in English or Bangla."""
    lang = _lang(lang)
    r = _R[lang]

    def yes_no(flag: bool | None) -> str:
        return "—" if flag is None else r["yes"] if flag else r["no"]

    out: list[str] = [f"# {r['title'].format(id=detail.id)}", ""]

    out += [f"## {r['summary']}", "", incident_narrative(detail, lang), ""]
    out += [
        f"- {r['status']}: {label(detail.status, lang)}",
        f"- {r['severity']}: {severity_sentence(detail, lang)}",
        f"- {r['opened']}: {bst(detail.opened_at, lang, True)} BST",
        f"- {r['scenario_now']}: {bst(detail.scenario_now, lang, True)} BST",
        f"- {r['reading']}: {label(detail.reading, lang)}",
        "",
    ]

    ind, burn = detail.indicator, detail.burn
    if ind is not None:
        out += [f"## {r['users']}", ""]
        impact = impact_sentence(detail, lang)
        if impact:
            out += [impact, ""]
        out += _table(
            [r["rule"], r["removed"], r["removed_err"], r["without"]],
            [
                [
                    e.rule_id,
                    count(e.removed_requests, lang),
                    count(e.removed_errors, lang),
                    pct(e.error_rate_without_rule, lang),
                ]
                for e in ind.exclusions
            ],
        )
        out.append("")
    if burn is not None:
        out += _table(
            [r["tier"], r["windows"], r["factor"], r["short"], r["long"], r["fired"]],
            [
                [
                    num(str(t.tier), lang),
                    f"{t.long}/{t.short}",
                    num(f"{t.factor:g}", lang),
                    burn_x(t.short_burn, lang) if t.evaluable else t.note,
                    f"{burn_x(t.long_burn, lang)} ({t.long_source})" if t.evaluable else "—",
                    yes_no(t.fired),
                ]
                for t in burn.tiers
            ],
        )
        out.append("")
        out.append(f"- {r['assumption']}: {burn.long_window_assumption}")
        if burn.budget is not None:
            out.append(
                f"- {r['budget']}: {pct(burn.budget.consumed_fraction, lang)} "
                f"({count(burn.budget.consumed_errors, lang)} / {count(burn.budget.allowed_errors, lang)}), "
                f"{r['remaining']} {pct(burn.budget.remaining_fraction, lang)}"
            )
        out.append("")

    a = detail.attribution
    if a is not None:
        out += [f"## {r['cause']}", "", *cause_sentences(detail, lang), ""]
        if a.narrative:
            out += [f"> {_single_line(a.narrative, 600)}", ""]
        if a.cause is not None and a.cause.fields:
            out += [f"**{r['fields']}**", ""]
            out += [f"- {f.field}: {f.previous_value} → {f.current_value} ({f.revision_id})" for f in a.cause.fields]
            out.append("")
        if a.distinguishing_signal is not None:
            s = a.distinguishing_signal
            out += [f"- {s.name} ({s.evidence_id}): {s.why}"]
        out += [f"- {r['evidence']}: {', '.join(a.evidence.all_ids()) or r['none']}", ""]
        for key, items in (("ruled_out", a.ruled_out), ("missing", a.missing_evidence), ("unknowns", a.unknowns)):
            if items:
                out += [f"**{r[key]}**", "", *[f"- {phrase(item, lang)}" for item in items], ""]

    blast = detail.blast_radius
    if blast is not None:
        out += [f"## {r['blast']}", ""]
        out += _table([r["service"], r["role"]], [[s.service, label(s.role, lang)] for s in blast.services])
        out.append("")
        if blast.routes:
            out += _table(
                [r["route"], r["requests"], r["errors"], r["error_rate"]],
                [
                    [x.route, count(x.requests, lang), count(x.errors, lang), pct(x.error_rate, lang)]
                    for x in blast.routes
                ],
            )
            out.append("")

    plan = detail.plan
    if plan is not None:
        out += [f"## {r['plan']}", ""]
        sentence = plan_sentence(detail, lang)
        if sentence:
            out += [sentence, ""]
        if plan.considered:
            out += [f"**{r['considered']}**", ""]
            out += [
                f"- {_LADDER[lang].get(c.ladder_level.value, c.ladder_level.value)}: {c.reason}"
                for c in plan.considered
            ]
            out.append("")
        for action in plan.actions:
            out += [
                f"**{action.id}** `{action.ladder_level.value}` → {action.target} "
                f"({label(action.idempotency_class, lang)}; {action.reversibility.how}; {action.blast_radius})",
                "",
            ]
            if action.gates:
                out += _table(
                    [r["gate"], r["verdict"], r["reason"]],
                    [[g.gate, label(g.verdict, lang), g.reason] for g in action.gates],
                )
                out.append("")

    v = detail.verification
    if v is not None:
        out += [f"## {r['verification']}", ""]
        out += [
            f"- {r['recovered']}: {yes_no(v.recovered)}" + (f" ({r['simulated']})" if v.simulated else ""),
            f"- {r['cause_removed']}: {yes_no(v.cause_removed)}",
            f"- {r['symptom_resolved']}: {yes_no(v.symptom_resolved)}",
            f"- {r['error_rate']}: {pct(v.error_rate_after, lang)}",
            "",
        ]
    cl = detail.closure
    if cl is not None:
        out += [
            f"## {r['closure']}",
            "",
            f"- {r['closed_by']}: {cl.closed_by} ({cl.role.value}), {bst(cl.at, lang, True)} BST",
            f"- {r['budget']}: {pct(cl.budget_consumed_fraction, lang)}",
            f"- {_single_line(cl.recovery_note, 300)}",
            "",
        ]

    if events:
        out += [f"## {r['timeline']}", ""]
        out += [
            f"- {bst(e.at, lang)} BST `{e.event_type.value}` {e.actor} ({e.role}): {_single_line(e.note, 200)}"
            for e in events
        ]
        out.append("")

    if a is not None and a.injection_flags:
        out += [f"## {r['flagged']}", "", "```text"]
        out += [f"{f.evidence_id}: {_single_line(f.excerpt, 300)}" for f in a.injection_flags]
        out += ["```", ""]

    if detail.labels:
        out += [f"## {r['labels']}", "", *[f"- {k}: {v}" for k, v in detail.labels.items()], ""]
    out.append(f"_{r['footer'].format(time=bst(now or datetime.now(timezone.utc), lang, True))}_")
    return "\n".join(out)

"""The phone notifications and the "Ask the author" draft (signature move 8)."""

from __future__ import annotations

from typing import Any

from cha_bagan.core.models import AuthorKind, IncidentDetail

from .narrative import cause_sentences, impact_sentence, plan_sentence
from .words import _lang, _single_line, bst, label, num, pct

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

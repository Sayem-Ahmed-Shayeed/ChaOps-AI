"""The shared wording: English and Bangla sentences, labels and fixed phrases, and the number and time format."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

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

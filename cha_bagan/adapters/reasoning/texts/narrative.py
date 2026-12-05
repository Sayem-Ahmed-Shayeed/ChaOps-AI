"""The incident explained in plain words, in English or Bangla (signature move 1)."""

from __future__ import annotations

from cha_bagan.core.models import AttributionStatus, IncidentDetail, Wording

from .words import _LADDER, _T, _lang, burn_x, count, label, num, pct, phrases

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

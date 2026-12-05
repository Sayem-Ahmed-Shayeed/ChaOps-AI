"""Ask Sardar: a read-only answer to a question about one incident. Owner: Tomal.

It only reads: the stored incident, its explanation and its newest history events. It writes nothing,
appends no event and has no tool that acts. Claude answers when the platform's reasoning adapter is
`llm`; with `rules` or `fault`, or when Claude fails, the rules answer from the stored fields does.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from cha_bagan.adapters.reasoning.chat import (
    ChatReasoning,
    chat_request,
    check_answer,
    incident_context,
    incident_evidence_ids,
    incident_record_ids,
)
from cha_bagan.adapters.reasoning.texts import incident_narrative
from cha_bagan.adapters.reasoning.texts.chat import rules_answer
from cha_bagan.adapters.resilience import breaker_for, bulkhead_for, retry_budget_for
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.app.decode import from_json
from cha_bagan.app.settings_values import agent_config
from cha_bagan.core.config import ReasoningConfig
from cha_bagan.core.models import IncidentDetail
from cha_bagan.core.ports import Reasoning, ReasoningUnavailable

log = logging.getLogger("cha_bagan.chat")


def make_chat_reasoning(config: ReasoningConfig) -> Reasoning:
    """Claude for one answer, behind the same breaker, bulkhead and retry budget as the agent's calls."""
    return ChatReasoning(
        config, breaker=breaker_for("llm"), bulkhead=bulkhead_for("llm"), retry_budget=retry_budget_for("llm")
    )


def _rules(detail: IncidentDetail, question: str, lang: str, why: str | None = None) -> dict[str, Any]:
    answer = rules_answer(detail, question, lang)
    notes = [n for n in (why, answer.note) if n]
    return {
        "answer": answer.text,
        "source": "rules",
        "evidence_ids": answer.evidence_ids,
        "note": " ".join(notes) or None,
    }


def ask(
    store: Store, stored: dict[str, Any], question: str, history: Sequence[tuple[str, str]], lang: str
) -> dict[str, Any]:
    """The answer, its source ("claude" or "rules"), the evidence IDs it rests on and a note when needed."""
    detail = from_json(IncidentDetail, stored)
    config = agent_config(store).reasoning
    if config.adapter != "llm":
        return _rules(detail, question, lang)

    events = store.incident_events(detail.id)
    context = incident_context(stored, incident_narrative(detail, lang), events)
    request = chat_request(detail, context, question, history, lang)
    try:
        reply = make_chat_reasoning(config).complete(request)
    except ReasoningUnavailable as exc:  # its messages are plain words and never hold the key
        return _rules(detail, question, lang, f"Claude could not answer ({exc}), so this comes from the rules.")
    except Exception as exc:  # a read-only answer must never fail the page
        log.warning("Ask Sardar fell back to the rules after %s", type(exc).__name__)
        return _rules(detail, question, lang, "Claude could not answer, so this comes from the rules.")

    text, evidence_ids, dropped = check_answer(
        reply.text or "",
        incident_evidence_ids(detail),
        lambda i: store.evidence(detail.run_id, i) is not None,
        incident_record_ids(stored),
    )
    if not text:
        return _rules(detail, question, lang, "Claude gave no answer, so this comes from the rules.")
    notes = []
    if dropped:
        notes.append(f"Removed {dropped} evidence reference(s) that this incident's record does not have.")
    if reply.stop_reason == "max_tokens":
        notes.append("The answer was cut short.")
    return {"answer": text, "source": "claude", "evidence_ids": evidence_ids, "note": " ".join(notes) or None}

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

from .narrative import cause_sentences, impact_sentence, incident_narrative, plan_sentence, severity_sentence
from .phone import ask_author_draft, notification_text
from .report import incident_report
from .words import BST, LANGS, bst, burn_x, count, label, num, pct, phrase, phrases

__all__ = [
    "BST",
    "LANGS",
    "ask_author_draft",
    "bst",
    "burn_x",
    "cause_sentences",
    "count",
    "impact_sentence",
    "incident_narrative",
    "incident_report",
    "label",
    "notification_text",
    "num",
    "pct",
    "phrase",
    "phrases",
    "plan_sentence",
    "severity_sentence",
]

"""R2 and R10: name the cause with evidence, or decline (PLAN.md sections 6.4 and 6.5). Owner: Araf.

The rules here are the fallback when the AI is down, the cross-check for every AI proposal,
and what the scorecard runs.
"""

from __future__ import annotations

from datetime import datetime

from .config import SafetyConfig
from .models import Attribution, Candidate, EvidenceBundle, Reading, ServiceInfo, Violation


def rank_candidates(
    evidence: EvidenceBundle,
    directory: dict[str, ServiceInfo],
    now: datetime,
    reading: Reading,
) -> list[Candidate]:
    """Every change in scope, ranked. A change whose field cannot explain the failure type ranks last.

    TODO(Araf). Never rank by recency alone and never match a service by a similar name.
    """
    raise NotImplementedError("rank_candidates: see PLAN.md section 6.4")


def attribute(
    evidence: EvidenceBundle,
    directory: dict[str, ServiceInfo],
    now: datetime,
    reading: Reading,
    safety: SafetyConfig,
) -> Attribution:
    """The rules-only attribution.

    TODO(Araf). Rules from PLAN.md section 6.5:
    - Name the object, field, old value, new value and change event, or decline.
    - An attributed cause needs at least one metric, one log line and one span from this run.
      Without them the wording is "correlated_with" and the incident goes to review.
    - When one commit changes two fields, `cause.field` is the pool limit and `cause.fields`
      lists both.
    - Fill `ruled_out`, `missing_evidence`, `unknowns` and `sources_searched`.
    - Author kind: bot and service-account patterns and our own identities come from `safety`.
      If the run lists `human_principals`, use that list.

    Check: scenario A names DestinationRule/ledger-service, field
    trafficPolicy.connectionPool.tcp.maxConnections, 200 to 20, commit a41f9c2, and rules out
    the older revision on the same field.
    """
    raise NotImplementedError("attribute: see PLAN.md section 6.5")


def validate_attribution(proposal: Attribution, evidence: EvidenceBundle) -> list[Violation]:
    """Cross-check an AI proposal against the data. An empty list means it is acceptable.

    TODO(Araf). Check that every evidence ID exists in this run, that the cause names a change
    that exists, and that the changed field can explain the failure type (mechanisms.py).
    """
    raise NotImplementedError("validate_attribution: see PLAN.md section 6.5")

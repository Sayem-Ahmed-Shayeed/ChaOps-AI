"""Shared helpers for the agent tests (PLAN.md sections 8 and 12.7). Owner: Muhon."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from cha_bagan.adapters.config_files import load_agent, load_slo
from cha_bagan.adapters.fixtures.part1 import LoadedRun, load_part1
from cha_bagan.core.agent import AgentContext, evidence_toolbox, load_prompts, run_agent
from cha_bagan.core.config import AgentConfig
from cha_bagan.core.models import AgentOutcome, AgentRole, AgentStep
from cha_bagan.core.ports import ReasoningReply, ReasoningRequest, ToolCall
from cha_bagan.paths import REPO_ROOT, fixtures_dir

INCIDENT = "INC-0001"


class FakeClock:
    def __init__(self, now: datetime) -> None:
        self.t = now

    def now(self) -> datetime:
        return self.t


class ScriptedReasoning:
    """A model stand-in: each role gets its own list of replies, served in order."""

    name = "claude"

    def __init__(
        self, script: dict[AgentRole, list[Callable[[ReasoningRequest], ReasoningReply] | ReasoningReply]]
    ) -> None:
        self.script = {role: list(replies) for role, replies in script.items()}
        self.requests: list[ReasoningRequest] = []

    def complete(self, request: ReasoningRequest) -> ReasoningReply:
        self.requests.append(request)
        role = AgentRole(request.system.splitlines()[0].strip("[]").split(":")[1])
        replies = self.script.get(role) or []
        if not replies:
            return text_reply({"incident_id": request.incident_id, "summary": "nothing more"})
        reply = replies.pop(0)
        return reply(request) if callable(reply) else reply


def text_reply(value: dict[str, Any] | str) -> ReasoningReply:
    return ReasoningReply(text=value if isinstance(value, str) else json.dumps(value), tokens_in=100, tokens_out=50)


def call_reply(*calls: tuple[str, dict[str, Any]]) -> ReasoningReply:
    return ReasoningReply(
        text=None,
        tool_calls=[ToolCall(id=f"tu-{i}-{name}", name=name, arguments=args) for i, (name, args) in enumerate(calls)],
        stop_reason="tool_use",
        tokens_in=200,
        tokens_out=80,
    )


def attribution_a(incident_id: str = INCIDENT, **overrides: Any) -> dict[str, Any]:
    """A correct attribution for corrected scenario A, in the shape of the propose_attribution tool."""
    value = {
        "incident_id": incident_id,
        "status": "attributed",
        "failure_mode": "pool_overflow",
        "victim_service": "payments-api",
        "constrained_service": "ledger-service",
        "distinguishing_signal": {
            "name": "envoy_cluster_upstream_rq_pending_overflow",
            "evidence_id": "MET-A4",
            "why": "it counts the 503s with flag UO at reporter=source while ledger-service is healthy",
        },
        "cause": {
            "object_kind": "DestinationRule",
            "object_name": "ledger-service",
            "field": "trafficPolicy.connectionPool.tcp.maxConnections",
            "previous_value": "200",
            "current_value": "20",
            "change_ref": "a41f9c2",
            "revision_ids": ["CFG-014", "CFG-014b"],
        },
        "intent": {"reading": "unclear", "reasons": ["the message says hotfix, not the EMERGENCY- pattern"]},
        "ruled_out": [
            "ledger-service pod failure: 8 replicas ready (MET-A8), ledger serves 200s (SPN-A5)",
            "older revision 7c21e0b (CFG-009) raised the limit, a raise cannot cause an overflow",
        ],
        "evidence": {
            "metrics": ["MET-A3", "MET-A4", "MET-A7"],
            "logs": ["LOG-A1"],
            "spans": ["SPN-A3"],
            "revisions": ["CFG-014", "CFG-014b"],
        },
        "missing_evidence": [],
        "unknowns": ["why the cap was applied during the freeze"],
        "sources_searched": ["git"],
        "narrative": "payments-api is the victim. Its sidecar refuses calls to ledger-service because commit a41f9c2 cut the pool limits. 14.2% of requests fail.",
    }
    value.update(overrides)
    return value


def plan_a(incident_id: str = INCIDENT, **overrides: Any) -> dict[str, Any]:
    value = {
        "incident_id": incident_id,
        "ladder_level": "roll_back",
        "action": "open_revert_pr",
        "target": "DestinationRule/ledger-service",
        "field": "trafficPolicy.connectionPool.tcp.maxConnections",
        "to_value": "200",
        "evidence": ["MET-A4", "LOG-A1", "SPN-A3", "CFG-014"],
        "idempotency_key": "revert-ledger-maxconn",
        "also_set": [{"field": "trafficPolicy.connectionPool.http.http1MaxPendingRequests", "to_value": "1024"}],
        "rationale": "restore the last known good pool limits of commit a41f9c2",
    }
    value.update(overrides)
    return value


def happy_script(incident_id: str = INCIDENT) -> dict[AgentRole, list[ReasoningReply]]:
    return {
        AgentRole.TRIAGE: [
            text_reply({"incident_id": incident_id, "summary": "users hurt, flag UO", "hypothesis": "pool_overflow"})
        ],
        AgentRole.ATTRIBUTION: [
            call_reply(("query_logs", {"service": "payments-api", "contains": "overflow", "trace_id": None})),
            call_reply(("propose_attribution", attribution_a(incident_id))),
            text_reply({"incident_id": incident_id, "summary": "commit a41f9c2 cut the ledger pool"}),
        ],
        AgentRole.PLANNER: [
            call_reply(("propose_plan", plan_a(incident_id))),
            text_reply({"incident_id": incident_id, "summary": "roll back a41f9c2 through Git"}),
        ],
        AgentRole.VERIFIER: [
            text_reply(
                {"incident_id": incident_id, "summary": "consistent", "agree": True, "concerns": [], "question": None}
            )
        ],
    }


@pytest.fixture
def agent_config() -> AgentConfig:
    return load_agent()


@pytest.fixture
def run_a() -> LoadedRun:
    return load_part1(fixtures_dir() / "corrected" / "scenario-A.compact.json", "RUN-A")


@pytest.fixture
def ctx_a(run_a: LoadedRun) -> AgentContext:
    return AgentContext(
        INCIDENT,
        "RUN-A",
        "4,260 of 30,000 user requests failed (14.2%), burn 142x",
        run_a.evidence,
        safety=load_slo().safety,
    )


@pytest.fixture
def clock_a(run_a: LoadedRun) -> FakeClock:
    return FakeClock(run_a.run.window_end)


@pytest.fixture
def run(agent_config: AgentConfig, clock_a: FakeClock) -> Callable[..., AgentOutcome]:
    """Run the agent with the repo's config and prompts. Keyword overrides pass through."""

    def _run(ctx: AgentContext, reasoning: Any, **overrides: Any) -> AgentOutcome:
        steps: list[AgentStep] = overrides.pop("steps", [])
        kwargs: dict[str, Any] = dict(
            toolbox=evidence_toolbox(ctx, agent_config.tools, clock_a.now),
            budgets=agent_config.budgets,
            autonomy=agent_config.autonomy,
            tools=agent_config.tools,
            clock=clock_a,
            on_step=steps.append,
            should_stop=lambda: False,
            prompts=load_prompts(REPO_ROOT / "prompts"),
        )
        kwargs.update(overrides)
        return run_agent(ctx, reasoning, **kwargs)

    return _run


FAULTS_FILE: Path = fixtures_dir() / "agentic" / "llm-faults.json"

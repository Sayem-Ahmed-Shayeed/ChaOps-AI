"""The agent settings in force: config/agent.yaml with the API's changes on top. Owner: Tomal."""

from __future__ import annotations

from dataclasses import replace

from cha_bagan.adapters.config_files import load_agent
from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.core.config import AgentConfig
from cha_bagan.core.models import AutonomyLevel


def agent_config(store: Store) -> AgentConfig:
    agent = load_agent()
    changed = store.get_setting("settings") or {}
    autonomy = agent.autonomy
    autonomy = replace(
        autonomy,
        kill_switch=changed.get("kill_switch", autonomy.kill_switch),
        default=AutonomyLevel(changed.get("autonomy_default", autonomy.default)),
        per_action=autonomy.per_action
        | {k: AutonomyLevel(v) for k, v in (changed.get("autonomy_per_action") or {}).items()},
    )
    reasoning = replace(agent.reasoning, adapter=changed.get("reasoning_adapter", agent.reasoning.adapter))
    return replace(agent, autonomy=autonomy, reasoning=reasoning)

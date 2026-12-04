"""The three adapters behind the Reasoning port (PLAN.md section 8.2). Owner: Muhon.

claude.py  Claude Haiku 5.5 with strict tools
rules.py   deterministic, wraps the Brain's functions. The fallback and what the scorecard runs
fault.py   replays fixtures/agentic/llm-faults.json as raw model output (scenario R)

The active adapter is chosen in config/agent.yaml (reasoning.adapter) or through PUT /api/settings.
"""

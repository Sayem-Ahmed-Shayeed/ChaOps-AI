# ADR 3: Guardrails are code outside the model

- Status: accepted
- Owner: Muhon
- Date: 4 December 2026

## Context

Model output can be malformed, can cite evidence that does not exist, can ask for a forbidden action and can repeat itself (scenario R). Text inside logs and commit messages can try to instruct the agent (scenario Q). A prompt cannot guarantee any of this away.

## Decision

Five layers of plain code check every step: input, output, tool, policy and budget (`cha_bagan/core/guardrails.py`). The model proposes. The safety gates in `cha_bagan/core/gates.py` decide what may run. The agent has no shell and no raw cluster write, only the allowlisted tools. Every rejection is recorded with its layer. When the model is unavailable, a rules adapter takes over and the incident is flagged.

## Consequences

To be completed: which layer caught each scenario R output, and one limitation we observed.

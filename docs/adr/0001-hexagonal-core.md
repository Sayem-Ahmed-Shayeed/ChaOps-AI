# ADR 1: A hexagonal core with ports and adapters

- Status: accepted
- Owner: Araf
- Date: 4 December 2026

## Context

The statement requires a ports-and-adapters architecture (section 19). Judges will ask us to swap one adapter and run the same incident again. Four people also need to build in parallel without waiting for each other.

## Decision

`cha_bagan/core/` holds all decisions and imports only the Python standard library and itself. Everything outside (telemetry, the model, the cluster, Git, the database, the clock) is reached through a port in `cha_bagan/core/ports.py` and implemented in `cha_bagan/adapters/`. The active adapter is a setting in `config/app.yaml` and `config/agent.yaml`. `tests/architecture/test_core_imports.py` fails the build when the core imports anything else.

## Consequences

To be completed with what we observed: which adapters were swapped live, and what the rule cost us.

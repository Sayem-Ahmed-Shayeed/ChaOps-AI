# ADR 1: A hexagonal core with ports and adapters

- Status: accepted
- Owner: Araf
- Date: 4 December 2026

## Context

The statement requires a ports-and-adapters architecture (section 19). Judges will ask us to swap one adapter and run the same incident again. Four people also need to build in parallel without waiting for each other.

## Decision

`cha_bagan/core/` holds all decisions and imports only the Python standard library and itself. Everything outside (telemetry, the model, the cluster, Git, the database, the clock) is reached through a port in `cha_bagan/core/ports.py` and implemented in `cha_bagan/adapters/`. The active adapter is a setting in `config/app.yaml` and `config/agent.yaml`. `tests/architecture/test_core_imports.py` fails the build when the core imports anything else.

## Consequences

Updated 4 December 2026, from what we built.

What the rule gave us:

- **The whole rules pipeline runs with no API, no database and no model.** `cha_bagan/scorecard/` calls the core functions in pipeline order on every fixture: error rate, burn, failure type, cause, blast radius, severity, plan, the nine gates and the recovery verdict. It checks them against `vendor/pset/tests/acceptance/`. The scorecard passed with 0 failures on the shipped fixtures and on fixtures regenerated with another seed, before the backend had wired the later stages.
- **One decision, many sources.** The recovery verdict (`core/recovery.py`) takes a plain timeline of error rates. The same code judges the simulator's data after a fix, and the run's own requests, which is how H's "worse after our action" is detected. Attribution on 72-hour data (`core/attribution72h.py`) takes an `EvidenceBundle`, so it does not care which loader built it.
- **The core never reads a clock.** "Now" is passed in (the scenario clock), so "changed 22 minutes ago" is reproducible in tests and during the demo.
- **Swappable reasoning.** The reasoning port has three adapters: `llm` (Claude), `rules` and `fault` (scenario R). The setting `agent.reasoning.adapter` chooses one. With no API key the Claude adapter raises `ReasoningUnavailable` at once and the rules take over, so every incident is still analysed and flagged "AI unavailable".
- **A rules cross-check for the model.** `validate_attribution` in the core rejects a proposal that cites evidence IDs not in the run, or a setting that cannot cause the observed failure type.
- **Parallel work.** The brain, the agent, the backend and the UI were built on separate branches against `models.py` and `ports.py`. Shared shapes only gained fields with defaults, so merges did not break each other.

What the rule cost us:

- **Two adapters are only settings so far.** `telemetry: live` and `remediation: git` are ports with one implementation each (the fixture loader and the simulator). The live swap we can show is the reasoning adapter.
- **The core was ready before the app used it.** The rules ran end to end in the scorecard hours before `app/pipeline.py` called the later stages. Until then the UI showed only the error rate and the burn.
- **A temporary reader.** The Part II loader (`load_part2`) was not built when the 72-hour attribution was, so `cha_bagan/scorecard/part2_reader.py` reads those files for the tests and the scorecard. It should become, or call, the real loader.
- **No YAML or HTTP in the core.** Config files are read by an adapter and passed to the core as plain dicts, and every check of a config value lives in `core/config.py`.

`tests/architecture/test_core_imports.py` still passes: the core imports only the standard library and itself.

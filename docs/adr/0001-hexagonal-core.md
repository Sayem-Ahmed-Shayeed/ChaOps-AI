# ADR 1: A hexagonal core with ports and adapters

- Status: accepted
- Owner: Araf
- Date: 4 December 2026

## Context

The statement requires a ports-and-adapters architecture (section 19). Judges will ask us to swap one adapter and run the same incident again. Four people also need to build in parallel without waiting for each other.

## Decision

`cha_bagan/core/` holds all decisions and imports only the Python standard library and itself. Everything outside (telemetry, the model, the cluster, Git, the database, the clock) is reached through a port in `cha_bagan/core/ports.py` and implemented in `cha_bagan/adapters/`. The active adapter is a setting in `config/app.yaml` and `config/agent.yaml`. `tests/architecture/test_core_imports.py` fails the build when the core imports anything else.

## Consequences

Updated 4 December 2026, from what we built. Checked against the code at 9:20 PM.

What the rule gave us:

- **The whole rules pipeline runs with no API, no database and no model.** `cha_bagan/scorecard/` calls the core functions in pipeline order on every fixture: error rate, burn, failure type, cause, blast radius, severity, plan, the nine gates and the recovery verdict. It checks them against `vendor/pset/tests/acceptance/`. The scorecard passed with 0 failures on the shipped fixtures and on fixtures regenerated with another seed, before the backend had wired the later stages.
- **One decision, many sources.** The recovery verdict (`core/recovery.py`) takes a plain timeline of error rates. The same code judges the simulator's data after a fix, and the run's own requests, which is how H's "worse after our action" is detected. Attribution on 72-hour data (`core/attribution72h.py`) takes an `EvidenceBundle`, so it does not care which loader built it.
- **The Brain never reads a clock.** "Now" is passed in (the scenario clock), so "changed 22 minutes ago" is reproducible in tests and during the demo. One exception in the core: `events_for_step` in `core/agent.py` stamps an agent step that carries no time with the wall clock.
- **Swappable reasoning.** The reasoning port has three adapters: `llm` (Claude), `rules` and `fault` (scenario R). The setting `reasoning.adapter` in `config/agent.yaml` chooses one. With no API key the Claude adapter raises `ReasoningUnavailable` at once and the rules take over, so every incident is still analysed and flagged "AI unavailable".
- **A rules cross-check for the model.** `validate_attribution` in the core rejects a proposal that cites evidence IDs not in the run, or a setting that cannot cause the observed failure type.
- **Swappable telemetry.** `adapters.telemetry: live` reads Prometheus, Loki and Tempo behind the OpenTelemetry Collector (`adapters/telemetry_live/`). When the stack does not answer, the recorded files are used through the same three ports, and the platform page says so.
- **Git through a port.** For a fix through Git (R11) the core decides the edit (`saga.choose_git_edit`) and runs the saga (`saga.git_fix_saga`) against the `GitRemote` port. The core never runs `git`. The tests drive the whole saga against an in-memory repo, so the steps, the undo in reverse and the stale-fix check were proved before any adapter existed.
- **Parallel work.** The brain, the agent, the backend and the UI were built on separate branches against `models.py` and `ports.py`. Shared shapes only gained fields with defaults, so merges did not break each other.

What the rule cost us:

- **One adapter is still only a setting.** `remediation: git` has its port and its saga in the core, but no adapter yet (Tomal), so Settings offers only the simulator. Every fix runs in the simulator and is labelled simulated.
- **The core was ready before the app used it.** The rules ran end to end in the scorecard hours before `app/pipeline.py` called the later stages. Until then the UI showed only the error rate and the burn.
- **Two readers of the Part II files.** The 72-hour attribution was built before the loader, so `cha_bagan/scorecard/part2_reader.py` reads those files for the Brain's tests and the scorecard. The platform now uses the real loader (`adapters/fixtures/part2.py`, `load_part2`). The two could drift, so `tests/core/test_part2_reader.py` checks that they read the same counters, changes, spans and logs from every Part II file. The reader should still become a call to the loader.
- **No YAML or HTTP in the core.** Config files are read by an adapter and passed to the core as plain dicts, and every check of a config value lives in `core/config.py`.

`tests/architecture/test_core_imports.py` still passes: the core imports only the standard library and itself.

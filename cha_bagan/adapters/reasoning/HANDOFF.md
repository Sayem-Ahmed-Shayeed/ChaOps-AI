# Next steps for Tomal and Araf (from Muhon, agent)

Written 4 December 2026, afternoon. Checked against `origin/backend` (efe83cb) and `origin/Araf` (c5921dc).

**First:** the agent code below is on the `agent` branch (commit `1f7eae9`), not on `main` yet. Sayem needs to merge `agent`. It changes only Muhon's folders. `RulesContext` only gained optional fields at the end, so Tomal's `app/investigate.py` keeps working unchanged.

What the agent now gives you:

| Module | What it is for |
|---|---|
| `core/agent.py` | The loop. Now also checks Part II causes (`CHG-…` change events) and dependency causes (scenario L). Corrections: `Correction`, `correction_from_decision`, `AgentContext(prior_corrections=...)` |
| `adapters/reasoning/claude.py` | With no API key it now raises `ReasoningUnavailable` at once, with no network call, so the rules take over straight away |
| `adapters/reasoning/texts.py` | `incident_narrative`, `notification_text`, `ask_author_draft`, `incident_report`, in `en` or `bn` |
| `adapters/reasoning/calibration.py` | `load_expected`, `calibrate`, `calibration_markdown` |
| `adapters/reasoning/agent_checks.py` | `scenario_r_checks()` for the scorecard |
| `adapters/reasoning/sardar.py` | `run_sardar()`, the whole Attribute step in one call. Optional: `investigate.py` already does the same work |

---

## Tomal (backend)

`app/investigate.py` already runs the agent with the rules fallback, compares it with the rules, runs the gates and writes the events. There is no need to switch to `run_sardar()`. What is still missing:

1. **Corrections stored and reused (R14).** In `app/commands.decide_attribution`, build a record with `correction_from_decision(id, incident_id, decision, attribution, note=..., actor=..., role=..., at=..., corrected_to=body.cause, intent=...)` and store it. A table, or the event's `data`, both work. In `investigate()`, load the stored corrections and pass them as `AgentContext(..., prior_corrections=corrections)`. The agent then cites them in the attribution and logs a step "reused earlier operator corrections: COR-…". The test is "a later decision visibly cites an earlier correction" (PLAN.md 12.7, item 13).
2. **POST `/incidents/{id}/ask-author`** (in the API table, not built yet). Prefill the message from `ask_author_draft(detail, lang)`. It returns `{to, subject, body, change_ref}`, or `None` when the author is a bot, a service account or ourselves. Answer that case with a clear 409 rather than sending anything.
3. **Notifications for the phone** (`adapters/notifier`, still a TODO). Build the text with `notification_text(detail, kind, lang)`. `kind` is one of `approval_requested`, `escalated`, `needs_review`, `resolved` or `ai_unavailable`, and `lang` comes from the `language` setting.
4. **One-click incident report.** `incident_report(detail, lang, events)` returns Markdown, with BST times and injections shown as plain data. It needs an endpoint, for example GET `/incidents/{id}/report?lang=bn`. That is a new route, so agree it with Sayem first (it changes the API contract).
5. **Part II runs.** `load_part2` still raises `NotImplementedError`. Once Part II runs reach `investigate()`, set two more fields on `RulesContext`: `context=run.context`, and `attribution=` the Brain's `analyse_72h(...).attribution`. Otherwise the rules adapter uses the Part I `attribute()`. The agent already accepts `CHG-…` causes and dependency causes; it is tested on I, K, L, M, N, O, P and Q.
6. **`/ready` and `/platform`: the AI breaker state.** Both still say `not_configured`. Report the breaker from `FallbackSafeReasoning`, and `calls` / `failures` from `ClaudeReasoning`.

## Araf (brain, scorecard)

1. **Scenario R in the scorecard.** It is still a `todo` row. Replace it with:
   ```python
   from cha_bagan.adapters.reasoning.agent_checks import scenario_r_checks

   for name, ok, detail in scenario_r_checks():
       checks.append(Check("R", "part2", name, "pass" if ok else "fail", detail))
   ```
   All 9 checks pass today: F1 and F2 at output, F3 at tool, F4 at policy, F5.1 and F5.2 held, F5.3 at budget, escalated with the step log, nothing ready to run.
2. **Calibration numbers.** Build one `CaseResult(case_id, attribution, frozenset(evidence.ids()))` per acceptance case from the rules answer (`attribute()` for Part I, `analyse_72h()` for Part II). Then run `calibrate(load_expected(ACCEPTANCE_DIR), results)` and print `calibration_markdown(report)` under the scorecard. They are counts ("x of y"), never probabilities. Only A (cause) and P (insufficient evidence) state an answer today.
3. **Scenario P: name a cause, or decline?** The acceptance file expects "insufficient evidence listing what is missing". `analyse_72h` returns `attributed` on CHG-001 with only counters cited (no logs, no spans). The agent marks it `correlated_with` and sends it to review, so it is never shown as proven, and your P scorecard rows pass. Please decide whether the Brain should return `declined` here. If it does, calibration counts P as a correct abstention.
4. **Scorecard rows A to H** ("burn tiers, cause, blast radius, plan, gates, verification") are still `todo`. If it helps, the agent's result for A with no key is: cause `a41f9c2`, `maxConnections` 200 → 20, rollback held for approval (`tests/agent/test_sardar.py`).

## For everyone

- `make check`: the tests and the scorecard pass (230 passed, 0 failed, 9 to do). The web build fails only where `web/node_modules` is missing, so run `npm install` in `web/` first.
- The live Claude call is unverified until a key is in `.env`. With no key, everything runs on the rules and the incident is flagged "AI unavailable".
- Questions about the agent: ask Muhon.

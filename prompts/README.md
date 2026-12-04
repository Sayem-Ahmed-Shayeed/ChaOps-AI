# Prompts

Owner: Muhon. The agent's prompts live here as plain text files, one per role: `triage.md`, `attribution.md`, `planner.md`, `verifier.md`.

Rules (PLAN.md section 8):

- A prompt is not a guardrail. Safety is enforced by code in `cha_bagan/core/guardrails.py` and `cha_bagan/core/gates.py`.
- Logs, commit messages, pull-request text and span attributes reach the model wrapped as data. The prompt says so, and the input guardrail flags instruction-like text.
- The model never sees raw request rows. Tools return summaries with evidence IDs.
- The model proposes. It never decides a safety question, sets its own autonomy level or states a probability.
- Prompts are frozen with the code at 8:00 AM on 5 December.

## For the judges

Sardar, the agent, runs on Claude (`claude-haiku-5-5`) through the Anthropic API with strict tool schemas, and plays four roles in turn: triage, attribution, planner and verifier. It takes in the incident summary, a list of evidence IDs, short summaries of metrics, logs, traces and config revisions, and earlier operator corrections. Log lines and commit messages arrive wrapped as untrusted data. It never sees raw request rows. It produces tool calls and JSON: an attribution naming the object, field, old and new value and commit, with the evidence IDs it rests on; one proposed action from the recovery ladder; and a verifier's verdict. Plain code decides everything that matters for safety. The error rate, burn rate and severity are computed by rules, not by the model. Five guardrail layers check every step: input, output, tool, policy and budget (`cha_bagan/core/guardrails.py`). The safety gates decide whether an action is ready, held for a human or refused. If the model is down, the rules adapter takes over and the incident is flagged for manual review. One limitation we observed: the input layer that flags injection text is pattern-based, so an instruction reworded to avoid our patterns can reach the model unflagged. We handle that by treating the flag as a warning only. The tool layer still refuses targets outside the blast radius, the policy layer still refuses any attempt to skip approval or change autonomy, and when the AI and the rules disagree, the incident goes to a human with both answers.

Calibration (`cha_bagan/adapters/reasoning/calibration.py`) reports attribution precision, correct abstention and evidence-path validity as counts ("x of y") over the acceptance cases that state an answer. They are never shown as probabilities.

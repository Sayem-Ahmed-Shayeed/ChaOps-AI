# Prompts

Owner: Muhon. The agent's prompts live here as plain text files, one per role: `triage.md`, `attribution.md`, `planner.md`, `verifier.md`.

Rules (PLAN.md section 8):

- A prompt is not a guardrail. Safety is enforced by code in `cha_bagan/core/guardrails.py` and `cha_bagan/core/gates.py`.
- Logs, commit messages, pull-request text and span attributes reach the model wrapped as data. The prompt says so, and the input guardrail flags instruction-like text.
- The model never sees raw request rows. Tools return summaries with evidence IDs.
- The model proposes. It never decides a safety question, sets its own autonomy level or states a probability.
- Prompts are frozen with the code at 8:00 AM on 5 December.

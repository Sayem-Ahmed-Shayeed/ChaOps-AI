# Prompt caching for Claude calls

Every Claude call used to send the whole prompt again: the tool list, the role's instructions and the incident brief. Now each call asks the API to cache that prefix.

## What is on

- `ClaudeReasoning._create` (in `cha_bagan/adapters/reasoning/claude.py`) adds the top-level field `cache_control: {"type": "ephemeral"}` to every `messages.create` call. Sardar's `ChatReasoning` goes through the same method, so its questions are covered too.
- The installed `anthropic` SDK (2.17.0 in `uv.lock`) takes `cache_control` as a keyword of `messages.create`, so no `extra_body` is needed. The API then puts the breakpoint on the last cacheable block and moves it forward as the conversation grows, which suits the 12-call agent loop.
- The cache covers the prefix in the order tools, system, messages. Prompts below the model's minimum size (512 tokens for Haiku 5.5) are not cached, and no error is raised.

## What must stay stable

- The tool list is built in a fixed order from `PHASE_TOOLS`, and the tool descriptions are constants.
- The system prompt is one file per role, with no time, request ID or step counter in it. Sardar's system prompt changes only with the answer language.
- Anything that changes from call to call sits in the messages. The agent's incident brief is the first user message of a phase and does not change within that phase.

## What is recorded

- `usage.cache_creation_input_tokens` becomes `cache_write_tokens` and `usage.cache_read_input_tokens` becomes `cache_read_tokens` on `ReasoningReply` (`cha_bagan/core/ports.py`).
- Each agent step carries both numbers next to `tokens_in` and `tokens_out` (`cha_bagan/core/models/steps.py`). Only the first step of a reply carries them, as with the other token counts. The step log is the `agent_step` history event, which stores the whole step.
- A response without the cache fields counts as zero. A non-integer value also counts as zero.
- The budget still counts `tokens_in + tokens_out` only, so the caching change does not move any budget limit.
- There is no `/api/metrics` token counter in the code, so none was added. Sardar's answers do not store token usage, so their cache numbers are only on the reply object.

## Prices

Cache reads cost 0.1 times the base input price. Writes with the 5-minute lifetime cost 1.25 times. A cache hit is cheaper than a full resend, and a miss costs a little more than before.

## Tests

`tests/agent/test_prompt_caching.py` uses a fake client and no network. It checks the request field, the recorded numbers, a response without the cache fields, the byte-identical prefix across two calls, and the step records.

## Measured live

One run of scenario A with the Claude adapter on 5 Dec 2026 (a throwaway database, read from `GET /api/incidents/{id}/trajectory`) made 8 calls. Four of them read from the cache: 6,222, 7,943, 5,243 and 6,260 tokens, 25,668 in all. The other four started a new prompt and wrote 4,251, 6,222, 5,243 and 4,902 tokens to the cache. Only 24 input tokens were sent uncached. At 0.1 times the input price, the 25,668 cached tokens cost what about 2,567 full-price tokens would.

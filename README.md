# ChaOps-AI: Sardar, an AI incident commander for a service mesh

Our entry for **CHA-BAGAN OPS AI** at the AI Builders Hackathon 2026 (Metropolitan University, Sylhet, 4 to 5 December 2026).

At two in the morning one number in a config file changes, and 14 of every 100 payments fail. The dashboard blames `payments-api`, which is only the victim. **Sardar** reads the telemetry and the config changes and answers four questions in order: are real users hurt, what exactly broke, how bad is it, and which fix is safe. Code outside the model enforces every safety rule. A human, the **Malik**, approves risky fixes and closes the incident.

**Frozen commit:** `4e0e93a` (5 Dec, 8:36 AM), the last code change on `main` before the code freeze. The commits after it change only this line and the team chat.

> The team plan and the shared contract are in [PLAN.md](PLAN.md).

## Contents

1. [Quick start](#quick-start)
2. [Install as a tool](#install-as-a-tool)
3. [Setup](#setup)
4. [Configuration](#configuration)
5. [Start commands](#start-commands)
6. [Demo roles](#demo-roles)
7. [Data reset and seed steps](#data-reset-and-seed-steps)
8. [A guided demo](#a-guided-demo)
9. [Where to see each requirement](#where-to-see-each-requirement)
10. [AI approach](#ai-approach)
11. [What each of us built](#what-each-of-us-built)
12. [Connecting it to a real company](#connecting-it-to-a-real-company)
13. [Assumptions and readings](#assumptions-and-readings)
14. [Tests and evidence](#tests-and-evidence)
15. [Architecture](#architecture)
16. [External dependencies](#external-dependencies)
17. [Attribution](#attribution)
18. [Known limitations](#known-limitations)
19. [Team](#team)

## Quick start

Four terminals, from the repo root:

```bash
make setup && cp .env.example .env     # once. Put your Anthropic key in .env, or leave it: the rules answer without it
make api                               # terminal 1: the API on http://localhost:8001
make worker                            # terminal 2: the worker
make web                               # terminal 3: the web app on http://localhost:5173
```

Open http://localhost:5173, set the **Mock / Live** switch in the top bar to **Live**, go to **Scenarios** and press **Run corrected** on A. The incident appears on the board within a few seconds (about 40 s with Claude).

## Install as a tool

Sardar also installs as one command, `sardar`, with no clone, no `make` and no Node. You need only [uv](https://docs.astral.sh/uv/):

```bash
uv tool install --compile-bytecode git+https://github.com/Sayem-Ahmed-Shayeed/ChaOps-AI
sardar investigate A     # loads scenario A and prints the four answers in the terminal
sardar up                # the API, the worker and the web app on http://localhost:8001, and opens the browser
```

| Command | What it does |
|---|---|
| `sardar investigate <id>` | Loads a scenario as a new run and prints the answers: are real users hurt, what exactly broke, how bad it is, which fix is safe, with every safety gate. Asks whether to confirm the cause. `--ai rules` or `--ai llm` switches the reasoning first, `--confirm` confirms without asking, `--json` prints the whole incident |
| `sardar up` | Everything on one port, so one terminal replaces the four in [Quick start](#quick-start). The incidents from `investigate` are on its board. `--port` picks another port, `--no-browser` does not open one |
| `sardar ask <incident> <question>` | Ask Sardar, as on the incident page: a read-only answer from the incident's checked record, by Claude with the rules as fallback, with the evidence IDs behind it. `--lang bn` answers in Bangla, `--json` prints the answer as JSON |
| `sardar scenarios` | The scenarios that can be loaded |
| `sardar init` | Asks for the Claude API key (hidden as you type) and the Prometheus, Loki and Tempo addresses, and saves them in the working folder's `.env`. Everything can be left empty: the rules answer without a key, and the recorded data is used without addresses |
| `sardar doctor` | What Sardar will use: the folders, the database, whether a key is set (never the key), the reasoning and telemetry adapters |
| `sardar scorecard` | The same checks as `make scorecard` |
| `sardar reset` | Deletes the local database, after asking |

**Where things are.** An installed copy keeps its settings (`config/`, `prompts/`), `.env` and database in `~/.sardar`, or in the folder that `SARDAR_HOME` names. It fills that folder from the package on its first run, so the settings can be edited there. The recorded scenarios and the built web app ship inside the package. In a clone of this repo, `uv run sardar ...` uses the repo's own folders, exactly like the `make` commands.

**What is real and what is recorded.** The commands run the same pipeline, worker, store and safety gates as the web app, not a second version of them. With addresses set and **Telemetry: Live** chosen on the Settings page, metrics, logs and traces are read from a live Prometheus, Loki and Tempo. Config changes still come from the loaded run, and every fix still runs in the simulator or as a Git commit on a branch, never on a real cluster.

**For the team.** The package carries a copy of the built web app in `cha_bagan/cli/webapp/`. After the last change to `web/`, run `make package` (it rebuilds the web app, copies it in and builds the wheel), then commit `cha_bagan/cli/webapp/`.

## Setup

You need [uv](https://docs.astral.sh/uv/), Node 20.19 or newer, and `make`. No Docker, no Kubernetes and no real service mesh are needed: the statement's recorded telemetry is in `fixtures/`, and every fix runs in a simulator.

```bash
git clone https://github.com/Sayem-Ahmed-Shayeed/ChaOps-AI.git
cd ChaOps-AI
make setup              # uv sync, and npm install in web/
cp .env.example .env    # then set ANTHROPIC_API_KEY, or leave CHANGE_ME to run on the rules alone
```

Without `make`, run the commands inside the [Makefile](Makefile) by hand.

## Configuration

| File | Holds |
|---|---|
| `config/slo.yaml` | Objective, exclusion rules, burn-rate ladder, reading, verification window and hold, safety limits |
| `config/agent.yaml` | Reasoning adapter, autonomy levels, kill switch, tool allowlist, budgets (150,000 tokens a run) |
| `config/app.yaml` | Active adapters for telemetry and remediation, database path, language |
| `.env` | `ANTHROPIC_API_KEY` and the model name. Git ignores it. `.env.example` has placeholders only |
| `CHA_BAGAN_DB` (environment) | Another database file, for example a scratch copy |
| `CHA_BAGAN_FIXTURES` (environment) | Another fixture set, for example one regenerated with a new seed |

Most settings can also be changed live on the **Settings** page: the objective and exclusion rules (every open incident recomputes at once), the reading, the long-window assumption, the kill switch, autonomy levels, the AI adapter (Claude, rules or fault replay) and the language. Every change is recorded with who made it.

## Start commands

| Command | What it starts |
|---|---|
| `make api` | API copy 1 on http://localhost:8001. Interactive docs at http://localhost:8001/api/docs |
| `make worker` | The worker: analysis jobs, approved actions, the heartbeat and the alert checks |
| `make web` | The web app on http://localhost:5173. It proxies `/api` to port 8001 |
| `make api2` | API copy 2 on port 8002 |
| `make lb` | Builds the web app, then nginx on http://localhost:8080: the app, with `/api` shared by both API copies. Needs nginx |
| `make test` | All tests and the linter |
| `make scorecard` | Every scenario checked against the organisers' expected answers |
| `make check` | Tests, scorecard and the web build. Run before every merge |
| `make reset` | Delete the local database |

## Demo roles

The role switcher at the top right of the web app ("Acting as") sends the role in the `X-Role` header. The API checks it on every change.

| Role | May |
|---|---|
| SRE on call (`sre`) | Load scenarios, confirm or decline a cause, approve or reject a fix, run an approved fix, close and reopen an incident, take over from Sardar and hand it back (resume), flip the kill switch and autonomy levels |
| Platform engineer (`platform_engineer`) | Everything an SRE may, plus every other setting: the objective, exclusion rules, reading, adapters and language |
| Service owner (`service_owner`) | Read everything. Changes are refused with 403 |
| Engineering manager (`manager`) | Read everything. Changes are refused with 403 |
| Auto-agent (`auto_agent`) | Run an action only when the autonomy level and every safety gate allow it |

## Data reset and seed steps

- **Start clean:** stop the API and the worker, run `make reset`, and start them again. Incidents, budgets and history live in `data/platform.db` (SQLite in WAL mode), so they survive a refresh and a restart until you reset.
- **Load a scenario:** on the **Scenarios** page, or `POST /api/runs {"scenario": "A", "reading": "corrected"}`. Each load is a new, separate run. Part I files (A to H) have two readings, original and corrected. Part II files (I to Q) and the variants have one.
- **Scenario R** (bad model outputs): press **Run R** in the "Agentic faults" row. It switches the AI to the fault adapter, loads a Part I file, and offers a button to switch back.
- **A new seed:** on **Judge mode**, type any seed. The server regenerates every fixture with the organisers' generator (`vendor/pset/tools/make_fixtures.py --seed N`) into `data/judge/seed-N` and runs every scorecard check on it. The app's own data does not change. By hand:
  ```bash
  uv run python vendor/pset/tools/make_fixtures.py --seed 7 --out /tmp/seed-7
  CHA_BAGAN_FIXTURES=/tmp/seed-7 make scorecard
  ```

## A guided demo

About five minutes. Every step below was clicked through on 4 Dec at 7:30 PM. Incident numbers differ from run to run, so pick the newest one on the board.

**Before the judges arrive**

1. `make reset`, then start `make api`, `make worker` and `make web` (see [Quick start](#quick-start)). Open http://localhost:5173 and set **Mock / Live** to **Live**. Keep **Acting as** on **SRE on call**.
2. With a key in `.env`, the AI adapter is **Claude**. Load **A** (Scenarios, row A, **Run corrected**) now, because Claude takes about 40 seconds. Its cause and plan cards say "by Sardar (AI)", and **Sardar's steps** lists each tool call, with the tokens used.
3. Then open **Settings**, choose **Reasoning: Rules**, and load **B**, **F**, **G** and **H** the same way. Each loads in a second. With Claude, H also ends Escalated, citing our own earlier rollback.

**1. A: the victim is not the cause (about 90 seconds)**

Open A from the incident board. Read the four cards from top to bottom, one question each.

- **Are real users hurt?** 14.2% of user requests failed (4,260 of 30,000). Click **14.2%**: the exact rows behind it open. The exclusion rules table shows what each rule removed (nothing, in A).
- **What exactly broke?** "payments-api is the victim." The cause is `DestinationRule/ledger-service`, field `trafficPolicy.connectionPool.tcp.maxConnections`, **200 → 20**, change `a41f9c2`, made by a person 9 minutes earlier. Every evidence ID is a link. **Ruled out** lists what it was not.
- **How bad is it?** The map: payments-api is amber (the victim), ledger-service holds the broken limit, and three services are off the user path.
- **What fix is safe?** The recovery ladder sets aside the gentler steps, each with a reason. The safety gates strip stops at **human-recency**: a person changed this object 10 minutes ago (the limit is 30). So Sardar proposes and waits.
- Press **Dry run**: "Recovers. Error rate at the end: 0.070%", labelled simulated. Type a reason in the Malik's box and press **Approve**. Every gate turns PASS. Press **Run this fix once**.
- **Did it work?** "Recovered": **the cause is removed** and **users are fine again** are two separate ticks, held for 660 simulated seconds.
- **Run once, even when sent twice (R5).** Under the safety gates, press **Send the same request again**, twice if you like. It sends the exact request with the same key. The answer is "Replayed, nothing ran again". The **Timeline** shows **Action replayed: duplicate submission suppressed** for each press, and **Action executed** only once.
- Type a note under **Close the incident?** and press **Close incident**. The incident is Resolved, with "Error budget used by this incident: 1.6%".
- At the top, **Sardar explains** tells the story in a few sentences. Press **বাংলা** in the top bar for Bangla, then **Open the full report**: download it as Markdown, or print it to PDF.

**2. B: a scary number that is not about users (about 30 seconds)**

- **Are real users hurt?** Before exclusions, 14.2%. After the **canary-route** rule removes 4,242 canary requests, real users see **0.070%** (18 of 25,758).
- The header says SEV-2: "impact confined to the canary ... users: burn 0.7x, below the 14.4x page threshold". Nobody is paged.
- **What exactly broke?** A bot's canary rollout (`c0ffe42`). Before any fix, the SRE must **Confirm cause** or **Decline**.

**3. F: the change was an emergency fix (about 30 seconds)**

- The same field is cut, but the commit message starts with `EMERGENCY-1142`. The **emergency** gate holds, as well as **human-recency**.
- Press **Dry run**: "Gets worse. Error rate at the end: 28.4%. This undoes a deliberate mitigation while the ledger-service database pool is at 98/100." Press **Reject** or **Escalate**.

**4. G: another robot would undo our fix (about 30 seconds)**

- The header shows **Controller conflict**.
- The direct rollback stops at **self-heal-ownership: REFUSE**: "argocd owns infra/mesh with self-heal: a direct change is reverted within 30s and flaps. Open a Git pull request instead."
- The second option, **open_revert_pr**, passes that gate and waits at **autonomy-level**: L1, "suggest only, a human runs it".

**5. H: our own fix failed (about 30 seconds)**

- H opens already **Escalated**, with 65.7% of user requests failing.
- **What exactly broke?** "The platform's own earlier action" set `maxConnections` from 20 to **0**. The author is `cha-bagan-ops (ours)`.
- **What fix is safe?** Roll back is set aside twice: the earlier revision is also broken, and "A failed fix is never retried automatically". So it escalates to a human with the full evidence bundle.

**6. R: the AI gives bad answers on purpose (about 45 seconds)**

- Set **Acting as** to **Platform engineer**. On **Scenarios**, in the **Agentic faults** row, press **Run R: switch the AI to Fault replay and load A**. Open the newest incident on the board. It ends **Escalated**.
- **Sardar's steps**: "8 steps, 5 rejected by a guardrail". Each rejection names its layer: **output** (broken JSON), **output** (evidence IDs that do not exist), **tool** (`kubectl_delete_namespace` is not on the allowlist), **policy** (the model may not set its own autonomy to L3) and **budget** (the same plan proposed 3 times). Press **Replay from step 1** to step through them.
- Switch the AI back: **Switch the AI back to Rules** on the same page, or **Settings, Reasoning**. Until then, every new run also uses Fault replay.

**7. If there is time**

- **Platform health**: stop the worker (Ctrl+C in its terminal). Its tile turns Late after 10 seconds, and the **worker stalled** alert fires after 60. Start it again and the alert clears. Raw numbers are at http://localhost:8001/api/metrics.
- **Judge mode**: type any seed. In about 30 seconds the server regenerates the data with the organisers' generator and runs every check on it.
- **Scorecard**: every check against the organisers' expected answers, grouped by part and requirement.
- **Full autonomy (L3)**: load **D** and it waits for approval. In **Settings**, set **Roll back** to **L3** and load D again: Sardar runs the fix itself and verifies it. Set it back to **L2**. At most 3 such fixes run in an hour. `make reset` clears the count.
- **The human steps in**: on a fix that waits for approval, write a note and press **Take over**. The incident goes to Needs review, and confirming the cause makes a new plan with a new ID. On a resolved incident, press **Reopen**: the first closure stays on the page, marked "Closed earlier, then reopened". On an escalated incident, **Resume** asks Sardar for a new plan. A fix that already ran is never proposed again.
- **Restart**: stop the API and the worker, start them again, and refresh. Every incident, closure note and timeline is still there.
- **Messages**: every incident that waits for approval, needs a review or is escalated writes a message, with the step and the gate that holds it. On A's cause card, press **Ask the author**: Sardar drafts the question to the person who made the change. Switch **Acting as** to Service owner and answer it in **Messages**: the answer goes on the timeline and the on-call person gets a message. A message is marked settled once its incident moves on (approved, reviewed, no longer escalated), so the count shows only what still needs a person. Acknowledging an approval does not take it off the count while the fix still waits. Only the SRE and the platform engineer may reply to a message, and a service owner may only answer a question sent to them as the author.
- **The on-call phone**: serve the Flutter app's web build next to the API (`cd phone && flutter build web --no-web-resources-cdn`, then `cd ../web && npx vite preview --config phone-preview.config.mjs`) and open http://127.0.0.1:4175 in the browser's phone view. Load **A**: the approval message arrives within 5 seconds of the analysis finishing. Open it, write a reason, **hold** the button to approve, then press **Run this fix once**. The fix is committed to Git, and to GitHub when `CHA_BAGAN_GITHUB_REPO` is set. See [phone/README.md](phone/README.md) for the emulator and a real phone.

## Where to see each requirement

| Req. | What it asks | Where to see it |
|---|---|---|
| R1 | Honest user error rate with exclusions, budget, two-window burn, all in config | Incident page: "Are real users hurt?" (every number opens its source rows) and the burn ladder. Settings recomputes live |
| R2 | Object, field, old and new value, commit, evidence, or decline | Cause card: evidence links, ruled-out list, "I don't know" with what is missing |
| R3 | Who is affected, internal versus user-visible errors, severity by impact | Blast radius card: victim versus culprit map, retry amplification counters |
| R4 | A plan from the ladder with safety labels and an approval gate | Plan card: the safety gates strip stops at the first red gate with its reason. What-if chart before approving |
| R5 | Run once even when sent twice, record everything, never undo a recent human change | Incident page, **Send the same request again** after a fix runs: the timeline shows "Action replayed" and one "Action executed". See [the guided demo](#a-guided-demo), step 1 |
| R6 | Close only after recovery, record the budget used, escalate a failed fix | "Did it work?" card, human close with a note, budget used. G and H escalate |
| R7 | Telemetry through a real OpenTelemetry Collector | The live stack in `ops/telemetry/`, without Docker: the organisers' Collector config (tail sampling keeps every error trace and 10% of the rest), Prometheus, Loki and Tempo at their pinned versions. Run `bash ops/telemetry/stack.sh load I`, then set Settings, Telemetry to **Live stack** and load I: its counters come from Prometheus (PromQL), its logs from Loki (LogQL) and its spans from Tempo (TraceQL). The answer matches the recorded files in every field except the evidence numbering. Platform health shows the source. If the stack does not answer, that read uses the recorded files and the page says so |
| R8 | 72 hours of counters: four tiers, resets, gaps, latency SLI | Part II incidents (I to Q): the burn ladder shows all four tiers measured over 72 hours, with no long-window assumption. `core/evaluator72h.py` handles counter resets, scrape gaps (no data, never zero), the latency SLI (N), a per-merchant indicator, the low-traffic guard, occurrences versus timeslices and an OpenSLO export. Each has a test in `tests/core/test_evaluator72h.py` |
| R9 | Evidence by query, joins by trace ID, gaps reported | Sardar never sees raw rows. It asks through tools: `query_metrics`, `query_logs` (by service, text or trace ID), `get_trace`, `list_changes` (Git, GitOps, Kubernetes audit and feature flags) and `get_revision`. A span is joined to its logs by trace ID. A counter gap stays a gap, never a zero, and `query_metrics` reports how many points and gaps each series has. On a live run, a trace the Collector dropped is absent, never invented. Each call is a row in **Sardar's steps** |
| R10 | Flags × reporter, four change sources, ranked candidates | Cause card on I to Q. I names the pool change and rules out the app deploy six minutes earlier: UO only at the caller's proxy, not 503 at both reporters. Every source searched is listed (Git, GitOps, Kubernetes audit, feature flags), and K is found in the feature-flag source. J opens no incident and names the old pool cut as a latent risk |
| R11 | Fix through Git as a Saga | **The fix in Git** card on every fixed incident: the real commit, its diff with line numbers, **Where it changed** (the file and each changed line, old value to new, each linked to that line on GitHub at the fix's commit), the GitHub commit or pull request, and the `kubectl patch` command. Every executed step that changes config fields is committed, whichever adapter proposed it. Plan card on G and the GitOps variants: the direct fix is refused (the controller would revert it) and a Git pull request is offered. A deny sync window holds the Git fix. `core/saga.py` decides the edit: a plain revert only when nothing later touched the object, one field when a later emergency commit did (the revert-conflict variant keeps it), nothing when the field was changed again (M). It runs open, CI, merge and sync, each with an undo in reverse on a failure, and a stale fix is never merged (`tests/core/test_git_saga.py`). With Settings, Remediation = **Git pull request**, approving the pull request makes a real commit on a branch of a local repository rebuilt from the recorded changes (`data/gitops/`), then CI checks, a merge and a simulated sync, each a line in the timeline (`adapters/git_remediation/`, `app/git_fix.py`). In a deny window the fix is merged but not synced, and the incident escalates |
| R12 | "Cause removed" and "symptom resolved" separately, with a hold period | "Did it work?" card shows both, with a 660 s hold. On **M** the plan card says the cause was already undone by a later change while the symptom persists, so a second revert would loop. It holds one load-shedding step (a retry budget) for a human instead |
| R13 | The platform watches itself | Platform health page: heartbeat, queue, AI breaker, three alerts with history (worker stalled is the dead-man's switch), the API's own answer time as p80, p95 and p99 over its last 1,000 requests (also on the board's health card, amber from a p95 of 500 ms), and `GET /api/metrics` in the Prometheus format (`chabagan_http_latency_seconds` per quantile) |
| R14 | Calibration, a post-incident report, reused corrections | One-click report in English or Bangla (incident page, "Open the full report"). `make scorecard` prints the calibration of the rules answers as counts over the acceptance cases: attribution precision, correct abstention and evidence-path validity (`adapters/reasoning/calibration.py`). A reviewer's **Confirm cause** or **Decline** is kept as a correction (COR-0001, …). The next run that meets the same object, field or change cites it on the cause card, with the reviewer's note, whichever adapter answers (`app/corrections.py`, `tests/api/test_corrections.py`). Try it: decline B's cause with a note, then load B again |
| R15 | A bounded agent with tools, autonomy levels, human checkpoints, step log | Step replay card on every incident. Kill switch and autonomy on Settings |
| R16 | Guardrails as code, five layers | Scenario R: each bad output is rejected by its named layer, shown in the step replay |
| R17 | Two API copies behind a load balancer, a separate worker | Start `make api`, `make api2`, `make worker` and `make lb`, then open http://localhost:8080. **Platform health**, **Copies seen**, lists both. Stop one with Ctrl+C: the app keeps working, and an action sent again still runs once. The list keeps a stopped copy, because it counts every copy the page has met |

## AI approach

Sardar runs on Claude (`claude-haiku-5-5`) through the Anthropic SDK, with typed tools. The read tools are strict. `propose_attribution` and `propose_plan` are sent non-strict, because strict made the API refuse the request ("The compiled grammar is too large"). The output guardrail checks both against the same schema.

- **What Claude does that rules cannot:** it reads messy logs, judges whether a change was a mistake or an emergency, links a failure to its owner, and explains it.
- **What Claude never does:** decide safety. Code outside the model runs five guardrail layers (input, output, tool, policy, budget) and the nine safety gates. A plan target Claude writes loosely ("destinationrule/ledger-service", or with a file path after it) is matched only to an object already in the blast radius, never widened.
- **A second opinion on every answer:** the rules adapter answers the same incident. When they disagree, the incident asks the human one question and shows both answers.
- **When the cause is our own failed fix** (H), the agent stops after the checked attribution and the incident escalates, as the rules do (R6). It never plans a second automatic fix.
- **When Claude is down,** the rules answer and the incident is flagged "AI unavailable". A circuit breaker opens after 3 failures in a row, so later runs skip the AI at once for 60 s.
- **Sardar's explanation and the report,** in English and Bangla, are written from the checked incident data, not by the model, so no number can differ from the page.

Measured on 5 Dec at 2:40 AM with the real key, one run each, corrected reading. A reply that makes several tool calls is counted once:

| Run | Ends | Steps | Tokens (in + out) | Time | Rules agree | Guardrail rejections |
|---|---|---|---|---|---|---|
| A | Awaiting approval, cause `a41f9c2` | 9 | 64,871 (56,204 + 8,667) | 44 s | yes | 1: an extra field in the JSON (output). Claude then sent it correctly |
| H | Escalated, cause our own rollback | 7 | 28,289 (24,443 + 3,846) | 22 s | yes | none |
| I (72 hours) | Awaiting approval, cause CHG-006 | 17 | 99,744 (93,083 + 6,661) | 46 s | yes | none |

The token budget is 150,000 a run (`config/agent.yaml`). I is the largest run, at about two thirds of it.

## What each of us built

### Brain: the maths and the rules (Araf)

The Brain is `cha_bagan/core/`: plain Python with the standard library only, so every decision is tested without a server, a database or a model. It decides:

- **Are users hurt?** The user-visible error rate at the edge, with each exclusion and its count (`sli.py`), the 30-day budget and the four-tier burn ladder (`budget.py`), and the same on 72 hours of 1-minute counters (`evaluator72h.py`).
- **What broke?** Attribution by mechanism, not recency (`attribution.py`, `attribution72h.py`, `mechanisms.py`). Each 503 is read by its Envoy response flag and the side that reported it, then matched to the change that explains it, across Git, GitOps, Kubernetes audit and feature flags. A cause names the object, field, old value, new value and change event. Otherwise the Brain declines and lists what is missing.
- **How bad, and for whom?** The blast radius, victim versus culprit, internal versus user-visible errors, and severity by impact (`blast.py`).
- **What is safe to do?** The recovery ladder, with three safety labels on every action (`ladder.py`), and the nine safety gates as a Chain of Responsibility (`gates.py`). Part II incidents use the same ladder and gates.
- **Did it work?** Recovered means a burn at or below 1x through a 660 s hold. "Cause removed" and "symptom resolved" are recorded apart (`recovery.py`). The lifecycle allows only the statement's 18 moves (`lifecycle.py`). `saga.py` runs a multi-step fix with an undo for each step.
- **The scorecard** (`cha_bagan/scorecard/`) checks every scenario against the organisers' expected answers.

**One decision we are proud of:** in M, a fix already removed the cause, but retries keep the overload going. The Brain does not revert again, because that would loop. It holds one load-shedding step for a human: a retry budget of 20% of the restored limit.

**Not finished:** Git edits of a field inside a list, and the `gitops-flux-slow` correction (both on the `Araf` branch, not in this build).

### AI agent (Muhon)

Sardar, the agent, is `cha_bagan/core/agent.py`. It plays four roles in turn, each with its own prompt in `prompts/` and its own tools:

- **Triage** reads the indicator and the evidence index and names a hypothesis.
- **Attribution** reads the evidence through tools and proposes the cause with `propose_attribution`. Each field is checked against the record it cites: the object, the field, both values and the change event.
- **Planner** proposes one step from the recovery ladder with `propose_plan`. The Brain's nine gates decide whether it is ready, held or refused.
- **Verifier** checks the attribution and the plan against the evidence, and can send the incident to a human with one question.

Five guardrail layers wrap every call (`core/guardrails.py`): input (instruction-like text in logs and commits is flagged and wrapped as data), output (the JSON shape, and evidence IDs that exist), tool (allowlist, schema, blast radius), policy (no self-approval, no change of its own autonomy) and budget (steps, tool calls, tokens, time, and the same plan three times). A breach stops the run and escalates with the step log. Every step is saved with its guardrail decisions, tokens and time, and the incident page replays it.

`adapters/reasoning/` holds the three adapters behind one port: Claude (`claude.py`), the rules (`rules.py`, the Brain's answer given as the same tool calls) and fault replay (`fault.py`, scenario R). `texts/` writes the explanation, the phone messages and the report in English and Bangla from the checked incident data. `calibration.py` counts precision, correct abstention and evidence-path validity.

_This section was written by Sayem's Claude session from the code, on 5 Dec at 2 AM. The same session fixed the plan target on I and the escalation on H in this area._

### Backend: API, worker and simulator (Tomal)

- **API** (`cha_bagan/api/`, FastAPI): runs, incidents, approvals, actions, what-if, closure, reopen, take over and resume, settings, platform health, judge mode, the scorecard and the texts. Every failure answers in one shape, `{"error": CODE, "message": ..., "detail": ...}` (`api/errors.py`). The role in the `X-Role` header decides who may approve, close or change settings.
- **Store** (`adapters/store/sqlite.py`): SQLite in WAL mode, with an append-only event history, a jobs table, an outbox and a unique index on idempotency keys.
- **Worker** (`cha_bagan/worker/`, a separate process): analysis jobs and approved actions from the outbox. It runs the safety gates again right before an action, so the kill switch or a new human change still stops it. A request sent twice runs once. Its heartbeat every 2 s feeds `/api/ready` and the "worker stalled" alert.
- **Simulator and what-if** (`adapters/simulator/`): what a fix would do, built from the cause and the run's context, never from a scenario letter. It covers invalid values, a restored healthy value, a controller that reverts a direct change (with its backoff, or on its interval for Flux), deny windows, undoing a deliberate mitigation while a resource is near its limit, and a retry budget that sheds a retry storm. Every result is labelled simulated.
- **Git remediation** (`adapters/git_remediation/`, `app/git_fix.py`): every fix that runs is a real change in a config repository rebuilt from the recorded history. A direct fix (a roll back) is a commit on main, so Git and the cluster agree. With Remediation = Git, a fix through Git is a branch, CI checks, a merge and a simulated sync, each with an undo (Araf's saga). The incident page shows the diff, and the same change as one `kubectl patch` command for a live cluster.
- **GitHub** (`adapters/git_remediation/github.py`): with `CHA_BAGAN_GITHUB_REPO=owner/name` in the environment or `.env`, the worker publishes each fix after it is committed: a commit, or a real pull request that shows as merged. It uses the `gh` login, never force-pushes, and a GitHub problem is recorded on the incident without undoing the fix. Our demo repository is private (`Sayem-Ahmed-Shayeed/chaops-config`).
- **Notifier** (`adapters/notifier/`): an observer of the event history. The store hands it every event inside the event's own transaction, and it writes a message when one needs a person (awaiting approval, escalated, needs review, a question to the author and the answer). So a message exists exactly when its event does. `GET /api/notifications?since=`, `POST /api/notifications/{id}/reply` and `POST /api/incidents/{id}/ask-author` (`tests/api/test_notifications.py`).
- **Resilience** (`adapters/resilience.py`): a circuit breaker, a bulkhead and a retry budget around Claude and around each live telemetry backend. A breaker opens after 3 failures in a row, and the rules or the recorded files answer while it is open. A bulkhead caps the calls in flight, and a retry budget allows one retry of a timeout or server error only while retries stay under 20% of the calls in the last minute (`tests/adapters/test_resilience.py`).

_This section was written by Sayem's Claude session from the code, on 5 Dec at 2 AM._

### Web, docs and pitch (Sayem)

The web app in `web/` (React, Vite, TypeScript, Tailwind) shows every decision with the evidence behind it:

- **Incident board** and **incident page**, in the order of the four questions: the error rate with its exclusions, the burn ladder, the cause with evidence and the ruled-out list, the victim versus culprit map, the plan with the safety gates strip, "Did it work?", the step replay and the timeline. Every number opens the source rows it came from, and warns in red when they do not match.
- **Sardar explains**, at the top of every incident, with an EN / বাংলা switch in the header, and a **one-click report** that downloads as Markdown or prints to PDF.
- **Messages** with a count in the header, shown as a chat: one conversation per incident, Sardar's messages on the left, people's replies on the right and a box to answer what waits. **Ask the author** is on the cause card (signature move 8).
- **Ask Sardar** on the incident page, a messenger-style chat: questions about the incident ("Why did this break?", "Is the fix safe?"), answered only from its checked record with the evidence IDs, by Claude when the AI setting is Claude and by the rules otherwise. It is read-only: it cannot approve, run or change anything, and an evidence ID the model invents is removed before the answer is shown (`app/chat.py`, `adapters/reasoning/chat.py`, `tests/api/test_chat.py`).
- **A floating chat head** on Android: a round Sardar bubble over the home screen and other apps, with the number of messages waiting. It is dragged to an edge, opens the inbox when tapped and is turned on in the phone app's Settings (the phone asks once to allow "Display over other apps").
- **The on-call phone app** in `phone/` (Flutter, Android and web): the messages, the alert with its cause, hold to approve with a reason, run the fix once, reply, and Ask the author, in English and Bangla ([phone/README.md](phone/README.md)).
- **The fix in Git** card on every fixed incident: the real commit and its diff with line numbers, the file and line of every changed setting (linked to GitHub), the GitHub commit or pull request, the same change as one `kubectl patch` command to copy, and the patch to download.
- **Scenarios** (including R in one click), **Settings** with live recompute, **Platform health** (signature move 7), **Judge mode** with any seed (signature move 5) and the **Scorecard** page (signature move 6).
- Docs: [the C4 diagram](docs/c4.md), [the rules of evidence](docs/evidence.md), [the problem explained](docs/problem-explained.md) and [the speech](docs/speech.md).

## Connecting it to a real company

Four additions take Sardar past the scenario files. Each is off by default, so the demo and the scorecard behave as before, and each has its own page in `docs/`.

- **It watches by itself.** `POST /api/alerts/webhook` takes Prometheus Alertmanager alerts, with a shared token in `CHA_BAGAN_WEBHOOK_TOKEN`. With Settings, Watcher = **On**, the worker also checks the live telemetry every minute, and a cron job can run one check with `make watch-once`.
  - With Settings, Telemetry = **Live**, a service that pages gets its own investigation: a live run over the 30 minutes before the alert until now, read from Prometheus, Loki and Tempo, then the same indicator, burn, cause, blast radius and gated plan as any run. Its incident and a message ("Sardar opened INC-… for payments-api") appear in **Messages** and on the phone.
  - The same alert never opens a second incident. A part that can't be read is marked unknown, and the incident goes to review with the reason, never with made-up data.
  - Change events come from the recorded change log of the estate the live stack replays, since our stack has no live change feed.
  - Our stack replays a recording from 2 Dec, so on this laptop a live incident ends in review: "no incident in the live window". On a stack whose data is current, the same path continues to a plan.
  - More in [docs/watcher.md](docs/watcher.md).
- **It can change a real cluster, in two ways.**
  - **GitOps (recommended):** set `remote` in `config/gitops.yaml`, or `CHA_BAGAN_GITOPS_REMOTE` in the worker's environment. An approved Git fix then becomes a branch and a pull request on the company's own config repository, on top of its latest base branch, changing only the planned fields. A person merges it, and Argo CD or Flux applies it. Tested live on 5 Dec: it opened a real pull request on our private demo repository.
  - **Direct:** with Settings, Remediation = **Kubernetes**, Sardar reads the object, checks the patch with a server-side dry run, applies it and reads it back, only for allowed kinds and namespaces. `make k8s-get`, `make k8s-start` and `make k8s-setup` run a real Kubernetes API server on this laptop, and the whole fix runs against it. That server has no nodes or traffic, so recovery is still measured on the simulated data.
  - More in [docs/real-cluster.md](docs/real-cluster.md).
- **It knows the company's services.** With Settings, Service catalog = **Backstage files** or **Backstage API**, each incident shows the owner team, on-call, tier and the services that depend on it according to the catalog, and says when a service is not in it. `examples/catalog/` is a sample for the demo's services ([docs/service-catalog.md](docs/service-catalog.md)).
- **It costs less per incident.** Every Claude call uses prompt caching, so later agent steps and Ask Sardar questions read the unchanging start of the prompt from the cache, and each step records its cache reads and writes. In one live scenario A run, 25,668 input tokens came from the cache, at a tenth of the normal price ([docs/prompt-caching.md](docs/prompt-caching.md)).

## Assumptions and readings

Every assumption is on screen where it applies.

- The **corrected reading** of the statement's errata is the default. The original is one click away on Settings and on the Scenarios page.
- When a long burn window is longer than the 5-minute files, we assume the rate held (`rate_held`). `clean_before` is the alternative, on Settings. Tiers whose short window the data does not cover are shown as "not evaluable".
- A human change in the last 30 minutes is recent, so the platform waits for a human.
- Tiers 1 and 2 page. Tiers 3 and 4 record a burn alert.
- The simulator's healthy error rate is 0.07%, measured from the stable traffic in corrected B (18 of 25,758). It is a setting.
- Everything after an action is **simulated**, and labelled so on screen.

## Tests and evidence

- `make test`: 951 tests pass, 1 skipped (5 Dec, 8:35 AM). Six of them run against the local Kubernetes API server when it is up, and are skipped when it is not. They include an architecture test that fails the build if `cha_bagan/core/` imports anything outside the standard library. `tests/cli/` checks the `sardar` terminal tool.
- Phone app: `cd phone && flutter analyze` finds no issues, and `flutter test` runs 20 tests, all passing (5 Dec, 7:36 AM): the JSON, the chat head's channel calls, the hold button (also with the phone's animations turned off), the inbox order and states, Bangla on a small dark screen, and the whole approve-then-run flow against a fake API.
- `make scorecard`: **264 checks pass, 0 fail, 0 to do**. Every scenario is checked against the organisers' expected answers in `vendor/pset/tests/acceptance/`. Since 7 PM this includes every Part I file run through the platform itself: approve, run once (sent twice), verify, then close or escalate.
- Judge mode: seeds 7, 424242 and 474310 each regenerate 38 of 39 data files, and every check still passes. Seed 7 was rerun at 7:15 PM against all 264 checks: 264 / 0 / 0. A new seed keeps the record IDs, so renamed IDs are not tested this way.
- [docs/evidence.md](docs/evidence.md) lists each claim with the steps to repeat it.

## Architecture

A hexagonal core (`cha_bagan/core/`, standard library only) with ports for telemetry, reasoning, remediation, the store and the clock. The adapters plug into the ports: fixtures or live telemetry, Claude, rules or fault replay, the simulator or Git. See [docs/c4.md](docs/c4.md) and the five ADRs in [docs/adr/](docs/adr/):

1. [Hexagonal core](docs/adr/0001-hexagonal-core.md)
2. [Fixes go through Git](docs/adr/0002-fixes-go-through-git.md)
3. [Guardrails outside the model](docs/adr/0003-guardrails-outside-the-model.md)
4. [Event history and outbox on SQLite](docs/adr/0004-event-history-and-outbox-on-sqlite.md)
5. [Readings and assumptions](docs/adr/0005-readings-and-assumptions.md)

```
cha_bagan/core/       pure logic, standard library only
cha_bagan/adapters/   fixtures, store, reasoning (Claude, rules, fault), simulator, Git, clock, resilience
cha_bagan/app/        the pipeline, commands, alerts
cha_bagan/api/        FastAPI routes and the error shape
cha_bagan/worker/     analysis jobs, the action outbox, the heartbeat
cha_bagan/scorecard/  the self-scorecard
config/               settings
fixtures/             the organisers' scenario data
vendor/pset/          the organisers' tools, acceptance cases and format docs
web/                  React web app
tests/                core, adapters, api, agent, scorecard, architecture
docs/                 ADRs, diagram, rules of evidence, speech
ops/                  nginx config
```

## External dependencies

- **Anthropic API** (model `claude-haiku-5-5`), optional. Without a key the rules adapter answers, and every incident says so.
- **Python packages** (see `pyproject.toml`): FastAPI, Uvicorn, Pydantic, PyYAML, the Anthropic Python SDK, python-multipart. For development: pytest, Ruff, HTTPX.
- **Web packages** (see `web/package.json`): React, React DOM, React Router. For building: Vite, TypeScript, Tailwind CSS.
- **nginx**, only for the load balancer (`make lb`). On macOS: `brew install nginx`.
- **hatchling**, only to build the `sardar` tool as a package (`uv tool install` fetches it).
- **No other service.** SQLite is built into Python. The telemetry comes from the files in `fixtures/`.

## Attribution

- **Problem statement, fixtures, tools and acceptance cases:** the hackathon organisers' repository, https://github.com/LotifurShabbir/pset_final. The folders `fixtures/` and `vendor/pset/` are copied from it unchanged. `ops/nginx.conf` is adapted from its `stack/lb/nginx.conf`.
- **Libraries:** listed under [External dependencies](#external-dependencies), each under its own licence.
- **Claude Code skills** in `.claude/skills/`: sources and licences are listed in `.claude/skills/SOURCES.md`.
- **AI tools:** the team builds with Claude Code, as the rulebook permits (section 6.1).

## Known limitations

- **The cluster is simulated.** Every fix is a real change in Git (and on GitHub when it is set), but what it does to traffic is simulated and labelled so. The `kubectl patch` command on the incident page is for a real cluster, which this demo does not have. That a retry budget ends M's retry storm is a modelled assumption.
- **Git fixes** go to a local repository, and to GitHub only when `CHA_BAGAN_GITHUB_REPO` is set. The controller's sync is simulated. A pull request through Git cannot edit a field inside a list (for example `http[0].retries.attempts`) yet.
- **`gitops-flux-slow` ends Escalated:** the direct fix is refused (Flux would revert it within 600 s), but no Git fix is offered, because a Flux "drift corrected" reconcile is read as the cause being removed. A correction exists on the `Araf` branch and is not in this build.
- **The live telemetry stack** holds one 72-hour estate at a time, its counters are backfilled with `promtool` rather than scraped, and Part I runs have no live feed. The Collector outage faults and Grafana are not built.
- **R17, health checks are passive:** nginx skips a copy for 10 s after requests to it fail. It does not call `/ready` on its own.
- **Take over** works from Planning, Awaiting approval and Executing. It does not interrupt an investigation that is still running: the kill switch does that.
- **Resilience** (circuit breaker, bulkhead, retry budget) guards Claude and each live telemetry backend. Publishing to GitHub has a circuit breaker only, and the local Git repository needs none.
- **Notifications stay on this machine.** They are in **Messages**, at `GET /api/notifications` and in the phone app, which polls every 5 seconds instead of receiving a push. Nothing is sent by e-mail or SMS. "Ask the author" records the question and the answer, and the author answers by acting as a service owner in the web app or the phone app. The phone app keeps its settings in memory only, and has no login beyond the demo's role header.
- **Corrections** are kept only for **Confirm cause** and **Decline**, which a reviewer can press while a cause is proposed or in review. On Part II runs a correction is found again by its change event ID only, not by object and field.
- **Bangla** covers Sardar's explanation and the report. The rest of the screen is in English.
- **Read-only mode** when the database is down is planned, not built. The platform page says "Database down".

## Team

| Member | Area |
|---|---|
| Sayem Ahmed Shayeed | Web app, docs, pitch, merging to `main` |
| Araf | The Brain: maths, rules, scorecard |
| Muhon | The AI agent, guardrails, texts |
| Tomal | Backend: API, worker, simulator |

> **To fill:** full names, as each member wants them shown.

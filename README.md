# ChaOps-AI

An AI incident commander for a service mesh. Our entry for **CHA-BAGAN OPS AI** at the AI Builders Hackathon 2026 (Metropolitan University, Sylhet, 4 to 5 December 2026).

The agent, **Sardar**, reads telemetry and config changes and answers four questions in order: are real users hurt, what exactly broke, how bad is it, and what fix is safe. Code outside the model enforces the safety rules. A human, the **Malik**, approves risky fixes and closes the incident.

> **Status: skeleton.** This README describes what runs today. The team plan, the shared contract and each person's tasks are in [PLAN.md](PLAN.md). The README is completed before the code freeze.

## Setup

You need [uv](https://docs.astral.sh/uv/), Node 20.19 or newer, and `make`.

```bash
git clone https://github.com/Sayem-Ahmed-Shayeed/ChaOps-AI.git
cd ChaOps-AI
make setup              # uv sync, and npm install in web/
cp .env.example .env    # then put your Anthropic API key in .env
```

Without `make`, run the commands inside the [Makefile](Makefile) by hand.

## Start

Run each in its own terminal, from the repo root.

| Command | What it starts |
|---|---|
| `make api` | The API on http://localhost:8001. Interactive docs at `/api/docs` |
| `make worker` | The worker process |
| `make web` | The web app on http://localhost:5173 |
| `make test` | Tests and lint |
| `make scorecard` | Every scenario checked against the organisers' expected answers |
| `make check` | Tests, scorecard and web build. Run before every merge |
| `make reset` | Delete the local database |

Later: `make api2` and `make lb` start a second API copy and nginx on port 8080 in front of both.

## What works today

- The Part I loader reads all eight scenarios in both readings (original and corrected).
- The user-visible error rate with its ordered exclusion rules. It matches the organisers' acceptance file for every Part I scenario.
- The incident status flow, with invalid moves refused.
- Config files with validation. An objective of 100% and unknown autonomy levels are refused.
- The API skeleton: `/api/health`, `/api/ready`, `/api/scenarios`, `/api/whoami`, and one error shape for every failure.
- The web shell with the role switcher and a preview of the incident shape.
- An architecture test that fails the build if the core imports anything outside the standard library.

## Configuration

| File | Holds |
|---|---|
| `config/slo.yaml` | Objective, exclusion rules, burn-rate ladder, reading, safety limits |
| `config/agent.yaml` | Reasoning adapter, autonomy levels, kill switch, tool allowlist, budgets |
| `config/app.yaml` | Which adapter is active for telemetry and remediation, database path |
| `.env` | `ANTHROPIC_API_KEY` and the model name. Never committed |

## Layout

```
cha_bagan/core/       pure logic, standard library only
cha_bagan/adapters/   fixtures, store, reasoning (Claude, rules, fault), simulator, Git, clock
cha_bagan/app/        the eight-stage pipeline
cha_bagan/api/        FastAPI routes and the error shape
cha_bagan/worker/     analysis jobs and the action outbox
cha_bagan/scorecard/  the self-scorecard
config/               settings
fixtures/             the organisers' scenario data
vendor/pset/          the organisers' tools, acceptance cases and format docs
web/                  React web app
tests/                core, adapters, api, agent, architecture
docs/                 ADRs, diagram, rules of evidence
ops/                  nginx config
```

## Demo roles

The web app has a role switcher. The API reads the role from the `X-Role` header: `sre`, `platform_engineer`, `service_owner`, `manager`, `auto_agent`. See PLAN.md section 7.

## AI approach

To be completed. The design is in PLAN.md section 8: Claude Haiku 5.5 through the Anthropic SDK with strict tools, a rules adapter as the fallback, and five guardrail layers enforced by code outside the model.

## Attribution

- **Problem statement, fixtures, tools and acceptance cases:** the hackathon organisers' repository, https://github.com/LotifurShabbir/pset_final. The folders `fixtures/` and `vendor/pset/` are copied from it unchanged. `ops/nginx.conf` is adapted from its `stack/lb/nginx.conf`.
- **Python libraries:** FastAPI, Uvicorn, Pydantic, PyYAML, the Anthropic Python SDK, python-multipart, pytest, Ruff, HTTPX.
- **Web libraries:** React, React Router, Vite, TypeScript, Tailwind CSS.
- **Claude Code skills** in `.claude/skills/`: sources and licences are listed in `.claude/skills/SOURCES.md`.
- **AI tools:** the team builds with Claude Code, as the rulebook permits (section 6.1).

## Known limitations

To be completed before the code freeze.

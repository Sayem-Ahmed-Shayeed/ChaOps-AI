# Next steps for the team (from Tomal, backend)

Written 4 December 2026, 3:40 PM. Checked against `origin/main` at `d23f8f6`, which includes `backend` up to `3db65ae`.

## What works now

Load a Part I scenario, detect, attribute, set severity, plan, pass the safety gates, approve, run once, verify. A resubmission has no second effect. The fix is **simulated**.

## Demo setup

1. `git pull` on `main`, then `make reset`.
2. `make api`, `make worker`, `make web`, each in its own terminal.
3. Without an API key, set the reasoning adapter to `rules` in Settings as platform engineer. With the default, each incident stops at NEEDS_REVIEW "AI unavailable" until someone confirms the cause.
4. Show A (approve and run), F (held for a human) and G (direct fix refused, Git route held). Approving F's rollback now shows it getting worse and escalates.

## Sayem (UI, docs, merger)

The web app on `main` does not call these yet. All of them work in the API.

1. **Close button (before the demo if possible).** `POST /api/incidents/{id}/closure` with `{"recovery_note": "..."}`, role `sre` or `platform_engineer`. Without it the demo stops at Verifying. From a terminal:
   `curl -X POST localhost:8001/api/incidents/INC-0001/closure -H 'Content-Type: application/json' -H 'X-Role: sre' -H 'X-Actor: demo' -d '{"recovery_note":"recovered"}'`
2. **Verification card** from `incident.verification` (`recovered`, `cause_removed`, `symptom_resolved`, `burn_after`, `note`, `simulated`).
3. **Confirm cause** button: `POST /api/incidents/{id}/attribution` with `{"decision": "confirm"}` or `"decline"`. `correct` is not built.
4. **What if** button: `POST /api/incidents/{id}/whatif` with `{"action_id": "..."}`.
5. Cosmetic: a finished action shows both "Ready to run" and "Executed".

## Everyone: please click through once

Whoever is free, run the demo steps above on `main` before the 4:00 PM checkpoint and say what breaks.

## Muhon (agent)

1. Someone needs to put the API key in `.env` and try the live model. It has never run. Do not paste the key in chat or commit it.
2. Your handoff note is read. The backend items in it are on my list below.

## Araf (brain, scorecard)

1. I am adding the Part II loader (`load_part2`). It will return a `LoadedRun` (run, evidence, rejected records), not a bare `EvidenceBundle`. Once it is on `main`, `scorecard/part2_reader.py` can call it and keep only the timeline.
2. The Part II files have no service directory. The loader copies it from the first corrected Part I file, as your scorecard does. Say if that is wrong.

## What not to claim to judges

- The fix and the data after it are simulated. G's Git route opens no real pull request.
- Not built: correcting a cause, re-running verification, reopen, takeover, approval timeouts, interval controllers (Flux) and sync windows in the simulator.
- "Escalate" on an approval returns the incident to review and records an escalation.

## Tomal's own list

1. Part II loader, in progress and not pushed. First step stops before planning a fix.
2. Pass the run's context to the rules adapter on Part I runs too (`app/investigate.py`), then recheck the expected failure for H.
3. Corrections stored and reused, ask-the-author, notifications, incident report (route to agree with Sayem).
4. AI breaker state on `/ready` and `/platform`.
5. Git remediation adapter, then add `git` to the allowed settings and tell Sayem.

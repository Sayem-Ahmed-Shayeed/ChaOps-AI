# ADR 5: Two readings of the statement, and stated assumptions

- Status: accepted
- Owner: Araf
- Date: 4 December 2026

## Context

Section 17 of the statement corrects several numbers from Part I, and the organisers ship both sets of fixtures. The 5-minute files also cannot fill the long windows of the burn-rate ladder.

## Decision

The corrected reading is the default and the original is shown beside it. The reading is a setting. A burn tier is evaluated only when its short window is covered by data. A long window that the data does not cover is filled by a stated assumption, "rate held" by default, with the value under "clean before" shown beside it. Every assumption is visible on screen and listed in PLAN.md section 15.

## Consequences

Updated 4 December 2026. Every number and constant below was checked against the code at 9:20 PM.

**Organisers' answers.** None received as of 9:20 PM, so every default above is unchanged: corrected reading, `rate_held`, and tiers with an uncovered short window marked "not evaluable". If an answer arrives, each of these is one setting.

**What the defaults do to the numbers** (scenario A, corrected reading):

- Only tier 1 (1h / 5m) can be evaluated on a 5-minute file. Tiers 2 to 4 need 30 minutes to 6 hours of data and show "not evaluable", never 0.
- Tier 1 fires at 142x on 5m (measured) and 1h (assumed: rate held). Under "clean before" the 1h burn would be 11.8x, below 14.4x. Both are on screen, so the page depends on a visible assumption.
- Budget consumed: 1.64% of the 30-day budget in five minutes.
- The reading changes the evidence, not just the counts. The distinguishing counter is `upstream_rq_pending_overflow` in the corrected reading and `upstream_cx_overflow` in the original. Every scenario passes the scorecard in both readings.
- Because tier 2 cannot be evaluated, a live change of the objective from 99.9% to 99% moves A from SEV-1 to SEV-2: 14.2x is just below 14.4x, and nothing else can fire. The change and its reason are recorded as `severity_changed`.
- The 72-hour files cover every window, so all four tiers are measured there and no long-window assumption is used.

**Assumptions added while building.** Each one is shown where it applies, in the attribution text or the verification note:

1. **Failed calls the service never counted.** In the 72-hour files, calls from `payments-api` to `ledger-service` that fail do not show in `payments-api`'s own counters. When its own 5xx stay normal while those calls fail, we count the failed calls as user errors and add them to the total. Traces must show the failure reaching the user. With no traces (P) this is marked "assumed (no traces)". With the calls added, the hourly totals of the incident files match the quiet file J within 0.2%.
2. **Onset.** A symptom starts at the first failed request. An overflow counter or a latency drop that rises earlier is reported as a leading signal.
3. **Clock tolerance.** Change sources and scrapes keep their own clocks, so a change up to one scrape interval (60 s) after the onset is not ruled out, only ranked lower.
4. **Quiet changes.** A change in effect more than 60 minutes before the onset, with no symptom meanwhile, did not start the incident. The exception is a lowered limit, which can sit unnoticed until traffic peaks.
5. **Scope by exact name.** A mesh rule configures traffic to the host it is named after. A rule named after another host is out of scope, even if no service directory lists that host. `fx-rates-cache` is never matched to `fx-rates-service` or `ledger-service`.
6. **Not collected is not zero.** A counter the proxy stats matcher does not include is reported as "not collected".
7. **No symptom, no incident.** For J (our question 1 in PLAN.md section 15) the answer is: no burn now, the 200 -> 60 pool cut named as a latent risk, and the recent commit ruled out explicitly.
8. **Latency on 72-hour data.** 300 ms with a 95% objective. The `+Inf` bucket is the total, and shares are clamped to 0..1.
9. **Recovery.** Recovered means a burn at or below 1x through the whole 660 s hold, which is longer than a 10-minute controller interval. "Worse after our action" means the error rate rose by a quarter and by more than the allowed error rate. Cause removed and symptom resolved are recorded separately.

10. **Exclusions on counters.** A rule matches the 72-hour counters by its `metric_match` labels. `status` also reads Istio's `response_code`. A rule without labels (retried attempts) removes nothing there, because the counters count each request once. The shipped Part II files carry no canary or 429 label, so no rule removes anything from them, and the table says so per rule.
11. **Cause removed, symptom persists (M).** A second revert is never proposed: it changes nothing and starts a loop. The plan holds one load-shedding step instead, a retry budget of 20% of the restored limit (Envoy's default retry budget), at the default autonomy level L1.
12. **The edit of a fix through Git.** A plain revert only when nothing later changed the object. One field when a later commit did, so a later emergency commit on the same file is kept. No edit when a later commit changed the cause's own field: a human decides.
13. **Sync windows.** A daily cron `schedule` with a `duration` is read in the window's `timezone`. When this machine has no data for that zone, the run's own `active_at_end` is used. An offset is never guessed.
14. **Verifying a Git fix is not a saga step.** Undoing a fix that restored the known-good value would bring the bad value back. A fix that does not help escalates (R6) and is not undone.

**Still open:** the Decision above says every assumption is listed in PLAN.md section 15. Today that section lists the first eight only. Items 1 to 14 above are on screen where they apply, and should be added to section 15 (Sayem's file).

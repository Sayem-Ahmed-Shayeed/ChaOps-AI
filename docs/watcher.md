# The watcher: Sardar notices trouble by itself

Until now a person had to load a run before Sardar did anything. The watcher lets the platform
open a watch alert on its own, in two ways, and with live telemetry it opens a real investigation of
the live data too. It is off until someone turns it on.

## What it watches

1. **The live sweep.** While Settings has `watch_mode` set to `on` and telemetry is `live`, the
   worker checks each service in the SLO file every `interval_seconds` (60 s by default). It asks
   Prometheus (Istio `istio_requests_total`, the caller side) for requests and 5xx answers over the
   last hour and the last 5 minutes. A service pages only when the burn-rate ladder of
   `cha_bagan/core/budget.py` pages on both windows, the same `page` decision that the platform's
   alert rule reads.
2. **Alertmanager.** The platform's `POST /api/alerts/webhook` accepts the Prometheus Alertmanager
   webhook (format version 4). A `firing` alert opens a watch alert for its service. A `resolved`
   alert is recorded on the open watch alert, and opens nothing.

A service never has more than one open watch alert. The same alert fingerprint never opens a second
one. After a sweep watch alert closes, the same service waits `cooldown_seconds` (900 s by default)
before the sweep may open another, so one long outage does not open fifty.

## What it does when it sees trouble

With `watch_mode` on and telemetry `live`, a new watch alert opens a real investigation: a **live run**
and its incident, in the same transaction as the watch alert. Both the sweep and a firing webhook alert
do this, under the same rules as before (one open watch alert per service, so one watcher incident per
service, the cooldown after a sweep alert closes, and the same fingerprint never twice).

A live run is not a scenario. It is one service and one time window, from 30 minutes before the alert
until now (at most 72 hours), on the 1-minute grid. It is recorded as it is:

- the run's `context.source` says `kind: live`, the service, the window, and what triggered it (the
  sweep and its time, or the webhook alert's fingerprint, name and start time); `source_file` is `live`;
- the incident's detection events (`incident_detected`, `indicator_computed`) and the `watch_alert` event
  have the actor `watcher`. The investigation that follows is the agent's and the Brain's, as for any run.

What a live run reads, and from where:

| Part | Source |
|---|---|
| Counters | Prometheus on the live stack, through the live telemetry adapter, for the window |
| Logs | Loki on the live stack, for the window |
| Traces | Tempo on the live stack, for the window |
| Change events and config revisions | the recorded change log of the live estate: the 72-hour file that `ops/telemetry/stack.sh load` replayed into the stack. This is the same source the 72-hour runs on the live stack already use. The stack has no live change feed |
| Service directory and controllers | the same recorded estate file |

`stack.sh load` writes the catalogue id of the file it replayed to `.stack/estate`.
`CHA_BAGAN_LIVE_ESTATE=<catalogue id>` overrides it, for a stack loaded before that file existed.

The worker then investigates the run like a 72-hour run: the indicator and burn, attribution, blast
radius, and a plan through the same gates. If a part cannot be read, the run still opens, that part is
marked unknown (a backend that does not answer, no counter series in the window, or no named estate for
the change events), and the incident goes to `NEEDS_REVIEW` with the reason, for example
"live data missing, marked unknown: logs: loki: URLError ...". Nothing is attributed or planned from a
guess. If the full indicator over the window finds no incident where the watcher paged, the incident also
goes to `NEEDS_REVIEW`, with the indicator's own reason.

The notification stays, and now names the incident:
"Sardar opened INC-0007 for payments-api: burning at 14x". Its `incident_id` is the incident, and its
`data` carries `incident`, `run_id` and `watch_alert`.

With telemetry `fixture`, a new watch alert opens no run. The watcher writes the `watch_alert` event and
the notification, and both say why: "A live investigation needs Settings, Telemetry: live". The webhook's
reply says it too, in `investigation`. With `watch_mode` off, the webhook opens only the watch alert, as
before, and the sweep does nothing.

Nothing is approved or run by the watcher. Every gate stays where it is.

## How to turn it on

1. Set the webhook token where the API runs (only needed for the webhook):
   `export CHA_BAGAN_WEBHOOK_TOKEN=<a long random string>`. Without it, the webhook refuses every call.
2. Set the telemetry to live (Settings, Telemetry), and start the stack with `ops/telemetry/stack.sh`.
   The sweep does nothing while telemetry is `fixture`.
3. Settings, Watcher: set `watch_mode` to `on`. `GET /api/watch` shows the mode, the last sweep and
   the open watch alerts. `GET /api/platform` shows the mode too.

## Why the worker's own loop is the default

The sweep runs inside the worker's heartbeat thread. The worker already writes a heartbeat every
2 seconds, and the platform raises a "worker stalled" alert when it goes quiet for 60 seconds. A
cron job can stop silently (the machine sleeps, the crontab is edited, the user changes), and nothing
on the platform would say so. The cron form is there for a site that cannot keep the worker running.

## Cron form

Run one sweep every minute. It does nothing while `watch_mode` is off:

```
* * * * * cd /path/to/ChaOps-AI && CHA_BAGAN_DB=/path/to/platform.db make watch-once >> /var/log/chaops-watch.log 2>&1
```

Use this instead of the worker's loop, not with it. Both respect `interval_seconds`, so running
both is harmless, but the loop is the one with the stall alert.

## Alertmanager configuration

Send the token from a file, not inline in the config:

```yaml
receivers:
  - name: cha-bagan
    webhook_configs:
      - url: http://API_HOST:8001/api/alerts/webhook
        send_resolved: true
        http_config:
          authorization:
            type: Bearer
            credentials_file: /etc/alertmanager/chabagan-webhook-token
route:
  receiver: cha-bagan
```

Each alert needs the labels `alertname`, `service` and `severity`. Alerts without them are refused
with a validation error.

## Demo on the live stack

Use a placeholder token. Replace `API` with the API address. The live stack holds the 72-hour estate it
replayed, with its original timestamps, so the window around "now" has no counters. The demo therefore
shows the honest path: the run opens, and the incident goes to `NEEDS_REVIEW` with the missing part named.

```
# 0. The stack, with the estate it replays named in .stack/estate (a stack loaded earlier:
#    export CHA_BAGAN_LIVE_ESTATE=<the catalogue id it was loaded with> where the API and worker run)
bash ops/telemetry/stack.sh up            # or: bash ops/telemetry/stack.sh load <catalogue id>
export CHA_BAGAN_WEBHOOK_TOKEN=PLACEHOLDER_TOKEN   # where the API runs
make api   # and, in another shell: make worker

# 1. Telemetry live and the watcher on (a Settings change, as a platform engineer)
curl -s -X PUT http://API/api/settings -H 'Content-Type: application/json' \
  -H 'X-Actor: rafi' -H 'X-Role: platform_engineer' -d '{"telemetry_adapter": "live", "watch_mode": "on"}'

# 2. Send a firing alert, as Alertmanager would. The reply names the watch alert and the incident
curl -s -X POST http://API/api/alerts/webhook -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer PLACEHOLDER_TOKEN' \
  -d '{"version":"4","status":"firing","alerts":[{"status":"firing","labels":{"alertname":"PaymentsBurn","service":"payments-api","severity":"critical"},"annotations":{},"startsAt":"2026-12-05T01:20:00Z","fingerprint":"demo-1"}]}'

# 3. The live run, its incident (after the worker's next pass), and the notification
curl -s http://API/api/runs
curl -s http://API/api/incidents/INC-XXXX          # the id from step 2
curl -s http://API/api/notifications
```

Sending the same payload again opens nothing (`"opened": []`).

What to expect on the replayed estate. With `startsAt` this morning, the window has no counter series, so
the incident goes to `NEEDS_REVIEW` with "live data missing, marked unknown: counters: prometheus: no
series in the window". With a `startsAt` inside the replayed estate's last hours (a new fingerprint), the
window reaches back into the replayed data: the run reads its counters, logs and traces from the stack,
the 72-hour analysis runs on them with the estate's change log, and the incident goes to `NEEDS_REVIEW`
with the analysis's own reason (for example "no burn now", and the config changes it sees as latent risks).

## Limits

- A live run's change events are the recorded change log of the live estate, not a live change feed.
  The stack has none. A change made after the estate was recorded is not seen.
- The window is 30 minutes before the alert until now. On the replayed estate, whose timestamps are days
  old, that window has no counters, so the incident goes to `NEEDS_REVIEW` with that reason. A stack fed
  with current data is read like any other.
- Counters are read as the backfilled series (no `job` label), as the 72-hour runs read them. Series that
  Prometheus scraped itself are not read, so a stack with only scraped data gives "no series in the window".
- The live run's indicator is the edge service's, as for every 72-hour run. The incident keeps the service
  that paged.
- The live sweep counts raw Istio requests at the caller. It does not apply the exclusions in
  `config/slo.yaml` (canary, mesh rate limit, retried attempts), so it can page where a full
  indicator would not. Treat it as an early warning.
- The webhook trusts Alertmanager's alert status. It does not check the alert against the telemetry.
- State is kept in the platform database. Fingerprints are kept for the newest 500 alerts.
- The sweep is run by one worker. Two workers would both sweep, and the one-open-per-service rule
  still holds, because both read and write the state in one transaction.
- The cooldown and interval are in `config/app.yaml` (`watch:` block). The mode is a Settings value,
  off by default, and it is not in the config file.
- Text in alert labels and annotations is data. It goes into a notification and is never used as an
  instruction.

# The watcher: Sardar notices trouble by itself

Until now a person had to load a run before Sardar did anything. The watcher lets the platform
open a watch alert on its own, in two ways. It is off until someone turns it on.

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

A watch alert is not an incident. A run for a live time window cannot be started today, because the
only way to create a run is to load a scenario file, and the watcher will not fake one. So the watcher:

- writes a `watch_alert` event in the history with the actor `watcher`;
- writes a notification through the existing notifier, so it shows in Messages on the web and on
  the phone. Example: "Sardar saw payments-api burning at 14x since 07:20 BST. Load a run to investigate".

Nothing is approved or run. Every gate stays where it is. A person loads a run from the usual page.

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

## Demo: three steps

Use a placeholder token. Replace `API` with the API address.

```
# 1. Turn the watcher on (a Settings change, as a platform engineer)
curl -s -X PUT http://API/api/settings -H 'Content-Type: application/json' \
  -H 'X-Actor: rafi' -H 'X-Role: platform_engineer' -d '{"watch_mode": "on"}'

# 2. Send a firing alert, as Alertmanager would
curl -s -X POST http://API/api/alerts/webhook -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer PLACEHOLDER_TOKEN' \
  -d '{"version":"4","status":"firing","alerts":[{"status":"firing","labels":{"alertname":"PaymentsBurn","service":"payments-api","severity":"critical"},"annotations":{},"startsAt":"2026-12-05T01:20:00Z","fingerprint":"demo-1"}]}'

# 3. See the open watch alert, and the notification on the phone or web
curl -s http://API/api/watch
curl -s http://API/api/notifications
```

## Limits

- A watch alert is not an incident. It cannot be investigated from the watch alert itself. Load a run
  to investigate, as the notification says.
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

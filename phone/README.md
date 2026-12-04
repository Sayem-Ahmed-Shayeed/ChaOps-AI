# On-call phone app

Owner: Sayem. Night work, and the first thing to cut if we are late (PLAN.md section 11).

Create it when its turn comes:

```bash
flutter create --platforms=android --project-name chaops_oncall phone
```

Then in `phone/android/app/build.gradle.kts` set `ndkVersion = "30.0.16248370"`.

What it does (signature move 8): polls `GET /api/notifications` on the local network, shows the alert card in English or Bangla, hold to approve with a reason (`POST /api/incidents/{id}/approvals`), and "Ask the author" (`POST /api/incidents/{id}/ask-author`).

# On-call phone app

Owner: Sayem. Flutter, Android and web. Signature move 8: what needs a person reaches the person on call.

## What it does

- **Messages.** It polls `GET /api/notifications` every 5 seconds, newest first, and shows how many are still waiting. A new message buzzes the phone once. The notifier in the backend writes these messages from the event history (approval needed, escalated, review needed, a question to the author, and the author's answer).
- **The alert.** Opening a message loads its incident: the share of user requests failing, the exact change that caused it (`maxConnections: 200 → 20`), and who made it.
- **Hold to approve.** You approve the fix Sardar proposes by holding the button for 1.2 seconds, so a pocket tap never approves anything. A reason is required, and it is recorded with your name and role (`POST /api/incidents/{id}/approvals` with the action's hash). Reject is one tap.
- **Run this fix once.** Once a fix is approved, this button queues it (`POST /api/incidents/{id}/actions` with its idempotency key). The worker applies it once and commits it to Git.
- **Ask the author.** When a person made the change, Sardar drafts a message to them with the change, the error rate and the evidence (`POST /api/incidents/{id}/ask-author`). Their answer comes back as a message.
- **Reply.** You can acknowledge any message with a short note, or answer as the author.
- **English and Bangla.** One tap switches the app's own words. Texts from the API are shown as they come.

The API checks the role on every request. In Settings you set the API address, your name and your role (`sre`, `platform_engineer` or `service_owner`).

## Code

`lib/` is split by feature. At the top: `config.dart` (settings), `api.dart` (the endpoints), `models.dart` (the JSON it reads) and `strings.dart` (English and Bangla).

- `features/inbox/`: the screen, the pine "waiting for you" header, one message tile.
- `features/alert/`: the screen, the live panel (the error rate), the cause, the decision panel with hold to confirm, the outcome line, the message with its reply, ask the author.
- `features/settings/`: the settings screen.
- `shared/`: small widgets more than one feature uses (labels, the kind chip, empty, loading and error states).
- `theme/`: the web app's colours (pine, leaf, chai, red), light and dark. The app follows the system's dark mode.
- `motion/`: three LIGHT recipes copied from the reel-inspiration motion library (count-up, reveal, tokens). Every one stops under the system's reduce-motion setting. The hold to approve keeps its full 1.2 s even then.

The tests in `test/` cover the JSON, the hold button (also with animations off), the whole approve-then-run flow against a fake API, the inbox order and its empty and error states, and the alert in Bangla on a phone-sized dark screen.

```bash
cd phone
flutter analyze
flutter test
```

## Run it

**In a browser, next to the demo API.** The API has no CORS, so the web build is served on the same origin, with `/api` proxied to the demo API on port 8001:

```bash
cd phone && flutter build web --no-web-resources-cdn
cd ../web && npx vite preview --config phone-preview.config.mjs     # http://127.0.0.1:4175
```

Open it with the browser's phone view (DevTools, device toolbar) for the phone size.

**On the Android emulator.** The app's default address, `http://10.0.2.2:8001`, is the laptop as the emulator sees it:

```bash
cd phone && flutter run
```

**On a real phone over USB** (no Wi-Fi needed): build with the address set, forward the port over the cable, and install.

```bash
cd phone && flutter build apk --debug --dart-define=CHA_API=http://127.0.0.1:8001
adb reverse tcp:8001 tcp:8001          # the phone's 127.0.0.1:8001 is now the laptop's API
adb install -r build/app/outputs/flutter-apk/app-debug.apk
```

Run `adb reverse` again after the cable is unplugged.

**On a real phone** on the same Wi-Fi, start the API on every interface (`uv run uvicorn cha_bagan.api.main:app --port 8001 --host 0.0.0.0`). Then set the laptop's address in the app's Settings, for example `http://192.168.0.10:8001`. The demo has no login: the role header is the demo identity (PLAN.md section 7), so do this only on a network you trust.

Build an APK with `flutter build apk --debug`. The Android project uses NDK `30.0.16248370` (`android/app/build.gradle.kts`).

## Floating chat head (Android)

A round Sardar bubble floats over the home screen and other apps, like a Messenger chat head. Its red badge shows how many messages wait for a person (the same count as the inbox). Drag it to a side edge and it snaps there. Tap it to open the inbox.

To turn it on, open Settings in the app and switch on "Floating chat head". Android asks you to allow "Display over other apps" for Sardar. Samsung phones may also ask about it under the app's permissions or special access, so allow it there too. Then go back to the app: the bubble starts by itself.

The bubble runs as a foreground service with an ongoing notification, "Sardar chat head is on". The notification is the only sign it is running, and it is low importance.

To remove it, drag the bubble onto the red close button at the bottom of the screen, or press and hold the bubble. You can also switch the setting off in Settings.

The code is in `android/app/src/main/kotlin/bd/deepnetlab/chaops_oncall/ChatHeadService.kt`, with the channel `chaops/chat_head` in `MainActivity.kt` and the Dart side in `lib/shared/chat_head.dart`. The chat head does nothing on the web build.

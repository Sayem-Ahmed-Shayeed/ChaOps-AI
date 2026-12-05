import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// The floating chat head (Android only): a round Sardar bubble over other apps, with the count of messages
/// waiting for a person. Native code is in android/.../ChatHeadService.kt; this talks to it over a MethodChannel.
///
/// On the web and on other platforms every call does nothing, so the web preview keeps working.
class ChatHead {
  ChatHead({MethodChannel? channel}) : _channel = channel ?? const MethodChannel(_name) {
    _channel.setMethodCallHandler(_onCall);
  }

  static const _name = 'chaops/chat_head';

  final MethodChannel _channel;

  /// The bubble was tapped: the app should show its inbox.
  VoidCallback? onOpenInbox;

  /// The bubble was closed on the phone (dragged to the close target or long-pressed): the switch goes off.
  VoidCallback? onClosed;

  String? _lastBadge; // the last count and title sent, so the same values are not sent every 5 seconds

  /// True only where the chat head exists: Android, not the web.
  static bool get supported => !kIsWeb && defaultTargetPlatform == TargetPlatform.android;

  Future<dynamic> _onCall(MethodCall call) async {
    switch (call.method) {
      case 'openInbox':
        onOpenInbox?.call();
      case 'bubbleClosed':
        onClosed?.call();
    }
    return null;
  }

  /// Whether the user has allowed "Display over other apps" for this app.
  Future<bool> canDrawOverlays() async {
    if (!supported) return false;
    try {
      return await _channel.invokeMethod<bool>('canDrawOverlays') ?? false;
    } on PlatformException {
      return false;
    }
  }

  /// Opens the system screen where the user allows "Display over other apps". The user taps it on the phone.
  Future<bool> openOverlaySettings() async {
    if (!supported) return false;
    try {
      await _channel.invokeMethod<void>('openOverlaySettings');
      return true;
    } on PlatformException {
      return false;
    }
  }

  /// Starts the bubble. Returns false when it could not start (the reason is in [lastError]).
  Future<bool> show() async {
    if (!supported) return false;
    try {
      _lastBadge = null;
      await _channel.invokeMethod<void>('show');
      lastError = null;
      return true;
    } on PlatformException catch (e) {
      lastError = e.message ?? e.code;
      return false;
    } on MissingPluginException catch (e) {
      lastError = e.message ?? 'no native chat head';
      return false;
    }
  }

  /// The reason the last [show] failed, for a short line in Settings.
  String? lastError;

  Future<void> hide() async {
    if (!supported) return;
    try {
      await _channel.invokeMethod<void>('hide');
    } on PlatformException {
      // Nothing to hide.
    } on MissingPluginException {
      // No native side in this build.
    }
  }

  /// Sets the badge to [count] and the label to [title] (the latest waiting message). Only sends a change.
  Future<void> update(int count, String title) async {
    if (!supported) return;
    final key = '$count|$title';
    if (key == _lastBadge) return;
    try {
      await _channel.invokeMethod<void>('update', {'count': count, 'title': title});
      _lastBadge = key;
    } on PlatformException {
      // The bubble is off or the native side refused: the next change is sent again.
    } on MissingPluginException {
      // No native side in this build.
    }
  }
}

/// The app's one chat head.
final chatHead = ChatHead();

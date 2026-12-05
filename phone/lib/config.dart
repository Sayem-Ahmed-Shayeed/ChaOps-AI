import 'package:flutter/foundation.dart';

/// Who is on call, where the API is, and the language. Kept in memory: the demo sets it once.
class Settings extends ChangeNotifier {
  Settings()
      : baseUrl = _defaultBaseUrl(),
        lang = kIsWeb && Uri.base.queryParameters['lang'] == 'bn' ? 'bn' : 'en';

  String baseUrl;
  String actor = 'oncall.phone';
  String role = 'sre';
  String lang; // the web build starts in Bangla with ?lang=bn
  bool floatingChatHead = false; // the user turned the chat head on (Android only)

  static const roles = ['sre', 'platform_engineer', 'service_owner'];

  bool get canApprove => role == 'sre' || role == 'platform_engineer';

  void update({String? baseUrl, String? actor, String? role, String? lang, bool? floatingChatHead}) {
    if (baseUrl != null) this.baseUrl = baseUrl.trim().replaceAll(RegExp(r'/+$'), '');
    if (actor != null && actor.trim().isNotEmpty) this.actor = actor.trim();
    if (role != null) this.role = role;
    if (lang != null) this.lang = lang;
    if (floatingChatHead != null) this.floatingChatHead = floatingChatHead;
    notifyListeners();
  }

  /// The web build is served next to the API, so it uses its own origin. A build can set the address
  /// with --dart-define=CHA_API=... (for a phone on USB with `adb reverse tcp:8001 tcp:8001`, that is
  /// http://127.0.0.1:8001). Otherwise the Android emulator reaches the laptop at 10.0.2.2.
  static const _fromBuild = String.fromEnvironment('CHA_API');
  static String _defaultBaseUrl() =>
      kIsWeb ? Uri.base.origin : (_fromBuild.isNotEmpty ? _fromBuild : 'http://10.0.2.2:8001');
}

final settings = Settings();

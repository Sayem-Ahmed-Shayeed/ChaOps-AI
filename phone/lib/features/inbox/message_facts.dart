import '../../models.dart';

final _severity = RegExp(r'\bSEV-[1-4]\b');
final _service = RegExp(r'^([a-z0-9]+(?:-[a-z0-9]+)+), ');

/// The severity and service a message names, read from its own text for the inbox's labels only.
/// The JSON has no fields for them; a message that does not name them shows no label.
extension MessageFacts on AppNotification {
  /// "SEV-1" when the title or body names a severity.
  String? get severity => _severity.firstMatch('$title $body')?.group(0);

  /// "payments-api" when the body starts with "payments-api, ".
  String? get service => _service.firstMatch(body)?.group(1);
}

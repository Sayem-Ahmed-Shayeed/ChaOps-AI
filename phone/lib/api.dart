import 'dart:convert';

import 'package:http/http.dart' as http;

import 'config.dart';
import 'models.dart';

/// The API's one error shape: {"error": CODE, "message": ..., "detail": ...}.
class ApiError implements Exception {
  ApiError(this.status, this.code, this.message, this.detail);

  final int status;
  final String code;
  final String message;
  final String detail;

  @override
  String toString() => detail.isEmpty ? message : '$message. $detail';
}

/// The endpoints the on-call phone uses. Every call says who is acting (X-Actor, X-Role).
class Api {
  Api([http.Client? client]) : _client = client ?? http.Client();

  final http.Client _client;
  static const _timeout = Duration(seconds: 10);

  Future<List<AppNotification>> notifications() async {
    final list = await _send('GET', '/notifications?limit=200') as List<dynamic>;
    final items = [for (final n in list) AppNotification.fromJson((n as Map).cast<String, dynamic>())];
    return items.reversed.toList(); // newest first
  }

  Future<Incident> incident(String id) async =>
      Incident.fromJson(((await _send('GET', '/incidents/${Uri.encodeComponent(id)}')) as Map).cast<String, dynamic>());

  /// approve, reject or escalate this exact action (its hash), with the reason recorded.
  Future<void> decide(Incident incident, PlanAction action, String decision, String rationale) async {
    await _send('POST', '/incidents/${Uri.encodeComponent(incident.id)}/approvals', {
      'plan_id': incident.planId,
      'action_id': action.id,
      'decision': decision,
      'action_hash': action.actionHash,
      'rationale': rationale,
    });
  }

  /// Queue the approved action. The worker runs it once (the idempotency key makes a resend harmless).
  Future<void> run(Incident incident, PlanAction action) async {
    await _send('POST', '/incidents/${Uri.encodeComponent(incident.id)}/actions', {
      'plan_id': incident.planId,
      'action_id': action.id,
      'idempotency_key': action.idempotencyKey,
    });
  }

  Future<void> reply(String notificationId, String text) async {
    await _send('POST', '/notifications/${Uri.encodeComponent(notificationId)}/reply', {'text': text});
  }

  Future<void> askAuthor(String incidentId, String message) async {
    await _send('POST', '/incidents/${Uri.encodeComponent(incidentId)}/ask-author',
        {'message': message, 'lang': settings.lang});
  }

  Future<dynamic> _send(String method, String path, [Map<String, dynamic>? body]) async {
    final request = http.Request(method, Uri.parse('${settings.baseUrl}/api$path'))
      ..headers.addAll({'Content-Type': 'application/json', 'X-Actor': settings.actor, 'X-Role': settings.role});
    if (body != null) request.body = jsonEncode(body);
    final http.Response response;
    try {
      response = await http.Response.fromStream(await _client.send(request).timeout(_timeout));
    } on Exception catch (e) {
      throw ApiError(0, 'UNREACHABLE', 'Cannot reach ${settings.baseUrl}', '$e');
    }
    final text = utf8.decode(response.bodyBytes);
    final decoded = text.isEmpty ? null : jsonDecode(text);
    if (response.statusCode >= 400) {
      final error = decoded is Map ? decoded : const {};
      throw ApiError(response.statusCode, '${error['error'] ?? 'HTTP_${response.statusCode}'}',
          '${error['message'] ?? 'The request failed'}', '${error['detail'] ?? ''}');
    }
    return decoded;
  }
}

/// The one client the screens use. Tests replace it with one over a fake HTTP client.
Api api = Api();

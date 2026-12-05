import 'dart:convert';

import 'package:chaops_oncall/api.dart';
import 'package:chaops_oncall/features/inbox/inbox_screen.dart';
import 'package:chaops_oncall/features/inbox/message_facts.dart';
import 'package:chaops_oncall/models.dart';
import 'package:chaops_oncall/strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

Map<String, dynamic> _message(int seq, String kind, {Object? reply}) => {
      'id': 'NTF-000$seq', 'seq': seq, 'incident_id': 'INC-000$seq', 'kind': kind,
      'title': 'INC-000$seq: message $seq', 'body': 'payments-api, SEV-1. something happened',
      'data': {}, 'at': DateTime.now().toUtc().toIso8601String(), 'reply': reply,
    };

/// Shows the inbox against [respond]. Each test ends by removing it, which stops its 5-second timer.
Future<void> _showInbox(WidgetTester tester, Future<http.Response> Function(http.Request) respond) async {
  api = Api(MockClient(respond));
  await tester.pumpWidget(const MaterialApp(home: InboxScreen()));
  await tester.pumpAndSettle();
}

void main() {
  tearDown(() => api = Api());

  test('a message names its severity and service in its text, or shows no label', () {
    final named = AppNotification.fromJson(_message(1, 'approval'));
    expect(named.severity, 'SEV-1');
    expect(named.service, 'payments-api');
    final plain = AppNotification.fromJson({..._message(2, 'ask_author'), 'body': 'Hello farhana, a question.'});
    expect(plain.severity, isNull);
    expect(plain.service, isNull);
  });

  test('ages read as minutes, hours and days', () {
    final now = DateTime(2026, 12, 5, 5);
    expect(ago(now.subtract(const Duration(seconds: 20)), now: now), 'just now');
    expect(ago(now.subtract(const Duration(minutes: 4)), now: now), '4 min ago');
    expect(ago(now.subtract(const Duration(hours: 2)), now: now), '2 h ago');
  });

  testWidgets('what waits for a person comes first, with the count', (tester) async {
    final reply = {'text': 'ok', 'actor': 'x', 'role': 'sre', 'at': '2026-12-05T04:01:00+06:00'};
    // The API lists oldest first: message 2 is newest, but it is answered.
    await _showInbox(tester, (_) async => http.Response(
        jsonEncode([_message(1, 'approval'), _message(2, 'escalated', reply: reply)]), 200));
    expect(find.text('Answered and earlier'), findsOneWidget);
    final waiting = tester.getTopLeft(find.text('INC-0001: message 1')).dy;
    final answered = tester.getTopLeft(find.text('INC-0002: message 2')).dy;
    expect(waiting, lessThan(answered));
    expect(find.textContaining('waiting for you'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('nothing waiting says so and how to check again', (tester) async {
    await _showInbox(tester, (_) async => http.Response('[]', 200));
    expect(find.text('Nothing waits for you'), findsOneWidget);
    expect(find.text('All quiet'), findsOneWidget);
    expect(find.textContaining('Pull down to check now'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('an unreachable API offers to try again and to open Settings', (tester) async {
    var calls = 0;
    await _showInbox(tester, (_) async {
      calls++;
      throw http.ClientException('connection refused');
    });
    expect(find.textContaining('Cannot reach the API'), findsOneWidget);
    expect(find.text('Nothing waits for you'), findsNothing); // unknown, not zero
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(calls, 2);
    expect(find.text('Open Settings'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });
}

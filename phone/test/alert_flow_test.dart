import 'dart:convert';

import 'package:chaops_oncall/api.dart';
import 'package:chaops_oncall/models.dart';
import 'package:chaops_oncall/features/alert/alert_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// A fake API for one incident: it records what the phone sends and moves the action like the real one.
class FakeApi {
  String state = 'held';
  final sent = <String, Map<String, dynamic>>{};

  Map<String, dynamic> incident() => {
        'id': 'INC-0001',
        'service': 'payments-api',
        'status': 'AWAITING_APPROVAL',
        'severity': {'level': 'SEV-1'},
        'indicator': {
          'user_visible': {'error_rate': 0.142}
        },
        'attribution': {
          'cause': {
            'object_kind': 'DestinationRule', 'object_name': 'ledger-service',
            'field': 'trafficPolicy.connectionPool.tcp.maxConnections', 'previous_value': 200, 'current_value': 20,
            'change_event': 'a41f9c2', 'author': 'someone@example.test', 'author_kind': 'human',
          }
        },
        'plan': {
          'id': 'PLAN-0001',
          'actions': [
            {
              'id': 'ACT-0001', 'action': 'apply_simulated_action', 'target': 'DestinationRule/ledger-service',
              'ladder_level': 'roll_back', 'decision': 'held', 'state': state, 'action_hash': 'HASH',
              'idempotency_key': 'INC-0001:PLAN-0001:ACT-0001',
              'params': {
                'set': [
                  {'field': 'trafficPolicy.connectionPool.tcp.maxConnections', 'to_value': '200'}
                ]
              },
            }
          ],
        },
      };

  Future<http.Response> handle(http.Request request) async {
    expect(request.headers['X-Role'], 'sre');
    final path = request.url.path;
    if (request.method == 'GET' && path == '/api/incidents/INC-0001') return http.Response(jsonEncode(incident()), 200);
    sent[path] = jsonDecode(request.body) as Map<String, dynamic>;
    if (path.endsWith('/approvals')) state = 'approved';
    if (path.endsWith('/actions')) state = 'queued';
    return http.Response('{}', path.endsWith('/actions') ? 202 : 200);
  }
}

void main() {
  testWidgets('hold to approve with a reason, then run the fix once', (tester) async {
    tester.view.physicalSize = const Size(800, 2400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final fake = FakeApi();
    api = Api(MockClient(fake.handle));
    final message = AppNotification(id: 'NTF-0001', seq: 1, incidentId: 'INC-0001', kind: 'approval',
        title: 'INC-0001: a fix waits for your approval', body: 'payments-api, SEV-1.', data: const {},
        at: DateTime.parse('2026-12-05T04:00:00+06:00'));

    await tester.pumpWidget(MaterialApp(home: AlertScreen(notification: message)));
    await tester.pumpAndSettle();
    expect(find.text('14.2% of user requests failing'), findsOneWidget);
    expect(find.text('maxConnections: 200 → 20'), findsOneWidget);
    expect(find.text('maxConnections = 200'), findsOneWidget);

    // no reason: nothing is sent
    final hold = find.text('Hold to approve');
    var gesture = await tester.startGesture(tester.getCenter(hold));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 1300));
    await gesture.up();
    await tester.pumpAndSettle();
    expect(fake.sent, isEmpty);
    expect(find.textContaining('Write a reason first'), findsOneWidget);

    await tester.enterText(find.widgetWithText(TextField, 'Your reason'), 'restore the ledger pool');
    gesture = await tester.startGesture(tester.getCenter(hold));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 1300));
    await gesture.up();
    await tester.pumpAndSettle();
    expect(fake.sent['/api/incidents/INC-0001/approvals'], {
      'plan_id': 'PLAN-0001',
      'action_id': 'ACT-0001',
      'decision': 'approve',
      'action_hash': 'HASH',
      'rationale': 'restore the ledger pool',
    });

    await tester.tap(find.text('Run this fix once'));
    await tester.pumpAndSettle();
    expect(fake.sent['/api/incidents/INC-0001/actions'],
        {'plan_id': 'PLAN-0001', 'action_id': 'ACT-0001', 'idempotency_key': 'INC-0001:PLAN-0001:ACT-0001'});
  });
}

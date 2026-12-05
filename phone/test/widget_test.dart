import 'package:chaops_oncall/models.dart';
import 'package:chaops_oncall/features/alert/hold_to_confirm.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Map<String, dynamic> _incident({String decision = 'held', String state = 'held'}) => {
      'id': 'INC-0001',
      'service': 'payments-api',
      'status': 'AWAITING_APPROVAL',
      'summary': 'payments-api: 14.2% of user requests failing',
      'severity': {'level': 'SEV-1'},
      'indicator': {
        'user_visible': {'error_rate': 0.142}
      },
      'attribution': {
        'cause': {
          'object_kind': 'DestinationRule',
          'object_name': 'ledger-service',
          'field': 'trafficPolicy.connectionPool.tcp.maxConnections',
          'previous_value': 200,
          'current_value': 20,
          'change_event': 'a41f9c2',
          'author': 'someone@example.test',
          'author_kind': 'human',
        }
      },
      'plan': {
        'id': 'PLAN-0001',
        'actions': [
          {
            'id': 'ACT-0001',
            'action': 'apply_simulated_action',
            'target': 'DestinationRule/ledger-service',
            'ladder_level': 'roll_back',
            'decision': decision,
            'state': state,
            'action_hash': 'h',
            'idempotency_key': 'k',
            'params': {
              'set': [
                {'field': 'trafficPolicy.connectionPool.tcp.maxConnections', 'to_value': '200'}
              ]
            },
          }
        ],
      },
    };

void main() {
  test('reads the incident the API returns', () {
    final incident = Incident.fromJson(_incident());
    expect(incident.errorRate, 0.142);
    expect(incident.cause!.shortField, 'maxConnections');
    expect(incident.cause!.hasPersonToAsk, isTrue);
    expect(incident.nextAction!.sets, ['maxConnections = 200']);
    expect(incident.nextAction!.awaitingApproval, isTrue);
  });

  test('an approved action may run, an executed one offers nothing', () {
    expect(Incident.fromJson(_incident(state: 'approved')).nextAction!.runnable, isTrue);
    expect(Incident.fromJson(_incident(decision: 'ready', state: 'executed')).nextAction, isNull);
  });

  test('a notification needs an answer until it has one, and an answer never does', () {
    Map<String, dynamic> n(String kind, {Object? reply}) =>
        {'id': 'NTF-0001', 'seq': 1, 'incident_id': 'INC-0001', 'kind': kind, 'title': 't', 'body': 'b',
         'data': {}, 'at': '2026-12-05T04:00:00+06:00', 'reply': reply};
    expect(AppNotification.fromJson(n('approval')).needsAnswer, isTrue);
    expect(AppNotification.fromJson(n('author_replied')).needsAnswer, isFalse);
    final reply = {'text': 'ok', 'actor': 'x', 'role': 'sre', 'at': '2026-12-05T04:01:00+06:00'};
    expect(AppNotification.fromJson(n('approval', reply: reply)).needsAnswer, isFalse);
    final settled = n('approval')..['settled'] = 'No longer waiting: INC-0001 is now verifying.';
    expect(AppNotification.fromJson(settled).needsAnswer, isFalse);
    // The API's `waiting` decides when it is there: an acknowledged approval still waits for its incident.
    expect(AppNotification.fromJson(n('approval', reply: reply)..['waiting'] = true).needsAnswer, isTrue);
    expect(AppNotification.fromJson(n('ask_author', reply: reply)..['waiting'] = false).needsAnswer, isFalse);
    expect(AppNotification.fromJson(n('approval')..['waiting'] = false).needsAnswer, isFalse);
  });

  testWidgets('a short tap does not approve, holding does', (tester) async {
    var confirmed = 0;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: HoldToConfirm(label: 'Hold to approve', onConfirmed: () => confirmed++)),
    ));
    final button = find.text('Hold to approve');

    final tap = await tester.startGesture(tester.getCenter(button));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    await tap.up();
    await tester.pumpAndSettle();
    expect(confirmed, 0);

    final hold = await tester.startGesture(tester.getCenter(button));
    await tester.pump(); // the animation's first frame only records its start
    await tester.pump(const Duration(milliseconds: 1300));
    await hold.up();
    await tester.pumpAndSettle();
    expect(confirmed, 1);
  });
}

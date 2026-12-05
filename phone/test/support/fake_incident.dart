import 'dart:convert';

import 'package:chaops_oncall/api.dart';
import 'package:chaops_oncall/models.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// The approval message the alert tests open.
final approvalMessage = AppNotification(
  id: 'NTF-0001', seq: 1, incidentId: 'INC-0001', kind: 'approval',
  title: 'INC-0001: a fix waits for your approval', body: 'payments-api, SEV-1.', data: const {},
  at: DateTime.parse('2026-12-05T04:00:00+06:00'),
);

/// An API that answers GET /api/incidents/INC-0001 with one SEV-1 incident whose fix is in [state].
Api fakeIncidentApi({String state = 'held'}) => Api(MockClient((request) async => http.Response(
      jsonEncode({
        'id': 'INC-0001', 'service': 'payments-api', 'status': 'AWAITING_APPROVAL',
        'severity': {'level': 'SEV-1'},
        'indicator': {'user_visible': {'error_rate': 0.142}},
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
              'idempotency_key': 'k',
              'params': {'set': [{'field': 'trafficPolicy.connectionPool.tcp.maxConnections', 'to_value': '200'}]},
            }
          ],
        },
      }),
      200,
    )));

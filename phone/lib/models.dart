/// The parts of the API's JSON the phone shows. Unknown fields are ignored.
library;

class Reply {
  Reply({required this.text, required this.actor, required this.role, required this.at});

  factory Reply.fromJson(Map<String, dynamic> j) => Reply(
        text: '${j['text']}',
        actor: '${j['actor']}',
        role: '${j['role']}',
        at: DateTime.parse('${j['at']}'),
      );

  final String text;
  final String actor;
  final String role;
  final DateTime at;
}

class AppNotification {
  AppNotification({
    required this.id,
    required this.seq,
    required this.incidentId,
    required this.kind,
    required this.title,
    required this.body,
    required this.data,
    required this.at,
    this.reply,
    this.settled,
    this.waiting,
  });

  factory AppNotification.fromJson(Map<String, dynamic> j) => AppNotification(
        id: '${j['id']}',
        seq: j['seq'] as int,
        incidentId: '${j['incident_id']}',
        kind: '${j['kind']}',
        title: '${j['title']}',
        body: '${j['body'] ?? ''}',
        data: (j['data'] as Map?)?.cast<String, dynamic>() ?? const {},
        at: DateTime.parse('${j['at']}'),
        reply: j['reply'] == null ? null : Reply.fromJson((j['reply'] as Map).cast<String, dynamic>()),
        settled: j['settled'] as String?,
        waiting: j['waiting'] as bool?,
      );

  final String id;
  final int seq;
  final String incidentId;
  final String kind; // approval, escalated, review, ask_author, author_replied
  final String title;
  final String body;
  final Map<String, dynamic> data;
  final DateTime at;
  final Reply? reply;

  /// Why it no longer needs anyone (its incident moved on, for example approved), or null while it still does.
  final String? settled;

  /// Still needs a person, as the API decides it (an acknowledgement does not end an approval's wait).
  /// Null from an API that does not send it.
  final bool? waiting;

  /// Still waits for a person: the API's [waiting]. Without it, not answered, not settled by its incident moving
  /// on, and not itself an answer (the web's rule too).
  bool get needsAnswer => waiting ?? (reply == null && settled == null && kind != 'author_replied');
}

class Cause {
  Cause({
    required this.objectKind,
    required this.objectName,
    required this.field,
    required this.previousValue,
    required this.currentValue,
    required this.changeEvent,
    this.author,
    this.authorKind,
  });

  factory Cause.fromJson(Map<String, dynamic> j) => Cause(
        objectKind: '${j['object_kind']}',
        objectName: '${j['object_name']}',
        field: '${j['field']}',
        previousValue: '${j['previous_value']}',
        currentValue: '${j['current_value']}',
        changeEvent: '${j['change_event']}',
        author: j['author'] as String?,
        authorKind: j['author_kind'] as String?,
      );

  final String objectKind;
  final String objectName;
  final String field;
  final String previousValue;
  final String currentValue;
  final String changeEvent;
  final String? author;
  final String? authorKind;

  /// The field's own name, without its path: "maxConnections".
  String get shortField => field.split('.').last;

  /// A person made the change, so "Ask the author" has someone to ask (the API's rule too).
  bool get hasPersonToAsk => author != null && !const ['bot', 'service_account', 'ours'].contains(authorKind);
}

class PlanAction {
  PlanAction({
    required this.id,
    required this.action,
    required this.target,
    required this.ladderLevel,
    required this.decision,
    required this.state,
    required this.actionHash,
    required this.idempotencyKey,
    required this.sets,
  });

  factory PlanAction.fromJson(Map<String, dynamic> j) {
    final params = (j['params'] as Map?)?.cast<String, dynamic>() ?? const {};
    final sets = [
      for (final s in (params['set'] as List?) ?? const [])
        '${'${(s as Map)['field']}'.split('.').last} = ${s['to_value']}',
    ];
    return PlanAction(
      id: '${j['id']}',
      action: '${j['action']}',
      target: '${j['target']}',
      ladderLevel: '${j['ladder_level']}',
      decision: '${j['decision']}',
      state: '${j['state']}',
      actionHash: '${j['action_hash']}',
      idempotencyKey: '${j['idempotency_key']}',
      sets: sets,
    );
  }

  final String id;
  final String action;
  final String target;
  final String ladderLevel;
  final String decision;
  final String state;
  final String actionHash;
  final String idempotencyKey;
  final List<String> sets; // "maxConnections = 200"

  /// Held by a gate for a person's approval (the web's rule too).
  bool get awaitingApproval => decision == 'held' && (state == 'held' || state == 'proposed');

  /// Approved, or ready without one: a person may run it once.
  bool get runnable => state == 'approved' || (decision == 'ready' && state == 'proposed');
}

class Incident {
  Incident({
    required this.id,
    required this.service,
    required this.status,
    required this.summary,
    required this.actions,
    this.severity,
    this.errorRate,
    this.planId,
    this.cause,
  });

  factory Incident.fromJson(Map<String, dynamic> j) {
    final plan = (j['plan'] as Map?)?.cast<String, dynamic>();
    final cause = ((j['attribution'] as Map?)?['cause'] as Map?)?.cast<String, dynamic>();
    final rate = (((j['indicator'] as Map?)?['user_visible'] as Map?)?['error_rate']) as num?;
    return Incident(
      id: '${j['id']}',
      service: '${j['service']}',
      status: '${j['status']}',
      summary: '${j['summary'] ?? ''}',
      severity: (j['severity'] as Map?)?['level'] as String?,
      errorRate: rate?.toDouble(),
      planId: plan?['id'] as String?,
      cause: cause == null ? null : Cause.fromJson(cause),
      actions: [
        for (final a in (plan?['actions'] as List?) ?? const []) PlanAction.fromJson((a as Map).cast<String, dynamic>()),
      ],
    );
  }

  final String id;
  final String service;
  final String status;
  final String summary;
  final String? severity;
  final double? errorRate;
  final String? planId;
  final Cause? cause;
  final List<PlanAction> actions;

  /// The one action a person can act on now: the held one first, else one that may run.
  PlanAction? get nextAction {
    for (final a in actions) {
      if (a.awaitingApproval) return a;
    }
    for (final a in actions) {
      if (a.runnable) return a;
    }
    return null;
  }
}

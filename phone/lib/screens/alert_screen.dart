import 'package:flutter/material.dart';

import '../api.dart';
import '../models.dart';
import '../strings.dart';
import '../widgets/ask_author_box.dart';
import '../widgets/decision_panel.dart';
import '../widgets/incident_panel.dart';
import '../widgets/kind_chip.dart';
import '../widgets/reply_box.dart';

/// One message and its incident: what is wrong, the fix to approve and run, the reply, "Ask the author".
class AlertScreen extends StatefulWidget {
  const AlertScreen({super.key, required this.notification});

  final AppNotification notification;

  @override
  State<AlertScreen> createState() => _AlertScreenState();
}

class _AlertScreenState extends State<AlertScreen> {
  Incident? _incident;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final incident = await api.incident(widget.notification.incidentId);
      if (mounted) {
        setState(() {
          _incident = incident;
          _error = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final n = widget.notification;
    final incident = _incident;
    final action = incident?.nextAction;
    final cause = incident?.cause;
    return Scaffold(
      appBar: AppBar(title: Text(n.incidentId)),
      body: RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          padding: const EdgeInsets.all(12),
          children: [
            Row(children: [KindChip(n.kind), const SizedBox(width: 8), Text(n.id)]),
            const SizedBox(height: 8),
            Text(n.title, style: Theme.of(context).textTheme.titleLarge),
            const SizedBox(height: 4),
            SelectableText(n.body),
            const SizedBox(height: 12),
            if (_error != null) Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            if (incident == null && _error == null) const Center(child: CircularProgressIndicator()),
            if (incident != null) ...[
              IncidentPanel(incident),
              if (action != null)
                DecisionPanel(key: ValueKey('${action.id}:${action.state}'), incident: incident, action: action,
                    onChanged: _load)
              else if (n.kind == 'approval')
                Padding(padding: const EdgeInsets.all(8), child: Text(tr('nothing_to_approve'))),
              if (cause != null && cause.hasPersonToAsk && n.kind != 'ask_author' && n.kind != 'author_replied')
                Card(child: AskAuthorBox(incident: incident, cause: cause, onChanged: _load)),
            ],
            const SizedBox(height: 12),
            if (n.reply != null)
              Text('${tr('answered_by')} ${n.reply!.actor} (${n.reply!.role}): ${n.reply!.text}')
            else if (n.needsAnswer)
              ReplyBox(notification: n, onChanged: () {}),
          ],
        ),
      ),
    );
  }
}

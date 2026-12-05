import 'package:flutter/material.dart';

import '../../api.dart';
import '../../models.dart';
import '../../motion/motion_tokens.dart';
import '../../motion/reveal.dart';
import '../../shared/state_message.dart';
import '../../strings.dart';
import 'ask_author_box.dart';
import 'cause_card.dart';
import 'decision_panel.dart';
import 'live_panel.dart';
import 'message_card.dart';
import 'status_line.dart';

/// One message and its incident, in the order a person decides: how many users are hurt, the exact
/// change and who made it, then the fix to approve and run. The message and the reply come last.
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
    // The cause and the decision come in after the number, 60 ms apart ("details after a result", LIGHT).
    const first = MotionTokens.medium;
    return Scaffold(
      appBar: AppBar(title: Text(n.incidentId)),
      body: RefreshIndicator(
        onRefresh: _load,
        // One short page, built whole, so a card scrolled away and back does not reveal itself again.
        child: SingleChildScrollView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (_error != null)
              StateMessage(
                error: true,
                icon: Icons.cloud_off_outlined,
                title: tr('incident_unreachable'),
                body: _error,
                actions: [FilledButton.tonal(onPressed: _load, child: Text(tr('retry')))],
              ),
            if (incident == null && _error == null) StateMessage(loading: true, title: tr('loading_incident')),
            if (incident != null) ...[
              LivePanel(incident),
              const SizedBox(height: 6),
              if (cause != null) Reveal(key: const ValueKey('cause'), delay: first, child: CauseCard(cause)),
              Reveal(
                key: const ValueKey('decision'),
                delay: first + MotionTokens.stagger,
                child: action != null
                    ? DecisionPanel(
                        key: ValueKey('${action.id}:${action.state}'),
                        incident: incident,
                        action: action,
                        onChanged: _load)
                    : StatusLine.forIncident(incident) ??
                        (n.kind == 'approval'
                            ? StatusLine(tr('nothing_to_approve'), icon: Icons.info_outline, quiet: true)
                            : const SizedBox.shrink()),
              ),
              if (cause != null && cause.hasPersonToAsk && n.kind != 'ask_author' && n.kind != 'author_replied')
                Card(child: AskAuthorBox(incident: incident, cause: cause, onChanged: _load)),
            ],
            MessageCard(n),
          ]),
        ),
      ),
    );
  }
}

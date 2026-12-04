import 'package:flutter/material.dart';

import '../api.dart';
import '../config.dart';
import '../models.dart';
import '../strings.dart';
import 'attempt.dart';
import 'hold_to_confirm.dart';

/// The fix Sardar proposes: hold to approve it with a reason, or reject it. Once approved, run it once.
class DecisionPanel extends StatefulWidget {
  const DecisionPanel({super.key, required this.incident, required this.action, required this.onChanged});

  final Incident incident;
  final PlanAction action;
  final VoidCallback onChanged;

  @override
  State<DecisionPanel> createState() => _DecisionPanelState();
}

class _DecisionPanelState extends State<DecisionPanel> with Attempt {
  final _reason = TextEditingController();

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  void _decide(String decision, String success) {
    if (_reason.text.trim().isEmpty) {
      setState(() => error = tr('reason_first'));
      return;
    }
    attempt(() => api.decide(widget.incident, widget.action, decision, _reason.text.trim()), success,
        then: widget.onChanged);
  }

  @override
  Widget build(BuildContext context) {
    final action = widget.action;
    final text = Theme.of(context).textTheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(tr('fix'), style: text.titleSmall),
            Text('${action.ladderLevel} ${action.target}', style: const TextStyle(fontFamily: 'monospace')),
            for (final set in action.sets) Text(set, style: text.titleMedium),
            const SizedBox(height: 12),
            if (!settings.canApprove)
              Text(tr('only_operators'), style: TextStyle(color: Theme.of(context).colorScheme.error))
            else if (action.awaitingApproval) ...[
              TextField(
                controller: _reason,
                enabled: !busy,
                decoration: InputDecoration(labelText: tr('reason'), helperText: tr('reason_hint')),
              ),
              const SizedBox(height: 12),
              HoldToConfirm(
                label: tr('hold_to_approve'),
                enabled: !busy,
                onConfirmed: () => _decide('approve', tr('approved')),
              ),
              TextButton(onPressed: busy ? null : () => _decide('reject', tr('rejected')), child: Text(tr('reject'))),
            ] else if (action.runnable)
              FilledButton(
                onPressed: busy ? null : () => attempt(() => api.run(widget.incident, action), tr('queued'),
                    then: widget.onChanged),
                child: Text(tr('run')),
              ),
            const SizedBox(height: 8),
            outcome(context),
          ],
        ),
      ),
    );
  }
}

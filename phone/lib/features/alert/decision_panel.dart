import 'package:flutter/material.dart';

import '../../api.dart';
import '../../config.dart';
import '../../models.dart';
import '../../shared/attempt.dart';
import '../../shared/section_label.dart';
import '../../strings.dart';
import '../../theme/palette.dart';
import 'hold_to_confirm.dart';
import 'status_line.dart';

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
    final scheme = Theme.of(context).colorScheme;
    final text = Theme.of(context).textTheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 6,
          children: [
            SectionLabel(tr('fix')),
            for (final set in action.sets)
              Text(set,
                  style: text.titleMedium?.copyWith(fontFamily: Brand.mono, fontWeight: FontWeight.w600, color: scheme.secondary)),
            Text('${action.ladderLevel} ${action.target}',
                style: TextStyle(fontFamily: Brand.mono, fontSize: 13, color: scheme.onSurfaceVariant)),
            const SizedBox(height: 8),
            if (!settings.canApprove)
              Text(tr('only_operators'), style: TextStyle(color: scheme.error))
            else if (action.awaitingApproval) ...[
              TextField(
                controller: _reason,
                enabled: !busy,
                decoration: InputDecoration(labelText: tr('reason'), helperText: tr('reason_hint')),
              ),
              const SizedBox(height: 6),
              HoldToConfirm(label: tr('hold_to_approve'), enabled: !busy, onConfirmed: () => _decide('approve', tr('approved'))),
              Text(tr('hold_hint'), textAlign: TextAlign.center, style: text.bodySmall?.copyWith(color: scheme.onSurfaceVariant)),
              const SizedBox(height: 4),
              OutlinedButton(
                style: OutlinedButton.styleFrom(foregroundColor: scheme.error, side: BorderSide(color: scheme.error)),
                onPressed: busy ? null : () => _decide('reject', tr('rejected')),
                child: Text(tr('reject')),
              ),
            ] else if (action.runnable) ...[
              if (action.state == 'approved') StatusLine(tr('approved')),
              FilledButton.icon(
                onPressed: busy ? null : () => attempt(() => api.run(widget.incident, action), tr('queued'),
                    then: widget.onChanged),
                icon: const Icon(Icons.play_arrow_rounded),
                label: Text(tr('run')),
              ),
            ],
            outcome(context),
          ],
        ),
      ),
    );
  }
}

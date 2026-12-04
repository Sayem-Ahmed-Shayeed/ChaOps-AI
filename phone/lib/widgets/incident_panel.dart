import 'package:flutter/material.dart';

import '../models.dart';
import '../strings.dart';

/// What is wrong, in four lines: who is hurt and how much, and the exact change that caused it.
class IncidentPanel extends StatelessWidget {
  const IncidentPanel(this.incident, {super.key});

  final Incident incident;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final rate = incident.errorRate;
    final cause = incident.cause;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('${incident.id}  ·  ${incident.service}  ·  ${incident.severity ?? ''}  ·  ${incident.status}',
                style: text.labelMedium),
            if (rate != null) ...[
              const SizedBox(height: 8),
              Text('${(rate * 100).toStringAsFixed(1)}% ${tr('users_failing')}', style: text.headlineSmall),
            ],
            if (cause != null) ...[
              const SizedBox(height: 12),
              Text(tr('cause'), style: text.titleSmall),
              Text('${cause.objectKind}/${cause.objectName}', style: const TextStyle(fontFamily: 'monospace')),
              Text('${cause.shortField}: ${cause.previousValue} → ${cause.currentValue}', style: text.titleMedium),
              if (cause.author != null)
                Text('${tr('changed_by')}: ${cause.author} (${cause.changeEvent})', style: text.bodySmall),
            ],
          ],
        ),
      ),
    );
  }
}

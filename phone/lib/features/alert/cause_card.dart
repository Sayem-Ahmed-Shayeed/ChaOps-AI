import 'package:flutter/material.dart';

import '../../models.dart';
import '../../shared/section_label.dart';
import '../../strings.dart';
import '../../theme/palette.dart';

/// The exact change that caused the incident (`maxConnections: 200 → 20`), on which object, and who made it.
class CauseCard extends StatelessWidget {
  const CauseCard(this.cause, {super.key});

  final Cause cause;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final muted = scheme.onSurfaceVariant;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 6,
          children: [
            SectionLabel(tr('cause')),
            Text.rich(
              TextSpan(
                style: TextStyle(fontFamily: Brand.mono, fontSize: 20, fontWeight: FontWeight.w600, color: scheme.onSurface),
                children: [
                  TextSpan(text: '${cause.shortField}: '),
                  TextSpan(text: cause.previousValue, style: TextStyle(color: muted)),
                  const TextSpan(text: ' → '),
                  TextSpan(text: cause.currentValue, style: TextStyle(color: scheme.error)),
                ],
              ),
            ),
            Text('${cause.objectKind}/${cause.objectName}',
                style: TextStyle(fontFamily: Brand.mono, fontSize: 13, color: muted)),
            if (cause.author != null)
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 8,
                children: [
                  Icon(Icons.person_outline, size: 18, color: muted),
                  Expanded(child: Text('${tr('changed_by')}: ${cause.author} (${cause.changeEvent})')),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

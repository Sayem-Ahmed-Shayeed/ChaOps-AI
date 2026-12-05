import 'package:flutter/material.dart';

import '../../models.dart';
import '../../motion/reveal.dart';
import '../../strings.dart';

/// A settled outcome in a tinted strip: approved, queued, ran, rejected. Its tick grows in once (LIGHT).
class StatusLine extends StatelessWidget {
  const StatusLine(this.text, {super.key, this.icon = Icons.check_circle, this.quiet = false});

  final String text;
  final IconData icon;

  /// Grey instead of leaf green, for an outcome where nothing runs.
  final bool quiet;

  /// What became of the incident's fix once nothing is left to decide, or null if nothing did.
  static StatusLine? forIncident(Incident incident) {
    for (final a in incident.actions) {
      switch (a.state) {
        case 'queued' || 'executing':
          return StatusLine(tr('queued'), icon: Icons.schedule);
        case 'executed':
          return StatusLine(tr('executed'));
        case 'rejected':
          return StatusLine(tr('rejected'), icon: Icons.block, quiet: true);
      }
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final ink = quiet ? scheme.onSurfaceVariant : scheme.onSecondaryContainer;
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 6),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: quiet ? scheme.surfaceContainer : scheme.secondaryContainer,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 10,
        children: [
          Reveal(grow: true, child: Icon(icon, size: 20, color: quiet ? ink : scheme.secondary)),
          Expanded(child: Text(text, style: TextStyle(color: ink, fontWeight: FontWeight.w500))),
        ],
      ),
    );
  }
}

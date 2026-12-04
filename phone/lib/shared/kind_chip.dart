import 'package:flutter/material.dart';

import '../strings.dart';
import 'tag.dart';

/// The notification's kind as a coloured label: chai when it waits for a person, red when escalated.
class KindChip extends StatelessWidget {
  const KindChip(this.kind, {super.key});

  final String kind;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final color = switch (kind) {
      'approval' || 'ask_author' => scheme.tertiary,
      'escalated' => scheme.error,
      'review' => scheme.secondary,
      'author_replied' => scheme.primary,
      _ => scheme.onSurfaceVariant,
    };
    return Tag(tr('kind.$kind'), color: color);
  }
}

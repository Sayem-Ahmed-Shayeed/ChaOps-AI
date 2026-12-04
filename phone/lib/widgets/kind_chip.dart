import 'package:flutter/material.dart';

import '../strings.dart';

/// The notification's kind as a coloured label.
class KindChip extends StatelessWidget {
  const KindChip(this.kind, {super.key});

  final String kind;

  static const _colors = {
    'approval': Color(0xFFB45309),
    'escalated': Color(0xFFB91C1C),
    'review': Color(0xFF6D28D9),
    'ask_author': Color(0xFF8A5A2B),
    'author_replied': Color(0xFF2F6B3A),
  };

  @override
  Widget build(BuildContext context) {
    final color = _colors[kind] ?? Colors.grey.shade700;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(color: color.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(6)),
      child: Text(tr('kind.$kind'), style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w600)),
    );
  }
}

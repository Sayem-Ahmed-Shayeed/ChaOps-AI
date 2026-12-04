import 'package:flutter/material.dart';

import '../theme/palette.dart';

/// A small rounded label in [color] on a light wash of it: a kind, a severity, a service.
class Tag extends StatelessWidget {
  const Tag(this.text, {super.key, required this.color, this.mono = false});

  final String text;
  final Color color;
  final bool mono;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(color: color.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(6)),
      child: Text(
        text,
        style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w600, fontFamily: mono ? Brand.mono : null),
      ),
    );
  }
}

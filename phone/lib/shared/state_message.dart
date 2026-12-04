import 'package:flutter/material.dart';

/// An empty, loading or error state: what happened, and what to do next.
class StateMessage extends StatelessWidget {
  const StateMessage({
    super.key,
    required this.title,
    this.body,
    this.icon,
    this.loading = false,
    this.error = false,
    this.actions = const [],
  });

  final String title;
  final String? body;
  final IconData? icon;
  final bool loading;
  final bool error;
  final List<Widget> actions;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final text = Theme.of(context).textTheme;
    final ink = error ? scheme.onErrorContainer : scheme.onSurface;
    return Card(
      color: error ? scheme.errorContainer : null,
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 8,
          children: [
            if (loading)
              const SizedBox.square(dimension: 24, child: CircularProgressIndicator(strokeWidth: 2.5))
            else if (icon != null)
              Icon(icon, size: 28, color: error ? scheme.error : scheme.secondary),
            Text(title, style: text.titleMedium?.copyWith(color: ink, fontWeight: FontWeight.w600)),
            if (body != null) Text(body!, style: text.bodyMedium?.copyWith(color: ink.withValues(alpha: 0.8))),
            if (actions.isNotEmpty)
              Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: actions),
          ],
        ),
      ),
    );
  }
}

import 'package:flutter/material.dart';

/// Busy, error and done state for one button's request, shared by the panels.
mixin Attempt<T extends StatefulWidget> on State<T> {
  bool busy = false;
  String? error;
  String? done;

  Future<void> attempt(Future<void> Function() work, String success, {VoidCallback? then}) async {
    setState(() {
      busy = true;
      error = null;
      done = null;
    });
    try {
      await work();
      if (!mounted) return;
      setState(() => done = success);
      then?.call();
    } catch (e) {
      if (mounted) setState(() => error = '$e');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  /// The outcome line under a panel's buttons.
  Widget outcome(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final (text, icon, color) = error != null
        ? (error!, Icons.error_outline, scheme.error)
        : (done ?? '', Icons.check_circle_outline, scheme.secondary);
    if (text.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 8,
        children: [
          Icon(icon, size: 18, color: color),
          Expanded(child: Text(text, style: TextStyle(color: color))),
        ],
      ),
    );
  }
}

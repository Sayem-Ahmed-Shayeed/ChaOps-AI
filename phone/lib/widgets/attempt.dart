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
    if (error != null) return Text(error!, style: TextStyle(color: scheme.error));
    if (done != null) return Text(done!, style: TextStyle(color: scheme.primary));
    return const SizedBox.shrink();
  }
}

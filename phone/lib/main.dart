// Sardar's on-call phone (signature move 8): the messages that need a person, the alert with its
// cause, hold to approve the fix with a reason, run it once, reply, and "Ask the author".

import 'package:flutter/material.dart';

import 'config.dart';
import 'features/inbox/inbox_screen.dart';
import 'strings.dart';
import 'theme/app_theme.dart';

void main() => runApp(const OnCallApp());

class OnCallApp extends StatelessWidget {
  const OnCallApp({super.key});

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: settings,
      builder: (context, _) => MaterialApp(
        title: tr('app'),
        debugShowCheckedModeBanner: false,
        theme: buildTheme(Brightness.light),
        darkTheme: buildTheme(Brightness.dark),
        themeMode: ThemeMode.system,
        home: const InboxScreen(),
      ),
    );
  }
}

// Sardar's on-call phone (signature move 8): the messages that need a person, the alert with its
// cause, hold to approve the fix with a reason, run it once, reply, and "Ask the author".

import 'package:flutter/material.dart';

import 'config.dart';
import 'features/inbox/inbox_screen.dart';
import 'shared/chat_head.dart';
import 'strings.dart';
import 'theme/app_theme.dart';

final _navigator = GlobalKey<NavigatorState>();

void main() {
  // The chat head registers a MethodChannel handler, which needs the binding before runApp.
  WidgetsFlutterBinding.ensureInitialized();
  // The floating chat head: a tap shows the inbox, and a close on the phone turns the switch off.
  chatHead.onOpenInbox = () => _navigator.currentState?.popUntil((route) => route.isFirst);
  chatHead.onClosed = () => settings.update(floatingChatHead: false);
  runApp(const OnCallApp());
}

class OnCallApp extends StatelessWidget {
  const OnCallApp({super.key});

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: settings,
      builder: (context, _) => MaterialApp(
        navigatorKey: _navigator,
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

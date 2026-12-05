import 'dart:ui' show AccessibilityFeatures;

import 'package:chaops_oncall/api.dart';
import 'package:chaops_oncall/config.dart';
import 'package:chaops_oncall/features/alert/alert_screen.dart';
import 'package:chaops_oncall/features/alert/hold_to_confirm.dart';
import 'package:chaops_oncall/theme/app_theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/fake_incident.dart';

/// The system's "remove animations" switch, as a phone reports it.
class _ReduceMotion implements AccessibilityFeatures {
  @override
  bool get disableAnimations => true;

  @override
  dynamic noSuchMethod(Invocation invocation) => false;
}

/// The alert for [approvalMessage], optionally with the app's dark theme or reduced motion.
Widget _alert({Brightness brightness = Brightness.light, bool reduceMotion = false}) => MaterialApp(
      theme: buildTheme(brightness),
      builder: (context, child) =>
          MediaQuery(data: MediaQuery.of(context).copyWith(disableAnimations: reduceMotion), child: child!),
      home: AlertScreen(notification: approvalMessage),
    );

void _phoneSize(WidgetTester tester) {
  tester.view.physicalSize = const Size(412, 915);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

void main() {
  tearDown(() => api = Api());

  testWidgets('a tap never approves, even when the system removes animations', (tester) async {
    tester.platformDispatcher.accessibilityFeaturesTestValue = _ReduceMotion();
    addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
    var confirmed = 0;
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: HoldToConfirm(label: 'Hold to approve', onConfirmed: () => confirmed++)),
    ));
    final tap = await tester.startGesture(tester.getCenter(find.text('Hold to approve')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    await tap.up();
    await tester.pumpAndSettle();
    expect(confirmed, 0);

    final hold = await tester.startGesture(tester.getCenter(find.text('Hold to approve')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 1300));
    await hold.up();
    await tester.pumpAndSettle();
    expect(confirmed, 1);
  });

  testWidgets('the error rate counts up, and shows at once under reduced motion', (tester) async {
    api = fakeIncidentApi();
    await tester.pumpWidget(_alert());
    await tester.pump(); // the incident arrives
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('14.2% of user requests failing'), findsNothing);
    await tester.pumpAndSettle();
    expect(find.text('14.2% of user requests failing'), findsOneWidget);

    await tester.pumpWidget(const SizedBox());
    await tester.pumpWidget(_alert(reduceMotion: true));
    await tester.pump();
    await tester.pump();
    expect(find.text('14.2% of user requests failing'), findsOneWidget);
  });

  testWidgets('Bangla fits a phone screen in the dark theme', (tester) async {
    _phoneSize(tester);
    settings.update(lang: 'bn');
    addTearDown(() => settings.update(lang: 'en'));
    api = fakeIncidentApi();
    await tester.pumpWidget(_alert(brightness: Brightness.dark));
    await tester.pumpAndSettle();
    expect(find.text('maxConnections: 200 → 20'), findsOneWidget);
    final page = find.byType(Scrollable).first;
    await tester.scrollUntilVisible(find.text('অনুমোদনের জন্য চেপে ধরুন'), 200, scrollable: page);
    await tester.scrollUntilVisible(find.text('প্রত্যাখ্যান'), 200, scrollable: page);
    expect(tester.takeException(), isNull);
  });

  testWidgets('a queued fix says so instead of "nothing waits"', (tester) async {
    api = fakeIncidentApi(state: 'queued');
    await tester.pumpWidget(_alert());
    await tester.pumpAndSettle();
    expect(find.textContaining('Queued. The worker applies it once'), findsOneWidget);
    expect(find.text('Nothing waits for approval now.'), findsNothing);
  });
}

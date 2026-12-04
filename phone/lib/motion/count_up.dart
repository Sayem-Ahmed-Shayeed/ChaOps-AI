// Copied from the reel-inspiration skill: library/flutter_motion/lib/src/count_up.dart (adds an optional suffix).
import 'package:flutter/widgets.dart';

import 'motion_tokens.dart';

/// A number that counts up to [value] when it first shows, and from the old value to the
/// new one when it changes: fast at first, then settling.
///
/// Source: flutteryourway DgFXRzhNsYQ f168–200, a calorie count reading 62, 119, 171,
/// 219 … 481, 519: ease-out cubic over 24 frames (800 ms), about 90% there at 430 ms.
/// The reel's digits jitter sideways; this uses tabular digits so they don't.
///
/// Weight: LIGHT. Screen readers hear only the final value. Under reduce-motion it shows
/// [value] at once.
class CountUp extends StatelessWidget {
  const CountUp({
    super.key,
    required this.value,
    required this.format,
    this.step = 1,
    this.style,
    this.semanticsLabel,
    this.duration = MotionTokens.count,
    this.curve = MotionTokens.settle,
    this.suffix,
  });

  final double value;

  /// Writes a value as shown: called with whole [step]s while counting, and with [value]
  /// itself at the end.
  final String Function(double value) format;

  /// The size of each step shown while counting, so a score can count in halves.
  final double step;

  final TextStyle? style;

  /// What screen readers hear; the formatted value when null.
  final String? semanticsLabel;

  final Duration duration;
  final Curve curve;

  /// Text after the number, in its own style, which does not count.
  final TextSpan? suffix;

  @override
  Widget build(BuildContext context) {
    final style = (this.style ?? DefaultTextStyle.of(context).style).copyWith(
      fontFeatures: const [FontFeature.tabularFigures()],
    );
    return Semantics(
      label: semanticsLabel ?? '${format(value)}${suffix?.toPlainText() ?? ''}',
      excludeSemantics: true,
      child: TweenAnimationBuilder<double>(
        tween: Tween(begin: 0, end: value),
        duration: motionDuration(context, duration),
        curve: curve,
        builder: (context, shown, _) => Text.rich(
          TextSpan(
            text: format(shown == value ? value : (shown / step).floorToDouble() * step),
            style: style,
            children: [?suffix],
          ),
        ),
      ),
    );
  }
}

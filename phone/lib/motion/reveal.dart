// Copied from the reel-inspiration skill: library/flutter_motion/lib/src/reveal.dart.
import 'package:flutter/widgets.dart';

import 'motion_tokens.dart';

/// Brings [child] in once, after [delay]: it fades in while rising [rise] pixels, or, with
/// [grow], grows from a dot (for a tick or a badge). Give a list of details delays
/// [MotionTokens.stagger] apart and they come in one after another.
///
/// Sources: flutteryourway DgFXRzhNsYQ f168–200 (the details start about 8 frames after
/// the count and come 1–2 frames apart) and DgAnPIVN1wL f126–130 (a tick grows from a
/// grey dot into a filled circle in 5 frames; the next row starts 10 frames later).
///
/// Weight: LIGHT. It keeps its layout space from the start, so nothing jumps. Under
/// reduce-motion it shows at once.
class Reveal extends StatefulWidget {
  const Reveal({
    super.key,
    required this.child,
    this.delay = Duration.zero,
    this.grow = false,
    this.rise = 8,
  });

  final Widget child;
  final Duration delay;

  /// Grow from a dot instead of rising.
  final bool grow;

  /// How far it rises, in logical pixels.
  final double rise;

  @override
  State<Reveal> createState() => _RevealState();
}

class _RevealState extends State<Reveal> with SingleTickerProviderStateMixin {
  late final AnimationController _controller = AnimationController(vsync: this);
  CurvedAnimation? _curved;
  Animation<double> _progress = kAlwaysCompleteAnimation;

  /// How big a growing child starts, against its full size.
  static const _dot = 0.4;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_controller.isAnimating || _controller.isCompleted) return;
    if (reduceMotion(context)) {
      _controller.value = 1;
      return;
    }
    final length = widget.grow ? MotionTokens.short : MotionTokens.medium;
    final total = widget.delay + length;
    _controller.duration = total;
    // The delay is the start of one interval, so nothing waits on a timer.
    _progress = _curved = CurvedAnimation(
      parent: _controller,
      curve: Interval(
        widget.delay.inMicroseconds / total.inMicroseconds,
        1,
        curve: widget.grow ? MotionTokens.settle : MotionTokens.enter,
      ),
    );
    _controller.forward();
  }

  @override
  void dispose() {
    _curved?.dispose();
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _progress,
      child: widget.child,
      builder: (context, child) {
        final t = _progress.value;
        return Opacity(
          opacity: t,
          child: widget.grow
              ? Transform.scale(scale: _dot + (1 - _dot) * t, child: child)
              : Transform.translate(offset: Offset(0, widget.rise * (1 - t)), child: child),
        );
      },
    );
  }
}

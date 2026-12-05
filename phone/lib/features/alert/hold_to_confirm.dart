import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// A button that acts only after it is held down for [duration], so a pocket tap never approves a fix.
/// The fill grows under the finger and the label turns light where the fill has passed.
class HoldToConfirm extends StatefulWidget {
  const HoldToConfirm({
    super.key,
    required this.label,
    required this.onConfirmed,
    this.enabled = true,
    this.duration = const Duration(milliseconds: 1200),
  });

  final String label;
  final VoidCallback onConfirmed;
  final bool enabled;
  final Duration duration;

  @override
  State<HoldToConfirm> createState() => _HoldToConfirmState();
}

class _HoldToConfirmState extends State<HoldToConfirm> with SingleTickerProviderStateMixin {
  late final AnimationController _hold = AnimationController(
    vsync: this,
    duration: widget.duration,
    reverseDuration: const Duration(milliseconds: 300),
    // The hold is a safety timer, not decoration. Under the system's reduce-motion setting a normal
    // controller runs 20 times faster, which would let a tap approve; this one keeps its full length.
    animationBehavior: AnimationBehavior.preserve,
  )..addStatusListener((status) {
      if (status == AnimationStatus.completed) {
        HapticFeedback.heavyImpact();
        widget.onConfirmed();
        _hold.reset();
      }
    });

  @override
  void dispose() {
    _hold.dispose();
    super.dispose();
  }

  void _release() {
    if (_hold.isAnimating) _hold.reverse();
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final color = widget.enabled ? scheme.primary : scheme.outline;
    final ink = widget.enabled ? scheme.onPrimary : scheme.surface;
    const radius = BorderRadius.all(Radius.circular(14));
    return Listener(
      onPointerDown: widget.enabled ? (_) => _hold.forward() : null,
      onPointerUp: (_) => _release(),
      onPointerCancel: (_) => _release(),
      child: AnimatedBuilder(
        animation: _hold,
        builder: (context, _) {
          final filled = _hold.value;
          return Container(
            constraints: const BoxConstraints(minHeight: 58),
            decoration: BoxDecoration(
              color: color.withValues(alpha: 0.10),
              borderRadius: radius,
              border: Border.all(color: color, width: 1.5),
            ),
            child: ClipRRect(
              borderRadius: radius,
              child: Stack(
                alignment: Alignment.center,
                children: [
                  Positioned.fill(
                    child: FractionallySizedBox(
                      alignment: Alignment.centerLeft,
                      widthFactor: filled,
                      child: ColoredBox(color: color),
                    ),
                  ),
                  ShaderMask(
                    blendMode: BlendMode.srcIn,
                    shaderCallback: (rect) => LinearGradient(
                      colors: [ink, ink, color, color],
                      stops: [0, filled, filled, 1],
                    ).createShader(rect),
                    child: Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
                      child: Row(
                        mainAxisAlignment: MainAxisAlignment.center,
                        spacing: 10,
                        children: [
                          const Icon(Icons.fingerprint, size: 24),
                          Flexible(
                            child: Text(widget.label,
                                textAlign: TextAlign.center,
                                style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
  }
}

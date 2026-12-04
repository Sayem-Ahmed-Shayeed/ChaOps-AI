import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// A button that acts only after it is held down for [duration], so a pocket tap never approves a fix.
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
  late final AnimationController _hold = AnimationController(vsync: this, duration: widget.duration)
    ..addStatusListener((status) {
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
    return Listener(
      onPointerDown: widget.enabled ? (_) => _hold.forward() : null,
      onPointerUp: (_) => _release(),
      onPointerCancel: (_) => _release(),
      child: AnimatedBuilder(
        animation: _hold,
        builder: (context, _) => ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child: Stack(
            alignment: Alignment.center,
            children: [
              Container(height: 52, color: color.withValues(alpha: 0.15)),
              Positioned.fill(
                child: FractionallySizedBox(
                  alignment: Alignment.centerLeft,
                  widthFactor: _hold.value,
                  child: Container(color: color),
                ),
              ),
              Text(
                widget.label,
                style: TextStyle(
                  fontWeight: FontWeight.w600,
                  color: _hold.value > 0.5 ? scheme.onPrimary : color,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

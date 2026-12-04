import 'package:flutter/material.dart';

import '../../models.dart';
import '../../motion/count_up.dart';
import '../../strings.dart';
import '../../theme/palette.dart';

/// The pine panel at the top of an alert, like the web's live panel: the service, severity and status,
/// then the share of user requests failing, big. The number counts up once (LIGHT motion).
class LivePanel extends StatelessWidget {
  const LivePanel(this.incident, {super.key});

  final Incident incident;

  @override
  Widget build(BuildContext context) {
    final rate = incident.errorRate;
    final severity = incident.severity;
    return Container(
      padding: const EdgeInsets.fromLTRB(20, 18, 20, 22),
      decoration: BoxDecoration(color: Brand.pine, borderRadius: BorderRadius.circular(20)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 14,
        children: [
          Wrap(spacing: 6, runSpacing: 6, children: [
            _Pill(incident.service, color: Brand.mint),
            if (severity != null) _Pill(severity, color: severity == 'SEV-1' ? Brand.alarm : Brand.ochre),
            _Pill(incident.status, color: Brand.snow.withValues(alpha: 0.75)),
          ]),
          if (rate != null)
            CountUp(
              value: rate * 100,
              step: 0.1,
              format: (v) => '${v.toStringAsFixed(1)}%',
              style: const TextStyle(fontSize: 52, height: 1.05, fontWeight: FontWeight.w600, color: Brand.snow),
              suffix: TextSpan(
                text: ' ${tr('users_failing')}',
                style: const TextStyle(fontSize: 17, height: 1.4, fontWeight: FontWeight.w400, color: Brand.mint),
              ),
            ),
        ],
      ),
    );
  }
}

class _Pill extends StatelessWidget {
  const _Pill(this.text, {required this.color});

  final String text;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: Brand.snow.withValues(alpha: 0.18)),
      ),
      child: Text(text, style: TextStyle(fontFamily: Brand.mono, fontSize: 12, color: color)),
    );
  }
}

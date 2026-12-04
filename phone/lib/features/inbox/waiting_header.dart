import 'package:flutter/material.dart';

import '../../strings.dart';
import '../../theme/palette.dart';

/// The pine panel at the top of the inbox: how many messages wait for you, and when the API was last checked.
/// [waiting] is null until the first answer, so an API that cannot be reached never reads as "nothing waits".
class WaitingHeader extends StatelessWidget {
  const WaitingHeader({super.key, required this.waiting, required this.checked, required this.reachable});

  final int? waiting;
  final DateTime? checked;
  final bool reachable;

  @override
  Widget build(BuildContext context) {
    final at = checked == null ? '…' : TimeOfDay.fromDateTime(checked!).format(context);
    return Container(
      padding: const EdgeInsets.fromLTRB(20, 18, 20, 18),
      decoration: BoxDecoration(color: Brand.pine, borderRadius: BorderRadius.circular(20)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 10,
        children: [
          Row(
            spacing: 8,
            children: [
              Icon(Icons.circle, size: 8, color: reachable ? Brand.bud : Brand.alarm),
              Expanded(
                child: Text('${tr('checked')} $at · ${tr('every')}',
                    style: TextStyle(fontFamily: Brand.mono, fontSize: 12, color: Brand.snow.withValues(alpha: 0.75))),
              ),
            ],
          ),
          if (waiting != 0)
            Text.rich(
              TextSpan(children: [
                TextSpan(
                  text: '${waiting ?? '–'}',
                  style: TextStyle(
                      fontSize: 44, height: 1.1, fontWeight: FontWeight.w600, color: waiting == null ? Brand.mint : Brand.ochre),
                ),
                TextSpan(text: '  ${tr('needs_you')}', style: const TextStyle(fontSize: 18, color: Brand.snow)),
              ]),
            )
          else
            Text(tr('nothing_waits'),
                style: const TextStyle(fontSize: 22, height: 1.3, fontWeight: FontWeight.w500, color: Brand.mint)),
        ],
      ),
    );
  }
}

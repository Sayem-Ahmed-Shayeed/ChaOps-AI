import 'package:flutter/material.dart';

import '../../models.dart';
import '../../motion/reveal.dart';
import '../../shared/kind_chip.dart';
import '../../shared/tag.dart';
import '../../strings.dart';
import '../../theme/palette.dart';
import 'message_facts.dart';

/// One message in the inbox: its kind, severity and service, how old it is, then the title and body.
/// A message that still waits for a person has a chai edge. A [fresh] one rises in once (LIGHT motion).
class MessageTile extends StatelessWidget {
  const MessageTile({super.key, required this.item, required this.onTap, this.fresh = false});

  final AppNotification item;
  final VoidCallback onTap;
  final bool fresh;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final text = Theme.of(context).textTheme;
    final waiting = item.needsAnswer;
    final muted = scheme.onSurfaceVariant;
    final card = Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Container(
          padding: const EdgeInsets.fromLTRB(14, 12, 14, 14),
          decoration: BoxDecoration(
            border: Border(left: BorderSide(color: waiting ? scheme.tertiary : Colors.transparent, width: 4)),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 6,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: Wrap(spacing: 6, runSpacing: 4, children: [
                      KindChip(item.kind),
                      if (item.severity case final sev?) Tag(sev, color: severityColor(scheme, sev), mono: true),
                      if (item.service case final service?) Tag(service, color: muted, mono: true),
                    ]),
                  ),
                  const SizedBox(width: 8),
                  Text(ago(item.at), style: TextStyle(fontFamily: Brand.mono, fontSize: 12, color: muted)),
                ],
              ),
              Text(item.title,
                  style: text.titleSmall?.copyWith(
                      fontWeight: waiting ? FontWeight.w600 : FontWeight.w400, color: waiting ? null : muted)),
              Text(item.body, maxLines: 2, overflow: TextOverflow.ellipsis, style: text.bodySmall?.copyWith(color: muted)),
              if (item.reply case final reply?)
                Row(spacing: 6, children: [
                  Icon(Icons.reply, size: 16, color: scheme.secondary),
                  Expanded(
                    child: Text('${tr('answered_by')} ${reply.actor}: ${reply.text}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: text.bodySmall?.copyWith(fontStyle: FontStyle.italic)),
                  ),
                ])
              else if (item.settled case final settled?)
                Row(spacing: 6, children: [
                  Icon(Icons.check_circle_outline, size: 16, color: muted),
                  Expanded(
                    child: Text(settled,
                        maxLines: 1, overflow: TextOverflow.ellipsis, style: text.bodySmall?.copyWith(color: muted)),
                  ),
                ]),
            ],
          ),
        ),
      ),
    );
    return fresh ? Reveal(child: card) : card;
  }
}

import 'package:flutter/material.dart';

import '../../models.dart';
import '../../shared/kind_chip.dart';
import '../../shared/section_label.dart';
import '../../strings.dart';
import '../../theme/palette.dart';
import 'reply_box.dart';

/// The message itself, as the API wrote it, with its answer or a box to answer it.
class MessageCard extends StatelessWidget {
  const MessageCard(this.notification, {super.key});

  final AppNotification notification;

  @override
  Widget build(BuildContext context) {
    final n = notification;
    final scheme = Theme.of(context).colorScheme;
    final text = Theme.of(context).textTheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 8,
          children: [
            Row(children: [
              Expanded(child: SectionLabel(tr('message'))),
              Text('${n.id} · ${ago(n.at)}',
                  style: TextStyle(fontFamily: Brand.mono, fontSize: 12, color: scheme.onSurfaceVariant)),
            ]),
            Align(alignment: AlignmentDirectional.centerStart, child: KindChip(n.kind)),
            Text(n.title, style: text.titleMedium?.copyWith(fontWeight: FontWeight.w600)),
            SelectableText(n.body, style: text.bodyMedium?.copyWith(color: scheme.onSurfaceVariant)),
            if (n.reply case final reply?)
              Text('${tr('answered_by')} ${reply.actor} (${reply.role}): ${reply.text}',
                  style: text.bodyMedium?.copyWith(fontStyle: FontStyle.italic))
            else if (n.needsAnswer) ...[
              const SizedBox(height: 4),
              ReplyBox(notification: n, onChanged: () {}),
            ],
          ],
        ),
      ),
    );
  }
}

import 'package:flutter/material.dart';

import '../../api.dart';
import '../../models.dart';
import '../../shared/attempt.dart';
import '../../strings.dart';

/// Answer a notification: the author's answer to a question, or an acknowledgement of anything else.
class ReplyBox extends StatefulWidget {
  const ReplyBox({super.key, required this.notification, required this.onChanged});

  final AppNotification notification;
  final VoidCallback onChanged;

  @override
  State<ReplyBox> createState() => _ReplyBoxState();
}

class _ReplyBoxState extends State<ReplyBox> with Attempt {
  final _text = TextEditingController();

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final asAuthor = widget.notification.kind == 'ask_author';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        TextField(
          controller: _text,
          enabled: !busy,
          maxLines: 3,
          minLines: 1,
          onChanged: (_) => setState(() {}),
          decoration: InputDecoration(labelText: tr(asAuthor ? 'answer_hint' : 'reply_hint')),
        ),
        const SizedBox(height: 8),
        FilledButton.tonal(
          onPressed: busy || _text.text.trim().isEmpty
              ? null
              : () => attempt(() => api.reply(widget.notification.id, _text.text.trim()), tr('sent'),
                  then: widget.onChanged),
          child: Text(tr(asAuthor ? 'send_answer' : 'acknowledge')),
        ),
        outcome(context),
      ],
    );
  }
}

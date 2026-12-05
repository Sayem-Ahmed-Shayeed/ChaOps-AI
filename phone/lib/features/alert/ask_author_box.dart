import 'package:flutter/material.dart';

import '../../api.dart';
import '../../config.dart';
import '../../models.dart';
import '../../shared/attempt.dart';
import '../../strings.dart';

/// "Ask the author": Sardar drafts the question to the person who made the change (signature move 8).
class AskAuthorBox extends StatefulWidget {
  const AskAuthorBox({super.key, required this.incident, required this.cause, required this.onChanged});

  final Incident incident;
  final Cause cause;
  final VoidCallback onChanged;

  @override
  State<AskAuthorBox> createState() => _AskAuthorBoxState();
}

class _AskAuthorBoxState extends State<AskAuthorBox> with Attempt {
  final _message = TextEditingController();

  @override
  void dispose() {
    _message.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ExpansionTile(
      leading: const Icon(Icons.mail_outline),
      title: Text(tr('ask_author'), style: const TextStyle(fontWeight: FontWeight.w600)),
      subtitle: Text('${widget.cause.author}'),
      shape: const Border(),
      collapsedShape: const Border(),
      childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
      expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(tr('ask_about')),
        const SizedBox(height: 10),
        TextField(
          controller: _message,
          enabled: !busy && done == null,
          decoration: InputDecoration(labelText: tr('ask_hint')),
        ),
        const SizedBox(height: 8),
        FilledButton.tonal(
          onPressed: busy || done != null || !settings.canApprove
              ? null
              : () => attempt(() => api.askAuthor(widget.incident.id, _message.text.trim()), tr('sent'),
                  then: widget.onChanged),
          child: Text(tr('send')),
        ),
        outcome(context),
      ],
    );
  }
}

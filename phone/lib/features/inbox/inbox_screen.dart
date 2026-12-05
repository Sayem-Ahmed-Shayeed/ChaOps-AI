import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../api.dart';
import '../../config.dart';
import '../../models.dart';
import '../../shared/chat_head.dart';
import '../../shared/section_label.dart';
import '../../shared/state_message.dart';
import '../../shared/tea_leaf_mark.dart';
import '../../strings.dart';
import '../alert/alert_screen.dart';
import '../settings/settings_screen.dart';
import 'message_tile.dart';
import 'waiting_header.dart';

/// Every message for the on-call person, checked every 5 seconds (GET /api/notifications).
/// What still waits for a person comes first, newest first; the rest follows under "Answered and earlier".
class InboxScreen extends StatefulWidget {
  const InboxScreen({super.key});

  @override
  State<InboxScreen> createState() => _InboxScreenState();
}

class _InboxScreenState extends State<InboxScreen> {
  static const _every = Duration(seconds: 5);

  List<AppNotification>? _items;
  bool _unreachable = false;
  DateTime? _checked;
  int _newest = -1; // the highest seq seen, so a new message buzzes once
  int? _baseline; // the highest seq at the first load: later messages rise in once
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _load();
    _timer = Timer.periodic(_every, (_) => _load());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final items = await api.notifications();
      if (!mounted) return;
      final newest = items.isEmpty ? 0 : items.first.seq;
      if (_newest >= 0 && newest > _newest) {
        HapticFeedback.vibrate();
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('${tr('new_message')}: ${items.first.title}')));
      }
      setState(() {
        _items = items;
        _unreachable = false;
        _checked = DateTime.now();
        _newest = newest;
        _baseline ??= newest;
      });
      // The chat head shows the same "waiting" count as this screen, newest first.
      final waitingNow = items.where((n) => n.needsAnswer).toList();
      chatHead.update(waitingNow.length, waitingNow.isEmpty ? '' : waitingNow.first.title);
    } catch (e) {
      if (mounted) setState(() => _unreachable = true);
    }
  }

  Future<void> _open(AppNotification item) async {
    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => AlertScreen(notification: item)));
    _load();
  }

  void _openSettings() =>
      Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const SettingsScreen()));

  Widget _tile(AppNotification n) =>
      MessageTile(key: ValueKey(n.id), item: n, fresh: n.seq > (_baseline ?? n.seq), onTap: () => _open(n));

  @override
  Widget build(BuildContext context) {
    final items = _items ?? const <AppNotification>[];
    final waiting = items.where((n) => n.needsAnswer).toList();
    final earlier = items.where((n) => !n.needsAnswer).toList();
    return Scaffold(
      appBar: AppBar(
        title: Row(spacing: 12, children: [
          const TeaLeafMark(size: 32),
          Flexible(child: Text(tr('app'), overflow: TextOverflow.ellipsis)),
        ]),
        actions: [
          TextButton(
            onPressed: () => settings.update(lang: settings.lang == 'en' ? 'bn' : 'en'),
            child: Text(settings.lang == 'en' ? 'বাংলা' : 'English'),
          ),
          IconButton(tooltip: tr('settings'), icon: const Icon(Icons.settings_outlined), onPressed: _openSettings),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
          children: [
            WaitingHeader(waiting: _items == null ? null : waiting.length, checked: _checked, reachable: !_unreachable),
            const SizedBox(height: 10),
            if (_unreachable)
              StateMessage(
                error: true,
                icon: Icons.cloud_off_outlined,
                title: tr('unreachable'),
                body: settings.baseUrl,
                actions: [
                  FilledButton.tonal(onPressed: _load, child: Text(tr('retry'))),
                  TextButton(onPressed: _openSettings, child: Text(tr('open_settings'))),
                ],
              ),
            if (_items == null && !_unreachable) StateMessage(loading: true, title: tr('loading')),
            if (_items != null && items.isEmpty)
              StateMessage(icon: Icons.spa_outlined, title: tr('empty_title'), body: '${tr('empty')} ${tr('pull_hint')}'),
            for (final n in waiting) _tile(n),
            if (earlier.isNotEmpty)
              Padding(padding: const EdgeInsets.fromLTRB(4, 14, 4, 4), child: SectionLabel(tr('earlier'))),
            for (final n in earlier) _tile(n),
          ],
        ),
      ),
    );
  }
}

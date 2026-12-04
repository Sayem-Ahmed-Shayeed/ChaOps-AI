import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api.dart';
import '../config.dart';
import '../models.dart';
import '../strings.dart';
import '../widgets/kind_chip.dart';
import 'alert_screen.dart';
import 'settings_screen.dart';

/// Every message for the on-call person, newest first, checked every 5 seconds (GET /api/notifications).
class InboxScreen extends StatefulWidget {
  const InboxScreen({super.key});

  @override
  State<InboxScreen> createState() => _InboxScreenState();
}

class _InboxScreenState extends State<InboxScreen> {
  static const _every = Duration(seconds: 5);

  List<AppNotification>? _items;
  String? _error;
  DateTime? _checked;
  int _newest = -1; // the highest seq seen, so a new message buzzes once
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
        _error = null;
        _checked = DateTime.now();
        _newest = newest;
      });
    } catch (e) {
      if (mounted) setState(() => _error = tr('unreachable'));
    }
  }

  Future<void> _open(AppNotification item) async {
    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => AlertScreen(notification: item)));
    _load();
  }

  @override
  Widget build(BuildContext context) {
    final items = _items ?? const <AppNotification>[];
    final waiting = items.where((n) => n.needsAnswer).length;
    return Scaffold(
      appBar: AppBar(
        title: Text(tr('app')),
        actions: [
          Tooltip(
            message: '$waiting ${tr('needs_you')}',
            child: Badge(
              isLabelVisible: waiting > 0,
              label: Text('$waiting'),
              child: const Icon(Icons.notifications_outlined),
            ),
          ),
          TextButton(
            onPressed: () => settings.update(lang: settings.lang == 'en' ? 'bn' : 'en'),
            child: Text(settings.lang == 'en' ? 'বাংলা' : 'English'),
          ),
          IconButton(
            tooltip: tr('settings'),
            icon: const Icon(Icons.settings),
            onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const SettingsScreen())),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          padding: const EdgeInsets.all(12),
          children: [
            if (_error != null)
              Card(
                color: Theme.of(context).colorScheme.errorContainer,
                child: Padding(padding: const EdgeInsets.all(12), child: Text('$_error\n${settings.baseUrl}')),
              ),
            if (_items == null && _error == null) const Center(child: CircularProgressIndicator()),
            if (_items != null && items.isEmpty) Padding(padding: const EdgeInsets.all(24), child: Text(tr('empty'))),
            for (final n in items) _Tile(item: n, onTap: () => _open(n)),
            if (_checked != null)
              Padding(
                padding: const EdgeInsets.all(8),
                child: Text('${tr('checked')} ${TimeOfDay.fromDateTime(_checked!).format(context)}',
                    textAlign: TextAlign.center, style: Theme.of(context).textTheme.bodySmall),
              ),
          ],
        ),
      ),
    );
  }
}

class _Tile extends StatelessWidget {
  const _Tile({required this.item, required this.onTap});

  final AppNotification item;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final at = TimeOfDay.fromDateTime(item.at.toLocal()).format(context);
    return Card(
      child: ListTile(
        onTap: onTap,
        title: Row(children: [KindChip(item.kind), const Spacer(), Text(at, style: const TextStyle(fontSize: 12))]),
        subtitle: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const SizedBox(height: 6),
            Text(item.title,
                style: TextStyle(fontWeight: item.needsAnswer ? FontWeight.w700 : FontWeight.w400, color: Colors.black87)),
            Text(item.body, maxLines: 2, overflow: TextOverflow.ellipsis),
            if (item.reply != null)
              Text('${tr('answered_by')} ${item.reply!.actor}: ${item.reply!.text}',
                  maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontStyle: FontStyle.italic)),
          ],
        ),
      ),
    );
  }
}

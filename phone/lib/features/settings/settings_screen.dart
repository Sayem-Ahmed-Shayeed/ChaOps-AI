import 'package:flutter/material.dart';

import '../../config.dart';
import '../../shared/chat_head.dart';
import '../../shared/section_label.dart';
import '../../strings.dart';

/// Where the API is and who is holding the phone. The API checks the role on every request.
class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> with WidgetsBindingObserver {
  late final _address = TextEditingController(text: settings.baseUrl);
  late final _actor = TextEditingController(text: settings.actor);
  late String _role = settings.role;
  late String _lang = settings.lang;

  bool _needsOverlayPermission = false; // the switch is on, but "Display over other apps" is not allowed yet
  bool _chatHeadFailed = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _address.dispose();
    _actor.dispose();
    super.dispose();
  }

  /// Back from the system screen: if the user allowed it, start the bubble now.
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && settings.floatingChatHead && _needsOverlayPermission) {
      _checkAndStartChatHead();
    }
  }

  Future<void> _toggleChatHead(bool on) async {
    if (!on) {
      settings.update(floatingChatHead: false);
      setState(() {
        _needsOverlayPermission = false;
        _chatHeadFailed = false;
      });
      await chatHead.hide();
      return;
    }
    settings.update(floatingChatHead: true);
    await _checkAndStartChatHead();
  }

  Future<void> _checkAndStartChatHead() async {
    if (!await chatHead.canDrawOverlays()) {
      if (mounted) setState(() => _needsOverlayPermission = true);
      return;
    }
    final ok = await chatHead.show();
    if (!mounted) return;
    if (ok) {
      setState(() {
        _needsOverlayPermission = false;
        _chatHeadFailed = false;
      });
    } else {
      settings.update(floatingChatHead: false);
      setState(() {
        _needsOverlayPermission = false;
        _chatHeadFailed = true;
      });
    }
  }

  Future<void> _openOverlaySettings() => chatHead.openOverlaySettings();

  void _save() {
    settings.update(baseUrl: _address.text, actor: _actor.text, role: _role, lang: _lang);
    Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(tr('settings'))),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
        children: [
          _Group(children: [
            TextField(
              controller: _address,
              keyboardType: TextInputType.url,
              decoration: InputDecoration(labelText: tr('api_address'), helperText: 'http://192.168.0.10:8001'),
            ),
          ]),
          _Group(children: [
            TextField(controller: _actor, decoration: InputDecoration(labelText: tr('your_name'))),
            DropdownButtonFormField<String>(
              initialValue: _role,
              decoration: InputDecoration(labelText: tr('role'), helperText: tr('role_hint')),
              items: [for (final r in Settings.roles) DropdownMenuItem(value: r, child: Text(r))],
              onChanged: (r) => setState(() => _role = r ?? _role),
            ),
          ]),
          ListenableBuilder(
            listenable: settings,
            builder: (context, _) => _Group(children: [
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(tr('chat_head')),
                subtitle: Text(
                  ChatHead.supported ? tr('chat_head_hint') : tr('chat_head_android_only'),
                ),
                value: settings.floatingChatHead,
                onChanged: ChatHead.supported ? _toggleChatHead : null,
              ),
              if (_needsOverlayPermission) ...[
                Text(tr('chat_head_permission')),
                FilledButton.tonal(onPressed: _openOverlaySettings, child: Text(tr('chat_head_allow'))),
              ],
              if (_chatHeadFailed) Text(tr('chat_head_failed'), style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ]),
          ),
          _Group(children: [
            SectionLabel(tr('language')),
            SegmentedButton<String>(
              segments: const [
                ButtonSegment(value: 'en', label: Text('English')),
                ButtonSegment(value: 'bn', label: Text('বাংলা')),
              ],
              selected: {_lang},
              onSelectionChanged: (s) => setState(() => _lang = s.first),
            ),
          ]),
          const SizedBox(height: 12),
          FilledButton(onPressed: _save, child: Text(tr('save'))),
        ],
      ),
    );
  }
}

/// A card of settings that belong together.
class _Group extends StatelessWidget {
  const _Group({required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, spacing: 16, children: children),
      ),
    );
  }
}

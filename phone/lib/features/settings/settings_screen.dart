import 'package:flutter/material.dart';

import '../../config.dart';
import '../../shared/section_label.dart';
import '../../strings.dart';

/// Where the API is and who is holding the phone. The API checks the role on every request.
class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late final _address = TextEditingController(text: settings.baseUrl);
  late final _actor = TextEditingController(text: settings.actor);
  late String _role = settings.role;
  late String _lang = settings.lang;

  @override
  void dispose() {
    _address.dispose();
    _actor.dispose();
    super.dispose();
  }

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

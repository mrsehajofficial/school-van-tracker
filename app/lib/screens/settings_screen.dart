import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../models/models.dart';
import '../state/app_controller.dart';
import 'stop_setup_screen.dart';

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late final TextEditingController _nameCtrl;
  late final TextEditingController _serverCtrl;
  late int _alertMinutes;

  @override
  void initState() {
    super.initState();
    final ctrl = context.read<AppController>();
    _nameCtrl = TextEditingController(text: ctrl.device?.name ?? '');
    _serverCtrl = TextEditingController(text: ctrl.serverUrl);
    _alertMinutes = ctrl.device?.alertMinutes ?? 10;
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    _serverCtrl.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final ctrl = context.read<AppController>();
    await ctrl.updateServerUrl(_serverCtrl.text);
    final ok = await ctrl.updateProfile(
      name: _nameCtrl.text.trim().isEmpty ? null : _nameCtrl.text,
      alertMinutes: ctrl.device?.role == UserRole.teacher ? _alertMinutes : null,
    );
    if (ok && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Settings saved')),
      );
      Navigator.of(context).pop();
    }
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<AppController>();
    final dev = ctrl.device!;
    final colorScheme = Theme.of(context).colorScheme;

    return Scaffold(
      appBar: AppBar(title: const Text('Settings')),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: Icon(
              dev.role == UserRole.driver
                  ? Icons.drive_eta
                  : Icons.person_pin_circle,
            ),
            title: Text('${dev.name} (${dev.role.apiValue.toUpperCase()})'),
            subtitle: Text('Van: ${dev.vanName} • Code: ${dev.vanCode}'),
          ),
          const Divider(height: 28),
          TextFormField(
            controller: _nameCtrl,
            decoration: const InputDecoration(
              labelText: 'Display Name',
              border: OutlineInputBorder(),
            ),
          ),
          const SizedBox(height: 16),
          TextFormField(
            controller: _serverCtrl,
            keyboardType: TextInputType.url,
            decoration: const InputDecoration(
              labelText: 'Backend Server URL',
              hintText: 'http://192.168.1.50:8000',
              border: OutlineInputBorder(),
            ),
          ),
          if (dev.role == UserRole.teacher) ...[
            const SizedBox(height: 20),
            Text(
              'Arrival alert lead time',
              style: Theme.of(context).textTheme.titleSmall,
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              children: [5, 10, 15, 20].map((mins) {
                return ChoiceChip(
                  label: Text('$mins min'),
                  selected: _alertMinutes == mins,
                  onSelected: (_) => setState(() => _alertMinutes = mins),
                );
              }).toList(),
            ),
            const SizedBox(height: 16),
            OutlinedButton.icon(
              onPressed: () {
                Navigator.of(context).push(
                  MaterialPageRoute(builder: (_) => const StopSetupScreen()),
                );
              },
              icon: const Icon(Icons.my_location),
              label: Text(
                dev.hasStop ? 'Update Saved Stop' : 'Register Pickup Stop',
              ),
            ),
          ],
          const SizedBox(height: 24),
          FilledButton(
            onPressed: ctrl.loading ? null : _save,
            child: const Text('Save Settings'),
          ),
          const SizedBox(height: 16),
          TextButton.icon(
            onPressed: () async {
              await ctrl.logoutAndReset();
              if (context.mounted) {
                Navigator.of(context).popUntil((route) => route.isFirst);
              }
            },
            style: TextButton.styleFrom(foregroundColor: colorScheme.error),
            icon: const Icon(Icons.logout),
            label: const Text('Reset Device / Switch Role'),
          ),
        ],
      ),
    );
  }
}

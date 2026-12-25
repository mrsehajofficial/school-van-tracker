import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../models/models.dart';
import '../state/app_controller.dart';

class OnboardingScreen extends StatefulWidget {
  const OnboardingScreen({super.key});

  @override
  State<OnboardingScreen> createState() => _OnboardingScreenState();
}

class _OnboardingScreenState extends State<OnboardingScreen> {
  final _formKey = GlobalKey<FormState>();
  final _nameCtrl = TextEditingController();
  final _pinCtrl = TextEditingController();
  final _inviteCtrl = TextEditingController();
  late final TextEditingController _serverCtrl;

  UserRole _role = UserRole.teacher;
  bool _showAdvanced = false;

  @override
  void initState() {
    super.initState();
    final ctrl = context.read<AppController>();
    _serverCtrl = TextEditingController(text: ctrl.serverUrl);
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    _pinCtrl.dispose();
    _inviteCtrl.dispose();
    _serverCtrl.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    final ctrl = context.read<AppController>();
    await ctrl.register(
      serverUrlInput: _serverCtrl.text,
      name: _nameCtrl.text,
      role: _role,
      driverPin: _role == UserRole.driver ? _pinCtrl.text : null,
      inviteCode: _role == UserRole.teacher ? _inviteCtrl.text : null,
    );
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<AppController>();
    final colorScheme = Theme.of(context).colorScheme;

    return Scaffold(
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: Form(
            key: _formKey,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const SizedBox(height: 16),
                Icon(
                  Icons.directions_bus_rounded,
                  size: 72,
                  color: colorScheme.primary,
                ),
                const SizedBox(height: 12),
                Text(
                  'School Van Tracker',
                  textAlign: TextAlign.center,
                  style: Theme.of(context)
                      .textTheme
                      .headlineMedium
                      ?.copyWith(fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 6),
                Text(
                  'Live bus location, 10-min pickup alerts, and automatic backup tracking.',
                  textAlign: TextAlign.center,
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                        color: colorScheme.onSurfaceVariant,
                      ),
                ),
                const SizedBox(height: 28),
                SegmentedButton<UserRole>(
                  segments: const [
                    ButtonSegment(
                      value: UserRole.teacher,
                      icon: Icon(Icons.person_pin_circle_outlined),
                      label: Text('Teacher'),
                    ),
                    ButtonSegment(
                      value: UserRole.driver,
                      icon: Icon(Icons.drive_eta_outlined),
                      label: Text('Driver'),
                    ),
                  ],
                  selected: {_role},
                  onSelectionChanged: (values) {
                    setState(() => _role = values.first);
                  },
                ),
                const SizedBox(height: 20),
                TextFormField(
                  controller: _nameCtrl,
                  textCapitalization: TextCapitalization.words,
                  decoration: const InputDecoration(
                    labelText: 'Your Name',
                    hintText: 'e.g. Ms. Priya or Driver Raj',
                    prefixIcon: Icon(Icons.badge_outlined),
                    border: OutlineInputBorder(),
                  ),
                  validator: (v) =>
                      (v == null || v.trim().isEmpty) ? 'Enter your name' : null,
                ),
                if (_role == UserRole.teacher) ...[
                  const SizedBox(height: 16),
                  TextFormField(
                    controller: _inviteCtrl,
                    textCapitalization: TextCapitalization.characters,
                    decoration: const InputDecoration(
                      labelText: 'Teacher Invite Code',
                      hintText: '6-letter code from Admin Panel',
                      helperText:
                          'Links you automatically to your assigned van number plate. Returning devices can leave this blank.',
                      prefixIcon: Icon(Icons.key_outlined),
                      border: OutlineInputBorder(),
                    ),
                  ),
                ],
                if (_role == UserRole.driver) ...[
                  const SizedBox(height: 16),
                  TextFormField(
                    controller: _pinCtrl,
                    obscureText: true,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(
                      labelText: 'Driver PIN',
                      hintText: 'Default: 1234',
                      prefixIcon: Icon(Icons.lock_outline),
                      border: OutlineInputBorder(),
                    ),
                    validator: (v) => (_role == UserRole.driver &&
                            (v == null || v.trim().isEmpty))
                        ? 'Enter the driver PIN'
                        : null,
                  ),
                ],
                const SizedBox(height: 8),
                TextButton.icon(
                  onPressed: () =>
                      setState(() => _showAdvanced = !_showAdvanced),
                  icon: Icon(_showAdvanced
                      ? Icons.expand_less
                      : Icons.settings_outlined),
                  label: Text(_showAdvanced
                      ? 'Hide Server Settings'
                      : 'Server Settings'),
                ),
                if (_showAdvanced) ...[
                  const SizedBox(height: 8),
                  TextFormField(
                    controller: _serverCtrl,
                    keyboardType: TextInputType.url,
                    decoration: const InputDecoration(
                      labelText: 'Backend Server URL',
                      hintText: 'http://192.168.1.50:8000',
                      prefixIcon: Icon(Icons.cloud_outlined),
                      border: OutlineInputBorder(),
                      helperText:
                          'Use your laptop LAN IP for Wi-Fi tests or your Render HTTPS URL.',
                    ),
                    validator: (v) {
                      final text = v?.trim() ?? '';
                      if (text.isEmpty ||
                          (!text.startsWith('http://') &&
                              !text.startsWith('https://'))) {
                        return 'Enter a valid http:// or https:// URL';
                      }
                      return null;
                    },
                  ),
                ],
                if (ctrl.errorMessage != null) ...[
                  const SizedBox(height: 16),
                  Container(
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: colorScheme.errorContainer,
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Text(
                      ctrl.errorMessage!,
                      style: TextStyle(color: colorScheme.onErrorContainer),
                    ),
                  ),
                ],
                const SizedBox(height: 24),
                FilledButton.icon(
                  onPressed: ctrl.loading ? null : _submit,
                  style: FilledButton.styleFrom(
                    padding: const EdgeInsets.symmetric(vertical: 16),
                  ),
                  icon: ctrl.loading
                      ? const SizedBox(
                          width: 20,
                          height: 20,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.arrow_forward_rounded),
                  label: Text(
                    ctrl.loading ? 'Connecting...' : 'Continue',
                    style: const TextStyle(fontSize: 16),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

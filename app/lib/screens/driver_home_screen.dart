import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import 'package:provider/provider.dart';

import '../models/models.dart';
import '../state/app_controller.dart';
import 'settings_screen.dart';

class DriverHomeScreen extends StatefulWidget {
  const DriverHomeScreen({super.key});

  @override
  State<DriverHomeScreen> createState() => _DriverHomeScreenState();
}

class _DriverHomeScreenState extends State<DriverHomeScreen> {
  final MapController _mapController = MapController();
  String _direction = 'morning_pickup';
  String? _selectedVanCode;

  @override
  void initState() {
    super.initState();
    final ctrl = context.read<AppController>();
    _selectedVanCode = ctrl.device?.vanCode;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      ctrl.loadVans();
    });
  }

  Future<void> _onStartPressed(AppController ctrl) async {
    final chosenCode = _selectedVanCode ?? ctrl.device?.vanCode;
    VanSummary? chosenVan;
    for (final v in ctrl.availableVans) {
      if (v.code == chosenCode) {
        chosenVan = v;
        break;
      }
    }
    if (chosenVan != null &&
        chosenVan.isActive &&
        chosenVan.activeDriverName != null &&
        chosenVan.activeDriverName != ctrl.device?.name) {
      final confirm = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: Text('${chosenVan!.name} is already live'),
          content: Text(
            'Driver ${chosenVan.activeDriverName} already started this van. '
            'Do you want to take over tracking for this trip?',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.of(ctx).pop(true),
              child: const Text('Take Over'),
            ),
          ],
        ),
      );
      if (confirm != true) return;
    }
    await ctrl.startTrip(_direction, vanCode: chosenCode);
  }

  String _formatTeacherEta(TeacherStopStatus t) {
    if (t.participantStatus == 'boarded') return 'Boarded';
    if (t.participantStatus == 'dropped_off') return 'Dropped off';
    if (t.etaSeconds == null) return t.stopLat == null ? 'No stop saved' : 'Waiting';
    final mins = (t.etaSeconds! / 60).ceil().clamp(1, 999);
    return '~$mins min';
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<AppController>();
    final dev = ctrl.device!;
    final trip = ctrl.activeTrip;
    final colorScheme = Theme.of(context).colorScheme;
    final isActive = trip != null && trip.isActive;

    final markers = <Marker>[];
    if (trip != null) {
      for (final t in trip.teachers) {
        if (t.stopLat != null && t.stopLng != null) {
          markers.add(
            Marker(
              point: LatLng(t.stopLat!, t.stopLng!),
              width: 34,
              height: 34,
              child: Tooltip(
                message: '${t.name} (${_formatTeacherEta(t)})',
                child: Icon(
                  Icons.location_pin,
                  color: t.participantStatus == 'boarded'
                      ? Colors.green
                      : Colors.redAccent,
                  size: 32,
                ),
              ),
            ),
          );
        }
      }
      if (trip.hasLocation) {
        markers.add(
          Marker(
            point: LatLng(trip.lastLat!, trip.lastLng!),
            width: 50,
            height: 50,
            child: Container(
              decoration: BoxDecoration(
                color: Colors.amber.shade600,
                shape: BoxShape.circle,
                border: Border.all(color: Colors.white, width: 3),
                boxShadow: const [
                  BoxShadow(blurRadius: 8, color: Colors.black26),
                ],
              ),
              child: const Icon(
                Icons.directions_bus_rounded,
                color: Colors.black87,
                size: 26,
              ),
            ),
          ),
        );
      }
    }

    final initialCenter = (trip != null && trip.hasLocation)
        ? LatLng(trip.lastLat!, trip.lastLng!)
        : const LatLng(28.6139, 77.2090);

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('${dev.vanName} — Driver',
                style: const TextStyle(fontSize: 17)),
            Text(
              isActive
                  ? (ctrl.isStreamingGps
                      ? 'Sharing live GPS'
                      : 'Backup teacher sharing GPS')
                  : 'Ready to start trip',
              style: Theme.of(context).textTheme.bodySmall?.copyWith(
                    color: isActive
                        ? Colors.green.shade700
                        : colorScheme.onSurfaceVariant,
                  ),
            ),
          ],
        ),
        actions: [
          IconButton(
            onPressed: () async {
              await ctrl.refreshActiveTrip();
              await ctrl.loadVans();
            },
            icon: const Icon(Icons.refresh),
          ),
          IconButton(
            onPressed: () {
              Navigator.of(context).push(
                MaterialPageRoute(builder: (_) => const SettingsScreen()),
              );
            },
            icon: const Icon(Icons.settings_outlined),
          ),
        ],
      ),
      body: Column(
        children: [
          if (ctrl.bannerMessage != null)
            Container(
              width: double.infinity,
              color: colorScheme.secondaryContainer,
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
              child: Row(
                children: [
                  Expanded(child: Text(ctrl.bannerMessage!)),
                  IconButton(
                    icon: const Icon(Icons.close, size: 18),
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(),
                    onPressed: ctrl.clearBanner,
                  ),
                ],
              ),
            ),
          if (isActive) ...[
            SizedBox(
              height: 220,
              child: FlutterMap(
                mapController: _mapController,
                options: MapOptions(
                  initialCenter: initialCenter,
                  initialZoom: 14,
                ),
                children: [
                  TileLayer(
                    urlTemplate:
                        'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                    userAgentPackageName: 'com.schoolbus.school_van_app',
                  ),
                  MarkerLayer(markers: markers),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 6),
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Row(
                    children: [
                      Icon(
                        trip.activeBroadcaster?.role == UserRole.driver
                            ? Icons.gps_fixed
                            : Icons.cell_tower,
                        color: trip.activeBroadcaster?.role == UserRole.driver
                            ? Colors.green
                            : Colors.deepOrange,
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Active GPS: ${trip.activeBroadcaster?.name ?? "Waiting..."}',
                              style:
                                  const TextStyle(fontWeight: FontWeight.bold),
                            ),
                            Text(
                              'Boarded: ${trip.boardedCount}  •  Waiting: ${trip.waitingCount}'
                              '${ctrl.lastAccuracyM != null ? "  •  ±${ctrl.lastAccuracyM!.round()}m" : ""}',
                              style: Theme.of(context).textTheme.bodySmall,
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
            Expanded(
              child: ListView.builder(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                itemCount: trip.teachers.length,
                itemBuilder: (context, index) {
                  final t = trip.teachers[index];
                  return ListTile(
                    dense: true,
                    leading: CircleAvatar(
                      backgroundColor: t.participantStatus == 'boarded'
                          ? Colors.green.shade100
                          : Colors.amber.shade100,
                      child: Icon(
                        t.participantStatus == 'boarded'
                            ? Icons.check_circle
                            : Icons.person_outline,
                        color: t.participantStatus == 'boarded'
                            ? Colors.green.shade800
                            : Colors.amber.shade900,
                        size: 20,
                      ),
                    ),
                    title: Text(t.name),
                    subtitle: Text(
                      [
                        if (t.stopLabel != null) t.stopLabel!,
                        if (t.alertSentAt != null) 'Alert sent',
                        if (t.batteryPct != null)
                          '${t.batteryPct}%${t.isCharging ? "⚡" : ""}',
                      ].join(' • '),
                    ),
                    trailing: Text(
                      _formatTeacherEta(t),
                      style: const TextStyle(fontWeight: FontWeight.w600),
                    ),
                  );
                },
              ),
            ),
          ] else ...[
            Expanded(
              child: Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(
                        Icons.directions_bus_rounded,
                        size: 88,
                        color: colorScheme.primary,
                      ),
                      const SizedBox(height: 16),
                      Text(
                        'Ready to Start the Van?',
                        style: Theme.of(context).textTheme.headlineSmall,
                        textAlign: TextAlign.center,
                      ),
                      const SizedBox(height: 8),
                      Text(
                        'Press Start when you leave. Teachers get automatic 10-minute alerts '
                        'and become backup GPS beacons once they tap "I\'m on the bus".',
                        textAlign: TextAlign.center,
                        style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                              color: colorScheme.onSurfaceVariant,
                            ),
                      ),
                      const SizedBox(height: 20),
                      if (ctrl.availableVans.isNotEmpty) ...[
                        Align(
                          alignment: Alignment.centerLeft,
                          child: Text(
                            'Which van (number plate) are you driving today?',
                            style: Theme.of(context)
                                .textTheme
                                .titleSmall
                                ?.copyWith(fontWeight: FontWeight.bold),
                          ),
                        ),
                        const SizedBox(height: 8),
                        DropdownButtonFormField<String>(
                          value: ctrl.availableVans
                                  .any((v) => v.code == _selectedVanCode)
                              ? _selectedVanCode
                              : ctrl.availableVans.first.code,
                          decoration: const InputDecoration(
                            prefixIcon: Icon(Icons.pin_outlined),
                            border: OutlineInputBorder(),
                          ),
                          items: ctrl.availableVans.map((v) {
                            final statusText = v.isActive
                                ? ' • Live (${v.activeDriverName ?? "Driver"})'
                                : '';
                            return DropdownMenuItem(
                              value: v.code,
                              child: Text('${v.name}$statusText'),
                            );
                          }).toList(),
                          onChanged: (code) {
                            setState(() => _selectedVanCode = code);
                          },
                        ),
                        const SizedBox(height: 16),
                      ],
                      SegmentedButton<String>(
                        segments: const [
                          ButtonSegment(
                            value: 'morning_pickup',
                            label: Text('Morning Pickup'),
                            icon: Icon(Icons.wb_sunny_outlined),
                          ),
                          ButtonSegment(
                            value: 'afternoon_dropoff',
                            label: Text('Afternoon Drop'),
                            icon: Icon(Icons.nights_stay_outlined),
                          ),
                        ],
                        selected: {_direction},
                        onSelectionChanged: (v) =>
                            setState(() => _direction = v.first),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ],
          if (ctrl.errorMessage != null)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
              child: Text(
                ctrl.errorMessage!,
                style: TextStyle(color: colorScheme.error, fontSize: 12),
              ),
            ),
          Padding(
            padding: const EdgeInsets.all(16),
            child: SafeArea(
              top: false,
              child: SizedBox(
                width: double.infinity,
                child: isActive
                    ? FilledButton.icon(
                        onPressed: ctrl.loading ? null : ctrl.endTrip,
                        style: FilledButton.styleFrom(
                          backgroundColor: colorScheme.error,
                          foregroundColor: colorScheme.onError,
                          padding: const EdgeInsets.symmetric(vertical: 18),
                        ),
                        icon: const Icon(Icons.stop_circle_outlined, size: 26),
                        label: const Text(
                          'STOP TRIP',
                          style: TextStyle(
                              fontSize: 17, fontWeight: FontWeight.bold),
                        ),
                      )
                    : FilledButton.icon(
                        onPressed: ctrl.loading
                            ? null
                            : () => _onStartPressed(ctrl),
                        style: FilledButton.styleFrom(
                          padding: const EdgeInsets.symmetric(vertical: 18),
                        ),
                        icon: const Icon(Icons.play_circle_outline, size: 26),
                        label: Text(
                          ctrl.loading ? 'STARTING...' : 'START TRIP',
                          style: const TextStyle(
                              fontSize: 17, fontWeight: FontWeight.bold),
                        ),
                      ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import 'package:provider/provider.dart';

import '../models/models.dart';
import '../state/app_controller.dart';
import 'settings_screen.dart';
import 'stop_setup_screen.dart';

class TeacherHomeScreen extends StatefulWidget {
  const TeacherHomeScreen({super.key});

  @override
  State<TeacherHomeScreen> createState() => _TeacherHomeScreenState();
}

class _TeacherHomeScreenState extends State<TeacherHomeScreen> {
  final MapController _mapController = MapController();

  String _formatEta(int? etaSec, double? distanceM) {
    if (etaSec == null) return 'Calculating ETA...';
    final mins = (etaSec / 60).ceil().clamp(1, 999);
    final km = distanceM != null ? (distanceM / 1000).toStringAsFixed(1) : null;
    if (km != null) return '~$mins min away ($km km)';
    return '~$mins min away';
  }

  LatLng _initialCenter(DeviceProfile dev, TripSnapshot? trip) {
    if (trip != null && trip.hasLocation) {
      return LatLng(trip.lastLat!, trip.lastLng!);
    }
    if (dev.hasStop) {
      return LatLng(dev.stopLat!, dev.stopLng!);
    }
    return const LatLng(28.6139, 77.2090);
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<AppController>();
    final dev = ctrl.device!;
    final trip = ctrl.activeTrip;
    final colorScheme = Theme.of(context).colorScheme;

    final isBoarded = trip?.myStatus == 'boarded';
    final isDroppedOff = trip?.myStatus == 'dropped_off';
    final isActingAsBeacon = trip != null && trip.shouldStreamGps;

    final markers = <Marker>[];
    if (dev.hasStop) {
      markers.add(
        Marker(
          point: LatLng(dev.stopLat!, dev.stopLng!),
          width: 48,
          height: 48,
          child: const Tooltip(
            message: 'My Stop',
            child: Icon(Icons.location_pin, color: Colors.red, size: 42),
          ),
        ),
      );
    }
    if (trip != null && trip.hasLocation) {
      markers.add(
        Marker(
          point: LatLng(trip.lastLat!, trip.lastLng!),
          width: 54,
          height: 54,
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
              size: 28,
            ),
          ),
        ),
      );
    }

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(dev.vanName, style: const TextStyle(fontSize: 17)),
            Text(
              ctrl.wsConnected ? 'Live connected' : 'Reconnecting...',
              style: Theme.of(context).textTheme.bodySmall?.copyWith(
                    color: ctrl.wsConnected ? Colors.green.shade700 : Colors.orange.shade800,
                  ),
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Refresh',
            onPressed: ctrl.refreshActiveTrip,
            icon: const Icon(Icons.refresh),
          ),
          IconButton(
            tooltip: 'Settings',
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
          if (!dev.hasStop)
            MaterialBanner(
              content: const Text(
                'Save your pickup stop once so we can alert you when the van is 10 minutes away.',
              ),
              leading: const Icon(Icons.add_location_alt_outlined),
              actions: [
                TextButton(
                  onPressed: () {
                    Navigator.of(context).push(
                      MaterialPageRoute(builder: (_) => const StopSetupScreen()),
                    );
                  },
                  child: const Text('SAVE STOP'),
                ),
              ],
            ),
          if (ctrl.bannerMessage != null)
            Container(
              width: double.infinity,
              color: isActingAsBeacon
                  ? Colors.orange.shade200
                  : colorScheme.secondaryContainer,
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
              child: Row(
                children: [
                  Icon(
                    isActingAsBeacon ? Icons.cell_tower : Icons.notifications_active_outlined,
                    size: 18,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      ctrl.bannerMessage!,
                      style: const TextStyle(fontWeight: FontWeight.w600),
                    ),
                  ),
                  IconButton(
                    icon: const Icon(Icons.close, size: 18),
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(),
                    onPressed: ctrl.clearBanner,
                  ),
                ],
              ),
            ),
          Expanded(
            child: Stack(
              children: [
                FlutterMap(
                  mapController: _mapController,
                  options: MapOptions(
                    initialCenter: _initialCenter(dev, trip),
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
                Positioned(
                  right: 12,
                  bottom: 12,
                  child: FloatingActionButton.small(
                    heroTag: 'center_van',
                    onPressed: () {
                      final target = _initialCenter(dev, trip);
                      _mapController.move(target, 15);
                    },
                    child: const Icon(Icons.my_location),
                  ),
                ),
              ],
            ),
          ),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: colorScheme.surface,
              boxShadow: const [
                BoxShadow(
                  blurRadius: 10,
                  offset: Offset(0, -2),
                  color: Colors.black12,
                ),
              ],
            ),
            child: SafeArea(
              top: false,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (trip == null || !trip.isActive) ...[
                    Row(
                      children: [
                        Icon(Icons.schedule, color: colorScheme.onSurfaceVariant),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Text(
                            'No active trip right now. You will see the van as soon as the driver presses Start.',
                            style: Theme.of(context).textTheme.bodyMedium,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),
                    OutlinedButton.icon(
                      onPressed: () {
                        Navigator.of(context).push(
                          MaterialPageRoute(
                            builder: (_) => const StopSetupScreen(),
                          ),
                        );
                      },
                      icon: const Icon(Icons.edit_location_alt_outlined),
                      label: Text(
                        dev.hasStop ? 'Update My Stop' : 'Register My Stop Now',
                      ),
                    ),
                  ] else ...[
                    Row(
                      children: [
                        Container(
                          padding: const EdgeInsets.symmetric(
                              horizontal: 10, vertical: 6),
                          decoration: BoxDecoration(
                            color: colorScheme.primaryContainer,
                            borderRadius: BorderRadius.circular(20),
                          ),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              const Icon(Icons.timer_outlined, size: 16),
                              const SizedBox(width: 4),
                              Text(
                                isBoarded
                                    ? 'On the bus'
                                    : isDroppedOff
                                        ? 'Dropped off'
                                        : _formatEta(trip.myEtaSeconds,
                                            trip.myDistanceM),
                                style: const TextStyle(
                                    fontWeight: FontWeight.bold),
                              ),
                            ],
                          ),
                        ),
                        const Spacer(),
                        if (trip.activeBroadcaster != null)
                          Flexible(
                            child: Text(
                              trip.activeBroadcaster!.role == UserRole.driver
                                  ? 'GPS: Driver'
                                  : 'Backup GPS: ${trip.activeBroadcaster!.name}',
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: trip.activeBroadcaster!.role ==
                                        UserRole.driver
                                    ? Colors.green.shade700
                                    : Colors.deepOrange.shade700,
                              ),
                            ),
                          ),
                      ],
                    ),
                    if (isActingAsBeacon) ...[
                      const SizedBox(height: 8),
                      Container(
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: Colors.deepOrange.shade50,
                          borderRadius: BorderRadius.circular(10),
                          border: Border.all(color: Colors.deepOrange.shade300),
                        ),
                        child: const Row(
                          children: [
                            Icon(Icons.cell_tower,
                                color: Colors.deepOrange, size: 20),
                            SizedBox(width: 8),
                            Expanded(
                              child: Text(
                                "Failover active: Your phone is sharing the bus location because the driver's phone is offline.",
                                style: TextStyle(fontSize: 12),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ] else if (isBoarded) ...[
                      const SizedBox(height: 6),
                      Text(
                        "Standby backup beacon ready — if the driver's phone dies, your phone will automatically take over.",
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    ],
                    if (ctrl.errorMessage != null) ...[
                      const SizedBox(height: 8),
                      Text(
                        ctrl.errorMessage!,
                        style: TextStyle(
                          color: colorScheme.error,
                          fontSize: 12,
                        ),
                      ),
                    ],
                    const SizedBox(height: 12),
                    if (!isBoarded)
                      FilledButton.icon(
                        onPressed: ctrl.loading ? null : ctrl.markBoarded,
                        style: FilledButton.styleFrom(
                          padding: const EdgeInsets.symmetric(vertical: 16),
                        ),
                        icon: const Icon(Icons.directions_bus_filled_rounded),
                        label: const Text(
                          "I'm on the bus",
                          style: TextStyle(
                              fontSize: 16, fontWeight: FontWeight.bold),
                        ),
                      )
                    else
                      OutlinedButton.icon(
                        onPressed: ctrl.loading ? null : ctrl.markDroppedOff,
                        style: OutlinedButton.styleFrom(
                          padding: const EdgeInsets.symmetric(vertical: 14),
                        ),
                        icon: const Icon(Icons.logout_rounded),
                        label: const Text('I got off the bus'),
                      ),
                  ],
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

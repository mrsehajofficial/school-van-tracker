import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:http/http.dart' as http;
import 'package:latlong2/latlong.dart';
import 'package:provider/provider.dart';

import '../services/location_service.dart';
import '../state/app_controller.dart';

class StopSetupScreen extends StatefulWidget {
  const StopSetupScreen({super.key});

  @override
  State<StopSetupScreen> createState() => _StopSetupScreenState();
}

class _StopSetupScreenState extends State<StopSetupScreen> {
  final _formKey = GlobalKey<FormState>();
  final _mapController = MapController();
  final _locationService = LocationService();

  late final TextEditingController _nameCtrl;
  late final TextEditingController _labelCtrl;
  final TextEditingController _mapsLinkCtrl = TextEditingController();

  late int _alertMinutes;
  LatLng? _selectedPoint;
  bool _resolvingLink = false;
  bool _locatingGps = false;
  String? _localStatus;

  @override
  void initState() {
    super.initState();
    final dev = context.read<AppController>().device!;
    _nameCtrl = TextEditingController(text: dev.name);
    _labelCtrl = TextEditingController(text: dev.stopLabel ?? '');
    _alertMinutes = dev.alertMinutes;
    if (dev.hasStop) {
      _selectedPoint = LatLng(dev.stopLat!, dev.stopLng!);
    }
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    _labelCtrl.dispose();
    _mapsLinkCtrl.dispose();
    super.dispose();
  }

  void _setSelectedPoint(LatLng point, {String? status, double zoom = 16}) {
    setState(() {
      _selectedPoint = point;
      _localStatus = status;
    });
    try {
      _mapController.move(point, zoom);
    } catch (_) {}
  }

  LatLng? _extractCoordsFromText(String raw) {
    final text = raw.trim();
    if (text.isEmpty) return null;

    // 1. Google Maps !3dLAT!4dLNG (most exact pin coordinates inside place URLs)
    final d3d4 = RegExp(r'!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)')
        .firstMatch(text);
    if (d3d4 != null) {
      return _validLatLng(d3d4.group(1)!, d3d4.group(2)!);
    }

    // 2. Google Maps @LAT,LNG
    final atMatch =
        RegExp(r'@(-?\d+(?:\.\d+)?),\s*(-?\d+(?:\.\d+)?)').firstMatch(text);
    if (atMatch != null) {
      return _validLatLng(atMatch.group(1)!, atMatch.group(2)!);
    }

    // 3. Query params: ?q=LAT,LNG, &ll=LAT,LNG, destination=LAT,LNG, center=LAT,LNG
    final queryMatch = RegExp(
      r'(?:[?&](?:q|ll|query|destination|center)=)(-?\d+(?:\.\d+)?)(?:,|%2C)\s*(-?\d+(?:\.\d+)?)',
      caseSensitive: false,
    ).firstMatch(text);
    if (queryMatch != null) {
      return _validLatLng(queryMatch.group(1)!, queryMatch.group(2)!);
    }

    // 4. Plain coordinates pasted directly (e.g. "28.6139, 77.2090" or "28.6139 77.2090")
    final plainMatch = RegExp(
      r'^(-?\d{1,3}(?:\.\d+)?)\s*[,\s]\s*(-?\d{1,3}(?:\.\d+)?)$',
    ).firstMatch(text);
    if (plainMatch != null) {
      return _validLatLng(plainMatch.group(1)!, plainMatch.group(2)!);
    }

    // 5. Fallback: any lat,lng pair inside a URL/text
    final anyPair =
        RegExp(r'(-?\d{1,2}\.\d{3,})\s*,\s*(-?\d{1,3}\.\d{3,})')
            .firstMatch(text);
    if (anyPair != null) {
      return _validLatLng(anyPair.group(1)!, anyPair.group(2)!);
    }

    return null;
  }

  LatLng? _validLatLng(String latStr, String lngStr) {
    final lat = double.tryParse(latStr);
    final lng = double.tryParse(lngStr);
    if (lat == null || lng == null) return null;
    if (lat < -90 || lat > 90 || lng < -180 || lng > 180) return null;
    return LatLng(lat, lng);
  }

  Future<void> _applyGoogleMapsInput() async {
    final input = _mapsLinkCtrl.text.trim();
    if (input.isEmpty) {
      setState(() {
        _localStatus =
            'Paste a Google Maps share link or coordinates like 28.6139, 77.2090.';
      });
      return;
    }

    final direct = _extractCoordsFromText(input);
    if (direct != null) {
      _setSelectedPoint(
        direct,
        status:
            'Picked from Google Maps (${direct.latitude.toStringAsFixed(5)}, ${direct.longitude.toStringAsFixed(5)}).',
      );
      return;
    }

    // Resolve shortened links like https://maps.app.goo.gl/... by following redirects.
    if (input.startsWith('http://') || input.startsWith('https://')) {
      setState(() {
        _resolvingLink = true;
        _localStatus = 'Resolving Google Maps link...';
      });
      try {
        var currentUri = Uri.parse(input);
        LatLng? found;
        final client = http.Client();
        try {
          for (var i = 0; i < 6; i++) {
            final req = http.Request('GET', currentUri)..followRedirects = false;
            final streamed =
                await client.send(req).timeout(const Duration(seconds: 8));
            final location = streamed.headers['location'];
            if (location != null && location.isNotEmpty) {
              final nextUri = currentUri.resolve(location);
              found = _extractCoordsFromText(nextUri.toString());
              if (found != null) break;
              currentUri = nextUri;
              continue;
            }
            found = _extractCoordsFromText(currentUri.toString());
            if (found != null) break;
            final body = await streamed.stream.bytesToString();
            found = _extractCoordsFromText(body);
            break;
          }
        } finally {
          client.close();
        }

        if (found != null) {
          _setSelectedPoint(
            found,
            status:
                'Picked from Google Maps link (${found.latitude.toStringAsFixed(5)}, ${found.longitude.toStringAsFixed(5)}).',
          );
        } else {
          setState(() {
            _localStatus =
                'Could not find coordinates in that link. Long-press the stop in Google Maps and copy the coordinates or link.';
          });
        }
      } catch (e) {
        setState(() {
          _localStatus = 'Could not resolve link: $e';
        });
      } finally {
        if (mounted) setState(() => _resolvingLink = false);
      }
      return;
    }

    setState(() {
      _localStatus =
          'Could not parse location. Paste a Google Maps link or "lat, lng" (e.g. 28.6139, 77.2090).';
    });
  }

  Future<void> _useCurrentGps() async {
    setState(() {
      _locatingGps = true;
      _localStatus = 'Getting your current GPS location...';
    });
    try {
      final pos = await _locationService.getCurrentFix();
      _setSelectedPoint(
        LatLng(pos.latitude, pos.longitude),
        status:
            'Current GPS selected (±${pos.accuracy.round()}m). Tap the map to fine-tune if needed.',
      );
    } catch (e) {
      setState(() => _localStatus = e.toString());
    } finally {
      if (mounted) setState(() => _locatingGps = false);
    }
  }

  Future<void> _saveStop() async {
    if (!_formKey.currentState!.validate()) return;
    final ctrl = context.read<AppController>();
    final ok = await ctrl.saveMyStop(
      name: _nameCtrl.text,
      label: _labelCtrl.text.trim().isEmpty ? null : _labelCtrl.text,
      alertMinutes: _alertMinutes,
      lat: _selectedPoint?.latitude,
      lng: _selectedPoint?.longitude,
    );
    if (ok && mounted) {
      Navigator.of(context).pop(true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<AppController>();
    final colorScheme = Theme.of(context).colorScheme;
    final mapCenter = _selectedPoint ?? const LatLng(28.6139, 77.2090);

    return Scaffold(
      appBar: AppBar(title: const Text('Save My Pickup Stop')),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Form(
          key: _formKey,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Container(
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  color: colorScheme.primaryContainer.withAlpha(140),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Row(
                  children: [
                    Icon(Icons.info_outline, color: colorScheme.primary),
                    const SizedBox(width: 12),
                    const Expanded(
                      child: Text(
                        'Save your stop using your current GPS, by tapping the map, '
                        'or by pasting a Google Maps link / coordinates.',
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 16),
              TextFormField(
                controller: _nameCtrl,
                textCapitalization: TextCapitalization.words,
                decoration: const InputDecoration(
                  labelText: 'Teacher Name',
                  prefixIcon: Icon(Icons.person_outline),
                  border: OutlineInputBorder(),
                ),
                validator: (v) =>
                    (v == null || v.trim().isEmpty) ? 'Enter your name' : null,
              ),
              const SizedBox(height: 14),
              TextFormField(
                controller: _labelCtrl,
                textCapitalization: TextCapitalization.words,
                decoration: const InputDecoration(
                  labelText: 'Stop Landmark / Label (optional)',
                  hintText: 'e.g. Main Gate Pharmacy',
                  prefixIcon: Icon(Icons.place_outlined),
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 18),
              Text(
                'Alert me when van is about:',
                style: Theme.of(context).textTheme.titleSmall,
              ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                children: [5, 10, 15, 20].map((mins) {
                  return ChoiceChip(
                    label: Text('$mins min away'),
                    selected: _alertMinutes == mins,
                    onSelected: (_) => setState(() => _alertMinutes = mins),
                  );
                }).toList(),
              ),
              const SizedBox(height: 20),
              Text(
                'Option 1: Paste from Google Maps',
                style: Theme.of(context).textTheme.titleSmall,
              ),
              const SizedBox(height: 8),
              Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _mapsLinkCtrl,
                      decoration: const InputDecoration(
                        hintText: 'Google Maps link or 28.6139, 77.2090',
                        prefixIcon: Icon(Icons.map_outlined),
                        border: OutlineInputBorder(),
                        isDense: true,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  FilledButton.tonal(
                    onPressed: _resolvingLink ? null : _applyGoogleMapsInput,
                    child: _resolvingLink
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Text('Use'),
                  ),
                ],
              ),
              const SizedBox(height: 16),
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'Option 2: Tap map to place pin',
                      style: Theme.of(context).textTheme.titleSmall,
                    ),
                  ),
                  TextButton.icon(
                    onPressed: _locatingGps ? null : _useCurrentGps,
                    icon: _locatingGps
                        ? const SizedBox(
                            width: 14,
                            height: 14,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.my_location_rounded, size: 18),
                    label: const Text('Use GPS'),
                  ),
                ],
              ),
              const SizedBox(height: 6),
              ClipRRect(
                borderRadius: BorderRadius.circular(12),
                child: SizedBox(
                  height: 230,
                  child: FlutterMap(
                    mapController: _mapController,
                    options: MapOptions(
                      initialCenter: mapCenter,
                      initialZoom: _selectedPoint != null ? 16 : 12,
                      onTap: (_, point) {
                        _setSelectedPoint(
                          point,
                          status:
                              'Pin placed (${point.latitude.toStringAsFixed(5)}, ${point.longitude.toStringAsFixed(5)}).',
                          zoom: _mapController.camera.zoom,
                        );
                      },
                    ),
                    children: [
                      TileLayer(
                        urlTemplate:
                            'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                        userAgentPackageName: 'com.schoolbus.school_van_app',
                      ),
                      if (_selectedPoint != null)
                        MarkerLayer(
                          markers: [
                            Marker(
                              point: _selectedPoint!,
                              width: 44,
                              height: 44,
                              child: const Icon(
                                Icons.location_pin,
                                color: Colors.red,
                                size: 42,
                              ),
                            ),
                          ],
                        ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 6),
              if (_selectedPoint != null)
                Text(
                  'Selected: ${_selectedPoint!.latitude.toStringAsFixed(5)}, ${_selectedPoint!.longitude.toStringAsFixed(5)}',
                  style: Theme.of(context).textTheme.bodySmall?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                )
              else
                Text(
                  'No pin picked yet — tap the map, paste a Google Maps link, or press Save to use your current GPS.',
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              if (_localStatus != null) ...[
                const SizedBox(height: 10),
                Container(
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: colorScheme.secondaryContainer,
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: Text(
                    _localStatus!,
                    style: TextStyle(
                      color: colorScheme.onSecondaryContainer,
                      fontSize: 13,
                    ),
                  ),
                ),
              ],
              if (ctrl.errorMessage != null) ...[
                const SizedBox(height: 12),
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
              const SizedBox(height: 20),
              FilledButton.icon(
                onPressed: ctrl.loading ? null : _saveStop,
                style: FilledButton.styleFrom(
                  padding: const EdgeInsets.symmetric(vertical: 16),
                ),
                icon: ctrl.loading
                    ? const SizedBox(
                        width: 20,
                        height: 20,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.check_circle_outline),
                label: Text(
                  _selectedPoint != null
                      ? 'Save Selected Stop Coordinates'
                      : 'Save My Current GPS Location as Stop',
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

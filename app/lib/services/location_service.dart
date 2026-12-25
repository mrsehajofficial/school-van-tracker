import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:geolocator/geolocator.dart';

class LocationPermissionException implements Exception {
  final String message;
  const LocationPermissionException(this.message);

  @override
  String toString() => message;
}

class LocationService {
  StreamSubscription<Position>? _subscription;

  bool get isTracking => _subscription != null;

  Future<void> ensurePermissions({bool requestBackgroundHint = false}) async {
    final serviceEnabled = await Geolocator.isLocationServiceEnabled();
    if (!serviceEnabled) {
      throw const LocationPermissionException(
          'Please enable GPS / Location services on your phone.');
    }

    var permission = await Geolocator.checkPermission();
    if (permission == LocationPermission.denied) {
      permission = await Geolocator.requestPermission();
    }
    if (permission == LocationPermission.denied) {
      throw const LocationPermissionException(
          'Location permission is required to track the school van.');
    }
    if (permission == LocationPermission.deniedForever) {
      throw const LocationPermissionException(
          'Location permission is permanently denied. Enable it in Android App Settings.');
    }
    // Note: Android 11+ requires directing the user to Settings for "Allow all the time"
    // if full background tracking without an active foreground service is desired.
    // While streaming, this app uses an Android foreground notification service.
    if (requestBackgroundHint &&
        permission == LocationPermission.whileInUse &&
        !kIsWeb) {
      debugPrint('Tip: Allow location all the time in settings for maximum reliability.');
    }
  }

  Future<Position> getCurrentFix() async {
    await ensurePermissions();
    return Geolocator.getCurrentPosition(
      locationSettings: const LocationSettings(
        accuracy: LocationAccuracy.high,
        timeLimit: Duration(seconds: 15),
      ),
    );
  }

  Future<void> startTracking({
    required String notificationTitle,
    required String notificationText,
    required void Function(Position position) onPosition,
    void Function(Object error)? onError,
  }) async {
    await stopTracking();
    await ensurePermissions(requestBackgroundHint: true);

    final LocationSettings settings;
    if (defaultTargetPlatform == TargetPlatform.android) {
      // distanceFilter: 0 guarantees periodic keepalive GPS ticks even when stopped in traffic,
      // preventing false failover switches when the van is waiting at a signal or stop.
      settings = AndroidSettings(
        accuracy: LocationAccuracy.high,
        distanceFilter: 0,
        intervalDuration: const Duration(seconds: 5),
        foregroundNotificationConfig: ForegroundNotificationConfig(
          notificationTitle: notificationTitle,
          notificationText: notificationText,
          enableWakeLock: true,
        ),
      );
    } else {
      settings = const LocationSettings(
        accuracy: LocationAccuracy.high,
        distanceFilter: 0,
      );
    }

    _subscription = Geolocator.getPositionStream(locationSettings: settings).listen(
      onPosition,
      onError: onError,
    );
  }

  Future<void> stopTracking() async {
    await _subscription?.cancel();
    _subscription = null;
  }
}

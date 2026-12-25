import 'dart:async';

import 'package:battery_plus/battery_plus.dart';
import 'package:flutter/foundation.dart';
import 'package:geolocator/geolocator.dart';

import '../models/models.dart';
import '../services/api_service.dart';
import '../services/location_service.dart';
import '../services/notification_service.dart';
import '../services/storage_service.dart';
import '../services/ws_service.dart';

class AppController extends ChangeNotifier {
  final StorageService _storage = StorageService();
  final LocationService _location = LocationService();
  final NotificationService _notifications = NotificationService();
  final WsService _ws = WsService();
  final Battery _battery = Battery();

  late ApiService _api;

  bool initialized = false;
  bool loading = false;
  bool wsConnected = false;
  String serverUrl = StorageService.defaultServerUrl;
  String? token;
  DeviceProfile? device;
  TripSnapshot? activeTrip;
  List<VanSummary> availableVans = [];
  String? bannerMessage;
  String? errorMessage;
  DateTime? lastLocationSentAt;
  double? lastAccuracyM;
  int? lastBatteryPct;
  bool _isStreamingGps = false;
  String? _lastAlertTripId;
  String? _fcmToken;

  Timer? _heartbeatTimer;
  Timer? _fallbackSyncTimer;

  bool get isLoggedIn => token != null && device != null;
  bool get isStreamingGps => _isStreamingGps;

  Future<void> init() async {
    serverUrl = await _storage.getServerUrl();
    token = await _storage.getToken();
    device = await _storage.getDevice();
    _api = ApiService(baseUrl: serverUrl, token: token);

    await _notifications.init();
    _fcmToken = await _notifications.initPush(onTokenRefresh: _syncFcmToken);

    if (isLoggedIn) {
      try {
        device = await _api.getMe();
        await _storage.setDevice(device!);
        if (_fcmToken != null && _fcmToken!.isNotEmpty) {
          await _syncFcmToken(_fcmToken!);
        }
      } catch (e) {
        if (e is ApiException && e.statusCode == 401) {
          await _storage.clearSession();
          token = null;
          device = null;
          _api.token = null;
        }
      }
    }

    if (isLoggedIn) {
      await refreshActiveTrip();
      await loadVans();
      _connectRealtime();
      _startTimers();
    }

    initialized = true;
    notifyListeners();
  }

  void clearError() {
    errorMessage = null;
    notifyListeners();
  }

  void clearBanner() {
    bannerMessage = null;
    notifyListeners();
  }

  Future<void> updateServerUrl(String url) async {
    final cleaned = url.trim().replaceAll(RegExp(r'/+$'), '');
    if (cleaned.isEmpty) return;
    serverUrl = cleaned;
    _api.baseUrl = cleaned;
    await _storage.setServerUrl(cleaned);
    if (isLoggedIn) {
      _ws.disconnect();
      _connectRealtime();
      await refreshActiveTrip();
    }
    notifyListeners();
  }

  Future<bool> register({
    required String serverUrlInput,
    String? vanCode,
    required String name,
    required UserRole role,
    String? driverPin,
    String? inviteCode,
    int alertMinutes = 10,
  }) async {
    loading = true;
    errorMessage = null;
    notifyListeners();

    try {
      final cleaned = serverUrlInput.trim().replaceAll(RegExp(r'/+$'), '');
      serverUrl = cleaned;
      await _storage.setServerUrl(cleaned);
      final deviceKey = await _storage.getOrCreateDeviceKey();
      _api = ApiService(baseUrl: cleaned);

      final result = await _api.registerDevice(
        vanCode: vanCode,
        name: name,
        role: role,
        driverPin: driverPin,
        inviteCode: inviteCode,
        deviceKey: deviceKey,
        alertMinutes: alertMinutes,
        fcmToken: _fcmToken,
      );

      token = result.token;
      device = result.device;
      _api.token = token;
      await _storage.setToken(token!);
      await _storage.setDevice(device!);

      await refreshActiveTrip();
      _connectRealtime();
      _startTimers();
      return true;
    } catch (e) {
      errorMessage = e.toString();
      return false;
    } finally {
      loading = false;
      notifyListeners();
    }
  }

  Future<bool> saveMyStop({
    required String name,
    String? label,
    int? alertMinutes,
    double? lat,
    double? lng,
  }) async {
    if (!isLoggedIn) return false;
    loading = true;
    errorMessage = null;
    notifyListeners();

    try {
      final double targetLat;
      final double targetLng;
      if (lat != null && lng != null) {
        targetLat = lat;
        targetLng = lng;
      } else {
        final pos = await _location.getCurrentFix();
        targetLat = pos.latitude;
        targetLng = pos.longitude;
      }
      final updated = await _api.saveStop(
        name: name,
        lat: targetLat,
        lng: targetLng,
        label: label,
        alertMinutes: alertMinutes,
      );
      device = updated;
      await _storage.setDevice(updated);
      bannerMessage =
          'Stop saved (${targetLat.toStringAsFixed(5)}, ${targetLng.toStringAsFixed(5)}).';
      await refreshActiveTrip();
      return true;
    } catch (e) {
      errorMessage = e.toString();
      return false;
    } finally {
      loading = false;
      notifyListeners();
    }
  }

  Future<void> _syncFcmToken(String newToken) async {
    _fcmToken = newToken;
    if (!isLoggedIn || newToken.isEmpty) return;
    try {
      final updated = await _api.updateProfile(fcmToken: newToken);
      device = updated;
      await _storage.setDevice(updated);
    } catch (e) {
      debugPrint('Failed to sync FCM token: $e');
    }
  }

  Future<bool> updateProfile({String? name, int? alertMinutes}) async {
    if (!isLoggedIn) return false;
    loading = true;
    errorMessage = null;
    notifyListeners();

    try {
      final updated = await _api.updateProfile(
        name: name,
        alertMinutes: alertMinutes,
      );
      device = updated;
      await _storage.setDevice(updated);
      return true;
    } catch (e) {
      errorMessage = e.toString();
      return false;
    } finally {
      loading = false;
      notifyListeners();
    }
  }

  Future<void> refreshActiveTrip() async {
    if (!isLoggedIn) return;
    try {
      final trip = await _api.getActiveTrip();
      activeTrip = trip;
      await _syncGpsStreamingState(announceFailover: false);
      notifyListeners();
    } catch (e) {
      debugPrint('Failed to refresh active trip: $e');
    }
  }

  Future<void> loadVans() async {
    if (!isLoggedIn) return;
    try {
      availableVans = await _api.getVans();
      notifyListeners();
    } catch (e) {
      debugPrint('Failed to load vans: $e');
    }
  }

  Future<bool> startTrip(String direction, {String? vanCode}) async {
    if (!isLoggedIn || device?.role != UserRole.driver) return false;
    loading = true;
    errorMessage = null;
    notifyListeners();

    try {
      final battery = await _readBattery();
      double? lat;
      double? lng;
      try {
        final pos = await _location.getCurrentFix();
        lat = pos.latitude;
        lng = pos.longitude;
        lastAccuracyM = pos.accuracy;
      } catch (e) {
        // Still allow trip start even if first fix is slow; streaming will begin immediately.
        debugPrint('Initial GPS fix unavailable on trip start: $e');
        await _location.ensurePermissions();
      }

      activeTrip = await _api.startTrip(
        direction: direction,
        vanCode: vanCode,
        lat: lat,
        lng: lng,
        batteryPct: battery.level,
        isCharging: battery.isCharging,
      );
      if (vanCode != null && vanCode.isNotEmpty) {
        try {
          device = await _api.getMe();
          await _storage.setDevice(device!);
          _ws.disconnect();
          _connectRealtime();
        } catch (_) {}
      }
      await loadVans();
      bannerMessage =
          'Trip started on ${activeTrip!.vanName}! Sharing live location.';
      await _syncGpsStreamingState(announceFailover: false);
      return true;
    } catch (e) {
      errorMessage = e.toString();
      return false;
    } finally {
      loading = false;
      notifyListeners();
    }
  }

  Future<bool> endTrip() async {
    if (activeTrip == null || device?.role != UserRole.driver) return false;
    loading = true;
    errorMessage = null;
    notifyListeners();

    try {
      await _api.endTrip(activeTrip!.id);
      activeTrip = null;
      await _stopGpsStreaming();
      bannerMessage = 'Trip ended.';
      return true;
    } catch (e) {
      errorMessage = e.toString();
      return false;
    } finally {
      loading = false;
      notifyListeners();
    }
  }

  Future<bool> markBoarded() async {
    if (activeTrip == null || device?.role != UserRole.teacher) return false;
    loading = true;
    errorMessage = null;
    notifyListeners();

    try {
      // Request permission up front so automatic failover can start seamlessly if driver's phone dies.
      await _location.ensurePermissions(requestBackgroundHint: true);
      final battery = await _readBattery();
      double? lat;
      double? lng;
      try {
        final pos = await _location.getCurrentFix();
        lat = pos.latitude;
        lng = pos.longitude;
      } catch (_) {}

      final res = await _api.boardBus(
        tripId: activeTrip!.id,
        batteryPct: battery.level,
        isCharging: battery.isCharging,
        lat: lat,
        lng: lng,
      );
      activeTrip = activeTrip!.copyWith(
        myStatus: 'boarded',
        shouldStreamGps: res.shouldStreamGps,
        activeBroadcaster: res.activeBroadcaster,
      );
      bannerMessage = res.shouldStreamGps
          ? 'You are now sharing the live van location (driver offline).'
          : "Checked in! You're on standby if the driver's phone dies.";
      await _syncGpsStreamingState(announceFailover: res.failoverTriggered);
      await refreshActiveTrip();
      return true;
    } catch (e) {
      errorMessage = e.toString();
      return false;
    } finally {
      loading = false;
      notifyListeners();
    }
  }

  Future<bool> markDroppedOff() async {
    if (activeTrip == null || device?.role != UserRole.teacher) return false;
    loading = true;
    errorMessage = null;
    notifyListeners();

    try {
      final res = await _api.dropOff(activeTrip!.id);
      activeTrip = activeTrip!.copyWith(
        myStatus: 'dropped_off',
        shouldStreamGps: res.shouldStreamGps,
        activeBroadcaster: res.activeBroadcaster,
      );
      await _stopGpsStreaming();
      bannerMessage = 'Marked as dropped off.';
      await refreshActiveTrip();
      return true;
    } catch (e) {
      errorMessage = e.toString();
      return false;
    } finally {
      loading = false;
      notifyListeners();
    }
  }

  Future<void> logoutAndReset() async {
    _ws.disconnect();
    _stopTimers();
    await _stopGpsStreaming();
    await _storage.clearSession();
    token = null;
    device = null;
    activeTrip = null;
    bannerMessage = null;
    errorMessage = null;
    _api.token = null;
    notifyListeners();
  }

  void _connectRealtime() {
    if (!isLoggedIn) return;
    _ws.connect(
      baseUrl: serverUrl,
      token: token!,
      onMessage: _handleWsMessage,
      onConnectionChange: (connected) {
        wsConnected = connected;
        notifyListeners();
      },
    );
  }

  void _handleWsMessage(Map<String, dynamic> msg) async {
    final type = msg['type'] as String?;
    switch (type) {
      case 'snapshot':
        final tripJson = msg['trip'];
        activeTrip = tripJson != null
            ? TripSnapshot.fromJson(tripJson as Map<String, dynamic>)
            : null;
        await _syncGpsStreamingState(announceFailover: false);
        notifyListeners();
        break;

      case 'trip_started':
        await refreshActiveTrip();
        if (device?.role == UserRole.teacher) {
          await _notifications.showStatusNotice(
            id: 1002,
            title: 'School van trip started',
            body: 'Open the app to see the live location and ETA.',
          );
        }
        break;

      case 'trip_ended':
        activeTrip = null;
        await _stopGpsStreaming();
        bannerMessage = 'Trip has ended.';
        notifyListeners();
        break;

      case 'location_update':
        if (activeTrip != null && activeTrip!.id == msg['trip_id']) {
          BroadcasterInfo? bc;
          if (msg['active_broadcaster'] is Map<String, dynamic>) {
            bc = BroadcasterInfo.fromJson(
                msg['active_broadcaster'] as Map<String, dynamic>);
          }
          activeTrip = activeTrip!.copyWith(
            lastLat: (msg['lat'] as num?)?.toDouble(),
            lastLng: (msg['lng'] as num?)?.toDouble(),
            lastSpeedMps: (msg['speed_mps'] as num?)?.toDouble(),
            lastHeading: (msg['heading'] as num?)?.toDouble(),
            lastAccuracyM: (msg['accuracy_m'] as num?)?.toDouble(),
            lastLocationAt: (msg['timestamp'] as num?)?.toDouble(),
            activeBroadcaster: bc,
          );
          notifyListeners();
        }
        break;

      case 'eta_update':
        if (activeTrip != null && activeTrip!.id == msg['trip_id']) {
          activeTrip = activeTrip!.copyWith(
            myEtaSeconds: (msg['eta_seconds'] as num?)?.toInt(),
            myDistanceM: (msg['distance_m'] as num?)?.toDouble(),
          );
          notifyListeners();
        }
        break;

      case 'eta_alert':
        final title = msg['title'] as String? ?? 'School van arriving soon!';
        final body = msg['body'] as String? ?? 'Please head to your stop.';
        final tripId = msg['trip_id'] as String?;
        bannerMessage = '$title $body';
        if (tripId != null && _lastAlertTripId != tripId) {
          _lastAlertTripId = tripId;
          await _notifications.showArrivalAlert(title: title, body: body);
        }
        if (activeTrip != null && activeTrip!.id == tripId) {
          activeTrip = activeTrip!.copyWith(
            myEtaSeconds: (msg['eta_seconds'] as num?)?.toInt(),
            myDistanceM: (msg['distance_m'] as num?)?.toDouble(),
            myAlertSentAt: (msg['timestamp'] as num?)?.toDouble(),
          );
        }
        notifyListeners();
        break;

      case 'beacon_assignment':
        final shouldStream = msg['should_stream_gps'] as bool? ?? false;
        final text = msg['message'] as String?;
        if (activeTrip != null && activeTrip!.id == msg['trip_id']) {
          activeTrip = activeTrip!.copyWith(shouldStreamGps: shouldStream);
          if (text != null) bannerMessage = text;
          await _syncGpsStreamingState(announceFailover: shouldStream);
          notifyListeners();
        }
        break;

      case 'beacon_changed':
        final text = msg['message'] as String?;
        if (text != null) bannerMessage = text;
        await refreshActiveTrip();
        break;

      case 'participant_changed':
        await refreshActiveTrip();
        break;
    }
  }

  void _startTimers() {
    _stopTimers();
    _heartbeatTimer = Timer.periodic(const Duration(seconds: 15), (_) {
      _sendHeartbeatIfNeeded();
    });
    _fallbackSyncTimer = Timer.periodic(const Duration(seconds: 20), (_) {
      if (!wsConnected) {
        refreshActiveTrip();
      }
    });
  }

  void _stopTimers() {
    _heartbeatTimer?.cancel();
    _heartbeatTimer = null;
    _fallbackSyncTimer?.cancel();
    _fallbackSyncTimer = null;
  }

  Future<void> _sendHeartbeatIfNeeded() async {
    final trip = activeTrip;
    final dev = device;
    if (!isLoggedIn || trip == null || !trip.isActive || dev == null) return;

    final shouldHeartbeat =
        dev.role == UserRole.driver || trip.myStatus == 'boarded';
    if (!shouldHeartbeat) return;

    try {
      final battery = await _readBattery();
      final res = await _api.sendHeartbeat(
        tripId: trip.id,
        batteryPct: battery.level,
        isCharging: battery.isCharging,
      );
      if (activeTrip != null && activeTrip!.id == trip.id) {
        activeTrip = activeTrip!.copyWith(
          shouldStreamGps: res.shouldStreamGps,
          activeBroadcaster: res.activeBroadcaster,
        );
        if (res.message != null) {
          bannerMessage = res.message;
        }
        await _syncGpsStreamingState(announceFailover: res.failoverTriggered);
        notifyListeners();
      }
    } catch (e) {
      debugPrint('Heartbeat failed: $e');
    }
  }

  Future<void> _syncGpsStreamingState({required bool announceFailover}) async {
    final trip = activeTrip;
    final shouldStream = trip != null && trip.isActive && trip.shouldStreamGps;

    if (shouldStream && !_isStreamingGps) {
      await _startGpsStreaming(trip);
      if (announceFailover && device?.role == UserRole.teacher) {
        await _notifications.showStatusNotice(
          id: 1003,
          title: 'Backup GPS Beacon Active',
          body:
              "Driver's phone is offline. Your phone is now sharing the school van's live location.",
        );
      }
    } else if (!shouldStream && _isStreamingGps) {
      await _stopGpsStreaming();
    }
  }

  Future<void> _startGpsStreaming(TripSnapshot trip) async {
    final isTeacherBackup = device?.role == UserRole.teacher;
    try {
      await _location.startTracking(
        notificationTitle: isTeacherBackup
            ? 'Backup Van Beacon Active'
            : 'School Van Tracking Active',
        notificationText: isTeacherBackup
            ? "Driver's phone is offline — your phone is sharing the van location."
            : 'Sharing live bus location with teachers.',
        onPosition: (Position pos) {
          _handlePositionUpdate(trip.id, pos);
        },
        onError: (err) {
          errorMessage = 'GPS error: $err';
          notifyListeners();
        },
      );
      _isStreamingGps = true;
      notifyListeners();
    } catch (e) {
      errorMessage = e.toString();
      _isStreamingGps = false;
      notifyListeners();
    }
  }

  Future<void> _stopGpsStreaming() async {
    await _location.stopTracking();
    _isStreamingGps = false;
  }

  Future<void> _handlePositionUpdate(String tripId, Position pos) async {
    if (activeTrip == null || activeTrip!.id != tripId) return;
    try {
      final battery = await _readBattery();
      final res = await _api.sendLocation(
        tripId: tripId,
        lat: pos.latitude,
        lng: pos.longitude,
        speedMps: pos.speed,
        heading: pos.heading,
        accuracyM: pos.accuracy,
        batteryPct: battery.level,
        isCharging: battery.isCharging,
      );
      lastLocationSentAt = DateTime.now();
      lastAccuracyM = pos.accuracy;
      activeTrip = activeTrip!.copyWith(
        lastLat: pos.latitude,
        lastLng: pos.longitude,
        lastAccuracyM: pos.accuracy,
        lastSpeedMps: pos.speed,
        shouldStreamGps: res.shouldStreamGps,
        activeBroadcaster: res.activeBroadcaster,
      );
      if (!res.shouldStreamGps) {
        await _stopGpsStreaming();
      }
      notifyListeners();
    } catch (e) {
      debugPrint('Failed to send location update: $e');
    }
  }

  Future<({int? level, bool isCharging})> _readBattery() async {
    try {
      final level = await _battery.batteryLevel;
      final state = await _battery.batteryState;
      final charging =
          state == BatteryState.charging || state == BatteryState.full;
      lastBatteryPct = level;
      return (level: level, isCharging: charging);
    } catch (_) {
      return (level: null, isCharging: false);
    }
  }

  @override
  void dispose() {
    _ws.disconnect();
    _stopTimers();
    _location.stopTracking();
    super.dispose();
  }
}

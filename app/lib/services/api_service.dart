import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/models.dart';

class ApiException implements Exception {
  final int statusCode;
  final String message;

  const ApiException(this.statusCode, this.message);

  @override
  String toString() => message;
}

class ApiService {
  String baseUrl;
  String? token;

  ApiService({required this.baseUrl, this.token});

  Map<String, String> _headers() {
    final headers = <String, String>{
      'Content-Type': 'application/json',
      'Accept': 'application/json',
    };
    if (token != null && token!.isNotEmpty) {
      headers['Authorization'] = 'Bearer $token';
    }
    return headers;
  }

  Uri _uri(String path) => Uri.parse('$baseUrl$path');

  dynamic _handleResponse(http.Response response) {
    final text = response.body;
    dynamic decoded;
    if (text.isNotEmpty) {
      try {
        decoded = jsonDecode(text);
      } catch (_) {
        decoded = null;
      }
    }
    if (response.statusCode >= 200 && response.statusCode < 300) {
      return decoded;
    }
    final detail = (decoded is Map<String, dynamic> && decoded['detail'] != null)
        ? decoded['detail'].toString()
        : 'Request failed (${response.statusCode})';
    throw ApiException(response.statusCode, detail);
  }

  Future<bool> checkHealth() async {
    try {
      final resp =
          await http.get(_uri('/health')).timeout(const Duration(seconds: 5));
      return resp.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  Future<({String token, DeviceProfile device})> registerDevice({
    String? vanCode,
    required String name,
    required UserRole role,
    String? driverPin,
    String? inviteCode,
    String? deviceKey,
    int alertMinutes = 10,
    String? fcmToken,
  }) async {
    final body = <String, dynamic>{
      if (vanCode != null && vanCode.trim().isNotEmpty)
        'van_code': vanCode.trim().toUpperCase(),
      'name': name.trim(),
      'role': role.apiValue,
      'alert_minutes': alertMinutes,
      if (inviteCode != null && inviteCode.trim().isNotEmpty)
        'invite_code': inviteCode.trim().toUpperCase(),
      if (deviceKey != null && deviceKey.trim().isNotEmpty)
        'device_key': deviceKey.trim(),
      if (fcmToken != null && fcmToken.isNotEmpty) 'fcm_token': fcmToken,
    };
    if (driverPin != null && driverPin.trim().isNotEmpty) {
      body['driver_pin'] = driverPin.trim();
    }
    final resp = await http
        .post(_uri('/api/devices/register'),
            headers: _headers(), body: jsonEncode(body))
        .timeout(const Duration(seconds: 12));
    final data = _handleResponse(resp) as Map<String, dynamic>;
    return (
      token: data['token'] as String,
      device: DeviceProfile.fromJson(data['device'] as Map<String, dynamic>),
    );
  }

  Future<DeviceProfile> getMe() async {
    final resp = await http
        .get(_uri('/api/devices/me'), headers: _headers())
        .timeout(const Duration(seconds: 10));
    final data = _handleResponse(resp) as Map<String, dynamic>;
    return DeviceProfile.fromJson(data);
  }

  Future<DeviceProfile> updateProfile({
    String? name,
    int? alertMinutes,
    String? fcmToken,
  }) async {
    final body = <String, dynamic>{};
    if (name != null) body['name'] = name.trim();
    if (alertMinutes != null) body['alert_minutes'] = alertMinutes;
    if (fcmToken != null && fcmToken.isNotEmpty) body['fcm_token'] = fcmToken;
    final resp = await http
        .patch(_uri('/api/devices/me'),
            headers: _headers(), body: jsonEncode(body))
        .timeout(const Duration(seconds: 10));
    final data = _handleResponse(resp) as Map<String, dynamic>;
    return DeviceProfile.fromJson(data);
  }

  Future<DeviceProfile> saveStop({
    required String name,
    required double lat,
    required double lng,
    String? label,
    int? alertMinutes,
  }) async {
    final body = <String, dynamic>{
      'name': name.trim(),
      'lat': lat,
      'lng': lng,
      if (label != null && label.trim().isNotEmpty) 'label': label.trim(),
      if (alertMinutes != null) 'alert_minutes': alertMinutes,
    };
    final resp = await http
        .put(_uri('/api/teachers/me/stop'),
            headers: _headers(), body: jsonEncode(body))
        .timeout(const Duration(seconds: 12));
    final data = _handleResponse(resp) as Map<String, dynamic>;
    return DeviceProfile.fromJson(data);
  }

  Future<TripSnapshot?> getActiveTrip() async {
    final resp = await http
        .get(_uri('/api/trips/active'), headers: _headers())
        .timeout(const Duration(seconds: 10));
    final data = _handleResponse(resp) as Map<String, dynamic>;
    final tripJson = data['trip'];
    if (tripJson == null) return null;
    return TripSnapshot.fromJson(tripJson as Map<String, dynamic>);
  }

  Future<List<VanSummary>> getVans() async {
    final resp = await http
        .get(_uri('/api/vans'), headers: _headers())
        .timeout(const Duration(seconds: 10));
    final data = _handleResponse(resp) as List<dynamic>;
    return data
        .map((e) => VanSummary.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<TripSnapshot> startTrip({
    required String direction,
    String? vanCode,
    double? lat,
    double? lng,
    int? batteryPct,
    bool isCharging = false,
  }) async {
    final body = <String, dynamic>{
      'direction': direction,
      if (vanCode != null && vanCode.trim().isNotEmpty)
        'van_code': vanCode.trim().toUpperCase(),
      if (lat != null) 'lat': lat,
      if (lng != null) 'lng': lng,
      if (batteryPct != null) 'battery_pct': batteryPct,
      'is_charging': isCharging,
    };
    final resp = await http
        .post(_uri('/api/trips/start'),
            headers: _headers(), body: jsonEncode(body))
        .timeout(const Duration(seconds: 12));
    final data = _handleResponse(resp) as Map<String, dynamic>;
    return TripSnapshot.fromJson(data);
  }

  Future<TripSnapshot> endTrip(String tripId) async {
    final resp = await http
        .post(_uri('/api/trips/$tripId/end'), headers: _headers())
        .timeout(const Duration(seconds: 10));
    final data = _handleResponse(resp) as Map<String, dynamic>;
    return TripSnapshot.fromJson(data);
  }

  Future<ControlResponse> sendLocation({
    required String tripId,
    required double lat,
    required double lng,
    double? speedMps,
    double? heading,
    double? accuracyM,
    int? batteryPct,
    bool isCharging = false,
  }) async {
    final body = <String, dynamic>{
      'lat': lat,
      'lng': lng,
      if (speedMps != null && speedMps >= 0) 'speed_mps': speedMps,
      if (heading != null && heading >= 0 && heading <= 360) 'heading': heading,
      if (accuracyM != null && accuracyM >= 0) 'accuracy_m': accuracyM,
      if (batteryPct != null) 'battery_pct': batteryPct,
      'is_charging': isCharging,
    };
    final resp = await http
        .post(_uri('/api/trips/$tripId/location'),
            headers: _headers(), body: jsonEncode(body))
        .timeout(const Duration(seconds: 8));
    final data = _handleResponse(resp) as Map<String, dynamic>;
    return ControlResponse.fromJson(data);
  }

  Future<ControlResponse> sendHeartbeat({
    required String tripId,
    int? batteryPct,
    bool isCharging = false,
  }) async {
    final body = <String, dynamic>{
      if (batteryPct != null) 'battery_pct': batteryPct,
      'is_charging': isCharging,
    };
    final resp = await http
        .post(_uri('/api/trips/$tripId/heartbeat'),
            headers: _headers(), body: jsonEncode(body))
        .timeout(const Duration(seconds: 8));
    final data = _handleResponse(resp) as Map<String, dynamic>;
    return ControlResponse.fromJson(data);
  }

  Future<ControlResponse> boardBus({
    required String tripId,
    int? batteryPct,
    bool isCharging = false,
    double? lat,
    double? lng,
  }) async {
    final body = <String, dynamic>{
      if (batteryPct != null) 'battery_pct': batteryPct,
      'is_charging': isCharging,
      if (lat != null) 'lat': lat,
      if (lng != null) 'lng': lng,
    };
    final resp = await http
        .post(_uri('/api/trips/$tripId/board'),
            headers: _headers(), body: jsonEncode(body))
        .timeout(const Duration(seconds: 10));
    final data = _handleResponse(resp) as Map<String, dynamic>;
    return ControlResponse.fromJson(data);
  }

  Future<ControlResponse> dropOff(String tripId) async {
    final resp = await http
        .post(_uri('/api/trips/$tripId/dropoff'), headers: _headers())
        .timeout(const Duration(seconds: 10));
    final data = _handleResponse(resp) as Map<String, dynamic>;
    return ControlResponse.fromJson(data);
  }
}

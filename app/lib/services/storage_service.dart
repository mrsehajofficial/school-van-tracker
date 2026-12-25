import 'dart:convert';
import 'dart:math';

import 'package:shared_preferences/shared_preferences.dart';

import '../models/models.dart';

class StorageService {
  static const String _keyServerUrl = 'server_url';
  static const String _keyToken = 'auth_token';
  static const String _keyDevice = 'device_profile';
  static const String _keyDeviceKey = 'persistent_device_key';

  /// Default points to Android emulator localhost; change in app Settings
  /// to your LAN IP (e.g. http://192.168.1.50:8000) or deployed HTTPS URL.
  static const String defaultServerUrl = 'http://10.0.2.2:8000';

  Future<String> getServerUrl() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getString(_keyServerUrl) ?? defaultServerUrl;
  }

  Future<void> setServerUrl(String url) async {
    final prefs = await SharedPreferences.getInstance();
    final cleaned = url.trim().replaceAll(RegExp(r'/+$'), '');
    await prefs.setString(_keyServerUrl, cleaned);
  }

  Future<String?> getToken() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getString(_keyToken);
  }

  Future<void> setToken(String token) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_keyToken, token);
  }

  Future<DeviceProfile?> getDevice() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(_keyDevice);
    if (raw == null || raw.isEmpty) return null;
    try {
      return DeviceProfile.fromJson(jsonDecode(raw) as Map<String, dynamic>);
    } catch (_) {
      return null;
    }
  }

  Future<void> setDevice(DeviceProfile device) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_keyDevice, jsonEncode(device.toJson()));
  }

  /// Persistent random key stored on this phone even after logout so the
  /// backend recognizes the same device and never creates duplicate members.
  Future<String> getOrCreateDeviceKey() async {
    final prefs = await SharedPreferences.getInstance();
    final existing = prefs.getString(_keyDeviceKey);
    if (existing != null && existing.isNotEmpty) return existing;
    final rng = Random.secure();
    final bytes = List<int>.generate(16, (_) => rng.nextInt(256));
    final key =
        bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
    await prefs.setString(_keyDeviceKey, key);
    return key;
  }

  Future<void> clearSession() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_keyToken);
    await prefs.remove(_keyDevice);
  }
}

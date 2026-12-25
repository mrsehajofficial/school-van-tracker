import 'dart:async';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';

/// Handles FCM data/notification messages when the app is in the background or terminated.
/// Android automatically displays `notification` payloads using the default channel
/// declared in AndroidManifest.xml (`van_eta_alerts`).
@pragma('vm:entry-point')
Future<void> firebaseMessagingBackgroundHandler(RemoteMessage message) async {
  try {
    await Firebase.initializeApp();
  } catch (_) {}
}

class NotificationService {
  static final FlutterLocalNotificationsPlugin _plugin =
      FlutterLocalNotificationsPlugin();
  static bool _initialized = false;
  static bool _pushInitialized = false;

  static const AndroidNotificationChannel _alertChannel =
      AndroidNotificationChannel(
    'van_eta_alerts',
    'School Van Alerts',
    description: '10-minute pickup alerts and failover tracking notices.',
    importance: Importance.max,
    playSound: true,
    enableVibration: true,
  );

  static const AndroidNotificationChannel _infoChannel =
      AndroidNotificationChannel(
    'van_status_updates',
    'School Van Status',
    description: 'Trip start, end, and backup beacon updates.',
    importance: Importance.high,
  );

  Future<void> init() async {
    if (_initialized) return;

    const androidInit = AndroidInitializationSettings('@mipmap/ic_launcher');
    const settings = InitializationSettings(android: androidInit);
    await _plugin.initialize(settings);

    final androidPlugin = _plugin
        .resolvePlatformSpecificImplementation<
            AndroidFlutterLocalNotificationsPlugin>();
    if (androidPlugin != null) {
      await androidPlugin.createNotificationChannel(_alertChannel);
      await androidPlugin.createNotificationChannel(_infoChannel);
      await androidPlugin.requestNotificationsPermission();
    }

    _initialized = true;
  }

  /// Safely initializes Firebase Cloud Messaging so alerts arrive even when
  /// the app is locked, backgrounded, or completely closed.
  ///
  /// Gracefully no-ops if Firebase (`google-services.json`) is not configured yet.
  Future<String?> initPush({
    Future<void> Function(String token)? onTokenRefresh,
  }) async {
    await init();
    if (_pushInitialized || kIsWeb) return null;

    try {
      await Firebase.initializeApp();
      FirebaseMessaging.onBackgroundMessage(firebaseMessagingBackgroundHandler);

      final messaging = FirebaseMessaging.instance;
      await messaging.requestPermission(
        alert: true,
        badge: true,
        sound: true,
      );

      // Android suppresses FCM notification banners while the app is foregrounded,
      // so forward them to our local notification channels.
      FirebaseMessaging.onMessage.listen((RemoteMessage message) async {
        final notif = message.notification;
        if (notif == null) return;
        final type = message.data['type'] as String?;
        if (type == 'eta_alert' || type == 'beacon_assignment') {
          await showArrivalAlert(
            title: notif.title ?? 'School Van Alert',
            body: notif.body ?? '',
          );
        } else {
          await showStatusNotice(
            id: 1002,
            title: notif.title ?? 'School Van Update',
            body: notif.body ?? '',
          );
        }
      });

      if (onTokenRefresh != null) {
        messaging.onTokenRefresh.listen((token) {
          unawaited(onTokenRefresh(token));
        });
      }

      _pushInitialized = true;
      return await messaging.getToken();
    } catch (e) {
      debugPrint('FCM not configured yet (falling back to WebSocket alerts): $e');
      return null;
    }
  }

  Future<void> showArrivalAlert({
    required String title,
    required String body,
  }) async {
    await init();
    await _plugin.show(
      1001,
      title,
      body,
      NotificationDetails(
        android: AndroidNotificationDetails(
          _alertChannel.id,
          _alertChannel.name,
          channelDescription: _alertChannel.description,
          importance: Importance.max,
          priority: Priority.high,
          playSound: true,
          enableVibration: true,
        ),
      ),
    );
  }

  Future<void> showStatusNotice({
    required int id,
    required String title,
    required String body,
  }) async {
    await init();
    await _plugin.show(
      id,
      title,
      body,
      NotificationDetails(
        android: AndroidNotificationDetails(
          _infoChannel.id,
          _infoChannel.name,
          channelDescription: _infoChannel.description,
          importance: Importance.high,
          priority: Priority.defaultPriority,
        ),
      ),
    );
  }
}

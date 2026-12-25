enum UserRole {
  driver,
  teacher;

  static UserRole fromString(String raw) {
    return raw == 'driver' ? UserRole.driver : UserRole.teacher;
  }

  String get apiValue => name;
}

class DeviceProfile {
  final String id;
  final int vanId;
  final String vanCode;
  final String vanName;
  final UserRole role;
  final String name;
  final double? stopLat;
  final double? stopLng;
  final String? stopLabel;
  final double? stopUpdatedAt;
  final int alertMinutes;

  const DeviceProfile({
    required this.id,
    required this.vanId,
    required this.vanCode,
    required this.vanName,
    required this.role,
    required this.name,
    this.stopLat,
    this.stopLng,
    this.stopLabel,
    this.stopUpdatedAt,
    this.alertMinutes = 10,
  });

  bool get hasStop => stopLat != null && stopLng != null;

  factory DeviceProfile.fromJson(Map<String, dynamic> json) {
    return DeviceProfile(
      id: json['id'] as String,
      vanId: (json['van_id'] as num).toInt(),
      vanCode: json['van_code'] as String,
      vanName: json['van_name'] as String,
      role: UserRole.fromString(json['role'] as String),
      name: json['name'] as String,
      stopLat: (json['stop_lat'] as num?)?.toDouble(),
      stopLng: (json['stop_lng'] as num?)?.toDouble(),
      stopLabel: json['stop_label'] as String?,
      stopUpdatedAt: (json['stop_updated_at'] as num?)?.toDouble(),
      alertMinutes: (json['alert_minutes'] as num?)?.toInt() ?? 10,
    );
  }

  Map<String, dynamic> toJson() => {
        'id': id,
        'van_id': vanId,
        'van_code': vanCode,
        'van_name': vanName,
        'role': role.apiValue,
        'name': name,
        'stop_lat': stopLat,
        'stop_lng': stopLng,
        'stop_label': stopLabel,
        'stop_updated_at': stopUpdatedAt,
        'alert_minutes': alertMinutes,
      };
}

class BroadcasterInfo {
  final String deviceId;
  final String name;
  final UserRole role;
  final int? batteryPct;
  final bool isCharging;

  const BroadcasterInfo({
    required this.deviceId,
    required this.name,
    required this.role,
    this.batteryPct,
    this.isCharging = false,
  });

  factory BroadcasterInfo.fromJson(Map<String, dynamic> json) {
    return BroadcasterInfo(
      deviceId: json['device_id'] as String,
      name: json['name'] as String,
      role: UserRole.fromString(json['role'] as String),
      batteryPct: (json['battery_pct'] as num?)?.toInt(),
      isCharging: json['is_charging'] as bool? ?? false,
    );
  }
}

class TeacherStopStatus {
  final String deviceId;
  final String name;
  final double? stopLat;
  final double? stopLng;
  final String? stopLabel;
  final int alertMinutes;
  final String participantStatus; // waiting | boarded | dropped_off
  final int? etaSeconds;
  final double? distanceM;
  final String? etaSource;
  final double? alertSentAt;
  final int? batteryPct;
  final bool isCharging;

  const TeacherStopStatus({
    required this.deviceId,
    required this.name,
    this.stopLat,
    this.stopLng,
    this.stopLabel,
    required this.alertMinutes,
    required this.participantStatus,
    this.etaSeconds,
    this.distanceM,
    this.etaSource,
    this.alertSentAt,
    this.batteryPct,
    this.isCharging = false,
  });

  factory TeacherStopStatus.fromJson(Map<String, dynamic> json) {
    return TeacherStopStatus(
      deviceId: json['device_id'] as String,
      name: json['name'] as String,
      stopLat: (json['stop_lat'] as num?)?.toDouble(),
      stopLng: (json['stop_lng'] as num?)?.toDouble(),
      stopLabel: json['stop_label'] as String?,
      alertMinutes: (json['alert_minutes'] as num?)?.toInt() ?? 10,
      participantStatus: json['participant_status'] as String? ?? 'waiting',
      etaSeconds: (json['eta_seconds'] as num?)?.toInt(),
      distanceM: (json['distance_m'] as num?)?.toDouble(),
      etaSource: json['eta_source'] as String?,
      alertSentAt: (json['alert_sent_at'] as num?)?.toDouble(),
      batteryPct: (json['battery_pct'] as num?)?.toInt(),
      isCharging: json['is_charging'] as bool? ?? false,
    );
  }
}

class TripEventItem {
  final int id;
  final String eventType;
  final String message;
  final double createdAt;

  const TripEventItem({
    required this.id,
    required this.eventType,
    required this.message,
    required this.createdAt,
  });

  factory TripEventItem.fromJson(Map<String, dynamic> json) {
    return TripEventItem(
      id: (json['id'] as num).toInt(),
      eventType: json['event_type'] as String,
      message: json['message'] as String,
      createdAt: (json['created_at'] as num).toDouble(),
    );
  }
}

class TripSnapshot {
  final String id;
  final String vanCode;
  final String vanName;
  final String status;
  final String direction;
  final double startedAt;
  final int failoverCount;
  final BroadcasterInfo? activeBroadcaster;
  final double? lastLat;
  final double? lastLng;
  final double? lastSpeedMps;
  final double? lastHeading;
  final double? lastAccuracyM;
  final double? lastLocationAt;
  final int boardedCount;
  final int waitingCount;
  final bool shouldStreamGps;
  final String myStatus;
  final int? myEtaSeconds;
  final double? myDistanceM;
  final double? myAlertSentAt;
  final List<TeacherStopStatus> teachers;
  final List<TripEventItem> recentEvents;

  const TripSnapshot({
    required this.id,
    required this.vanCode,
    required this.vanName,
    required this.status,
    required this.direction,
    required this.startedAt,
    required this.failoverCount,
    this.activeBroadcaster,
    this.lastLat,
    this.lastLng,
    this.lastSpeedMps,
    this.lastHeading,
    this.lastAccuracyM,
    this.lastLocationAt,
    required this.boardedCount,
    required this.waitingCount,
    required this.shouldStreamGps,
    required this.myStatus,
    this.myEtaSeconds,
    this.myDistanceM,
    this.myAlertSentAt,
    required this.teachers,
    required this.recentEvents,
  });

  bool get isActive => status == 'active';
  bool get hasLocation => lastLat != null && lastLng != null;

  factory TripSnapshot.fromJson(Map<String, dynamic> json) {
    return TripSnapshot(
      id: json['id'] as String,
      vanCode: json['van_code'] as String,
      vanName: json['van_name'] as String,
      status: json['status'] as String,
      direction: json['direction'] as String? ?? 'morning_pickup',
      startedAt: (json['started_at'] as num).toDouble(),
      failoverCount: (json['failover_count'] as num?)?.toInt() ?? 0,
      activeBroadcaster: json['active_broadcaster'] != null
          ? BroadcasterInfo.fromJson(
              json['active_broadcaster'] as Map<String, dynamic>)
          : null,
      lastLat: (json['last_lat'] as num?)?.toDouble(),
      lastLng: (json['last_lng'] as num?)?.toDouble(),
      lastSpeedMps: (json['last_speed_mps'] as num?)?.toDouble(),
      lastHeading: (json['last_heading'] as num?)?.toDouble(),
      lastAccuracyM: (json['last_accuracy_m'] as num?)?.toDouble(),
      lastLocationAt: (json['last_location_at'] as num?)?.toDouble(),
      boardedCount: (json['boarded_count'] as num?)?.toInt() ?? 0,
      waitingCount: (json['waiting_count'] as num?)?.toInt() ?? 0,
      shouldStreamGps: json['should_stream_gps'] as bool? ?? false,
      myStatus: json['my_status'] as String? ?? 'waiting',
      myEtaSeconds: (json['my_eta_seconds'] as num?)?.toInt(),
      myDistanceM: (json['my_distance_m'] as num?)?.toDouble(),
      myAlertSentAt: (json['my_alert_sent_at'] as num?)?.toDouble(),
      teachers: (json['teachers'] as List<dynamic>? ?? [])
          .map((e) => TeacherStopStatus.fromJson(e as Map<String, dynamic>))
          .toList(),
      recentEvents: (json['recent_events'] as List<dynamic>? ?? [])
          .map((e) => TripEventItem.fromJson(e as Map<String, dynamic>))
          .toList(),
    );
  }

  TripSnapshot copyWith({
    BroadcasterInfo? activeBroadcaster,
    double? lastLat,
    double? lastLng,
    double? lastSpeedMps,
    double? lastHeading,
    double? lastAccuracyM,
    double? lastLocationAt,
    bool? shouldStreamGps,
    String? myStatus,
    int? myEtaSeconds,
    double? myDistanceM,
    double? myAlertSentAt,
    String? status,
  }) {
    return TripSnapshot(
      id: id,
      vanCode: vanCode,
      vanName: vanName,
      status: status ?? this.status,
      direction: direction,
      startedAt: startedAt,
      failoverCount: failoverCount,
      activeBroadcaster: activeBroadcaster ?? this.activeBroadcaster,
      lastLat: lastLat ?? this.lastLat,
      lastLng: lastLng ?? this.lastLng,
      lastSpeedMps: lastSpeedMps ?? this.lastSpeedMps,
      lastHeading: lastHeading ?? this.lastHeading,
      lastAccuracyM: lastAccuracyM ?? this.lastAccuracyM,
      lastLocationAt: lastLocationAt ?? this.lastLocationAt,
      boardedCount: boardedCount,
      waitingCount: waitingCount,
      shouldStreamGps: shouldStreamGps ?? this.shouldStreamGps,
      myStatus: myStatus ?? this.myStatus,
      myEtaSeconds: myEtaSeconds ?? this.myEtaSeconds,
      myDistanceM: myDistanceM ?? this.myDistanceM,
      myAlertSentAt: myAlertSentAt ?? this.myAlertSentAt,
      teachers: teachers,
      recentEvents: recentEvents,
    );
  }
}

class VanSummary {
  final String code;
  final String name; // Readable number plate
  final bool isActive;
  final String? activeDriverName;
  final int teacherCount;
  final int boardedCount;

  const VanSummary({
    required this.code,
    required this.name,
    this.isActive = false,
    this.activeDriverName,
    this.teacherCount = 0,
    this.boardedCount = 0,
  });

  factory VanSummary.fromJson(Map<String, dynamic> json) {
    return VanSummary(
      code: json['code'] as String,
      name: json['name'] as String,
      isActive: json['is_active'] as bool? ?? false,
      activeDriverName: json['active_driver_name'] as String?,
      teacherCount: (json['teacher_count'] as num?)?.toInt() ?? 0,
      boardedCount: (json['boarded_count'] as num?)?.toInt() ?? 0,
    );
  }
}

class ControlResponse {
  final bool acceptedLocation;
  final bool shouldStreamGps;
  final BroadcasterInfo? activeBroadcaster;
  final bool failoverTriggered;
  final int alertsSent;
  final String? message;

  const ControlResponse({
    required this.acceptedLocation,
    required this.shouldStreamGps,
    this.activeBroadcaster,
    this.failoverTriggered = false,
    this.alertsSent = 0,
    this.message,
  });

  factory ControlResponse.fromJson(Map<String, dynamic> json) {
    return ControlResponse(
      acceptedLocation: json['accepted_location'] as bool? ?? true,
      shouldStreamGps: json['should_stream_gps'] as bool? ?? false,
      activeBroadcaster: json['active_broadcaster'] != null
          ? BroadcasterInfo.fromJson(
              json['active_broadcaster'] as Map<String, dynamic>)
          : null,
      failoverTriggered: json['failover_triggered'] as bool? ?? false,
      alertsSent: (json['alerts_sent'] as num?)?.toInt() ?? 0,
      message: json['message'] as String?,
    );
  }
}

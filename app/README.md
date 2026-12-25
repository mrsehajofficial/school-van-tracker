# School Van Tracker — Flutter App

Single Android Flutter app supporting both **Driver** and **Teacher** modes.

## Screens

- `lib/screens/onboarding_screen.dart` — Select Teacher/Driver, enter name, van code (`SCHOOL1`), driver PIN (`1234`), and backend server URL.
- `lib/screens/teacher_home_screen.dart` — Live OpenStreetMap with bus & stop pin, ETA chip, failover banner, and **"I'm on the bus"** / **"I got off"** button.
- `lib/screens/stop_setup_screen.dart` — One-time stop registration saving teacher name, current GPS location, optional landmark, and alert lead time (5/10/15/20 min).
- `lib/screens/driver_home_screen.dart` — One-tap **START TRIP / STOP TRIP**, trip direction toggle, map of bus + all teacher stops, active GPS beacon card, and teacher roster.
- `lib/screens/settings_screen.dart` — Update server URL, display name, alert lead time, saved stop, or reset device role.

## Services

- `lib/services/api_service.dart` — REST API client with bearer token auth.
- `lib/services/ws_service.dart` — Auto-reconnecting WebSocket client with keepalive ping.
- `lib/services/location_service.dart` — `geolocator` foreground notification service with `distanceFilter: 0` so stopped-in-traffic vehicles keep sending heartbeats.
- `lib/services/notification_service.dart` — High-priority local notification channels for 10-minute pickup alerts & failover notices.
- `lib/services/storage_service.dart` — `shared_preferences` persistence for server URL, token, and saved stop profile.
- `lib/state/app_controller.dart` — Coordinates API, WebSocket, standby battery heartbeats, automatic GPS streaming start/stop, and failover alerts.

## Building the APK

Flutter is not preinstalled in this Android workspace, so you have two easy options:

1. **GitHub Actions (easiest):** Push this repo to GitHub. `.github/workflows/build-apk.yml` generates any missing Gradle wrapper files (preserving `lib/`, `pubspec.yaml`, and `android/app/src/main/AndroidManifest.xml`) and uploads `school-van-tracker-apk`.
2. **Local PC with Flutter:**
   ```bash
   cd app
   # Generate missing android/gradle files without overwriting AndroidManifest.xml:
   mkdir -p /tmp/scaf && cd /tmp/scaf
   flutter create --platforms=android --org com.schoolbus school_van_app
   cd -
   cp -rn /tmp/scaf/school_van_app/android/. android/
   flutter pub get
   flutter build apk --release
   ```

## Android Permissions Note

`android/app/src/main/AndroidManifest.xml` includes `INTERNET`, `ACCESS_FINE_LOCATION`, `ACCESS_BACKGROUND_LOCATION`, `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_LOCATION`, `WAKE_LOCK`, `POST_NOTIFICATIONS`, and `usesCleartextTraffic="true"` (for local HTTP testing — remove cleartext traffic once you switch to HTTPS).

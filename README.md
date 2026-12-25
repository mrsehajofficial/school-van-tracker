# School Van Tracker (Flutter + Python)

A live school van tracking app designed for schools with **multiple vans, rotating drivers, teachers of all ages**, and **zero paid map/routing API keys**:

- **Number Plate Multi-Van Support:** Admin adds vans by **number plate** (e.g., `DL 01 AB 1234`). Any driver can pick which plate they're driving today right before tapping **START TRIP** — with a takeover warning if another driver already started it.
- **Admin Panel (`/admin`):** Manage van number plates, see which driver is live on each van, inspect member IPs & last-seen times, and register teachers (generating a 6-character **Invite Code**).
- **Admin-Only Teacher Registration:** Unauthorized teacher self-signup is blocked (`403`). Teachers log in with **Name + Invite Code** (no Van Code required!), and a persistent `device_key` prevents duplicate member records.
- **3 Ways to Save a Stop:** Paste a **Google Maps share link** (including `maps.app.goo.gl/...`) or coordinates, **tap directly on the map**, or use **current GPS**.
- **Background & Killed-App Alerts (FCM HTTP v1):** High-priority push notifications for *van started*, *~10 min arrival alert* (showing the van's number plate), and *backup GPS failover wake-up*.
- **Automatic Teacher Failover Beacon:** When a teacher taps **"I'm on the bus"**, their phone becomes a standby backup beacon. If the driver's phone dies or stops sending GPS for 35 seconds, the server automatically promotes the healthiest boarded teacher (preferring charging / highest battery) and hands back if the driver recovers.

## Project Structure

- [backend/](backend/README.md) — Python FastAPI + WebSockets + SQLite server, Admin Panel (`/admin`), FCM HTTP v1 push notifications, failover election engine, ETA estimator, Dockerfile, and pytest suite.
- [app/](app/README.md) — Flutter Android app (single APK supporting both Driver and Teacher modes, OpenStreetMap via `flutter_map`).
- [render.yaml](render.yaml) — One-click Render deployment Blueprint.
- [.github/workflows/build-apk.yml](.github/workflows/build-apk.yml) — GitHub Actions workflow that builds the release Android APK (with Google Services & core library desugaring auto-enabled).

## Production Environment Variables

| Setting | Default | Environment Variable |
|---|---|---|
| Admin Panel PIN | `admin1234` | `ADMIN_PIN` |
| Driver PIN | `1234` | `DEFAULT_DRIVER_PIN` |
| Default Van Code | `SCHOOL1` | `DEFAULT_VAN_CODE` |
| Max Trip Duration | `8` hrs | `MAX_TRIP_HOURS` |
| Failover Timeout | `35` s | `FAILOVER_TIMEOUT_SECONDS` |
| Default Alert Lead Time | `10` min | `DEFAULT_ALERT_MINUTES` |
| Firebase Project ID | `cis-staff-vann` | `FIREBASE_PROJECT_ID` |
| Firebase Service Account | *(secret)* | `FCM_SERVICE_ACCOUNT_JSON` (or `FCM_SERVICE_ACCOUNT_PATH`) |

## Going Live Checklist

1. **Change `ADMIN_PIN` and `DEFAULT_DRIVER_PIN`** on Render before sharing with staff.
2. **Rotate your Firebase Service Account key** after local testing and paste the new JSON into `FCM_SERVICE_ACCOUNT_JSON` on Render (never commit `firebase-service-account.json` or `.env`).
3. Deploy the backend with [render.yaml](render.yaml) (uses persistent disk `/data/school_van.db`).
4. Open `https://<your-render-url>/admin`, add your school's van **number plates**, and register each teacher to get their **6-letter Invite Code**.
5. Set the default production URL in `app/lib/services/storage_service.dart` (or enter it in **Server Settings**) and rebuild/distribute the APK.

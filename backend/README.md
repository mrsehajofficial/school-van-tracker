# School Van Tracker — Backend

Python FastAPI + WebSockets + SQLite backend powering live van tracking, one-time teacher stops, ETA arrival alerts, and automatic failover beacon election.

## Modules

- `app/config.py` — Environment-driven configuration.
- `app/db.py` — Thread-safe SQLite (`sqlite3`, WAL mode) schema & auto-seed.
- `app/auth.py` — Bearer session token generation, SHA-256 hashing, and driver PIN verification.
- `app/eta.py` — OSRM driving ETA lookup with automatic Haversine + smoothed speed fallback.
- `app/failover.py` — Broadcaster health check and backup election (`charging DESC, battery_pct DESC, boarded_at ASC`).
- `app/trip_service.py` — Start/end trip, location ingestion, driver recovery reclaim, boarding/drop-off, watchdog auto-end, and one-time ETA alert dispatch.
- `app/notifications.py` — Firebase Cloud Messaging (HTTP v1) push notifications for background / killed-app alerts.
- `app/ws_manager.py` — In-memory WebSocket connection hub per van & device.
- `app/main.py` — FastAPI REST + `/ws` routes.

## Quick Run (When Ready to Test)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Run tests:

```bash
pytest -v
```

## Key Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Health check & failover timeout |
| `POST` | `/api/devices/register` | Join as `teacher` or `driver` (driver requires `driver_pin`) |
| `GET` / `PATCH` | `/api/devices/me` | View or update profile & alert minutes |
| `PUT` | `/api/teachers/me/stop` | Save teacher name + current GPS stop once |
| `GET` | `/api/trips/active` | Current trip snapshot tailored for the caller |
| `POST` | `/api/trips/start` | Driver starts a trip (`morning_pickup` / `afternoon_dropoff`) |
| `POST` | `/api/trips/{id}/end` | Driver ends the trip |
| `POST` | `/api/trips/{id}/location` | Active beacon (or recovering driver) pushes GPS |
| `POST` | `/api/trips/{id}/heartbeat` | Boarded teacher / driver heartbeat with battery status |
| `POST` | `/api/trips/{id}/board` | Teacher taps **"I'm on the bus"** |
| `POST` | `/api/trips/{id}/dropoff` | Teacher taps **"I got off"** (triggers immediate handoff if active beacon) |
| `WS` | `/ws?token=<bearer>` | Real-time location, ETA, arrival alert, and failover events |

## Deployment

Use the root `render.yaml` Blueprint or build `Dockerfile` directly (`DATABASE_PATH=/data/school_van.db` on a persistent volume).

### Background Push Notifications (FCM HTTP v1)

To receive **10-minute pickup alerts**, **trip started alerts**, and **backup beacon wake-up alerts** even when the app is locked, in the background, or closed:

1. Create a free Firebase project and register the Android app (`com.schoolbus.school_van_app`).
2. Download `google-services.json` and place it at `app/android/app/google-services.json`.
3. In Firebase Console → **Project Settings → Service accounts**, generate a private key JSON.
4. Set either `FCM_SERVICE_ACCOUNT_JSON` (full JSON string — easiest on Render) or `FCM_SERVICE_ACCOUNT_PATH` (file path) on the backend. `FIREBASE_PROJECT_ID` is read automatically from the JSON if omitted.

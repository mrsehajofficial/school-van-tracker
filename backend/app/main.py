"""FastAPI entrypoint for the School Van Tracker backend."""

from __future__ import annotations

import asyncio
import logging
import secrets
import uuid
from contextlib import asynccontextmanager, suppress
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from .admin_ui import ADMIN_HTML
from .auth import generate_token, get_current_device, get_device_by_token, hash_token, require_driver, verify_pin
from .config import settings
from .db import get_db, init_db, now_ts
from .schemas import (
    ActiveTripResponse,
    AdminCreateTeacherRequest,
    AdminCreateVanRequest,
    BoardRequest,
    ControlResponse,
    DeviceOut,
    HeartbeatRequest,
    LocationUpdateRequest,
    RegisterDeviceRequest,
    RegisterDeviceResponse,
    SaveStopRequest,
    StartTripRequest,
    TripSnapshot,
    UpdateProfileRequest,
)
from .trip_service import (
    board_teacher,
    build_trip_snapshot,
    drop_off_teacher,
    end_trip,
    get_active_trip_id,
    record_heartbeat,
    record_location,
    run_watchdog_tick,
    start_trip,
)
from .ws_manager import ws_manager

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def _client_ip(request: Request) -> Optional[str]:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    if request.client:
        return request.client.host
    return None


def _generate_invite_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(6))


def _normalize_plate(raw: str) -> tuple[str, str]:
    """Return (normalized_code, display_plate) for a van number plate."""
    cleaned = " ".join(raw.strip().upper().split())
    code = "".join(ch for ch in cleaned if ch.isalnum())
    return code, cleaned


def _list_vans_with_status() -> list[dict]:
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT v.id,
                   v.code,
                   v.name,
                   v.driver_pin,
                   t.id AS active_trip_id,
                   t.started_at AS active_started_at,
                   drv.name AS active_driver_name,
                   (SELECT COUNT(*) FROM devices d WHERE d.van_id = v.id AND d.role = 'teacher') AS teacher_count,
                   (SELECT COUNT(*) FROM trip_participants tp WHERE tp.trip_id = t.id AND tp.status = 'boarded') AS boarded_count
            FROM vans v
            LEFT JOIN trips t
              ON t.van_id = v.id AND t.status = 'active'
            LEFT JOIN devices drv
              ON drv.id = t.started_by_device_id
            ORDER BY v.name COLLATE NOCASE ASC
            """
        ).fetchall()
    result = []
    for r in rows:
        result.append(
            {
                "id": r["id"],
                "code": r["code"],
                "name": r["name"],
                "is_active": bool(r["active_trip_id"]),
                "active_trip_id": r["active_trip_id"],
                "active_driver_name": r["active_driver_name"],
                "active_started_at": r["active_started_at"],
                "teacher_count": r["teacher_count"],
                "boarded_count": r["boarded_count"],
            }
        )
    return result


def require_admin(x_admin_pin: Optional[str] = Header(default=None)) -> None:
    if not verify_pin(x_admin_pin, settings.admin_pin):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Admin PIN.",
        )


def _device_to_out(row: dict) -> DeviceOut:
    return DeviceOut(
        id=row["id"],
        van_id=row["van_id"],
        van_code=row["van_code"],
        van_name=row["van_name"],
        role=row["role"],
        name=row["name"],
        stop_lat=row["stop_lat"],
        stop_lng=row["stop_lng"],
        stop_label=row["stop_label"],
        stop_updated_at=row["stop_updated_at"],
        alert_minutes=row["alert_minutes"],
        fcm_token=row.get("fcm_token"),
        last_ip=row.get("last_ip"),
        invite_code=row.get("invite_code"),
    )


async def _watchdog_loop() -> None:
    while True:
        await asyncio.sleep(settings.watchdog_interval_seconds)
        try:
            await run_watchdog_tick()
        except Exception as exc:
            logger.exception("Watchdog tick failed: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    task = asyncio.create_task(_watchdog_loop())
    logger.info(
        "School Van Tracker started (default van code=%s, failover=%ss)",
        settings.default_van_code,
        settings.failover_timeout_seconds,
    )
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    title="School Van Tracker API",
    version="1.0.0",
    description="Live school van tracking with one-time teacher stops, ETA alerts, and automatic teacher failover beacons.",
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()] or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "server_time": now_ts(),
        "default_van_code": settings.default_van_code,
        "failover_timeout_seconds": settings.failover_timeout_seconds,
    }


@app.post("/api/devices/register", response_model=RegisterDeviceResponse, status_code=status.HTTP_201_CREATED)
async def register_device(
    payload: RegisterDeviceRequest,
    request: Request,
) -> RegisterDeviceResponse:
    raw_van_code = payload.van_code.strip().upper() if payload.van_code and payload.van_code.strip() else None
    name = payload.name.strip()
    device_key = payload.device_key.strip() if payload.device_key and payload.device_key.strip() else None
    invite_code = payload.invite_code.strip().upper() if payload.invite_code and payload.invite_code.strip() else None
    client_ip = _client_ip(request)
    now = now_ts()

    with get_db() as conn:
        existing = None
        token = generate_token()
        token_hash = hash_token(token)

        if payload.role == "driver":
            van = None
            if raw_van_code:
                norm_code, _ = _normalize_plate(raw_van_code)
                van = conn.execute(
                    "SELECT * FROM vans WHERE code = ? OR UPPER(name) = ?",
                    (norm_code, raw_van_code),
                ).fetchone()
            if van is None:
                van = conn.execute("SELECT * FROM vans ORDER BY id ASC LIMIT 1").fetchone()
            if van is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No vans configured yet. Add a van number plate in the Admin Panel.",
                )
            if not verify_pin(payload.driver_pin, van["driver_pin"]):
                # Also accept the global default driver PIN for substitute drivers.
                if not verify_pin(payload.driver_pin, settings.default_driver_pin):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Invalid driver PIN.",
                    )
            # Deduplicate driver by device_key first, then by same driver name.
            if device_key:
                existing = conn.execute(
                    "SELECT * FROM devices WHERE role = 'driver' AND device_key = ?",
                    (device_key,),
                ).fetchone()
            if existing is None:
                existing = conn.execute(
                    "SELECT * FROM devices WHERE role = 'driver' AND LOWER(name) = LOWER(?)",
                    (name,),
                ).fetchone()

            if existing is not None:
                device_id = existing["id"]
                conn.execute(
                    """
                    UPDATE devices
                    SET name = ?,
                        token_hash = ?,
                        device_key = COALESCE(?, device_key),
                        last_ip = ?,
                        fcm_token = COALESCE(?, fcm_token),
                        alert_minutes = ?,
                        last_heartbeat_at = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (name, token_hash, device_key, client_ip, payload.fcm_token, payload.alert_minutes, now, now, device_id),
                )
            else:
                device_id = str(uuid.uuid4())
                conn.execute(
                    """
                    INSERT INTO devices (
                        id, van_id, role, name, token_hash, device_key, last_ip, fcm_token,
                        alert_minutes, last_heartbeat_at, created_at, updated_at
                    )
                    VALUES (?, ?, 'driver', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (device_id, van["id"], name, token_hash, device_key, client_ip, payload.fcm_token, payload.alert_minutes, now, now, now),
                )
        else:
            # Teacher registration is Admin-only: look up globally by invite_code
            # (so teachers never need to type a Van Code!), or by existing device_key.
            if invite_code:
                existing = conn.execute(
                    "SELECT * FROM devices WHERE role = 'teacher' AND UPPER(invite_code) = ?",
                    (invite_code,),
                ).fetchone()
                if existing is None:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Invalid teacher Invite Code. Ask your Admin for a valid code.",
                    )
            elif device_key:
                existing = conn.execute(
                    "SELECT * FROM devices WHERE role = 'teacher' AND device_key = ?",
                    (device_key,),
                ).fetchone()

            if existing is None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only the Admin can register new teachers. Enter the Invite Code from the Admin Panel.",
                )

            device_id = existing["id"]
            conn.execute(
                """
                UPDATE devices
                SET name = ?,
                    token_hash = ?,
                    device_key = COALESCE(?, device_key),
                    last_ip = ?,
                    fcm_token = COALESCE(?, fcm_token),
                    alert_minutes = COALESCE(?, alert_minutes),
                    last_heartbeat_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (name or existing["name"], token_hash, device_key, client_ip, payload.fcm_token, payload.alert_minutes, now, now, device_id),
            )

        row = conn.execute(
            """
            SELECT d.*, v.code AS van_code, v.name AS van_name
            FROM devices d
            JOIN vans v ON v.id = d.van_id
            WHERE d.id = ?
            """,
            (device_id,),
        ).fetchone()

    return RegisterDeviceResponse(token=token, device=_device_to_out(dict(row)))


@app.get("/api/devices/me", response_model=DeviceOut)
async def get_me(request: Request, device: dict = Depends(get_current_device)) -> DeviceOut:
    client_ip = _client_ip(request)
    now = now_ts()
    with get_db() as conn:
        conn.execute(
            "UPDATE devices SET last_ip = COALESCE(?, last_ip), last_heartbeat_at = ?, updated_at = ? WHERE id = ?",
            (client_ip, now, now, device["id"]),
        )
        row = conn.execute(
            """
            SELECT d.*, v.code AS van_code, v.name AS van_name
            FROM devices d
            JOIN vans v ON v.id = d.van_id
            WHERE d.id = ?
            """,
            (device["id"],),
        ).fetchone()
    return _device_to_out(dict(row))


@app.patch("/api/devices/me", response_model=DeviceOut)
async def update_me(
    payload: UpdateProfileRequest,
    request: Request,
    device: dict = Depends(get_current_device),
) -> DeviceOut:
    now = now_ts()
    client_ip = _client_ip(request)
    with get_db() as conn:
        conn.execute(
            """
            UPDATE devices
            SET name = COALESCE(?, name),
                alert_minutes = COALESCE(?, alert_minutes),
                fcm_token = COALESCE(?, fcm_token),
                last_ip = COALESCE(?, last_ip),
                updated_at = ?
            WHERE id = ?
            """,
            (
                payload.name.strip() if payload.name else None,
                payload.alert_minutes,
                payload.fcm_token,
                client_ip,
                now,
                device["id"],
            ),
        )
        row = conn.execute(
            """
            SELECT d.*, v.code AS van_code, v.name AS van_name
            FROM devices d
            JOIN vans v ON v.id = d.van_id
            WHERE d.id = ?
            """,
            (device["id"],),
        ).fetchone()
    return _device_to_out(dict(row))


@app.put("/api/teachers/me/stop", response_model=DeviceOut)
async def save_teacher_stop(
    payload: SaveStopRequest,
    request: Request,
    device: dict = Depends(get_current_device),
) -> DeviceOut:
    if device["role"] != "teacher":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only teachers can register a pickup stop.",
        )
    now = now_ts()
    client_ip = _client_ip(request)
    with get_db() as conn:
        conn.execute(
            """
            UPDATE devices
            SET name = COALESCE(?, name),
                stop_lat = ?,
                stop_lng = ?,
                stop_label = ?,
                stop_updated_at = ?,
                alert_minutes = COALESCE(?, alert_minutes),
                last_ip = COALESCE(?, last_ip),
                updated_at = ?
            WHERE id = ?
            """,
            (
                payload.name.strip() if payload.name else None,
                payload.lat,
                payload.lng,
                payload.label.strip() if payload.label else None,
                now,
                payload.alert_minutes,
                client_ip,
                now,
                device["id"],
            ),
        )
        row = conn.execute(
            """
            SELECT d.*, v.code AS van_code, v.name AS van_name
            FROM devices d
            JOIN vans v ON v.id = d.van_id
            WHERE d.id = ?
            """,
            (device["id"],),
        ).fetchone()
    return _device_to_out(dict(row))


@app.get("/api/trips/active", response_model=ActiveTripResponse)
async def get_active_trip(device: dict = Depends(get_current_device)) -> ActiveTripResponse:
    trip_id = get_active_trip_id(device["van_id"])
    snapshot = build_trip_snapshot(trip_id, device["id"]) if trip_id else None
    return ActiveTripResponse(trip=snapshot, server_time=now_ts())


@app.get("/api/trips/{trip_id}", response_model=TripSnapshot)
async def get_trip_by_id(trip_id: str, device: dict = Depends(get_current_device)) -> TripSnapshot:
    snapshot = build_trip_snapshot(trip_id, device["id"])
    if snapshot is None or snapshot.van_code != device["van_code"]:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found.")
    return snapshot


@app.post("/api/trips/start", response_model=TripSnapshot, status_code=status.HTTP_201_CREATED)
async def api_start_trip(
    payload: StartTripRequest,
    driver: dict = Depends(require_driver),
) -> TripSnapshot:
    selected_driver = driver
    if payload.van_code and payload.van_code.strip():
        norm_code, _ = _normalize_plate(payload.van_code)
        with get_db() as conn:
            van = conn.execute(
                "SELECT * FROM vans WHERE code = ? OR UPPER(name) = UPPER(?)",
                (norm_code, payload.van_code.strip()),
            ).fetchone()
            if van is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Van '{payload.van_code}' not found.",
                )
            # Reassign the driver to whichever van number plate they are driving today.
            conn.execute(
                "UPDATE devices SET van_id = ?, updated_at = ? WHERE id = ?",
                (van["id"], now_ts(), driver["id"]),
            )
            row = conn.execute(
                """
                SELECT d.*, v.code AS van_code, v.name AS van_name
                FROM devices d
                JOIN vans v ON v.id = d.van_id
                WHERE d.id = ?
                """,
                (driver["id"],),
            ).fetchone()
            selected_driver = dict(row)

    return await start_trip(
        driver=selected_driver,
        direction=payload.direction,
        lat=payload.lat,
        lng=payload.lng,
        battery_pct=payload.battery_pct,
        is_charging=payload.is_charging,
    )


@app.post("/api/trips/{trip_id}/end", response_model=TripSnapshot)
async def api_end_trip(
    trip_id: str,
    driver: dict = Depends(require_driver),
) -> TripSnapshot:
    snapshot = await end_trip(trip_id, driver)
    if snapshot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found.")
    return snapshot


@app.post("/api/trips/{trip_id}/location", response_model=ControlResponse)
async def api_update_location(
    trip_id: str,
    payload: LocationUpdateRequest,
    device: dict = Depends(get_current_device),
) -> ControlResponse:
    result = await record_location(
        trip_id=trip_id,
        device=device,
        lat=payload.lat,
        lng=payload.lng,
        speed_mps=payload.speed_mps,
        heading=payload.heading,
        accuracy_m=payload.accuracy_m,
        battery_pct=payload.battery_pct,
        is_charging=payload.is_charging,
    )
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active trip not found.")
    return result


@app.post("/api/trips/{trip_id}/heartbeat", response_model=ControlResponse)
async def api_heartbeat(
    trip_id: str,
    payload: HeartbeatRequest,
    device: dict = Depends(get_current_device),
) -> ControlResponse:
    result = await record_heartbeat(
        trip_id=trip_id,
        device=device,
        battery_pct=payload.battery_pct,
        is_charging=payload.is_charging,
    )
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active trip not found.")
    return result


@app.post("/api/trips/{trip_id}/board", response_model=ControlResponse)
async def api_board_bus(
    trip_id: str,
    payload: BoardRequest,
    device: dict = Depends(get_current_device),
) -> ControlResponse:
    if device["role"] != "teacher":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only teachers press 'I'm on the bus'.",
        )
    result = await board_teacher(
        trip_id=trip_id,
        teacher=device,
        battery_pct=payload.battery_pct,
        is_charging=payload.is_charging,
        lat=payload.lat,
        lng=payload.lng,
    )
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active trip not found.")
    return result


@app.post("/api/trips/{trip_id}/dropoff", response_model=ControlResponse)
async def api_drop_off(
    trip_id: str,
    device: dict = Depends(get_current_device),
) -> ControlResponse:
    if device["role"] != "teacher":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only teachers press 'I got off'.",
        )
    result = await drop_off_teacher(trip_id=trip_id, teacher=device)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active trip not found.")
    return result


@app.get("/api/vans")
async def list_vans(_device: dict = Depends(get_current_device)) -> list[dict]:
    """List all registered vans (by number plate) with live active driver status."""
    return _list_vans_with_status()


@app.get("/admin", response_class=HTMLResponse)
async def admin_panel() -> HTMLResponse:
    return HTMLResponse(ADMIN_HTML)


@app.get("/api/admin/vans", dependencies=[Depends(require_admin)])
async def admin_list_vans() -> list[dict]:
    return _list_vans_with_status()


@app.post("/api/admin/vans", dependencies=[Depends(require_admin)], status_code=status.HTTP_201_CREATED)
async def admin_create_van(payload: AdminCreateVanRequest) -> dict:
    code, display_plate = _normalize_plate(payload.plate_number)
    if len(code) < 2:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Enter a valid number plate.")
    pin = (payload.driver_pin or settings.default_driver_pin).strip()
    now = now_ts()
    with get_db() as conn:
        existing = conn.execute("SELECT * FROM vans WHERE code = ?", (code,)).fetchone()
        if existing is not None:
            conn.execute(
                "UPDATE vans SET name = ?, driver_pin = ? WHERE id = ?",
                (display_plate, pin, existing["id"]),
            )
            return {"id": existing["id"], "code": code, "name": display_plate, "existing": True}
        cur = conn.execute(
            "INSERT INTO vans (code, name, driver_pin, created_at) VALUES (?, ?, ?, ?)",
            (code, display_plate, pin, now),
        )
        return {"id": cur.lastrowid, "code": code, "name": display_plate, "existing": False}


@app.delete("/api/admin/vans/{van_id}", dependencies=[Depends(require_admin)])
async def admin_delete_van(van_id: int) -> dict:
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) FROM vans").fetchone()[0]
        if count <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot delete the last remaining van.",
            )
        cur = conn.execute("DELETE FROM vans WHERE id = ?", (van_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Van not found.")
    return {"ok": True, "deleted_id": van_id}


@app.get("/api/admin/members", dependencies=[Depends(require_admin)])
async def admin_list_members() -> list[dict]:
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT d.id, d.role, d.name, d.invite_code, d.last_ip,
                   d.stop_lat, d.stop_lng, d.stop_label, d.alert_minutes,
                   d.battery_pct, d.is_charging, d.last_heartbeat_at,
                   d.created_at, v.code AS van_code
            FROM devices d
            JOIN vans v ON v.id = d.van_id
            ORDER BY d.role ASC, d.name COLLATE NOCASE ASC
            """
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/admin/teachers", dependencies=[Depends(require_admin)], status_code=status.HTTP_201_CREATED)
async def admin_create_teacher(payload: AdminCreateTeacherRequest) -> dict:
    van_code = payload.van_code.strip().upper()
    name = payload.name.strip()
    now = now_ts()

    with get_db() as conn:
        van = conn.execute("SELECT * FROM vans WHERE code = ?", (van_code,)).fetchone()
        if van is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Van code '{van_code}' not found.",
            )

        # Deduplicate: if teacher with same name already exists in this van, return existing record.
        existing = conn.execute(
            "SELECT * FROM devices WHERE van_id = ? AND role = 'teacher' AND LOWER(name) = LOWER(?)",
            (van["id"], name),
        ).fetchone()
        if existing is not None:
            code = existing["invite_code"] or _generate_invite_code()
            conn.execute(
                """
                UPDATE devices
                SET invite_code = ?,
                    stop_label = COALESCE(?, stop_label),
                    alert_minutes = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (code, payload.stop_label.strip() if payload.stop_label else None, payload.alert_minutes, now, existing["id"]),
            )
            return {
                "id": existing["id"],
                "name": existing["name"],
                "van_code": van_code,
                "invite_code": code,
                "existing": True,
            }

        device_id = str(uuid.uuid4())
        invite_code = _generate_invite_code()
        # Placeholder token hash until the teacher activates their account in the app.
        placeholder_hash = hash_token(generate_token())
        conn.execute(
            """
            INSERT INTO devices (
                id, van_id, role, name, token_hash, invite_code,
                stop_label, alert_minutes, created_at, updated_at
            )
            VALUES (?, ?, 'teacher', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                device_id,
                van["id"],
                name,
                placeholder_hash,
                invite_code,
                payload.stop_label.strip() if payload.stop_label else None,
                payload.alert_minutes,
                now,
                now,
            ),
        )
    return {
        "id": device_id,
        "name": name,
        "van_code": van_code,
        "invite_code": invite_code,
        "existing": False,
    }


@app.delete("/api/admin/members/{device_id}", dependencies=[Depends(require_admin)])
async def admin_delete_member(device_id: str) -> dict:
    with get_db() as conn:
        # Clear trip references so foreign keys stay happy if removing a driver who started trips.
        trip_ids = [
            r["id"]
            for r in conn.execute(
                "SELECT id FROM trips WHERE started_by_device_id = ? OR active_broadcaster_device_id = ?",
                (device_id, device_id),
            ).fetchall()
        ]
        for tid in trip_ids:
            conn.execute("DELETE FROM trips WHERE id = ?", (tid,))
        cur = conn.execute("DELETE FROM devices WHERE id = ?", (device_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found.")
    return {"ok": True, "deleted_id": device_id}


@app.post("/api/admin/clear-trips", dependencies=[Depends(require_admin)])
async def admin_clear_trips() -> dict:
    with get_db() as conn:
        for tbl in ("trip_events", "trip_etas", "trip_alerts", "trip_participants", "trips"):
            conn.execute(f"DELETE FROM {tbl}")
    return {"ok": True, "message": "All trips cleared."}


@app.post("/api/admin/clear-all", dependencies=[Depends(require_admin)])
async def admin_clear_all() -> dict:
    with get_db() as conn:
        for tbl in ("trip_events", "trip_etas", "trip_alerts", "trip_participants", "trips", "devices"):
            conn.execute(f"DELETE FROM {tbl}")
    return {"ok": True, "message": "All members and trips cleared."}


@app.get("/api/van/teachers")
async def list_van_teachers(device: dict = Depends(get_current_device)) -> list[dict]:
    """List registered teachers and saved stops for the caller's van."""
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, name, stop_lat, stop_lng, stop_label, alert_minutes, stop_updated_at
            FROM devices
            WHERE van_id = ? AND role = 'teacher'
            ORDER BY name COLLATE NOCASE ASC
            """,
            (device["van_id"],),
        ).fetchall()
    return [dict(r) for r in rows]


@app.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None),
) -> None:
    if not token:
        await websocket.close(code=1008, reason="Missing token")
        return
    device = get_device_by_token(token)
    if device is None:
        await websocket.close(code=1008, reason="Invalid token")
        return

    client = await ws_manager.connect(websocket, device["van_id"], device["id"], device["role"])
    try:
        # Send immediate initial trip snapshot on connect.
        trip_id = get_active_trip_id(device["van_id"])
        snapshot = build_trip_snapshot(trip_id, device["id"]) if trip_id else None
        await websocket.send_json(
            {
                "type": "snapshot",
                "trip": snapshot.model_dump() if snapshot else None,
                "server_time": now_ts(),
            }
        )
        while True:
            msg = await websocket.receive_json()
            if msg.get("type") == "ping":
                await websocket.send_json({"type": "pong", "server_time": now_ts()})
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug("WebSocket error for %s: %s", device["id"], exc)
    finally:
        await ws_manager.disconnect(client)

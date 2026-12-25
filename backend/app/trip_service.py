"""Trip orchestration: snapshots, location ingestion, failover broadcasting, and ETA alerts."""

from __future__ import annotations

import logging
import uuid
from typing import Optional

import httpx

from .config import settings
from .db import get_db, now_ts
from .eta import estimate_eta, smooth_speed_mps
from .failover import ElectionResult, get_device_info, reconcile_broadcaster
from .notifications import send_push_notification, send_push_to_many
from .schemas import (
    BroadcasterInfo,
    ControlResponse,
    TeacherStopStatus,
    TripEventOut,
    TripSnapshot,
)
from .ws_manager import ws_manager

logger = logging.getLogger(__name__)


def _to_broadcaster_info(info: Optional[dict]) -> Optional[BroadcasterInfo]:
    if not info:
        return None
    return BroadcasterInfo(
        device_id=info["device_id"],
        name=info["name"],
        role=info["role"],
        battery_pct=info.get("battery_pct"),
        is_charging=bool(info.get("is_charging", False)),
    )


def build_trip_snapshot(trip_id: str, viewer_device_id: str) -> Optional[TripSnapshot]:
    """Build a complete trip snapshot tailored for a specific requesting device."""
    with get_db() as conn:
        trip = conn.execute(
            """
            SELECT t.*, v.code AS van_code, v.name AS van_name
            FROM trips t
            JOIN vans v ON v.id = t.van_id
            WHERE t.id = ?
            """,
            (trip_id,),
        ).fetchone()
        if trip is None:
            return None

        broadcaster_dict = get_device_info(conn, trip["active_broadcaster_device_id"])
        broadcaster = _to_broadcaster_info(broadcaster_dict)

        rows = conn.execute(
            """
            SELECT d.id AS device_id,
                   d.name,
                   d.stop_lat,
                   d.stop_lng,
                   d.stop_label,
                   d.alert_minutes,
                   tp.status AS participant_status,
                   COALESCE(tp.battery_pct, d.battery_pct) AS battery_pct,
                   COALESCE(tp.is_charging, d.is_charging) AS is_charging,
                   te.eta_seconds,
                   te.distance_m,
                   te.source AS eta_source,
                   ta.sent_at AS alert_sent_at
            FROM devices d
            LEFT JOIN trip_participants tp
              ON tp.trip_id = ? AND tp.device_id = d.id
            LEFT JOIN trip_etas te
              ON te.trip_id = ? AND te.device_id = d.id
            LEFT JOIN trip_alerts ta
              ON ta.trip_id = ? AND ta.device_id = d.id
            WHERE d.van_id = ? AND d.role = 'teacher'
            ORDER BY d.name COLLATE NOCASE ASC
            """,
            (trip_id, trip_id, trip_id, trip["van_id"]),
        ).fetchall()

        teachers: list[TeacherStopStatus] = []
        boarded_count = 0
        waiting_count = 0
        my_status = "waiting"
        my_eta_seconds: Optional[int] = None
        my_distance_m: Optional[float] = None
        my_alert_sent_at: Optional[float] = None

        for r in rows:
            p_status = r["participant_status"] or "waiting"
            if p_status == "boarded":
                boarded_count += 1
            elif p_status == "waiting":
                waiting_count += 1

            if r["device_id"] == viewer_device_id:
                my_status = p_status
                my_eta_seconds = r["eta_seconds"]
                my_distance_m = r["distance_m"]
                my_alert_sent_at = r["alert_sent_at"]

            teachers.append(
                TeacherStopStatus(
                    device_id=r["device_id"],
                    name=r["name"],
                    stop_lat=r["stop_lat"],
                    stop_lng=r["stop_lng"],
                    stop_label=r["stop_label"],
                    alert_minutes=r["alert_minutes"],
                    participant_status=p_status,
                    eta_seconds=r["eta_seconds"],
                    distance_m=r["distance_m"],
                    eta_source=r["eta_source"],
                    alert_sent_at=r["alert_sent_at"],
                    battery_pct=r["battery_pct"],
                    is_charging=bool(r["is_charging"]),
                )
            )

        events_rows = conn.execute(
            """
            SELECT id, event_type, message, created_at
            FROM trip_events
            WHERE trip_id = ?
            ORDER BY id DESC
            LIMIT 15
            """,
            (trip_id,),
        ).fetchall()
        events = [
            TripEventOut(
                id=e["id"],
                event_type=e["event_type"],
                message=e["message"],
                created_at=e["created_at"],
            )
            for e in events_rows
        ]

    should_stream = (
        trip["status"] == "active"
        and trip["active_broadcaster_device_id"] == viewer_device_id
    )
    return TripSnapshot(
        id=trip["id"],
        van_code=trip["van_code"],
        van_name=trip["van_name"],
        status=trip["status"],
        direction=trip["direction"],
        started_at=trip["started_at"],
        ended_at=trip["ended_at"],
        end_reason=trip["end_reason"],
        failover_count=trip["failover_count"],
        active_broadcaster=broadcaster,
        last_lat=trip["last_lat"],
        last_lng=trip["last_lng"],
        last_speed_mps=trip["last_speed_mps"],
        last_heading=trip["last_heading"],
        last_accuracy_m=trip["last_accuracy_m"],
        last_location_at=trip["last_location_at"],
        boarded_count=boarded_count,
        waiting_count=waiting_count,
        should_stream_gps=should_stream,
        my_status=my_status,
        my_eta_seconds=my_eta_seconds,
        my_distance_m=my_distance_m,
        my_alert_sent_at=my_alert_sent_at,
        teachers=teachers,
        recent_events=events,
    )


def get_active_trip_id(van_id: int) -> Optional[str]:
    with get_db() as conn:
        row = conn.execute(
            "SELECT id FROM trips WHERE van_id = ? AND status = 'active' ORDER BY started_at DESC LIMIT 1",
            (van_id,),
        ).fetchone()
    return row["id"] if row else None


async def notify_election_result(van_id: int, trip_id: str, result: ElectionResult) -> None:
    if not result.changed or not result.new_broadcaster:
        return
    broadcaster_payload = {
        "device_id": result.new_broadcaster["device_id"],
        "name": result.new_broadcaster["name"],
        "role": result.new_broadcaster["role"],
        "battery_pct": result.new_broadcaster.get("battery_pct"),
        "is_charging": bool(result.new_broadcaster.get("is_charging", False)),
    }
    await ws_manager.broadcast_van(
        van_id,
        {
            "type": "beacon_changed",
            "trip_id": trip_id,
            "active_broadcaster": broadcaster_payload,
            "message": result.message,
            "timestamp": now_ts(),
        },
    )
    if result.old_broadcaster and result.old_broadcaster["device_id"] != result.new_broadcaster["device_id"]:
        await ws_manager.send_to_device(
            result.old_broadcaster["device_id"],
            {
                "type": "beacon_assignment",
                "trip_id": trip_id,
                "should_stream_gps": False,
                "message": "Another phone is now sharing the van location.",
            },
        )
    await ws_manager.send_to_device(
        result.new_broadcaster["device_id"],
        {
            "type": "beacon_assignment",
            "trip_id": trip_id,
            "should_stream_gps": True,
            "message": result.message or "You are now sharing the live van location.",
        },
    )
    if result.new_broadcaster["role"] == "teacher":
        with get_db() as conn:
            row = conn.execute(
                "SELECT fcm_token FROM devices WHERE id = ?",
                (result.new_broadcaster["device_id"],),
            ).fetchone()
        if row and row["fcm_token"]:
            await send_push_notification(
                row["fcm_token"],
                "Backup GPS Beacon Active",
                result.message or "Please open the app — your phone is now sharing the van location.",
                data={"trip_id": trip_id, "type": "beacon_assignment"},
                channel_id="van_eta_alerts",
            )


async def evaluate_etas_and_alerts(
    trip_id: str,
    van_id: int,
    van_lat: float,
    van_lng: float,
    smoothed_speed_mps: Optional[float],
    force: bool = False,
) -> int:
    """Recalculate ETAs for waiting teachers and send one-time arrival alerts."""
    now = now_ts()
    with get_db() as conn:
        trip = conn.execute(
            "SELECT status, last_eta_recalc_at FROM trips WHERE id = ?",
            (trip_id,),
        ).fetchone()
        if trip is None or trip["status"] != "active":
            return 0
        if (
            not force
            and trip["last_eta_recalc_at"] is not None
            and (now - trip["last_eta_recalc_at"]) < settings.eta_recalc_min_interval_seconds
        ):
            return 0
        conn.execute(
            "UPDATE trips SET last_eta_recalc_at = ? WHERE id = ?",
            (now, trip_id),
        )
        candidates = conn.execute(
            """
            SELECT d.id AS device_id,
                   d.name,
                   d.fcm_token,
                   d.stop_lat,
                   d.stop_lng,
                   d.stop_label,
                   d.alert_minutes,
                   tp.status AS participant_status,
                   ta.sent_at AS alert_sent_at
            FROM devices d
            LEFT JOIN trip_participants tp
              ON tp.trip_id = ? AND tp.device_id = d.id
            LEFT JOIN trip_alerts ta
              ON ta.trip_id = ? AND ta.device_id = d.id
            WHERE d.van_id = ?
              AND d.role = 'teacher'
              AND d.stop_lat IS NOT NULL
              AND d.stop_lng IS NOT NULL
            """,
            (trip_id, trip_id, van_id),
        ).fetchall()

    if not candidates:
        return 0

    alerts_to_send: list[dict] = []
    eta_updates: list[dict] = []

    async with httpx.AsyncClient(timeout=settings.osrm_timeout_seconds) as client:
        for row in candidates:
            if row["participant_status"] in ("boarded", "dropped_off"):
                continue
            estimate = await estimate_eta(
                van_lat,
                van_lng,
                float(row["stop_lat"]),
                float(row["stop_lng"]),
                smoothed_speed_mps,
                client=client,
            )
            eta_updates.append(
                {
                    "device_id": row["device_id"],
                    "eta_seconds": estimate.eta_seconds,
                    "distance_m": estimate.distance_m,
                    "source": estimate.source,
                }
            )
            threshold_seconds = max(60, int(row["alert_minutes"]) * 60)
            if row["alert_sent_at"] is None and estimate.eta_seconds <= threshold_seconds:
                alerts_to_send.append(
                    {
                        "device_id": row["device_id"],
                        "name": row["name"],
                        "fcm_token": row["fcm_token"],
                        "stop_label": row["stop_label"],
                        "eta_seconds": estimate.eta_seconds,
                        "distance_m": estimate.distance_m,
                    }
                )

    newly_alerted: list[dict] = []
    with get_db() as conn:
        for upd in eta_updates:
            conn.execute(
                """
                INSERT INTO trip_etas (trip_id, device_id, eta_seconds, distance_m, source, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(trip_id, device_id) DO UPDATE SET
                    eta_seconds = excluded.eta_seconds,
                    distance_m = excluded.distance_m,
                    source = excluded.source,
                    updated_at = excluded.updated_at
                """,
                (
                    trip_id,
                    upd["device_id"],
                    upd["eta_seconds"],
                    upd["distance_m"],
                    upd["source"],
                    now,
                ),
            )

        for alert in alerts_to_send:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO trip_alerts (trip_id, device_id, eta_seconds, distance_m, sent_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    trip_id,
                    alert["device_id"],
                    alert["eta_seconds"],
                    alert["distance_m"],
                    now,
                ),
            )
            if cur.rowcount > 0:
                mins = max(1, (alert["eta_seconds"] + 59) // 60)
                label = f" ({alert['stop_label']})" if alert["stop_label"] else ""
                conn.execute(
                    """
                    INSERT INTO trip_events (trip_id, event_type, message, actor_device_id, created_at)
                    VALUES (?, 'eta_alert', ?, ?, ?)
                    """,
                    (
                        trip_id,
                        f"Sent ~{mins} min arrival alert to {alert['name']}{label}.",
                        alert["device_id"],
                        now,
                    ),
                )
                newly_alerted.append(alert)

    for upd in eta_updates:
        await ws_manager.send_to_device(
            upd["device_id"],
            {
                "type": "eta_update",
                "trip_id": trip_id,
                "eta_seconds": upd["eta_seconds"],
                "distance_m": upd["distance_m"],
                "source": upd["source"],
                "timestamp": now,
            },
        )

    with get_db() as conn:
        van_row = conn.execute("SELECT name FROM vans WHERE id = ?", (van_id,)).fetchone()
        van_label = van_row["name"] if van_row else "School van"

    for alert in newly_alerted:
        mins = max(1, (alert["eta_seconds"] + 59) // 60)
        stop_text = f" ({alert['stop_label']})" if alert["stop_label"] else ""
        title = f"{van_label} is ~{mins} min away!"
        body = f"Please head to your stop{stop_text}. Tap 'I'm on the bus' once boarded."
        await ws_manager.send_to_device(
            alert["device_id"],
            {
                "type": "eta_alert",
                "trip_id": trip_id,
                "title": title,
                "body": body,
                "eta_seconds": alert["eta_seconds"],
                "distance_m": alert["distance_m"],
                "timestamp": now,
            },
        )
        await send_push_notification(
            alert["fcm_token"],
            title,
            body,
            data={"trip_id": trip_id, "type": "eta_alert"},
            channel_id="van_eta_alerts",
        )

    return len(newly_alerted)


async def start_trip(
    driver: dict,
    direction: str,
    lat: Optional[float],
    lng: Optional[float],
    battery_pct: Optional[int],
    is_charging: bool,
) -> TripSnapshot:
    now = now_ts()
    van_id = driver["van_id"]
    driver_id = driver["id"]

    with get_db() as conn:
        # Close any stale active trip cleanly before starting a new one.
        conn.execute(
            """
            UPDATE trips
            SET status = 'ended', ended_at = ?, end_reason = 'superseded_by_new_trip'
            WHERE van_id = ? AND status = 'active'
            """,
            (now, van_id),
        )
        conn.execute(
            """
            UPDATE devices
            SET battery_pct = COALESCE(?, battery_pct),
                is_charging = ?,
                last_heartbeat_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (battery_pct, int(is_charging), now, now, driver_id),
        )

        trip_id = str(uuid.uuid4())
        has_coords = lat is not None and lng is not None
        conn.execute(
            """
            INSERT INTO trips (
                id, van_id, status, direction, started_by_device_id,
                active_broadcaster_device_id,
                last_lat, last_lng, last_location_at,
                started_at
            )
            VALUES (?, ?, 'active', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trip_id,
                van_id,
                direction,
                driver_id,
                driver_id,
                lat if has_coords else None,
                lng if has_coords else None,
                now if has_coords else None,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO trip_events (trip_id, event_type, message, actor_device_id, created_at)
            VALUES (?, 'trip_started', ?, ?, ?)
            """,
            (trip_id, f"{driver['name']} started the trip ({direction.replace('_', ' ')}).", driver_id, now),
        )

    await ws_manager.broadcast_van(
        van_id,
        {
            "type": "trip_started",
            "trip_id": trip_id,
            "direction": direction,
            "active_broadcaster": {
                "device_id": driver_id,
                "name": driver["name"],
                "role": "driver",
                "battery_pct": battery_pct,
                "is_charging": is_charging,
            },
            "last_lat": lat,
            "last_lng": lng,
            "timestamp": now,
        },
    )

    with get_db() as conn:
        van_row = conn.execute("SELECT name FROM vans WHERE id = ?", (van_id,)).fetchone()
        van_label = van_row["name"] if van_row else "School van"
        token_rows = conn.execute(
            """
            SELECT fcm_token FROM devices
            WHERE van_id = ? AND role = 'teacher' AND fcm_token IS NOT NULL AND fcm_token != ''
            """,
            (van_id,),
        ).fetchall()
    teacher_tokens = [r["fcm_token"] for r in token_rows]
    if teacher_tokens:
        await send_push_to_many(
            teacher_tokens,
            f"{van_label} trip started",
            f"Driven by {driver['name']}. Open the app for live location and ETA.",
            data={"trip_id": trip_id, "type": "trip_started"},
            channel_id="van_status_updates",
        )

    if lat is not None and lng is not None:
        await evaluate_etas_and_alerts(trip_id, van_id, lat, lng, None, force=True)

    snapshot = build_trip_snapshot(trip_id, driver_id)
    assert snapshot is not None
    return snapshot


async def end_trip(trip_id: str, actor: dict, reason: str = "driver_ended") -> Optional[TripSnapshot]:
    now = now_ts()
    with get_db() as conn:
        trip = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if trip is None or trip["van_id"] != actor["van_id"]:
            return None
        if trip["status"] == "active":
            conn.execute(
                """
                UPDATE trips
                SET status = 'ended', ended_at = ?, end_reason = ?
                WHERE id = ?
                """,
                (now, reason, trip_id),
            )
            conn.execute(
                """
                INSERT INTO trip_events (trip_id, event_type, message, actor_device_id, created_at)
                VALUES (?, 'trip_ended', ?, ?, ?)
                """,
                (trip_id, f"{actor['name']} ended the trip.", actor["id"], now),
            )
        van_id = trip["van_id"]

    await ws_manager.broadcast_van(
        van_id,
        {
            "type": "trip_ended",
            "trip_id": trip_id,
            "reason": reason,
            "timestamp": now,
        },
    )
    return build_trip_snapshot(trip_id, actor["id"])


async def record_location(
    trip_id: str,
    device: dict,
    lat: float,
    lng: float,
    speed_mps: Optional[float],
    heading: Optional[float],
    accuracy_m: Optional[float],
    battery_pct: Optional[int],
    is_charging: bool,
) -> Optional[ControlResponse]:
    now = now_ts()
    device_id = device["id"]
    reclaimed_by_driver = False
    election_result = ElectionResult(changed=False, old_broadcaster=None, new_broadcaster=None)
    accepted = False
    smoothed_speed: Optional[float] = None
    van_id = device["van_id"]

    with get_db() as conn:
        trip = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if trip is None or trip["van_id"] != van_id or trip["status"] != "active":
            return None

        # Always refresh device heartbeat & battery.
        conn.execute(
            """
            UPDATE devices
            SET battery_pct = COALESCE(?, battery_pct),
                is_charging = ?,
                last_heartbeat_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (battery_pct, int(is_charging), now, now, device_id),
        )
        conn.execute(
            """
            UPDATE trip_participants
            SET last_heartbeat_at = ?,
                battery_pct = COALESCE(?, battery_pct),
                is_charging = ?
            WHERE trip_id = ? AND device_id = ?
            """,
            (now, battery_pct, int(is_charging), trip_id, device_id),
        )

        active_id = trip["active_broadcaster_device_id"]
        is_driver = device["role"] == "driver"
        if active_id == device_id:
            accepted = True
        elif is_driver:
            # Driver recovered/came back online -> reclaim primary broadcaster cleanly.
            old_info = get_device_info(conn, active_id)
            new_info = get_device_info(conn, device_id)
            conn.execute(
                "UPDATE trips SET active_broadcaster_device_id = ? WHERE id = ?",
                (device_id, trip_id),
            )
            conn.execute(
                """
                INSERT INTO trip_events (trip_id, event_type, message, actor_device_id, created_at)
                VALUES (?, 'broadcaster_reclaimed', ?, ?, ?)
                """,
                (
                    trip_id,
                    f"Driver ({device['name']}) is back online and sharing the van location.",
                    device_id,
                    now,
                ),
            )
            accepted = True
            reclaimed_by_driver = True
            election_result = ElectionResult(
                changed=True,
                old_broadcaster=old_info,
                new_broadcaster=new_info,
                event_type="broadcaster_reclaimed",
                message=f"Driver ({device['name']}) is back online and sharing the van location.",
            )
        else:
            # Check if a boarded teacher can take over immediately because active beacon is stale.
            part = conn.execute(
                "SELECT status FROM trip_participants WHERE trip_id = ? AND device_id = ?",
                (trip_id, device_id),
            ).fetchone()
            if part and part["status"] == "boarded":
                election_result = reconcile_broadcaster(conn, trip_id, now, reason="timeout")
                if election_result.new_broadcaster and election_result.new_broadcaster["device_id"] == device_id:
                    accepted = True

        if accepted:
            smoothed_speed = smooth_speed_mps(trip["smoothed_speed_mps"], speed_mps)
            conn.execute(
                """
                UPDATE trips
                SET last_lat = ?,
                    last_lng = ?,
                    last_speed_mps = ?,
                    smoothed_speed_mps = ?,
                    last_heading = ?,
                    last_accuracy_m = ?,
                    last_location_at = ?
                WHERE id = ?
                """,
                (lat, lng, speed_mps, smoothed_speed, heading, accuracy_m, now, trip_id),
            )

        updated_trip = conn.execute(
            "SELECT active_broadcaster_device_id FROM trips WHERE id = ?",
            (trip_id,),
        ).fetchone()
        active_broadcaster = get_device_info(conn, updated_trip["active_broadcaster_device_id"])

    if election_result.changed:
        await notify_election_result(van_id, trip_id, election_result)

    alerts_sent = 0
    if accepted:
        await ws_manager.broadcast_van(
            van_id,
            {
                "type": "location_update",
                "trip_id": trip_id,
                "lat": lat,
                "lng": lng,
                "speed_mps": speed_mps,
                "heading": heading,
                "accuracy_m": accuracy_m,
                "active_broadcaster": _to_broadcaster_info(active_broadcaster).model_dump()
                if active_broadcaster
                else None,
                "timestamp": now,
            },
        )
        alerts_sent = await evaluate_etas_and_alerts(
            trip_id,
            van_id,
            lat,
            lng,
            smoothed_speed,
        )

    should_stream = bool(active_broadcaster and active_broadcaster["device_id"] == device_id)
    return ControlResponse(
        accepted_location=accepted,
        should_stream_gps=should_stream,
        active_broadcaster=_to_broadcaster_info(active_broadcaster),
        failover_triggered=election_result.changed and not reclaimed_by_driver,
        alerts_sent=alerts_sent,
        message=election_result.message if election_result.changed else None,
    )


async def record_heartbeat(
    trip_id: str,
    device: dict,
    battery_pct: Optional[int],
    is_charging: bool,
) -> Optional[ControlResponse]:
    now = now_ts()
    device_id = device["id"]
    van_id = device["van_id"]

    with get_db() as conn:
        trip = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if trip is None or trip["van_id"] != van_id or trip["status"] != "active":
            return None

        conn.execute(
            """
            UPDATE devices
            SET battery_pct = COALESCE(?, battery_pct),
                is_charging = ?,
                last_heartbeat_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (battery_pct, int(is_charging), now, now, device_id),
        )
        conn.execute(
            """
            UPDATE trip_participants
            SET last_heartbeat_at = ?,
                battery_pct = COALESCE(?, battery_pct),
                is_charging = ?
            WHERE trip_id = ? AND device_id = ?
            """,
            (now, battery_pct, int(is_charging), trip_id, device_id),
        )

        election = reconcile_broadcaster(conn, trip_id, now, reason="timeout")
        updated_trip = conn.execute(
            "SELECT active_broadcaster_device_id FROM trips WHERE id = ?",
            (trip_id,),
        ).fetchone()
        active_broadcaster = get_device_info(conn, updated_trip["active_broadcaster_device_id"])

    if election.changed:
        await notify_election_result(van_id, trip_id, election)

    should_stream = bool(active_broadcaster and active_broadcaster["device_id"] == device_id)
    return ControlResponse(
        accepted_location=True,
        should_stream_gps=should_stream,
        active_broadcaster=_to_broadcaster_info(active_broadcaster),
        failover_triggered=election.changed,
        message=election.message if election.changed else None,
    )


async def board_teacher(
    trip_id: str,
    teacher: dict,
    battery_pct: Optional[int],
    is_charging: bool,
    lat: Optional[float],
    lng: Optional[float],
) -> Optional[ControlResponse]:
    now = now_ts()
    device_id = teacher["id"]
    van_id = teacher["van_id"]

    with get_db() as conn:
        trip = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if trip is None or trip["van_id"] != van_id or trip["status"] != "active":
            return None

        conn.execute(
            """
            UPDATE devices
            SET battery_pct = COALESCE(?, battery_pct),
                is_charging = ?,
                last_heartbeat_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (battery_pct, int(is_charging), now, now, device_id),
        )
        conn.execute(
            """
            INSERT INTO trip_participants (
                trip_id, device_id, status, boarded_at, dropped_off_at,
                last_heartbeat_at, battery_pct, is_charging
            )
            VALUES (?, ?, 'boarded', ?, NULL, ?, ?, ?)
            ON CONFLICT(trip_id, device_id) DO UPDATE SET
                status = 'boarded',
                boarded_at = excluded.boarded_at,
                dropped_off_at = NULL,
                last_heartbeat_at = excluded.last_heartbeat_at,
                battery_pct = COALESCE(excluded.battery_pct, trip_participants.battery_pct),
                is_charging = excluded.is_charging
            """,
            (trip_id, device_id, now, now, battery_pct, int(is_charging)),
        )
        conn.execute(
            """
            INSERT INTO trip_events (trip_id, event_type, message, actor_device_id, created_at)
            VALUES (?, 'teacher_boarded', ?, ?, ?)
            """,
            (trip_id, f"{teacher['name']} got on the bus (backup beacon ready).", device_id, now),
        )

        # If the driver/active phone is already offline when this teacher boards, promote immediately!
        election = reconcile_broadcaster(conn, trip_id, now, reason="timeout")
        if (
            election.changed
            and election.new_broadcaster
            and election.new_broadcaster["device_id"] == device_id
            and lat is not None
            and lng is not None
        ):
            conn.execute(
                "UPDATE trips SET last_lat = ?, last_lng = ?, last_location_at = ? WHERE id = ?",
                (lat, lng, now, trip_id),
            )

        updated_trip = conn.execute(
            "SELECT active_broadcaster_device_id FROM trips WHERE id = ?",
            (trip_id,),
        ).fetchone()
        active_broadcaster = get_device_info(conn, updated_trip["active_broadcaster_device_id"])

    await ws_manager.broadcast_van(
        van_id,
        {
            "type": "participant_changed",
            "trip_id": trip_id,
            "device_id": device_id,
            "name": teacher["name"],
            "status": "boarded",
            "timestamp": now,
        },
    )
    if election.changed:
        await notify_election_result(van_id, trip_id, election)

    should_stream = bool(active_broadcaster and active_broadcaster["device_id"] == device_id)
    return ControlResponse(
        accepted_location=True,
        should_stream_gps=should_stream,
        active_broadcaster=_to_broadcaster_info(active_broadcaster),
        failover_triggered=election.changed,
        message=election.message if election.changed else "Boarded. Standby backup beacon active.",
    )


async def drop_off_teacher(trip_id: str, teacher: dict) -> Optional[ControlResponse]:
    now = now_ts()
    device_id = teacher["id"]
    van_id = teacher["van_id"]

    with get_db() as conn:
        trip = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if trip is None or trip["van_id"] != van_id or trip["status"] != "active":
            return None

        conn.execute(
            """
            INSERT INTO trip_participants (
                trip_id, device_id, status, boarded_at, dropped_off_at,
                last_heartbeat_at, battery_pct, is_charging
            )
            VALUES (?, ?, 'dropped_off', ?, ?, ?, NULL, 0)
            ON CONFLICT(trip_id, device_id) DO UPDATE SET
                status = 'dropped_off',
                dropped_off_at = excluded.dropped_off_at,
                last_heartbeat_at = excluded.last_heartbeat_at
            """,
            (trip_id, device_id, now, now, now),
        )
        conn.execute(
            """
            INSERT INTO trip_events (trip_id, event_type, message, actor_device_id, created_at)
            VALUES (?, 'teacher_dropped_off', ?, ?, ?)
            """,
            (trip_id, f"{teacher['name']} got off the bus.", device_id, now),
        )

        # If this teacher was actively broadcasting, hand off immediately to another boarded teacher or driver.
        election = reconcile_broadcaster(
            conn,
            trip_id,
            now,
            force_handoff_from_device_id=device_id,
            reason="dropped_off",
        )
        updated_trip = conn.execute(
            "SELECT active_broadcaster_device_id FROM trips WHERE id = ?",
            (trip_id,),
        ).fetchone()
        active_broadcaster = get_device_info(conn, updated_trip["active_broadcaster_device_id"])

    await ws_manager.broadcast_van(
        van_id,
        {
            "type": "participant_changed",
            "trip_id": trip_id,
            "device_id": device_id,
            "name": teacher["name"],
            "status": "dropped_off",
            "timestamp": now,
        },
    )
    if election.changed:
        await notify_election_result(van_id, trip_id, election)

    should_stream = bool(active_broadcaster and active_broadcaster["device_id"] == device_id)
    return ControlResponse(
        accepted_location=True,
        should_stream_gps=should_stream,
        active_broadcaster=_to_broadcaster_info(active_broadcaster),
        failover_triggered=election.changed,
        message="Marked as dropped off.",
    )


async def run_watchdog_tick() -> None:
    """Periodic task: trigger failovers on silent broadcasters and auto-end abandoned trips."""
    now = now_ts()
    elections: list[tuple[int, str, ElectionResult]] = []
    auto_ended: list[tuple[int, str, str]] = []

    with get_db() as conn:
        active_trips = conn.execute("SELECT * FROM trips WHERE status = 'active'").fetchall()
        for trip in active_trips:
            trip_id = trip["id"]
            van_id = trip["van_id"]

            # Safety stop if max trip duration exceeded.
            if (now - trip["started_at"]) > settings.max_trip_hours * 3600:
                conn.execute(
                    "UPDATE trips SET status = 'ended', ended_at = ?, end_reason = 'max_duration_reached' WHERE id = ?",
                    (now, trip_id),
                )
                conn.execute(
                    """
                    INSERT INTO trip_events (trip_id, event_type, message, created_at)
                    VALUES (?, 'trip_ended', 'Trip auto-ended after reaching maximum duration.', ?)
                    """,
                    (trip_id, now),
                )
                auto_ended.append((van_id, trip_id, "max_duration_reached"))
                continue

            # Check failover first.
            election = reconcile_broadcaster(conn, trip_id, now, reason="timeout")
            if election.changed:
                elections.append((van_id, trip_id, election))
                continue

            # Safety stop if completely idle (no GPS & no heartbeats for auto_end_idle_seconds).
            last_loc = trip["last_location_at"] or trip["started_at"]
            hb_row = conn.execute(
                """
                SELECT MAX(last_heartbeat_at) AS max_hb FROM (
                    SELECT last_heartbeat_at FROM trip_participants WHERE trip_id = ? AND status = 'boarded'
                    UNION ALL
                    SELECT last_heartbeat_at FROM devices WHERE id = ?
                )
                """,
                (trip_id, trip["started_by_device_id"]),
            ).fetchone()
            last_activity = max(last_loc, hb_row["max_hb"] or 0.0)
            if (now - last_activity) > settings.auto_end_idle_seconds:
                conn.execute(
                    "UPDATE trips SET status = 'ended', ended_at = ?, end_reason = 'inactivity_timeout' WHERE id = ?",
                    (now, trip_id),
                )
                conn.execute(
                    """
                    INSERT INTO trip_events (trip_id, event_type, message, created_at)
                    VALUES (?, 'trip_ended', 'Trip auto-ended due to inactivity.', ?)
                    """,
                    (trip_id, now),
                )
                auto_ended.append((van_id, trip_id, "inactivity_timeout"))

    for van_id, trip_id, election in elections:
        await notify_election_result(van_id, trip_id, election)

    for van_id, trip_id, reason in auto_ended:
        await ws_manager.broadcast_van(
            van_id,
            {
                "type": "trip_ended",
                "trip_id": trip_id,
                "reason": reason,
                "timestamp": now,
            },
        )

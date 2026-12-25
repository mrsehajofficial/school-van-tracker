"""Automatic GPS beacon failover election logic (Driver -> Boarded Teachers)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Optional

from .config import settings


@dataclass(frozen=True)
class ElectionResult:
    changed: bool
    old_broadcaster: Optional[dict]
    new_broadcaster: Optional[dict]
    event_type: Optional[str] = None
    message: Optional[str] = None


def get_device_info(conn: sqlite3.Connection, device_id: Optional[str]) -> Optional[dict]:
    if not device_id:
        return None
    row = conn.execute(
        """
        SELECT id AS device_id, name, role, battery_pct, is_charging, last_heartbeat_at
        FROM devices
        WHERE id = ?
        """,
        (device_id,),
    ).fetchone()
    if not row:
        return None
    return {
        "device_id": row["device_id"],
        "name": row["name"],
        "role": row["role"],
        "battery_pct": row["battery_pct"],
        "is_charging": bool(row["is_charging"]),
        "last_heartbeat_at": row["last_heartbeat_at"],
    }


def _record_event(
    conn: sqlite3.Connection,
    trip_id: str,
    event_type: str,
    message: str,
    actor_device_id: Optional[str],
    now: float,
) -> None:
    conn.execute(
        """
        INSERT INTO trip_events (trip_id, event_type, message, actor_device_id, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (trip_id, event_type, message, actor_device_id, now),
    )


def select_best_backup_teacher(
    conn: sqlite3.Connection,
    trip_id: str,
    now: float,
    stale_seconds: Optional[int] = None,
    exclude_device_id: Optional[str] = None,
) -> Optional[dict]:
    """Select the healthiest currently boarded teacher (charging > higher battery > earlier boarded)."""
    threshold = stale_seconds if stale_seconds is not None else settings.heartbeat_stale_seconds
    min_hb = now - threshold

    params: list = [trip_id, min_hb]
    exclude_sql = ""
    if exclude_device_id:
        exclude_sql = "AND tp.device_id != ?"
        params.append(exclude_device_id)

    row = conn.execute(
        f"""
        SELECT d.id AS device_id, d.name, d.role,
               COALESCE(tp.battery_pct, d.battery_pct) AS battery_pct,
               COALESCE(tp.is_charging, d.is_charging) AS is_charging,
               tp.last_heartbeat_at
        FROM trip_participants tp
        JOIN devices d ON d.id = tp.device_id
        WHERE tp.trip_id = ?
          AND tp.status = 'boarded'
          AND tp.last_heartbeat_at >= ?
          {exclude_sql}
        ORDER BY COALESCE(tp.is_charging, 0) DESC,
                 COALESCE(tp.battery_pct, d.battery_pct, 50) DESC,
                 tp.boarded_at ASC
        LIMIT 1
        """,
        params,
    ).fetchone()
    if not row:
        return None
    return {
        "device_id": row["device_id"],
        "name": row["name"],
        "role": row["role"],
        "battery_pct": row["battery_pct"],
        "is_charging": bool(row["is_charging"]),
        "last_heartbeat_at": row["last_heartbeat_at"],
    }


def is_current_broadcaster_stale(
    conn: sqlite3.Connection,
    trip: sqlite3.Row,
    now: float,
    failover_timeout_seconds: Optional[int] = None,
) -> bool:
    """Determine if the trip needs a new active GPS broadcaster."""
    timeout = (
        failover_timeout_seconds
        if failover_timeout_seconds is not None
        else settings.failover_timeout_seconds
    )
    active_id = trip["active_broadcaster_device_id"]
    if not active_id:
        return True

    # If a backup teacher got off the bus, immediately fail over.
    active_dev = get_device_info(conn, active_id)
    if active_dev is None:
        return True
    if active_dev["role"] == "teacher":
        part = conn.execute(
            "SELECT status FROM trip_participants WHERE trip_id = ? AND device_id = ?",
            (trip["id"], active_id),
        ).fetchone()
        if part is None or part["status"] != "boarded":
            return True

    last_signal = trip["last_location_at"] or trip["started_at"]
    return (now - last_signal) > timeout


def reconcile_broadcaster(
    conn: sqlite3.Connection,
    trip_id: str,
    now: float,
    *,
    force_handoff_from_device_id: Optional[str] = None,
    reason: str = "timeout",
) -> ElectionResult:
    """Evaluate active broadcaster health and promote a boarded teacher if needed."""
    trip = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
    if trip is None or trip["status"] != "active":
        return ElectionResult(changed=False, old_broadcaster=None, new_broadcaster=None)

    old_id = trip["active_broadcaster_device_id"]
    old_info = get_device_info(conn, old_id)

    must_switch = bool(force_handoff_from_device_id and old_id == force_handoff_from_device_id)
    if not must_switch and not is_current_broadcaster_stale(conn, trip, now):
        return ElectionResult(changed=False, old_broadcaster=old_info, new_broadcaster=old_info)

    # Try boarded backup teachers first (excluding the device that just handed off/died).
    candidate = select_best_backup_teacher(
        conn,
        trip_id,
        now,
        exclude_device_id=force_handoff_from_device_id or old_id,
    )

    # If no other teacher is available and the driver has a recent heartbeat, fall back to driver.
    if candidate is None:
        driver_id = trip["started_by_device_id"]
        if driver_id != (force_handoff_from_device_id or old_id):
            driver = get_device_info(conn, driver_id)
            if (
                driver
                and driver["last_heartbeat_at"]
                and (now - driver["last_heartbeat_at"]) <= settings.heartbeat_stale_seconds
            ):
                candidate = driver

    if candidate is None:
        return ElectionResult(changed=False, old_broadcaster=old_info, new_broadcaster=old_info)

    new_id = candidate["device_id"]
    if new_id == old_id:
        return ElectionResult(changed=False, old_broadcaster=old_info, new_broadcaster=old_info)

    conn.execute(
        """
        UPDATE trips
        SET active_broadcaster_device_id = ?,
            failover_count = failover_count + 1
        WHERE id = ?
        """,
        (new_id, trip_id),
    )

    old_label = old_info["name"] if old_info else "Previous device"
    if reason == "dropped_off":
        msg = f"{old_label} got off the bus — now tracking via {candidate['name']}'s phone."
        event_type = "failover_handoff"
    else:
        msg = f"{old_label}'s signal stopped — now tracking via {candidate['name']}'s phone."
        event_type = "failover_promoted"

    _record_event(conn, trip_id, event_type, msg, new_id, now)
    return ElectionResult(
        changed=True,
        old_broadcaster=old_info,
        new_broadcaster=candidate,
        event_type=event_type,
        message=msg,
    )

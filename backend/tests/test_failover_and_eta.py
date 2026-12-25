"""Unit tests for failover beacon election and Haversine ETA estimation."""

from __future__ import annotations

import os
import tempfile
import uuid

import pytest

# Point DB to a temporary file before importing app modules.
_TMP_DB = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_TMP_DB.close()
os.environ["DATABASE_PATH"] = _TMP_DB.name
os.environ["OSRM_ENABLED"] = "false"

from app.db import get_db, init_db  # noqa: E402
from app.eta import haversine_eta, haversine_m, smooth_speed_mps  # noqa: E402
from app.failover import reconcile_broadcaster  # noqa: E402


@pytest.fixture(autouse=True)
def reset_db():
    if os.path.exists(_TMP_DB.name):
        os.remove(_TMP_DB.name)
    init_db()
    yield


def _seed_device(conn, van_id: int, role: str, name: str, now: float, battery: int, charging: bool = False) -> str:
    dev_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO devices (
            id, van_id, role, name, token_hash,
            battery_pct, is_charging, last_heartbeat_at, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (dev_id, van_id, role, name, f"hash-{dev_id}", battery, int(charging), now, now, now),
    )
    return dev_id


def test_haversine_and_eta_fallback():
    dist = haversine_m(28.6139, 77.2090, 28.6239, 77.2090)
    assert 1050 < dist < 1150

    smoothed = smooth_speed_mps(None, 8.0)
    assert smoothed > 0

    eta = haversine_eta(28.6139, 77.2090, 28.6400, 77.2090, smoothed_speed_mps=7.0)
    assert eta.source == "haversine"
    assert eta.eta_seconds > 0
    assert eta.distance_m > 2500


def test_failover_selects_charging_or_highest_battery_teacher():
    t0 = 1_000.0
    with get_db() as conn:
        van_id = conn.execute("SELECT id FROM vans LIMIT 1").fetchone()["id"]
        driver_id = _seed_device(conn, van_id, "driver", "Driver Raj", t0, battery=5)
        low_bat_id = _seed_device(conn, van_id, "teacher", "Ms. A", t0 + 50, battery=25, charging=False)
        high_bat_id = _seed_device(conn, van_id, "teacher", "Mr. B", t0 + 50, battery=85, charging=False)
        charging_id = _seed_device(conn, van_id, "teacher", "Ms. C", t0 + 50, battery=40, charging=True)

        trip_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO trips (
                id, van_id, status, direction, started_by_device_id,
                active_broadcaster_device_id, last_location_at, started_at
            )
            VALUES (?, ?, 'active', 'morning_pickup', ?, ?, ?, ?)
            """,
            (trip_id, van_id, driver_id, driver_id, t0, t0),
        )
        for tid, bat, chg in [(low_bat_id, 25, 0), (high_bat_id, 85, 0), (charging_id, 40, 1)]:
            conn.execute(
                """
                INSERT INTO trip_participants (
                    trip_id, device_id, status, boarded_at, last_heartbeat_at, battery_pct, is_charging
                )
                VALUES (?, ?, 'boarded', ?, ?, ?, ?)
                """,
                (trip_id, tid, t0 + 10, t0 + 50, bat, chg),
            )

        # Driver silent for 60s -> charging teacher wins first.
        res1 = reconcile_broadcaster(conn, trip_id, now=t0 + 60)
        assert res1.changed is True
        assert res1.new_broadcaster is not None
        assert res1.new_broadcaster["device_id"] == charging_id

        # Charging teacher gets off -> highest battery teacher takes over immediately.
        conn.execute(
            "UPDATE trip_participants SET status = 'dropped_off' WHERE trip_id = ? AND device_id = ?",
            (trip_id, charging_id),
        )
        res2 = reconcile_broadcaster(
            conn,
            trip_id,
            now=t0 + 62,
            force_handoff_from_device_id=charging_id,
            reason="dropped_off",
        )
        assert res2.changed is True
        assert res2.new_broadcaster is not None
        assert res2.new_broadcaster["device_id"] == high_bat_id

"""SQLite database initialization and helpers (stdlib sqlite3 with WAL mode)."""

from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Iterator

from .config import settings

_lock = threading.RLock()


def now_ts() -> float:
    return time.time()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(settings.database_path, check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    """Thread-safe SQLite connection context with automatic commit/rollback."""
    with _lock:
        conn = _connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def init_db() -> None:
    """Create schema if absent and seed the default school van."""
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS vans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                driver_pin TEXT NOT NULL,
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS devices (
                id TEXT PRIMARY KEY,
                van_id INTEGER NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('driver', 'teacher')),
                name TEXT NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                device_key TEXT,
                invite_code TEXT UNIQUE,
                last_ip TEXT,
                fcm_token TEXT,
                stop_lat REAL,
                stop_lng REAL,
                stop_label TEXT,
                stop_updated_at REAL,
                alert_minutes INTEGER NOT NULL DEFAULT 10,
                battery_pct INTEGER,
                is_charging INTEGER NOT NULL DEFAULT 0,
                last_heartbeat_at REAL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                FOREIGN KEY (van_id) REFERENCES vans(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS trips (
                id TEXT PRIMARY KEY,
                van_id INTEGER NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('active', 'ended')),
                direction TEXT NOT NULL DEFAULT 'morning_pickup'
                    CHECK (direction IN ('morning_pickup', 'afternoon_dropoff')),
                started_by_device_id TEXT NOT NULL,
                active_broadcaster_device_id TEXT,
                last_lat REAL,
                last_lng REAL,
                last_speed_mps REAL,
                smoothed_speed_mps REAL,
                last_heading REAL,
                last_accuracy_m REAL,
                last_location_at REAL,
                last_eta_recalc_at REAL,
                failover_count INTEGER NOT NULL DEFAULT 0,
                started_at REAL NOT NULL,
                ended_at REAL,
                end_reason TEXT,
                FOREIGN KEY (van_id) REFERENCES vans(id) ON DELETE CASCADE,
                FOREIGN KEY (started_by_device_id) REFERENCES devices(id),
                FOREIGN KEY (active_broadcaster_device_id) REFERENCES devices(id)
            );

            CREATE INDEX IF NOT EXISTS idx_trips_van_status
                ON trips(van_id, status);

            CREATE TABLE IF NOT EXISTS trip_participants (
                trip_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('boarded', 'dropped_off')),
                boarded_at REAL NOT NULL,
                dropped_off_at REAL,
                last_heartbeat_at REAL NOT NULL,
                battery_pct INTEGER,
                is_charging INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (trip_id, device_id),
                FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE,
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS trip_alerts (
                trip_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                eta_seconds INTEGER NOT NULL,
                distance_m REAL NOT NULL,
                sent_at REAL NOT NULL,
                PRIMARY KEY (trip_id, device_id),
                FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE,
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS trip_etas (
                trip_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                eta_seconds INTEGER NOT NULL,
                distance_m REAL NOT NULL,
                source TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (trip_id, device_id),
                FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE,
                FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS trip_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trip_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                message TEXT NOT NULL,
                actor_device_id TEXT,
                created_at REAL NOT NULL,
                FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE
            );
            """
        )

        # Lightweight migrations for existing databases.
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(devices)").fetchall()
        }
        if "device_key" not in cols:
            conn.execute("ALTER TABLE devices ADD COLUMN device_key TEXT")
        if "invite_code" not in cols:
            conn.execute("ALTER TABLE devices ADD COLUMN invite_code TEXT")
        if "last_ip" not in cols:
            conn.execute("ALTER TABLE devices ADD COLUMN last_ip TEXT")
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_devices_invite_code ON devices(invite_code) WHERE invite_code IS NOT NULL"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_devices_van_device_key ON devices(van_id, device_key)"
        )

        existing = conn.execute(
            "SELECT id FROM vans WHERE code = ?",
            (settings.default_van_code,),
        ).fetchone()
        if existing is None:
            conn.execute(
                "INSERT INTO vans (code, name, driver_pin, created_at) VALUES (?, ?, ?, ?)",
                (
                    settings.default_van_code,
                    settings.default_van_name,
                    settings.default_driver_pin,
                    now_ts(),
                ),
            )

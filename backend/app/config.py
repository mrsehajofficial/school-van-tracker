"""Configuration loaded from environment variables with sensible defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv() -> None:
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


_load_dotenv()


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _get_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


def _get_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_path: str = os.getenv("DATABASE_PATH", "school_van.db")
    default_van_code: str = os.getenv("DEFAULT_VAN_CODE", "SCHOOL1").upper()
    default_van_name: str = os.getenv("DEFAULT_VAN_NAME", "School Van 1")
    default_driver_pin: str = os.getenv("DEFAULT_DRIVER_PIN", "1234")
    admin_pin: str = os.getenv("ADMIN_PIN", "admin1234")

    # Failover & heartbeat timings (seconds)
    failover_timeout_seconds: int = _get_int("FAILOVER_TIMEOUT_SECONDS", 35)
    heartbeat_stale_seconds: int = _get_int("HEARTBEAT_STALE_SECONDS", 45)
    watchdog_interval_seconds: int = _get_int("WATCHDOG_INTERVAL_SECONDS", 5)

    # Trip safety limits
    auto_end_idle_seconds: int = _get_int("AUTO_END_IDLE_SECONDS", 1800)  # 30 min
    max_trip_hours: int = _get_int("MAX_TRIP_HOURS", 8)

    # ETA & alert settings
    default_alert_minutes: int = _get_int("DEFAULT_ALERT_MINUTES", 10)
    eta_recalc_min_interval_seconds: int = _get_int("ETA_RECALC_MIN_INTERVAL_SECONDS", 12)
    osrm_enabled: bool = _get_bool("OSRM_ENABLED", True)
    osrm_base_url: str = os.getenv("OSRM_BASE_URL", "https://router.project-osrm.org").rstrip("/")
    osrm_timeout_seconds: float = _get_float("OSRM_TIMEOUT_SECONDS", 3.0)
    fallback_avg_speed_kmh: float = _get_float("FALLBACK_AVG_SPEED_KMH", 25.0)
    road_detour_factor: float = _get_float("ROAD_DETOUR_FACTOR", 1.35)

    # Firebase Cloud Messaging HTTP v1 (for background / killed-app alerts)
    firebase_project_id: str = os.getenv("FIREBASE_PROJECT_ID", "")
    fcm_service_account_path: str = os.getenv("FCM_SERVICE_ACCOUNT_PATH", "")
    fcm_service_account_json: str = os.getenv("FCM_SERVICE_ACCOUNT_JSON", "")

    # CORS origins (comma-separated, "*" for quick testing)
    cors_origins: str = os.getenv("CORS_ORIGINS", "*")


settings = Settings()

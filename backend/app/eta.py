"""ETA calculation using OSRM driving routes with Haversine + smoothed speed fallback."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Optional

import httpx

from .config import settings

logger = logging.getLogger(__name__)

EARTH_RADIUS_M = 6_371_000.0


@dataclass(frozen=True)
class EtaEstimate:
    eta_seconds: int
    distance_m: float
    source: str  # "osrm" | "haversine"


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two GPS coordinates in meters."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_M * c


def fallback_speed_mps() -> float:
    return max(2.0, settings.fallback_avg_speed_kmh / 3.6)


def smooth_speed_mps(prev_smoothed: Optional[float], measured_speed_mps: Optional[float]) -> float:
    """Compute a clamped exponential moving average of van speed."""
    base = prev_smoothed if (prev_smoothed is not None and prev_smoothed > 0) else fallback_speed_mps()
    if measured_speed_mps is None or measured_speed_mps < 1.5:
        # Stopped at a signal/stop; keep previous moving speed estimate.
        return base
    clamped = max(3.5, min(18.0, measured_speed_mps))
    return round(0.7 * base + 0.3 * clamped, 3)


def haversine_eta(
    van_lat: float,
    van_lng: float,
    stop_lat: float,
    stop_lng: float,
    smoothed_speed_mps: Optional[float],
) -> EtaEstimate:
    straight_m = haversine_m(van_lat, van_lng, stop_lat, stop_lng)
    road_m = straight_m * settings.road_detour_factor
    speed = smoothed_speed_mps if (smoothed_speed_mps and smoothed_speed_mps > 0) else fallback_speed_mps()
    eta_sec = max(0, int(round(road_m / speed)))
    return EtaEstimate(eta_seconds=eta_sec, distance_m=round(road_m, 1), source="haversine")


async def estimate_eta(
    van_lat: float,
    van_lng: float,
    stop_lat: float,
    stop_lng: float,
    smoothed_speed_mps: Optional[float],
    client: Optional[httpx.AsyncClient] = None,
) -> EtaEstimate:
    """Estimate driving ETA via OSRM, falling back cleanly to Haversine."""
    if not settings.osrm_enabled:
        return haversine_eta(van_lat, van_lng, stop_lat, stop_lng, smoothed_speed_mps)

    # Note: OSRM coordinate order is longitude,latitude
    url = (
        f"{settings.osrm_base_url}/route/v1/driving/"
        f"{van_lng:.6f},{van_lat:.6f};{stop_lng:.6f},{stop_lat:.6f}"
    )
    params = {"overview": "false"}

    try:
        if client is not None:
            resp = await client.get(url, params=params, timeout=settings.osrm_timeout_seconds)
        else:
            async with httpx.AsyncClient(timeout=settings.osrm_timeout_seconds) as tmp_client:
                resp = await tmp_client.get(url, params=params)
        if resp.status_code == 200:
            payload = resp.json()
            routes = payload.get("routes") or []
            if routes:
                duration = float(routes[0]["duration"])
                distance = float(routes[0]["distance"])
                return EtaEstimate(
                    eta_seconds=max(0, int(round(duration))),
                    distance_m=round(distance, 1),
                    source="osrm",
                )
    except Exception as exc:
        logger.debug("OSRM lookup failed, using Haversine fallback: %s", exc)

    return haversine_eta(van_lat, van_lng, stop_lat, stop_lng, smoothed_speed_mps)

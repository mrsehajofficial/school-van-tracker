"""Pydantic request and response models for the School Van Tracker API."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Role = Literal["driver", "teacher"]
TripDirection = Literal["morning_pickup", "afternoon_dropoff"]
ParticipantStatus = Literal["waiting", "boarded", "dropped_off"]


class RegisterDeviceRequest(BaseModel):
    van_code: Optional[str] = Field(default=None, max_length=32)
    name: str = Field(..., min_length=1, max_length=80)
    role: Role
    driver_pin: Optional[str] = Field(default=None, max_length=32)
    invite_code: Optional[str] = Field(default=None, max_length=32)
    device_key: Optional[str] = Field(default=None, max_length=128)
    fcm_token: Optional[str] = None
    alert_minutes: int = Field(default=10, ge=1, le=60)


class AdminCreateTeacherRequest(BaseModel):
    van_code: str = Field(default="SCHOOL1", min_length=2, max_length=32)
    name: str = Field(..., min_length=1, max_length=80)
    stop_label: Optional[str] = Field(default=None, max_length=120)
    alert_minutes: int = Field(default=10, ge=1, le=60)


class DeviceOut(BaseModel):
    id: str
    van_id: int
    van_code: str
    van_name: str
    role: Role
    name: str
    stop_lat: Optional[float] = None
    stop_lng: Optional[float] = None
    stop_label: Optional[str] = None
    stop_updated_at: Optional[float] = None
    alert_minutes: int
    fcm_token: Optional[str] = None
    last_ip: Optional[str] = None
    invite_code: Optional[str] = None


class RegisterDeviceResponse(BaseModel):
    token: str
    device: DeviceOut


class SaveStopRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lng: float = Field(..., ge=-180.0, le=180.0)
    label: Optional[str] = Field(default=None, max_length=120)
    alert_minutes: Optional[int] = Field(default=None, ge=1, le=60)


class UpdateProfileRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    alert_minutes: Optional[int] = Field(default=None, ge=1, le=60)
    fcm_token: Optional[str] = None


class AdminCreateVanRequest(BaseModel):
    plate_number: str = Field(..., min_length=2, max_length=32)
    driver_pin: Optional[str] = Field(default=None, max_length=32)


class StartTripRequest(BaseModel):
    direction: TripDirection = "morning_pickup"
    van_code: Optional[str] = Field(default=None, max_length=32)
    lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    lng: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    battery_pct: Optional[int] = Field(default=None, ge=0, le=100)
    is_charging: bool = False


class LocationUpdateRequest(BaseModel):
    lat: float = Field(..., ge=-90.0, le=90.0)
    lng: float = Field(..., ge=-180.0, le=180.0)
    speed_mps: Optional[float] = Field(default=None, ge=0.0)
    heading: Optional[float] = Field(default=None, ge=0.0, le=360.0)
    accuracy_m: Optional[float] = Field(default=None, ge=0.0)
    battery_pct: Optional[int] = Field(default=None, ge=0, le=100)
    is_charging: bool = False


class HeartbeatRequest(BaseModel):
    battery_pct: Optional[int] = Field(default=None, ge=0, le=100)
    is_charging: bool = False


class BoardRequest(BaseModel):
    battery_pct: Optional[int] = Field(default=None, ge=0, le=100)
    is_charging: bool = False
    lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    lng: Optional[float] = Field(default=None, ge=-180.0, le=180.0)


class BroadcasterInfo(BaseModel):
    device_id: str
    name: str
    role: Role
    battery_pct: Optional[int] = None
    is_charging: bool = False


class TeacherStopStatus(BaseModel):
    device_id: str
    name: str
    stop_lat: Optional[float] = None
    stop_lng: Optional[float] = None
    stop_label: Optional[str] = None
    alert_minutes: int
    participant_status: ParticipantStatus
    eta_seconds: Optional[int] = None
    distance_m: Optional[float] = None
    eta_source: Optional[str] = None
    alert_sent_at: Optional[float] = None
    battery_pct: Optional[int] = None
    is_charging: bool = False


class TripEventOut(BaseModel):
    id: int
    event_type: str
    message: str
    created_at: float


class TripSnapshot(BaseModel):
    id: str
    van_code: str
    van_name: str
    status: str
    direction: TripDirection
    started_at: float
    ended_at: Optional[float] = None
    end_reason: Optional[str] = None
    failover_count: int
    active_broadcaster: Optional[BroadcasterInfo] = None
    last_lat: Optional[float] = None
    last_lng: Optional[float] = None
    last_speed_mps: Optional[float] = None
    last_heading: Optional[float] = None
    last_accuracy_m: Optional[float] = None
    last_location_at: Optional[float] = None
    boarded_count: int = 0
    waiting_count: int = 0
    should_stream_gps: bool = False
    my_status: ParticipantStatus = "waiting"
    my_eta_seconds: Optional[int] = None
    my_distance_m: Optional[float] = None
    my_alert_sent_at: Optional[float] = None
    teachers: list[TeacherStopStatus] = Field(default_factory=list)
    recent_events: list[TripEventOut] = Field(default_factory=list)


class ActiveTripResponse(BaseModel):
    trip: Optional[TripSnapshot] = None
    server_time: float


class ControlResponse(BaseModel):
    ok: bool = True
    accepted_location: bool = True
    should_stream_gps: bool
    active_broadcaster: Optional[BroadcasterInfo] = None
    failover_triggered: bool = False
    alerts_sent: int = 0
    message: Optional[str] = None

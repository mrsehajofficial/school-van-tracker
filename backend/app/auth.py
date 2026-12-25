"""Bearer token authentication and token hashing helpers."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import Optional

from fastapi import Depends, Header, HTTPException, status

from .db import get_db


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_pin(provided: Optional[str], expected: str) -> bool:
    if not provided:
        return False
    return hmac.compare_digest(provided.strip(), expected.strip())


def get_device_by_token(token: str) -> Optional[dict]:
    token_hash = hash_token(token)
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT d.*, v.code AS van_code, v.name AS van_name
            FROM devices d
            JOIN vans v ON v.id = d.van_id
            WHERE d.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
    return dict(row) if row else None


def get_current_device(authorization: Optional[str] = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization Bearer token",
        )
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Empty bearer token",
        )
    device = get_device_by_token(token)
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired device token",
        )
    return device


def require_driver(device: dict = Depends(get_current_device)) -> dict:
    if device["role"] != "driver":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the driver can perform this action",
        )
    return device

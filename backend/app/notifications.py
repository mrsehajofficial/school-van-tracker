"""Firebase Cloud Messaging (HTTP v1) push notifications for background/killed-app alerts."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Optional

import httpx

from .config import settings

logger = logging.getLogger(__name__)

_FCM_SCOPE = ["https://www.googleapis.com/auth/firebase.messaging"]
_cached_credentials = None
_cached_project_id: Optional[str] = None
_cred_init_attempted = False


def _load_service_account_info() -> Optional[dict]:
    if settings.fcm_service_account_json.strip():
        try:
            return json.loads(settings.fcm_service_account_json)
        except json.JSONDecodeError as exc:
            logger.error("Invalid FCM_SERVICE_ACCOUNT_JSON: %s", exc)
            return None

    if settings.fcm_service_account_path.strip():
        try:
            with open(settings.fcm_service_account_path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except OSError as exc:
            logger.error("Failed to read FCM_SERVICE_ACCOUNT_PATH: %s", exc)
            return None
        except json.JSONDecodeError as exc:
            logger.error("Invalid JSON in FCM_SERVICE_ACCOUNT_PATH: %s", exc)
            return None

    return None


def _get_credentials_and_project() -> tuple[Optional[object], Optional[str]]:
    global _cached_credentials, _cached_project_id, _cred_init_attempted
    if _cred_init_attempted:
        return _cached_credentials, _cached_project_id

    _cred_init_attempted = True
    info = _load_service_account_info()
    if info is None:
        return None, None

    try:
        from google.oauth2 import service_account
    except ImportError:
        logger.warning("google-auth is not installed; background FCM push is disabled.")
        return None, None

    project_id = settings.firebase_project_id.strip() or info.get("project_id")
    if not project_id:
        logger.error("FIREBASE_PROJECT_ID missing and not found in service account JSON.")
        return None, None

    try:
        creds = service_account.Credentials.from_service_account_info(info, scopes=_FCM_SCOPE)
    except Exception as exc:
        logger.error("Failed to initialize Firebase credentials: %s", exc)
        return None, None

    _cached_credentials = creds
    _cached_project_id = project_id
    return _cached_credentials, _cached_project_id


def _refresh_access_token_sync(creds) -> str:
    from google.auth.transport.requests import Request

    if not creds.valid:
        creds.refresh(Request())
    return creds.token


async def _get_access_token() -> tuple[Optional[str], Optional[str]]:
    creds, project_id = _get_credentials_and_project()
    if creds is None or not project_id:
        return None, None
    try:
        token = await asyncio.to_thread(_refresh_access_token_sync, creds)
        return token, project_id
    except Exception as exc:
        logger.warning("Failed to refresh FCM OAuth token: %s", exc)
        return None, None


def _stringify_data(data: Optional[dict]) -> dict[str, str]:
    if not data:
        return {}
    return {str(k): str(v) for k, v in data.items() if v is not None}


async def send_push_notification(
    fcm_token: Optional[str],
    title: str,
    body: str,
    data: Optional[dict] = None,
    *,
    channel_id: str = "van_eta_alerts",
    client: Optional[httpx.AsyncClient] = None,
) -> bool:
    """Send a high-priority Android notification via FCM HTTP v1.

    Works when the app is in the background, locked, or completely killed.
    Returns False cleanly if Firebase credentials are not configured.
    """
    if not fcm_token:
        return False

    access_token, project_id = await _get_access_token()
    if not access_token or not project_id:
        return False

    url = f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
    payload = {
        "message": {
            "token": fcm_token,
            "notification": {"title": title, "body": body},
            "data": _stringify_data(data),
            "android": {
                "priority": "HIGH",
                "notification": {
                    "channel_id": channel_id,
                    "sound": "default",
                },
            },
        }
    }
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json; charset=UTF-8",
    }

    try:
        if client is not None:
            resp = await client.post(url, json=payload, headers=headers, timeout=6.0)
        else:
            async with httpx.AsyncClient(timeout=6.0) as tmp_client:
                resp = await tmp_client.post(url, json=payload, headers=headers)
        if resp.status_code == 200:
            return True
        logger.warning("FCM HTTP v1 returned %s: %s", resp.status_code, resp.text[:300])
        return False
    except Exception as exc:
        logger.warning("Push notification send failed: %s", exc)
        return False


async def send_push_to_many(
    tokens: list[str],
    title: str,
    body: str,
    data: Optional[dict] = None,
    *,
    channel_id: str = "van_status_updates",
) -> int:
    """Send the same FCM HTTP v1 notification to multiple device tokens."""
    unique_tokens = [t for t in dict.fromkeys(tokens) if t]
    if not unique_tokens:
        return 0

    access_token, project_id = await _get_access_token()
    if not access_token or not project_id:
        return 0

    sent = 0
    async with httpx.AsyncClient(timeout=6.0) as client:
        for token in unique_tokens:
            ok = await send_push_notification(
                token,
                title,
                body,
                data=data,
                channel_id=channel_id,
                client=client,
            )
            if ok:
                sent += 1
    return sent

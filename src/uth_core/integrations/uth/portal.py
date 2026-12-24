import base64
import json
from datetime import UTC, datetime
from uuid import UUID, uuid5

import httpx

from uth_core.modules.sessions import Credentials, Provider, Session, SessionError

ORIGIN = "https://portal-publicapp.ut.edu.vn"
USER_AGENT = "okhttp/4.12.0"
DEVICE_NAMESPACE = UUID("63df41e2-3003-4f4b-b464-43046afb672e")


def token_expiry(token: str) -> datetime:
    """Read exp only to bound cache lifetime. It does not authenticate a caller."""
    try:
        parts = token.split(".")
        if len(parts) != 3 or not all(parts):
            raise ValueError
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
        exp = payload.get("exp") if isinstance(payload, dict) else None
        if not isinstance(exp, (int, float)) or isinstance(exp, bool):
            raise ValueError
        expiry = datetime.fromtimestamp(exp, UTC)
        if expiry <= datetime.now(UTC):
            raise ValueError
        return expiry
    except (ValueError, TypeError, OverflowError, OSError):
        raise SessionError("INVALID_PORTAL_TOKEN") from None


async def login(
    http: httpx.AsyncClient, user_id: int, credentials: Credentials, verification: str | None = None
) -> Session:
    # Match the legacy Portal request independently of the host or Docker image.
    response = await http.post(
        "/api/v1/user/login",
        params={"g-recaptcha-response": verification} if verification else None,
        json={
            "username": credentials.username,
            "password": credentials.password,
            "deviceId": str(
                uuid5(
                    DEVICE_NAMESPACE,
                    f"{credentials.external_id or user_id}:{credentials.username.casefold()}",
                )
            ),
            "deviceModel": "2412DPC0AG",
            "deviceName": "onyx",
            "deviceVersion": "15",
            "platform": "Android",
            "versionApp": "2.0.26",
            "lang": "vi",
            "lat": 0.0,
            "long": 0.0,
            "fcmToken": "",
        },
        headers={"Accept": "application/json"},
    )
    if "json" not in response.headers.get("content-type", "").lower():
        raise SessionError("INVALID_PORTAL_RESPONSE")
    try:
        data = response.json()
    except ValueError:
        raise SessionError("INVALID_PORTAL_RESPONSE") from None
    if not isinstance(data, dict):
        raise SessionError("INVALID_PORTAL_RESPONSE")
    if data.get("status") == 429:
        from_response = response.headers.get("Retry-After")
        raise Throttled(from_response)
    if response.status_code == 401 or any(
        s in str(data.get("message", "")).casefold()
        for s in ("sai thông tin đăng nhập", "sai mật khẩu", "invalid credentials")
    ):
        raise SessionError("INVALID_CREDENTIALS")
    if (
        response.status_code != 200
        or data.get("success") is not True
        or data.get("status") not in (None, 200)
    ):
        raise SessionError("INVALID_PORTAL_RESPONSE")
    token = data.get("token")
    if not token:
        raise SessionError("OTP_REQUIRED")
    if not isinstance(token, str):
        raise SessionError("INVALID_PORTAL_TOKEN")
    return Session(Provider.PORTAL, token, token_expiry(token))


class Throttled(Exception):
    """Portal may signal throttling inside a successful HTTP response."""

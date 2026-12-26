from fastapi import Request
from fastapi.responses import JSONResponse

from uth_core.api.protocol import problem
from uth_core.modules.sessions import RateLimited, SessionError


def session_problem(request: Request, exc: SessionError) -> JSONResponse:
    if isinstance(exc, RateLimited):
        return problem(request, 429, {"Retry-After": str(exc.retry_after)}, code="UTH_RATE_LIMITED")
    status = {
        "ACCOUNT_CHANGED": 409,
        "ACCOUNT_NOT_LINKED": 409,
        "SESSION_REJECTED": 409,
        "SESSION_REVOKED": 409,
        "UTH_BUSY": 503,
        "INVALID_SCHEDULE_DATE": 502,
        "UTH_INVALID_JSON": 502,
        "UTH_INVALID_DATA": 502,
        "CALENDAR_LINKED": 409,
        "INVALID_CREDENTIALS": 422,
        "OTP_REQUIRED": 422,
        "VERIFICATION_REQUIRED": 422,
        "UTH_ACCESS_DENIED": 502,
        "INVALID_PORTAL_TOKEN": 502,
        "INVALID_PORTAL_RESPONSE": 502,
        "UTH_TIMEOUT": 504,
        "UTH_NOT_CONFIGURED": 503,
        "UTH_UNAVAILABLE": 503,
        "UTH_DECRYPT_FAILED": 500,
    }
    code = str(exc)
    return problem(
        request, status.get(code, 502), code=code if code in status else "UTH_HTTP_ERROR"
    )

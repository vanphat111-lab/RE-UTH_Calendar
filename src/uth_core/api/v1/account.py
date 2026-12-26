from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from uth_core.api.protocol import problem
from uth_core.api.v1.dependencies import active_user, identity
from uth_core.application.accounts import Accounts
from uth_core.modules.sessions import Credentials, RateLimited, SessionError
from uth_core.modules.users import Identity


class AccountInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, pattern=r"^\S+$", repr=False)
    password: SecretStr = Field(min_length=1)


class AccountStatus(BaseModel):
    registered: bool
    updated_at: datetime | None


class Meta(BaseModel):
    trace_id: str


class AccountResponse(BaseModel):
    data: AccountStatus
    meta: Meta


router = APIRouter(prefix="/v1", tags=["account"])
UserId = Annotated[int, Depends(active_user)]


def _response(request: Request, updated: datetime | None) -> AccountResponse:
    return AccountResponse(
        data=AccountStatus(registered=updated is not None, updated_at=updated),
        meta=Meta(trace_id=request.state.trace_id),
    )


def _error(request: Request, exc: SessionError) -> JSONResponse:
    if isinstance(exc, RateLimited):
        return problem(request, 429, {"Retry-After": str(exc.retry_after)}, code="UTH_RATE_LIMITED")
    status = {
        "ACCOUNT_CHANGED": 409,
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


@router.get("/account", operation_id="get_account", response_model=AccountResponse)
async def get_account(request: Request, user_id: UserId) -> AccountResponse | JSONResponse:
    accounts: Accounts = request.app.state.accounts
    try:
        return _response(request, await accounts.status(user_id))
    except SessionError as exc:
        return _error(request, exc)


@router.put("/account", operation_id="put_account", response_model=AccountResponse)
async def put_account(
    request: Request,
    user_id: UserId,
    who: Annotated[Identity, Depends(identity)],
    body: AccountInput,
) -> AccountResponse | JSONResponse:
    """Verify credentials before saving. A different MSSV replaces local account data."""
    accounts: Accounts = request.app.state.accounts
    credentials = Credentials(body.username, body.password.get_secret_value(), who.external_id)
    try:
        return _response(request, await accounts.link(user_id, credentials))
    except SessionError as exc:
        return _error(request, exc)

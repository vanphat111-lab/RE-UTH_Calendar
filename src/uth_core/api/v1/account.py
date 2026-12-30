from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, SecretStr

from uth_core.api.v1.dependencies import active_user, identity
from uth_core.api.v1.errors import session_problem
from uth_core.application.accounts import Accounts
from uth_core.modules.sessions import Credentials, SessionError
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


@router.get("/account", operation_id="get_account", response_model=AccountResponse)
async def get_account(request: Request, user_id: UserId) -> AccountResponse | JSONResponse:
    accounts: Accounts = request.app.state.accounts
    try:
        return _response(request, await accounts.status(user_id))
    except SessionError as exc:
        return session_problem(request, exc)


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
        return session_problem(request, exc)


@router.delete("/account", operation_id="delete_account", status_code=204)
async def delete_account(
    request: Request,
    user: Annotated[Identity, Depends(identity)],
    revision: Annotated[AwareDatetime, Header(alias="X-Account-Revision")],
) -> Response:
    if not await request.app.state.retention.delete_account(user, revision):
        raise HTTPException(409)
    return Response(status_code=204)

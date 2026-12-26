from datetime import date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool

from uth_core.api.protocol import success
from uth_core.api.v1.dependencies import active_user
from uth_core.api.v1.errors import session_problem
from uth_core.application.deadlines import Deadlines
from uth_core.modules.deadlines import SCHOOL_TZ, Results, Source
from uth_core.modules.sessions import SessionError


class Completion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    completed: StrictBool


class DeadlineResponse[T](BaseModel):
    data: T
    meta: dict[str, str]


router = APIRouter(prefix="/v1/deadlines", tags=["deadlines"])
UserId = Annotated[int, Depends(active_user)]


@router.get("", operation_id="get_deadlines", response_model=DeadlineResponse[Results])
async def read(
    request: Request,
    user_id: UserId,
    start_date: Annotated[
        str | None,
        Query(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", json_schema_extra={"format": "date"}),
    ] = None,
    days: Annotated[int, Query(ge=1, le=366)] = 7,
) -> dict | JSONResponse:
    try:
        start = (
            datetime.combine(date.fromisoformat(start_date), time.min, SCHOOL_TZ)
            if start_date
            else datetime.now(SCHOOL_TZ)
        )
        _ = start + timedelta(days=days)
    except (ValueError, OverflowError):
        raise HTTPException(422) from None
    service: Deadlines = request.app.state.deadlines
    try:
        return success(request, await service.read(user_id, start, days))
    except SessionError as exc:
        return session_problem(request, exc)


@router.patch(
    "/{source}/{id}",
    operation_id="patch_deadlines_source_id",
    response_model=DeadlineResponse[Completion],
)
async def mark(
    request: Request,
    user_id: UserId,
    source: Source,
    id: Annotated[str, Path(min_length=1, max_length=256, pattern=r"^[^\s\x00/]+$")],
    body: Completion,
) -> dict | JSONResponse:
    service: Deadlines = request.app.state.deadlines
    try:
        await service.mark(user_id, (source, id), body.completed)
        return success(request, body)
    except SessionError as exc:
        return session_problem(request, exc)

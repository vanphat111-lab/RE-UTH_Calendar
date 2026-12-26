from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from uth_core.api.protocol import success
from uth_core.api.v1.dependencies import active_user
from uth_core.api.v1.errors import session_problem
from uth_core.application.schedules import Schedules
from uth_core.modules.schedule import Day, Week
from uth_core.modules.sessions import SessionError


class ScheduleResponse[T](BaseModel):
    data: T
    meta: dict[str, str]


router = APIRouter(prefix="/v1/schedules", tags=["schedules"])
UserId = Annotated[int, Depends(active_user)]
Target = Annotated[
    str, Query(alias="date", json_schema_extra={"format": "date"}, pattern=r"^\d{4}-\d{2}-\d{2}$")
]


async def _read(request: Request, user_id: int, target: str, weekly: bool) -> dict | JSONResponse:
    try:
        selected = date.fromisoformat(target)
        if weekly and selected.toordinal() - selected.weekday() + 6 > date.max.toordinal():
            raise ValueError
    except ValueError:
        raise HTTPException(422) from None
    schedules: Schedules = request.app.state.schedules
    try:
        return success(request, await schedules.read(user_id, selected, weekly=weekly))
    except SessionError as exc:
        return session_problem(request, exc)


@router.get("/day", operation_id="get_schedules_day", response_model=ScheduleResponse[Day])
async def day(request: Request, user_id: UserId, target: Target) -> dict | JSONResponse:
    return await _read(request, user_id, target, False)


@router.get("/week", operation_id="get_schedules_week", response_model=ScheduleResponse[Week])
async def week(request: Request, user_id: UserId, target: Target) -> dict | JSONResponse:
    return await _read(request, user_id, target, True)

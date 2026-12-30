from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StringConstraints

from uth_core.api.protocol import success
from uth_core.api.v1.dependencies import active_user, admin, identity
from uth_core.modules.admin import BROADCAST, DEADLINES, PORTAL, WEATHER
from uth_core.modules.users import Identity

router = APIRouter(prefix="/v1")
Admin = Annotated[Identity, Depends(admin)]
Message = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r"^[^\x00]+$")
]


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: Message


class Broadcast(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: Message


@router.post(
    "/feedback",
    operation_id="post_feedback",
    tags=["feedback"],
    status_code=202,
    dependencies=[Depends(active_user)],
)
async def feedback(
    request: Request, user: Annotated[Identity, Depends(identity)], body: Feedback
) -> dict:
    if not await request.app.state.admin.feedback(user, body.message, request.state.trace_id):
        raise HTTPException(503)
    return success(request, dict(status="ACCEPTED"))


@router.get("/admin/stats", operation_id="get_admin_stats", tags=["admin"])
async def stats(request: Request, user: Admin) -> dict:
    return success(request, await request.app.state.admin.stats(user.client_id))


async def submit(request: Request, user: Identity, kind: str, content: str | None = None) -> dict:
    state = request.app.state
    if kind in (PORTAL, DEADLINES) and state.uth_calendar is None:
        raise HTTPException(503)
    if kind == WEATHER and not state.settings.weather_api_key:
        raise HTTPException(503)
    ident = await state.admin.submit(user, kind, request.state.trace_id, content)
    state.jobs.wake.set()
    return success(request, dict(status="ACCEPTED", job_id=str(ident)))


@router.post(
    "/admin/broadcasts", operation_id="post_admin_broadcasts", tags=["admin"], status_code=202
)
async def broadcast(request: Request, user: Admin, body: Broadcast) -> dict:
    return await submit(request, user, BROADCAST, body.content)


@router.post(
    "/admin/scans/portal", operation_id="post_admin_scans_portal", tags=["admin"], status_code=202
)
async def portal(request: Request, user: Admin) -> dict:
    return await submit(request, user, PORTAL)


@router.post(
    "/admin/scans/deadlines",
    operation_id="post_admin_scans_deadlines",
    tags=["admin"],
    status_code=202,
)
async def deadlines(request: Request, user: Admin) -> dict:
    return await submit(request, user, DEADLINES)


@router.post(
    "/admin/weather/refresh",
    operation_id="post_admin_weather_refresh",
    tags=["admin"],
    status_code=202,
)
async def weather(request: Request, user: Admin) -> dict:
    return await submit(request, user, WEATHER)

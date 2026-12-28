from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict

from uth_core.api.protocol import success
from uth_core.api.v1.dependencies import admin, identity
from uth_core.modules.retention import CLEANUP, MAINTENANCE, REQUEST_ALL, Action
from uth_core.modules.users import Identity

router = APIRouter(prefix="/v1")
User = Annotated[Identity, Depends(identity)]
Admin = Annotated[Identity, Depends(admin)]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID


async def decide(request: Request, user: Identity, body: Decision, action: Action) -> Response:
    if not await request.app.state.retention.respond(user, body.request_id, action):
        raise HTTPException(409)
    return Response(status_code=204)


@router.post(
    "/retention/confirm", tags=["retention"], operation_id="post_retention_confirm", status_code=204
)
async def confirm(request: Request, user: User, body: Decision) -> Response:
    return await decide(request, user, body, "confirm")


@router.post(
    "/retention/delete", tags=["retention"], operation_id="post_retention_delete", status_code=204
)
async def delete(request: Request, user: User, body: Decision) -> Response:
    return await decide(request, user, body, "delete")


@router.get("/admin/retention/stats", tags=["admin"], operation_id="get_admin_retention_stats")
async def stats(request: Request, user: Admin) -> dict:
    return success(request, await request.app.state.retention.stats(user.client_id))


async def submit(request: Request, user: Identity, kind: str) -> dict:
    job_id = await request.app.state.retention.submit(user, kind, request.state.trace_id)
    request.app.state.jobs.wake.set()
    return success(request, dict(status="ACCEPTED", job_id=str(job_id)))


@router.post(
    "/admin/retention/request-all",
    tags=["admin"],
    operation_id="post_admin_retention_request-all",
    status_code=202,
)
async def request_all(request: Request, user: Admin) -> dict:
    return await submit(request, user, REQUEST_ALL)


@router.post(
    "/admin/retention/cleanup",
    tags=["admin"],
    operation_id="post_admin_retention_cleanup",
    status_code=202,
)
async def cleanup(request: Request, user: Admin) -> dict:
    return await submit(request, user, CLEANUP)


@router.post(
    "/admin/retention/maintenance",
    tags=["admin"],
    operation_id="post_admin_retention_maintenance",
    status_code=202,
)
async def maintenance(request: Request, user: Admin) -> dict:
    return await submit(request, user, MAINTENANCE)

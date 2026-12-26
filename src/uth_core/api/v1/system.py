from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from uth_core.api.v1.dependencies import identity
from uth_core.application.status import Status, SystemStatus


class StatusResponse(BaseModel):
    data: SystemStatus
    meta: dict[str, str]


router = APIRouter(prefix="/v1/system", tags=["system"])


@router.get("/status", operation_id="get_system_status", dependencies=[Depends(identity)])
async def system_status(request: Request) -> StatusResponse:
    service: Status = request.app.state.status
    return StatusResponse(data=await service.read(), meta={"trace_id": request.state.trace_id})

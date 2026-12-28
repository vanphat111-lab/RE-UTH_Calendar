from collections.abc import AsyncIterator
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from uth_core.api.v1.dependencies import client_id
from uth_core.application.delivery import Deliveries

router = APIRouter(prefix="/v1")
Client = Annotated[str, Depends(client_id)]


class Delivered(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt_id: UUID
    status: Literal["DELIVERED"]
    delivered_at: AwareDatetime | None = None

    @field_validator("delivered_at", mode="before")
    @classmethod
    def timestamp(cls, value):
        if not isinstance(value, str) or "T" not in value:
            raise ValueError("Expected a timestamp with timezone")
        return value


class FailureDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    retry_after: int = Field(default=0, strict=True, ge=0, le=2147483647)


class Failed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt_id: UUID
    status: Literal["RETRYABLE_FAILURE", "PERMANENT_FAILURE"]
    error: FailureDetail


async def reserve_stream(request: Request, client: Client) -> AsyncIterator[str]:
    accepts = request.headers.getlist("accept")
    if accepts and not any(
        entry.split(";", 1)[0].strip().lower() in ("text/event-stream", "text/*", "*/*")
        for header in accepts
        for entry in header.split(",")
    ):
        raise HTTPException(406)
    service: Deliveries = request.app.state.deliveries
    if not service.connect(client):
        raise HTTPException(409)
    try:
        yield client
    finally:
        service.disconnect(client)


@router.get(
    "/events/stream",
    tags=["sse"],
    operation_id="get_events_stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def stream(
    request: Request,
    client: Annotated[str, Depends(reserve_stream)],
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    # Last-Event-ID describes receipt of a frame, never successful delivery.
    service: Deliveries = request.app.state.deliveries
    return StreamingResponse(
        service.stream(client),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.put(
    "/deliveries/{id}/result",
    tags=["ack"],
    operation_id="put_deliveries_id_result",
    status_code=204,
    response_class=Response,
)
async def acknowledge(
    request: Request,
    client: Client,
    id: UUID,
    body: Annotated[Delivered | Failed, Field(discriminator="status")],
) -> Response:
    service: Deliveries = request.app.state.deliveries
    outcome = await service.acknowledge(
        client, id, body.model_dump(mode="json", exclude_defaults=True)
    )
    if outcome == "missing":
        raise HTTPException(404)
    if outcome == "conflict":
        raise HTTPException(409)
    return Response(status_code=204)

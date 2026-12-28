from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictBool, model_validator

from uth_core.api.protocol import problem, success
from uth_core.api.v1.dependencies import active_user
from uth_core.application.calendar import Calendar, sources
from uth_core.integrations.caldera import CalendarError

router = APIRouter(prefix="/v1/calendar", tags=["calendar"])
User = Annotated[int, Depends(active_user)]


def calendar(request: Request) -> Calendar:
    return request.app.state.calendar


Service = Annotated[Calendar, Depends(calendar)]


async def error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, CalendarError)
    headers = {"Retry-After": str(exc.retry)} if exc.retry else None
    return problem(request, exc.status, headers, code=str(exc))


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Sources(Input):
    model_config = ConfigDict(json_schema_extra={"minProperties": 1})
    portal: StrictBool = Field(default_factory=bool)
    deadline: StrictBool = Field(default_factory=bool)

    @model_validator(mode="after")
    def nonempty(self):
        if not self.model_fields_set:
            raise ValueError("Choose at least one source")
        return self


class Destination(Input):
    calendar_id: str = Field(min_length=1, max_length=2048)


class Apple(Input):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)
    app_specific_password: SecretStr = Field(min_length=1, max_length=512)


@router.get("", operation_id="get_calendar")
async def status(request: Request, uid: User, service: Service):
    row = await service.subscription(uid)
    pending = bool(row and row["delete_pending"])
    connected = bool(
        row and not pending and await service.client.listing(row["external_id"], "accounts")
    )
    return success(
        request,
        dict(
            sources=sources(row),
            connected=connected,
            delete_pending=pending,
            last_synced_at=row["last_synced_at"] if row else None,
        ),
    )


@router.patch("/sources", operation_id="patch_calendar_sources")
async def configure(request: Request, uid: User, service: Service, body: Sources):
    row = await service.subscription(uid, changes=body.model_dump(exclude_unset=True))
    return success(request, dict(sources=sources(row)))


@router.post("/connect/{provider}", operation_id="post_calendar_connect_provider")
async def connect(
    request: Request,
    uid: User,
    service: Service,
    provider: Literal["google", "microsoft", "apple"],
    body: Apple | None = None,
):
    if (provider == "apple") != (body is not None):
        raise HTTPException(422)
    apple = (
        dict(email=body.email, app_specific_password=body.app_specific_password.get_secret_value())
        if body
        else None
    )
    data = await service.connect(uid, provider, apple)
    return success(request, data)


@router.get("/accounts", operation_id="get_calendar_accounts")
async def accounts(request: Request, uid: User, service: Service):
    row = await service.subscription(uid)
    items = await service.client.listing(row["external_id"], "accounts") if row else []
    return success(request, dict(accounts=items))


@router.get("/accounts/{id}/calendars", operation_id="get_calendar_accounts_id_calendars")
async def calendars(request: Request, uid: User, service: Service, id: UUID):
    return success(request, dict(calendars=await service.calendars(uid, id)))


@router.put("/destinations/{id}", operation_id="put_calendar_destinations_id", status_code=204)
async def destination(uid: User, service: Service, id: UUID, body: Destination) -> Response:
    await service.select(uid, id, body.calendar_id)
    return Response(status_code=204)


@router.post("/sync", operation_id="post_calendar_sync", status_code=202)
async def sync(request: Request, uid: User, service: Service):
    await service.subscription(uid, sync=True)
    return success(request, dict(status="ACCEPTED"))


@router.delete("", operation_id="delete_calendar", status_code=202)
async def delete(request: Request, uid: User, service: Service):
    row = await service.subscription(uid, delete=True)
    return success(request, dict(delete_pending=bool(row)))


@router.get("/cleanup", operation_id="get_calendar_cleanup")
async def cleanup(request: Request, uid: User, service: Service):
    return success(request, await service.cleanup(uid))

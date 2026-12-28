from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from uth_core.api.protocol import problem, success
from uth_core.api.v1.dependencies import active_user
from uth_core.modules.deadlines import SCHOOL_TZ
from uth_core.modules.notifications import Preferences, PreferencesStore

router = APIRouter(prefix="/v1/notifications", tags=["notifications"])
UserId = Annotated[int, Depends(active_user)]


class Changes(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"minProperties": 1})
    schedule_enabled: StrictBool = Field(default_factory=bool)
    deadline_enabled: StrictBool = Field(default_factory=bool)

    @model_validator(mode="after")
    def nonempty(self):
        if not self.model_fields_set:
            raise ValueError("Provide a notification flag")
        return self


class Mute(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", json_schema_extra={"format": "date"})


class SettingsResponse(BaseModel):
    data: Preferences
    meta: dict[str, str]


@router.get("/settings", operation_id="get_notifications_settings", response_model=SettingsResponse)
async def read(request: Request, user_id: UserId) -> dict | JSONResponse:
    store: PreferencesStore = request.app.state.preferences
    settings = await store.settings(user_id)
    if settings is None:
        return problem(request, 409, code="ACCOUNT_NOT_LINKED")
    return success(request, settings)


@router.patch(
    "/settings", operation_id="patch_notifications_settings", response_model=SettingsResponse
)
async def update(request: Request, user_id: UserId, body: Changes) -> dict | JSONResponse:
    store: PreferencesStore = request.app.state.preferences
    settings = await store.settings(user_id, **body.model_dump(exclude_unset=True))
    if settings is None:
        return problem(request, 409, code="ACCOUNT_NOT_LINKED")
    return success(request, settings)


@router.put("/schedules/mute", operation_id="put_notifications_schedules_mute", status_code=204)
async def mute(request: Request, user_id: UserId, body: Mute) -> Response:
    today = datetime.now(SCHOOL_TZ).date()
    if body.date != today.isoformat():
        raise HTTPException(422)
    store: PreferencesStore = request.app.state.preferences
    if await store.settings(user_id, mute=today) is None:
        return problem(request, 409, code="ACCOUNT_NOT_LINKED")
    return Response(status_code=204)

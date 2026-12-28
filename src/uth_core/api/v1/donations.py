from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from uth_core.api.protocol import problem, success
from uth_core.api.v1.dependencies import active_user, identity
from uth_core.application.payments import Payments
from uth_core.modules.payments import MIN_AMOUNT, Donation, PaymentError
from uth_core.modules.users import Identity

router = APIRouter(prefix="/v1", tags=["donations"])


class Amount(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: int = Field(strict=True, ge=MIN_AMOUNT)


class DonationResponse(BaseModel):
    data: Donation
    meta: dict[str, str]


@router.post("/donations", operation_id="post_donations", response_model=DonationResponse)
async def donate(
    request: Request,
    response: Response,
    body: Amount,
    uid: Annotated[int, Depends(active_user)],
    user: Annotated[Identity, Depends(identity)],
    username: Annotated[str | None, Header(alias="X-End-User-Username", max_length=128)] = None,
) -> dict | JSONResponse:
    payments: Payments | None = request.app.state.payments
    if not payments:
        return problem(request, 503, code="PAYOS_NOT_CONFIGURED", retryable=False)
    try:
        link = await payments.create(uid, user, body.amount, username, request.state.trace_id)
    except PaymentError as exc:
        return problem(request, exc.status, code=str(exc), retryable=False)
    response.headers["Cache-Control"] = "no-store"
    return success(request, link)

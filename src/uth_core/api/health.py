from fastapi import APIRouter, Request, Response

from uth_core.infrastructure.database import ready

router = APIRouter(include_in_schema=False)


@router.get("/healthz")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readiness(request: Request, response: Response) -> dict[str, str]:
    state = request.app.state
    if await ready(state.engine, state.settings.ready_timeout):
        return {"status": "ready"}
    response.status_code = 503
    return {"status": "unavailable"}

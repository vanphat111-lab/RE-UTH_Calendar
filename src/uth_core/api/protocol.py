import re
from http import HTTPStatus
from time import monotonic
from typing import Any
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send


def success(request: Request, data: Any) -> dict[str, Any]:
    return {"data": data, "meta": {"trace_id": request.state.trace_id}}


def problem(
    request: Request,
    status: int,
    headers: dict[str, str] | None = None,
    *,
    code: str | None = None,
    retryable: bool | None = None,
) -> JSONResponse:
    name = HTTPStatus(status).name
    error_code = code or {422: "VALIDATION_ERROR", 429: "RATE_LIMITED"}.get(status, name)
    return JSONResponse(
        {
            "type": "urn:uth:error:" + (code or name).lower().replace("_", "-"),
            "title": HTTPStatus(status).phrase,
            "status": status,
            "code": error_code,
            "detail": HTTPStatus(status).description,
            "retryable": retryable
            if retryable is not None
            else status in (429, 502, 503, 504)
            and error_code not in {"UTH_ACCESS_DENIED", "UTH_NOT_CONFIGURED"},
            "trace_id": request.state.trace_id,
        },
        status_code=status,
        headers=headers,
        media_type="application/problem+json",
    )


class TraceMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        match = re.fullmatch(
            r"00-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}", request.headers.get("traceparent", "")
        )
        trace = match[1] if match and int(match[1], 16) and int(match[2], 16) else uuid4().hex
        request.state.trace_id = trace
        start = monotonic()
        status = 0

        async def emit(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", []).append((b"x-trace-id", trace.encode()))
            await send(message)

        with structlog.contextvars.bound_contextvars(trace_id=trace):
            log = structlog.get_logger()
            try:
                await self.app(scope, receive, emit)
            except Exception as exc:
                log.error("http.failed", error_type=type(exc).__name__)
                if status:
                    raise
                await problem(request, 500)(scope, receive, emit)
            finally:
                route = getattr(scope.get("route"), "path", None)
                quiet = status == 200 and route in ("/healthz", "/readyz")
                write = log.debug if quiet else log.info
                write(
                    "http.completed",
                    status=status,
                    method=request.method,
                    route=route,
                    duration_ms=round((monotonic() - start) * 1000),
                )


def install(app: FastAPI) -> None:
    app.add_middleware(TraceMiddleware)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return problem(request, exc.status_code, dict(exc.headers or {}))

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return problem(
            request, 400 if any(e["type"] == "json_invalid" for e in exc.errors()) else 422
        )

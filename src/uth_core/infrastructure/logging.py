import logging
from typing import Any

import structlog


def safe_fields(logger: Any, method: str, fields: structlog.typing.EventDict) -> dict[str, Any]:
    # Event names must be constants. Drop raw payloads and exception strings.
    allowed = {
        "event",
        "trace_id",
        "job_id",
        "delivery_id",
        "attempt_id",
        "attempt",
        "status",
        "duration_ms",
        "error_type",
        "method",
        "route",
        "source",
        "campus",
        "provider",
        "transport",
        "retry_after",
        "operation",
        "upstream_status",
        "response_kind",
        "challenge",
    }
    return {key: value for key, value in fields.items() if key in allowed}


def configure(level: str) -> None:
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("payos").setLevel(logging.WARNING)
    structlog.configure(
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level)),
        processors=[
            structlog.contextvars.merge_contextvars,
            safe_fields,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.PrintLoggerFactory(),
    )

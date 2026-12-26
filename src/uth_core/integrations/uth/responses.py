from typing import Any

import httpx

from uth_core.modules.sessions import SessionError

type Record = dict[str, Any]
type Rows = list[Record]


class RejectedSession(SessionError):
    """An authenticated read lost its session. Login failures are separate."""


def read_json(response: httpx.Response) -> Any:
    if response.status_code != 200:
        raise SessionError("UTH_HTTP_ERROR")
    try:
        return response.json()
    except ValueError:
        raise SessionError("UTH_INVALID_JSON") from None


def rows_from(value: Any) -> Rows:
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise SessionError("UTH_INVALID_DATA")
    return value

from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from uth_core.modules.users import Identity, Users


async def client_id(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> str:
    if credentials and len(request.headers.getlist("authorization")) == 1:
        for key, token in request.app.state.settings.client_tokens.items():
            if compare_digest(token.get_secret_value().encode(), credentials.credentials.encode()):
                return key
    raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})


async def identity(
    request: Request,
    client: Annotated[str, Depends(client_id)],
    external_id: Annotated[str, Header(alias="X-End-User-Id", min_length=1)],
) -> Identity:
    if external_id.strip() != external_id or len(request.headers.getlist("x-end-user-id")) != 1:
        raise HTTPException(422)
    return Identity(client, external_id)


async def admin(request: Request, user: Annotated[Identity, Depends(identity)]) -> Identity:
    if user.external_id not in request.app.state.settings.admin_ids.get(user.client_id, ()):
        raise HTTPException(403)
    return user


async def active_user(request: Request, user: Annotated[Identity, Depends(identity)]) -> int:
    users: Users = request.app.state.users
    access = await users.consume(user)
    if access.retry_after:
        raise HTTPException(429, headers={"Retry-After": str(access.retry_after)})
    return access.user_id

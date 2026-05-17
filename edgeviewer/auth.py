from __future__ import annotations

from fastapi import Header, HTTPException, Query, WebSocket, status


def require_bearer_token(expected_token: str, authorization: str | None = Header(default=None)) -> None:
    if not authorization:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or token != expected_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid bearer token")


def token_matches_query(token: str | None, expected_token: str) -> bool:
    return bool(token) and token == expected_token


async def reject_websocket(websocket: WebSocket) -> None:
    await websocket.close(code=status.WS_1008_POLICY_VIOLATION)


def dashboard_token_query(token: str | None = Query(default=None)) -> str | None:
    return token

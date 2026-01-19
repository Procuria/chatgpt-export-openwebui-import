from __future__ import annotations

import os
from typing import Optional

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)


def require_ui_login(request: Request) -> None:
    if request.session.get("authenticated") is True:
        return
    raise HTTPException(status_code=401, detail="Not authenticated")


def check_credentials(username: str, password: str) -> bool:
    admin_user = os.getenv("ADMIN_USER", "admin")
    admin_pass = os.getenv("ADMIN_PASSWORD", "change-me")
    return username == admin_user and password == admin_pass


def require_api_token(
    request: Request,
    creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
) -> None:
    token = os.getenv("API_TOKEN", "")
    if not token:
        # If not set, lock down by default
        raise HTTPException(status_code=500, detail="API_TOKEN is not configured")

    # Accept:
    # - Authorization: Bearer <token>
    # - X-Api-Token: <token>
    header_token = request.headers.get("x-api-token")

    if creds and creds.scheme.lower() == "bearer" and creds.credentials == token:
        return
    if header_token and header_token == token:
        return

    raise HTTPException(status_code=401, detail="Invalid or missing API token")

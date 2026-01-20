from __future__ import annotations

from typing import Any, Dict, List, Optional

import httpx


def _join(base: str, path: str) -> str:
    base = (base or "").rstrip("/")
    path = "/" + (path or "").lstrip("/")
    return base + path


def import_chats(
    *,
    base_url: str,
    token: str,
    chats: List[Dict[str, Any]],
    folder_id: str = "",
    pinned: bool = False,
    meta: Optional[Dict[str, Any]] = None,
    timeout_s: float = 30.0,
) -> Dict[str, Any]:
    """Import chats into an OpenWebUI instance.

    Uses: POST /api/v1/chats/import
    Auth: Authorization: Bearer <token>
    """

    if not base_url.strip():
        raise ValueError("base_url is required")
    if not token.strip():
        raise ValueError("token is required")

    endpoint = _join(base_url, "/api/v1/chats/import")
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    payload = {
        "chats": [
            {
                # OpenWebUI's import endpoint expects the *inner* chat object
                # (with title/messages/history). Our download/export format wraps
                # it in an outer record (id/user_id/title/chat/meta/...).
                "chat": (c.get("chat") if isinstance(c, dict) and "chat" in c else c),
                "folder_id": (folder_id or "").strip() or None,
                "meta": meta or {},
                "pinned": bool(pinned),
                "created_at": int((c.get("created_at") if isinstance(c, dict) else 0) or 0),
                "updated_at": int((c.get("updated_at") if isinstance(c, dict) else 0) or 0),
            }
            for c in chats
        ]
    }

    with httpx.Client(timeout=timeout_s, follow_redirects=True) as client:
        r = client.post(endpoint, headers=headers, json=payload)

    # OpenWebUI typically returns JSON; if not, include text
    ct = (r.headers.get("content-type") or "").lower()
    body: Any
    if "application/json" in ct:
        try:
            body = r.json()
        except Exception:
            body = {"raw": r.text}
    else:
        body = {"raw": r.text}

    if r.status_code < 200 or r.status_code >= 300:
        raise httpx.HTTPStatusError(
            f"OpenWebUI import failed with status {r.status_code}",
            request=r.request,
            response=r,
        )

    return {"status": r.status_code, "body": body}


def list_folders(
    *,
    base_url: str,
    token: str,
    timeout_s: float = 15.0,
) -> List[Dict[str, Any]]:
    """List folders from an OpenWebUI instance.

    Uses: GET /api/v1/folders/
    Auth: Authorization: Bearer <token>
    Returns: list of folder objects (as provided by OpenWebUI).
    """
    if not base_url.strip():
        raise ValueError("base_url is required")
    if not token.strip():
        raise ValueError("token is required")

    endpoint = _join(base_url, "/api/v1/folders/")
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }

    with httpx.Client(timeout=timeout_s, follow_redirects=True) as client:
        r = client.get(endpoint, headers=headers)

    ct = (r.headers.get("content-type") or "").lower()
    data: Any
    if "application/json" in ct:
        try:
            data = r.json()
        except Exception:
            data = None
    else:
        data = None

    if r.status_code < 200 or r.status_code >= 300:
        raise httpx.HTTPStatusError(
            f"OpenWebUI folders request failed with status {r.status_code}",
            request=r.request,
            response=r,
        )

    # OpenWebUI versions may return either a list or an object wrapper.
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        # common wrappers we defensively support
        for key in ("folders", "items", "data"):
            val = data.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []

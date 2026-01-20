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

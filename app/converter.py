from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

try:
    from zoneinfo import ZoneInfo  # py3.9+
except Exception:
    ZoneInfo = None  # type: ignore


_THOUGHT_PREFIX_RE = re.compile(r"^\s*Thought for[^\n]*\n+", re.IGNORECASE)
_CONV_ID_RE = re.compile(r"/c/([0-9a-fA-F-]{16,})")


def _new_uuid() -> str:
    return str(uuid.uuid4())


def _safe_get(d: Dict[str, Any], path: List[str], default=None):
    cur: Any = d
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def _role_map(role: str) -> str:
    r = (role or "").strip().lower()
    if r in {"prompt", "user"}:
        return "user"
    if r in {"response", "assistant"}:
        return "assistant"
    return "user"


def _clean_assistant_text(text: str) -> str:
    cleaned = _THOUGHT_PREFIX_RE.sub("", text or "")
    return cleaned.strip()


def _extract_conversation_id(link: Optional[str]) -> Optional[str]:
    if not link or not isinstance(link, str):
        return None
    m = _CONV_ID_RE.search(link)
    if not m:
        return None
    conv = m.group(1)
    try:
        uuid.UUID(conv)
        return conv
    except Exception:
        return conv


def _parse_datetime_local(dt_str: Optional[str], tz_name: str) -> Optional[datetime]:
    if not dt_str or not isinstance(dt_str, str):
        return None

    patterns = [
        "%m/%d/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%m/%d/%Y %H:%M",
        "%d/%m/%Y %H:%M",
        "%Y-%m-%d %H:%M",
    ]

    s = dt_str.strip()
    for p in patterns:
        try:
            naive = datetime.strptime(s, p)
            if ZoneInfo is not None:
                return naive.replace(tzinfo=ZoneInfo(tz_name))
            return naive.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _to_epoch_ms(dt: Optional[datetime]) -> int:
    if not dt:
        return int(datetime.now(tz=timezone.utc).timestamp() * 1000)
    return int(dt.astimezone(timezone.utc).timestamp() * 1000)


@dataclass
class ConvertOptions:
    user_id: str
    tz_name: str = "Europe/Berlin"
    tag: str = "imported-chatgpt-exporter"
    wrapped_list: bool = True  # True -> [chat], False -> chat
    keep_empty_messages: bool = False
    # Optional: set this to a valid model id in your OpenWebUI instance if you
    # want user/assistant messages to carry model metadata.
    default_model: str = ""


def convert_export_json_to_openwebui(
    src: Dict[str, Any],
    opts: ConvertOptions,
) -> Dict[str, Any] | List[Dict[str, Any]]:
    """
    Converts a ChatGPT Exporter/Toolbox-like JSON:
      { metadata: {...}, messages: [{role: Prompt/Response, say: "..."}] }

    Into OpenWebUI import format:
      Wrapped list: [ { id, user_id, title, chat:{messages:[]}, meta, created_at, updated_at } ]
      or single object (wrapped_list=False)
    """
    metadata = src.get("metadata") or {}
    title = _safe_get(metadata, ["title"], default="Imported Chat") or "Imported Chat"
    link = _safe_get(metadata, ["link"], default=None)
    powered_by = _safe_get(metadata, ["powered_by"], default=None)

    created_str = _safe_get(metadata, ["dates", "created"], default=None)
    updated_str = _safe_get(metadata, ["dates", "updated"], default=None)

    created_dt = _parse_datetime_local(created_str, opts.tz_name)
    updated_dt = _parse_datetime_local(updated_str, opts.tz_name)

    created_at = _to_epoch_ms(created_dt)
    updated_at = _to_epoch_ms(updated_dt) if updated_dt else created_at

    conv_id = _extract_conversation_id(link) or _new_uuid()

    in_messages = src.get("messages") or []

    # IMPORTANT: Build a *kept* message list first.
    # If we skip empty messages but still reference their ids in childrenIds,
    # OpenWebUI's UI can get stuck loading (dangling references).
    kept: List[Dict[str, Any]] = []
    for msg in in_messages:
        msg = msg or {}
        role = _role_map(msg.get("role", ""))
        content = msg.get("say", "") or ""

        if role == "assistant":
            content = _clean_assistant_text(content)
        else:
            content = (content or "").strip()

        if not opts.keep_empty_messages and not content:
            continue

        kept.append({"role": role, "content": content})

    # Create ids only for kept messages
    ids: List[str] = [_new_uuid() for _ in range(len(kept))]

    # Use a monotonic timestamp sequence (ms) for UI compatibility
    base_ts = created_at if created_at else _to_epoch_ms(None)
    step = 1000

    out_messages: List[Dict[str, Any]] = []
    history_messages: Dict[str, Any] = {}

    for idx, msg in enumerate(kept):
        role = msg["role"]
        content = msg["content"]

        ts = int(base_ts + (idx * step))
        mid = ids[idx]
        parent_id = ids[idx - 1] if idx > 0 else None
        children = [ids[idx + 1]] if idx < len(kept) - 1 else []

        m: Dict[str, Any] = {
            "id": mid,
            "role": role,
            "content": content,
            "parentId": parent_id,
            "childrenIds": children,
            "timestamp": ts,
        }

        # Best-effort model metadata (optional)
        if opts.default_model:
            if role == "user":
                m["models"] = [opts.default_model]
            else:
                m["modelName"] = opts.default_model
                m["modelIdx"] = 0

        out_messages.append(m)
        history_messages[mid] = m

    current_id = ids[-1] if ids else None

    # Inner chat state that OpenWebUI UI expects (messages + history map)
    chat_state: Dict[str, Any] = {
        "id": conv_id,
        "title": title,
        "messages": out_messages,
        "history": {
            # some parts of the stack use snake_case, the Svelte UI uses camelCase
            "current_id": current_id,
            "currentId": current_id,
            "messages": history_messages,
        },
    }
    if opts.default_model:
        chat_state["models"] = [opts.default_model]

    # Outer export object (works with UI drag&drop import)
    chat_obj: Dict[str, Any] = {
        "id": conv_id,
        "user_id": opts.user_id,
        "title": title,
        "chat": chat_state,
        "meta": {
            "tags": [opts.tag] if opts.tag else [],
            "source": powered_by or "ChatGPT Export JSON",
            "original_link": link,
        },
        "created_at": created_at,
        "updated_at": updated_at,
    }

    return [chat_obj] if opts.wrapped_list else chat_obj

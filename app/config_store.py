from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional


def load_config(path: str) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception:
        # Corrupt config? start fresh
        return {}


def save_config(path: str, data: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def get_default_user_id(path: str) -> Optional[str]:
    cfg = load_config(path)
    val = cfg.get("default_user_id")
    if isinstance(val, str) and val.strip():
        return val.strip()
    return None


def set_default_user_id(path: str, user_id: str) -> None:
    cfg = load_config(path)
    cfg["default_user_id"] = user_id
    save_config(path, cfg)

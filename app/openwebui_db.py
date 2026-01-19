from __future__ import annotations

import os
import sqlite3
from typing import Dict, List


def list_openwebui_users(db_path: str) -> List[Dict[str, str]]:
    """Return list of users from OpenWebUI SQLite DB.

    Expected table name: user
    Columns usually include: id, email, name
    """
    if not db_path or not os.path.exists(db_path):
        return []

    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        cur = con.cursor()
        # Quote table because 'user' can be reserved in some SQL contexts
        rows = cur.execute('SELECT id, email, name FROM "user" ORDER BY email').fetchall()
        out = []
        for r in rows:
            out.append({
                "id": str(r["id"]),
                "email": str(r["email"]) if r["email"] is not None else "",
                "name": str(r["name"]) if r["name"] is not None else "",
            })
        return out
    finally:
        con.close()

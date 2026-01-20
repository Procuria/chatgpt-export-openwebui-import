from __future__ import annotations

import io
import json
import os
import re
import zipfile
from typing import List, Optional, Tuple

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from .auth import check_credentials, require_api_token, require_ui_login
from .config_store import (
    get_default_user_id,
    get_openwebui_target,
    set_default_user_id,
    set_openwebui_target,
)
from .converter import ConvertOptions, convert_export_json_to_openwebui
from .openwebui_db import list_openwebui_users
from .openwebui_importer import import_chats, list_folders

DEFAULT_TZ = os.getenv("DEFAULT_TZ", "Europe/Berlin")
DEFAULT_TAG = os.getenv("DEFAULT_TAG", "imported-chatgpt-exporter")
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "50"))
OPENWEBUI_DB_PATH = os.getenv("OPENWEBUI_DB_PATH", "")
APP_CONFIG_PATH = os.getenv("APP_CONFIG_PATH", "/app/app/data/config.json")
SESSION_SECRET = os.getenv("SESSION_SECRET", "change-me-super-secret")

# Optional: remote OpenWebUI import target
OPENWEBUI_TARGET_URL = os.getenv("OPENWEBUI_TARGET_URL", "")
OPENWEBUI_TARGET_TOKEN = os.getenv("OPENWEBUI_TARGET_TOKEN", "")
OPENWEBUI_TARGET_FOLDER_ID = os.getenv("OPENWEBUI_TARGET_FOLDER_ID", "")

app = FastAPI(title="ChatGPT → OpenWebUI Import Converter", version="1.2.0")

app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    same_site="lax",
    https_only=False,  # set True behind HTTPS
)

app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")


def _read_json_from_upload(upload: UploadFile) -> dict:
    try:
        raw = upload.file.read()
    finally:
        upload.file.close()

    if len(raw) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File too large (max {MAX_UPLOAD_MB} MB).")

    try:
        return json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON in {upload.filename}: {e}")


def _to_json_download(obj, filename: str):
    data = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
    return StreamingResponse(
        io.BytesIO(data),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _sanitize_filename(s: str, fallback: str) -> str:
    s = (s or "").strip()
    if not s:
        return fallback
    s = re.sub(r"[^a-zA-Z0-9._-]+", "_", s)
    s = s.strip("._-")
    return s[:80] if s else fallback


def _zip_download(files: List[Tuple[str, bytes]]):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for fname, payload in files:
            zf.writestr(fname, payload)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="openwebui_import_bundle.zip"'},
    )


def _get_default_user() -> Optional[str]:
    return get_default_user_id(APP_CONFIG_PATH)


def _get_target_settings() -> dict:
    # precedence: stored config > env
    stored = get_openwebui_target(APP_CONFIG_PATH)
    return {
        "url": (stored.get("url") or OPENWEBUI_TARGET_URL or "").strip(),
        "token": (stored.get("token") or OPENWEBUI_TARGET_TOKEN or "").strip(),
        "folder_id": (stored.get("folder_id") or OPENWEBUI_TARGET_FOLDER_ID or "").strip(),
    }


@app.get("/api/health")
def health():
    return {"ok": True}


# --------------------
# UI Auth
# --------------------

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if request.session.get("authenticated") is True:
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(
        "login.html",
        {"request": request, "error": None},
    )


@app.post("/login")
async def login_action(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    if check_credentials(username, password):
        request.session["authenticated"] = True
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(
        "login.html",
        {"request": request, "error": "Invalid credentials"},
        status_code=401,
    )


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)


# --------------------
# UI Pages
# --------------------

@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    # Require UI login
    try:
        require_ui_login(request)
    except HTTPException:
        return RedirectResponse(url="/login", status_code=303)

    default_user_id = _get_default_user() or ""
    users = list_openwebui_users(OPENWEBUI_DB_PATH) if OPENWEBUI_DB_PATH else []
    target = _get_target_settings()

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "default_tz": DEFAULT_TZ,
            "default_tag": DEFAULT_TAG,
            "default_user_id": default_user_id,
            "openwebui_db_path": OPENWEBUI_DB_PATH,
            "users": users,
            "target": target,
        },
    )


@app.post("/ui/set-default-user")
async def ui_set_default_user(
    request: Request,
    user_id: str = Form(...),
):
    require_ui_login(request)
    if not user_id.strip():
        raise HTTPException(status_code=400, detail="user_id is required")
    set_default_user_id(APP_CONFIG_PATH, user_id.strip())
    return RedirectResponse(url="/", status_code=303)


@app.post("/ui/set-openwebui-target")
async def ui_set_openwebui_target(
    request: Request,
    url: str = Form(""),
    token: str = Form(""),
    folder_id: str = Form(""),
):
    require_ui_login(request)
    if not url.strip():
        raise HTTPException(status_code=400, detail="OpenWebUI URL is required")
    if not token.strip():
        raise HTTPException(status_code=400, detail="OpenWebUI token is required")
    set_openwebui_target(APP_CONFIG_PATH, url=url, token=token, folder_id=folder_id)
    return RedirectResponse(url="/", status_code=303)


# NEW: UI helper endpoint for folder picker (server-side proxy; avoids CORS/token-in-browser)
@app.get("/ui/openwebui/folders")
async def ui_openwebui_folders(request: Request):
    require_ui_login(request)
    target = _get_target_settings()
    if not target.get("url") or not target.get("token"):
        raise HTTPException(status_code=400, detail="OpenWebUI target is not configured (url + token required).")
    try:
        folders = list_folders(base_url=target["url"], token=target["token"])
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to load folders from OpenWebUI: {e}")
    return JSONResponse({"ok": True, "folders": folders})


@app.post("/convert")
async def ui_convert(
    request: Request,
    files: List[UploadFile] = File(...),
    user_id: str = Form(""),
    tz: str = Form(DEFAULT_TZ),
    tag: str = Form(DEFAULT_TAG),
    wrapped_list: Optional[str] = Form("on"),
):
    require_ui_login(request)

    effective_user_id = (user_id or "").strip() or (_get_default_user() or "")
    if not effective_user_id:
        raise HTTPException(status_code=400, detail="user_id is required (or set a default user_id).")

    opts = ConvertOptions(
        user_id=effective_user_id,
        tz_name=tz,
        tag=tag,
        wrapped_list=(wrapped_list == "on"),
    )

    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    if len(files) == 1:
        src = _read_json_from_upload(files[0])
        out = convert_export_json_to_openwebui(src, opts)
        return _to_json_download(out, filename="openwebui_import.json")

    # Multi-file -> zip bundle
    bundle: List[Tuple[str, bytes]] = []
    for idx, f in enumerate(files, start=1):
        src = _read_json_from_upload(f)
        out = convert_export_json_to_openwebui(src, opts)
        # derive filename
        title = None
        md = (src or {}).get("metadata") or {}
        if isinstance(md, dict):
            t = md.get("title")
            if isinstance(t, str) and t.strip():
                title = t.strip()
        base = _sanitize_filename(title or "", fallback=f"chat_{idx:03d}")
        fname = f"{base}.openwebui.json"
        payload = json.dumps(out, ensure_ascii=False, indent=2).encode("utf-8")
        bundle.append((fname, payload))

    # include manifest
    manifest = {
        "count": len(bundle),
        "tag": tag,
        "tz": tz,
        "user_id": effective_user_id,
        "note": "Each file is an OpenWebUI-importable JSON (wrapped chats list).",
    }
    bundle.append(("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")))

    return _zip_download(bundle)


@app.post("/convert-import")
async def ui_convert_import(
    request: Request,
    files: List[UploadFile] = File(...),
    user_id: str = Form(""),
    tz: str = Form(DEFAULT_TZ),
    tag: str = Form(DEFAULT_TAG),
    wrapped_list: Optional[str] = Form("on"),
    folder_id: str = Form(""),
):
    """Convert incoming ChatGPT export JSONs and import them into a configured OpenWebUI instance."""
    require_ui_login(request)

    effective_user_id = (user_id or "").strip() or (_get_default_user() or "")
    if not effective_user_id:
        raise HTTPException(status_code=400, detail="user_id is required (or set a default user_id).")

    opts = ConvertOptions(
        user_id=effective_user_id,
        tz_name=tz,
        tag=tag,
        wrapped_list=True,  # for import we always build a chats list internally
    )

    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    target = _get_target_settings()
    if not target.get("url") or not target.get("token"):
        raise HTTPException(
            status_code=400,
            detail="OpenWebUI target is not configured. Set OPENWEBUI_TARGET_URL/_TOKEN env vars or save it in the UI.",
        )

    # Convert each file to the OpenWebUI "chats list" structure, then flatten to chat objects.
    converted_chats = []
    titles = []
    for f in files:
        src = _read_json_from_upload(f)
        out = convert_export_json_to_openwebui(src, opts)
        # out is a list[chat_obj]
        if isinstance(out, list) and out:
            converted_chats.append(out[0])
            titles.append(str(out[0].get("title") or ""))

    if not converted_chats:
        raise HTTPException(status_code=400, detail="No chats could be converted (empty input?)")

    effective_folder_id = (folder_id or "").strip() or (target.get("folder_id") or "")

    try:
        resp = import_chats(
            base_url=target["url"],
            token=target["token"],
            chats=converted_chats,
            folder_id=effective_folder_id,
        )
    except Exception as e:
        # Best-effort error surfacing
        detail = str(e)
        raise HTTPException(status_code=502, detail=f"Failed to import into OpenWebUI: {detail}")

    return JSONResponse(
        {
            "ok": True,
            "imported": len(converted_chats),
            "target": {"url": target.get("url"), "folder_id": effective_folder_id},
            "titles": [t for t in titles if t],
            "openwebui_response": resp,
        }
    )


# --------------------
# API Endpoints (token protected)
# --------------------

@app.post("/api/convert")
async def api_convert(
    request: Request,
    files: List[UploadFile] = File(...),
    user_id: str = Form(""),
    tz: str = Form(DEFAULT_TZ),
    tag: str = Form(DEFAULT_TAG),
    wrapped_list: bool = Form(True),
    force_zip: bool = Form(False),
    _: None = Depends(require_api_token),
):
    effective_user_id = (user_id or "").strip() or (_get_default_user() or "")
    if not effective_user_id:
        raise HTTPException(status_code=400, detail="user_id is required (or set a default user_id).")

    opts = ConvertOptions(user_id=effective_user_id, tz_name=tz, tag=tag, wrapped_list=wrapped_list)

    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    if len(files) == 1 and not force_zip:
        src = _read_json_from_upload(files[0])
        out = convert_export_json_to_openwebui(src, opts)
        return _to_json_download(out, filename="openwebui_import.json")

    # zip bundle
    bundle: List[Tuple[str, bytes]] = []
    for idx, f in enumerate(files, start=1):
        src = _read_json_from_upload(f)
        out = convert_export_json_to_openwebui(src, opts)
        title = None
        md = (src or {}).get("metadata") or {}
        if isinstance(md, dict):
            t = md.get("title")
            if isinstance(t, str) and t.strip():
                title = t.strip()
        base = _sanitize_filename(title or "", fallback=f"chat_{idx:03d}")
        fname = f"{base}.openwebui.json"
        payload = json.dumps(out, ensure_ascii=False, indent=2).encode("utf-8")
        bundle.append((fname, payload))

    manifest = {
        "count": len(bundle),
        "tag": tag,
        "tz": tz,
        "user_id": effective_user_id,
    }
    bundle.append(("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")))

    return _zip_download(bundle)


@app.post("/api/convert-import")
async def api_convert_import(
    request: Request,
    files: List[UploadFile] = File(...),
    user_id: str = Form(""),
    tz: str = Form(DEFAULT_TZ),
    tag: str = Form(DEFAULT_TAG),
    folder_id: str = Form(""),
    openwebui_url: str = Form(""),
    openwebui_token: str = Form(""),
    _: None = Depends(require_api_token),
):
    """Convert incoming JSONs and import them into an OpenWebUI instance.

    If openwebui_url/openwebui_token are not provided, uses stored config (or env).
    """

    effective_user_id = (user_id or "").strip() or (_get_default_user() or "")
    if not effective_user_id:
        raise HTTPException(status_code=400, detail="user_id is required (or set a default user_id).")

    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    target = _get_target_settings()
    target_url = (openwebui_url or "").strip() or target.get("url") or ""
    target_token = (openwebui_token or "").strip() or target.get("token") or ""
    target_folder_id = (folder_id or "").strip() or (target.get("folder_id") or "")

    if not target_url or not target_token:
        raise HTTPException(
            status_code=400,
            detail="OpenWebUI target not configured (need url + token).",
        )

    opts = ConvertOptions(user_id=effective_user_id, tz_name=tz, tag=tag, wrapped_list=True)

    converted_chats = []
    for f in files:
        src = _read_json_from_upload(f)
        out = convert_export_json_to_openwebui(src, opts)
        if isinstance(out, list) and out:
            converted_chats.append(out[0])

    if not converted_chats:
        raise HTTPException(status_code=400, detail="No chats could be converted (empty input?)")

    try:
        resp = import_chats(
            base_url=target_url,
            token=target_token,
            chats=converted_chats,
            folder_id=target_folder_id,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to import into OpenWebUI: {e}")

    return {
        "ok": True,
        "imported": len(converted_chats),
        "target": {"url": target_url, "folder_id": target_folder_id},
        "openwebui_response": resp,
    }


@app.post("/api/convert-json")
async def api_convert_json(payload: dict, _: None = Depends(require_api_token)):
    data = payload.get("data")
    user_id = (payload.get("user_id") or "").strip() or (_get_default_user() or "")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="payload must include: data (object)")
    if not user_id:
        raise HTTPException(status_code=400, detail="user_id is required (or set a default user_id).")

    tz = str(payload.get("tz") or DEFAULT_TZ)
    tag = str(payload.get("tag") or DEFAULT_TAG)
    wrapped_list = bool(payload.get("wrapped_list", True))

    opts = ConvertOptions(user_id=user_id, tz_name=tz, tag=tag, wrapped_list=wrapped_list)
    out = convert_export_json_to_openwebui(data, opts)
    return JSONResponse(out)


@app.get("/api/openwebui/users")
async def api_list_users(_: None = Depends(require_api_token)):
    if not OPENWEBUI_DB_PATH:
        return []
    return list_openwebui_users(OPENWEBUI_DB_PATH)


@app.post("/api/default-user")
async def api_set_default_user(payload: dict, _: None = Depends(require_api_token)):
    user_id = (payload.get("user_id") or "").strip()
    if not user_id:
        raise HTTPException(status_code=400, detail="user_id is required")
    set_default_user_id(APP_CONFIG_PATH, user_id)
    return {"ok": True, "default_user_id": user_id}


@app.get("/api/openwebui/target")
async def api_get_openwebui_target(_: None = Depends(require_api_token)):
    t = _get_target_settings()
    tok = t.get("token") or ""
    masked = tok[:4] + "..." + tok[-4:] if len(tok) >= 10 else ("***" if tok else "")
    return {
        "url": t.get("url") or "",
        "folder_id": t.get("folder_id") or "",
        "token_set": bool(tok),
        "token_masked": masked,
    }


@app.post("/api/openwebui/target")
async def api_set_openwebui_target(payload: dict, _: None = Depends(require_api_token)):
    url = (payload.get("url") or "").strip()
    token = (payload.get("token") or "").strip()
    folder_id = (payload.get("folder_id") or "").strip()
    if not url or not token:
        raise HTTPException(status_code=400, detail="url and token are required")
    set_openwebui_target(APP_CONFIG_PATH, url=url, token=token, folder_id=folder_id)
    return {"ok": True, "url": url, "folder_id": folder_id}

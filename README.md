# ChatGPT → OpenWebUI Import Converter (Web Service)

A small FastAPI webservice with a dark (blue/teal) UI to convert **ChatGPT Exporter / Toolbox JSON** into **OpenWebUI import JSON** — optionally importing directly into an OpenWebUI instance.

## Features

- UI login screen (session-based)
- API token auth for `/api/*`
- Drag & drop upload + upload progress
- Multi-file upload → ZIP bundle output (each file converted individually)
- Optional: read OpenWebUI `webui.db` (SQLite) to list users and store a default `user_id`
- Optional: convert **and import** directly into a target OpenWebUI instance (OpenWebUI API: `/api/v1/chats/import`)
- **Folder Picker (OpenWebUI):** load folders from the configured OpenWebUI target and select the destination folder for imports

## Run

```bash
docker compose up --build
```

Open:
- UI: `http://localhost:8088` (login required)
- Health: `http://localhost:8088/api/health`

## Credentials / Security

Set these env vars in `docker-compose.yml`:

- `ADMIN_USER`, `ADMIN_PASSWORD` — UI login
- `SESSION_SECRET` — cookie signing
- `API_TOKEN` — required for API requests

> If you expose this publicly: run behind HTTPS + add reverse-proxy auth (Traefik/Authelia/etc.).

## OpenWebUI target configuration (for auto-import + folder picker)

To use **Convert & Import** and the **Folder Picker**, configure a target OpenWebUI instance either:

- via env vars:
  - `OPENWEBUI_TARGET_URL`
  - `OPENWEBUI_TARGET_TOKEN`
  - `OPENWEBUI_TARGET_FOLDER_ID` (optional)
- or via the UI (“OpenWebUI auto-import target” card)

**Precedence:** stored UI config takes precedence over env vars.

### Folder Picker (UI)

The UI can load folders from the configured OpenWebUI target (server-side proxy, no CORS/token issues) and lets you select the folder where chats will be imported.

- In **OpenWebUI auto-import target**:
  - Click **Load folders**
  - Choose a folder → the **default** `folder_id` field is auto-filled
- In **Convert**:
  - Click **Load folders**
  - Choose a folder → the `folder_id` field is auto-filled for the next **Convert & Import**

**Folder selection logic (import):**  
1) `folder_id` from Convert form (if set)  
2) otherwise saved target `folder_id` (if set)  
3) otherwise no folder (imports into “All chats”)

## API usage

### Convert (file upload)

```bash
curl -X POST "http://localhost:8088/api/convert" \
  -H "Authorization: Bearer YOUR_API_TOKEN" \
  -F "files=@export1.json" \
  -F "files=@export2.json" \
  -F "user_id=YOUR_OPENWEBUI_USER_UUID" \
  -F "tz=Europe/Berlin" \
  -F "tag=imported-chatgpt-exporter" \
  -F "wrapped_list=true" \
  -o openwebui_import_bundle.zip
```

### List OpenWebUI users (requires mounting `webui.db`)

```bash
curl -H "Authorization: Bearer YOUR_API_TOKEN" \
  "http://localhost:8088/api/openwebui/users"
```

### Store a default user_id

```bash
curl -X POST "http://localhost:8088/api/default-user" \
  -H "Authorization: Bearer YOUR_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"user_id":"YOUR_OPENWEBUI_USER_UUID"}'
```

### Convert + import into OpenWebUI (automation)

You can configure the target OpenWebUI instance either:

- via env vars (`OPENWEBUI_TARGET_URL`, `OPENWEBUI_TARGET_TOKEN`, optional `OPENWEBUI_TARGET_FOLDER_ID`), or
- via the UI (OpenWebUI auto-import target card).

Then call:

```bash
curl -X POST "http://localhost:8088/api/convert-import" \
  -H "Authorization: Bearer YOUR_API_TOKEN" \
  -F "files=@export1.json" \
  -F "user_id=YOUR_OPENWEBUI_USER_UUID" \
  -F "tz=Europe/Berlin" \
  -F "tag=imported-chatgpt-exporter" \
  -F "folder_id=OPENWEBUI_FOLDER_UUID" \
  -F "openwebui_url=https://openwebui.example.com" \
  -F "openwebui_token=OPENWEBUI_API_TOKEN"
```

If `openwebui_url` / `openwebui_token` are omitted, the stored config (or env) will be used.

## UI helper endpoint: list folders

The UI “Load folders” buttons call this helper route:

- **GET** `/ui/openwebui/folders`

It fetches folders from the configured OpenWebUI target and returns JSON:

```json
{
  "ok": true,
  "folders": [
    { "id": "uuid", "name": "My Folder" }
  ]
}
```

Notes:
- Requires UI login (session cookie)
- Returns `400` if the target is not configured
- Returns `502` if OpenWebUI is unreachable or the token is invalid

## Getting `user_id` from OpenWebUI (manual)

1) Copy the DB out of your OpenWebUI container:

```bash
docker cp open-webui:/app/backend/data/webui.db ./webui.db
```

2) Query users:

```bash
sqlite3 webui.db "select id, email, name from \"user\";"
```

Use the `id` value as `user_id`.

## Mounting OpenWebUI DB for auto-detection

Uncomment and adjust the volume mount in `docker-compose.yml`, e.g.:

```yaml
volumes:
  - /path/to/openwebui/webui.db:/openwebui/webui.db:ro
```

Then the UI will show a dropdown of users and you can store a default.

## Troubleshooting

### “Load folders” returns 400

- OpenWebUI target is not configured (missing URL or token).
- Save the target in the UI first (OpenWebUI auto-import target card), or set env vars.

### “Load folders” returns 502

- The service cannot reach OpenWebUI or the token is invalid.
- Verify:
  - Base URL is correct (do **not** include `/api`)
  - Token is valid
  - Network/DNS between containers/hosts works

### Folder list is empty

- Your OpenWebUI instance has no folders, or returns an unexpected format.
- Open an issue and attach the JSON response from `/ui/openwebui/folders` (anonymized).

# Release Notes

## v0.1 (Initial Release)

This is the first tagged release of **ChatGPT → OpenWebUI Import Converter (Web Service)**.

### Highlights

- Convert **ChatGPT Exporter / Toolbox JSON** into **OpenWebUI import JSON**
- Web UI with dark (blue/teal) styling and session-based login
- Token-protected API endpoints for automation
- Multi-file upload support (ZIP bundle output)
- Optional direct import into OpenWebUI via `/api/v1/chats/import`
- Optional OpenWebUI `webui.db` (SQLite) integration to detect users and store a default `user_id`
- OpenWebUI **Folder Picker**: load folders from the configured OpenWebUI target and choose an import destination folder

### Included Functionality

#### UI
- Login screen (session cookie)
- Convert & Download
- Convert & Import to OpenWebUI
- Drag & drop upload with progress
- Saved configuration:
  - Default OpenWebUI `user_id`
  - OpenWebUI auto-import target (URL, token, optional default folder_id)
- Folder pickers (Load folders) for:
  - Target default folder
  - Per-import folder selection

#### API (token protected)
- `POST /api/convert` — convert one or many JSON files (ZIP if multiple)
- `POST /api/convert-import` — convert and import into OpenWebUI
- `GET /api/openwebui/users` — list users from mounted `webui.db`
- `POST /api/default-user` — store a default `user_id`
- `GET /api/openwebui/target` / `POST /api/openwebui/target` — read/update OpenWebUI target settings
- `GET /api/health` — health check

#### UI helper route
- `GET /ui/openwebui/folders` — server-side folder listing used by the UI “Load folders” buttons

### Upgrade Notes

- v0.1 is the initial release; no migration steps required.
- If you want user auto-detection, mount `webui.db` read-only into the container (see README).
- If you want folder selection, configure an OpenWebUI target (URL + token) via env vars or UI.

### Known Notes / Limitations

- Folder listing depends on OpenWebUI target connectivity and a valid token.
- If OpenWebUI returns an unexpected folder schema, the UI may show an empty list (see Troubleshooting in README).

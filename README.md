# CLOUD-STORAGE
Your Google Drives, unified. A self-hosted, privacy-first Flask hub featuring encrypted OAuth, smart upload routing, and an interactive dark UI.
# MyCloud — Unified Multi-Drive Dashboard

> **One dashboard to rule all your Drives.** A self-hosted, Bring-Your-Own-Key (BYOK) Flask file manager that unifies multiple Google Drive accounts into one searchable, streamable, encrypted workspace.

## Features
- **Unified Multi-Drive View:** Connect multiple Google accounts and track combined usage & free space from one dashboard.
- **Smart Upload Routing:** Pin a **Default** Drive or let the app automatically route new uploads to the account with the most free space.
- **Encrypted Credentials:** OAuth tokens are encrypted at rest with Fernet (`cryptography`) inside a local SQLite database.
- **In-Browser Streaming & Previews:** Stream PDFs, images, audio, and video inline with chunked loading, plus one-click Google Drive Viewer redirects for Office files (`.pptx`, `.docx`, `.xlsx`).
- **Live Search & Drag-and-Drop:** Instant client-side file filtering and drag-and-drop uploads.
- **Least-Privilege Access:** Uses Google's `drive.file` scope so the app can only see and manage files uploaded through it.
- **Interactive Dark UI:** Deep navy & cyan theme with mouse-reactive canvas threads and a frosted blur cursor.

## Tech Stack
- **Backend:** Python, Flask, SQLite, `google-api-python-client`, `google-auth-oauthlib`, `cryptography`
- **Frontend:** HTML, CSS, Vanilla JavaScript, HTML5 Canvas

## Quick Start (Run Locally — BYOK)

Each user runs their own local instance with their own Google Cloud credentials—nothing is shared with anyone else's account.

### 1. Clone the repository & install dependencies
```bash
git clone https://github.com/YOUR_USERNAME/YOUR_REPO_NAME.git
cd YOUR_REPO_NAME
pip install -r requirements.txt
```

### 2. Get your free Google OAuth credentials
1. Go to the [Google Cloud Console](https://console.cloud.google.com/) and create a **New Project**.
2. Go to **APIs & Services > Library**, search for **Google Drive API**, and click **Enable**.
3. Open **Google Auth Platform** (OAuth consent screen):
   - Under **Data Access**, add the `.../auth/drive.file` scope and save.
   - Under **Audience > Test users**, add the Gmail addresses you want to connect.
4. Go to **Clients** (or **APIs & Services > Credentials**) → **Create OAuth client ID**:
   - Application type: **Web application**
   - Authorized redirect URIs:
     - `http://localhost:5000/callback`
     - `[http://127.0.0.1:5000/callback](http://127.0.0.1:5000/callback)`
5. Click **Download JSON**, rename the file to `client_secret.json`, and place it in the root project folder (next to `app.py`).

### 3. Run the app
```bash
python app.py
```
Open **`http://localhost:5000`** in your browser and click **+ Connect Account** to link your Drives.

## Security & Notes
- `client_secret.json`, `secret.key`, and `cloud.db` are generated/stored locally and should never be committed to GitHub.
- While a Google Cloud project is in **Testing** mode, OAuth refresh tokens typically expire after **7 days**—just click **+ Connect Account** to re-authenticate.
- Keep local backups of important files.

## License
MIT

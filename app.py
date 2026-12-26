import io
import json
import os
import sqlite3
from cryptography.fernet import Fernet
from flask import Flask, redirect, render_template, request, send_file, session, url_for
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload
from google_auth_oauthlib.flow import Flow

os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"

app = Flask(__name__)
app.secret_key = "dev-local-secret-change-later"

CLIENT_SECRETS_FILE = "client_secret.json"
SCOPES = ["https://www.googleapis.com/auth/drive.file"]
DB_FILE = "cloud.db"
KEY_FILE = "secret.key"

if not os.path.exists(KEY_FILE):
    with open(KEY_FILE, "wb") as f:
        f.write(Fernet.generate_key())
with open(KEY_FILE, "rb") as f:
    cipher = Fernet(f.read())


def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE,
            credentials_encrypted TEXT
        )
        """
    )
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            size INTEGER,
            mime_type TEXT,
            drive_file_id TEXT,
            account_id INTEGER,
            FOREIGN KEY (account_id) REFERENCES accounts (id)
        )
        """
    )
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """
    )
    conn.commit()
    conn.close()


init_db()


def get_default_account_id():
    conn = sqlite3.connect(DB_FILE)
    row = conn.execute(
        "SELECT value FROM settings WHERE key = 'default_account_id'"
    ).fetchone()
    conn.close()
    return int(row[0]) if row and row[0] else None


def get_drive_service(encrypted_creds):
    creds_json = cipher.decrypt(encrypted_creds.encode()).decode()
    creds = Credentials.from_authorized_user_info(json.loads(creds_json), SCOPES)
    return build("drive", "v3", credentials=creds)


def get_storage_quota(service):
    about = service.about().get(fields="storageQuota,user").execute()
    quota = about["storageQuota"]
    limit = int(quota.get("limit", 15 * 1024**3))
    usage = int(quota.get("usage", 0))
    return {
        "email": about["user"]["emailAddress"],
        "limit": limit,
        "usage": usage,
        "free": limit - usage,
    }


@app.route("/")
def index():
    default_account_id = get_default_account_id()

    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    accounts_db = c.execute("SELECT * FROM accounts").fetchall()
    files_db = c.execute(
        """
        SELECT files.*, accounts.email as account_email
        FROM files
        JOIN accounts ON files.account_id = accounts.id
        ORDER BY files.id DESC
        """
    ).fetchall()
    conn.close()

    accounts_info = []
    total_limit = 0
    total_usage = 0

    for acc in accounts_db:
        try:
            service = get_drive_service(acc["credentials_encrypted"])
            q = get_storage_quota(service)
            total_limit += q["limit"]
            total_usage += q["usage"]
            accounts_info.append(
                {
                    "id": acc["id"],
                    "email": q["email"],
                    "usage_gb": round(q["usage"] / (1024**3), 2),
                    "limit_gb": round(q["limit"] / (1024**3), 2),
                    "free_gb": round(q["free"] / (1024**3), 2),
                    "is_default": acc["id"] == default_account_id,
                }
            )
        except Exception:
            accounts_info.append(
                {
                    "id": acc["id"],
                    "email": acc["email"],
                    "usage_gb": 0,
                    "limit_gb": 0,
                    "free_gb": 0,
                    "is_default": acc["id"] == default_account_id,
                    "error": "Re-login needed",
                }
            )

    summary = {
        "total_usage_gb": round(total_usage / (1024**3), 2),
        "total_limit_gb": round(total_limit / (1024**3), 2),
        "total_free_gb": round((total_limit - total_usage) / (1024**3), 2),
    }

    return render_template(
        "index.html",
        accounts=accounts_info,
        files=files_db,
        summary=summary,
        default_account_id=default_account_id,
    )


@app.route("/set-default/<int:account_id>", methods=["POST"])
def set_default(account_id):
    conn = sqlite3.connect(DB_FILE)
    current = conn.execute(
        "SELECT value FROM settings WHERE key = 'default_account_id'"
    ).fetchone()

    # Clicking the active default toggles it back to Auto (emptiest Drive)
    if current and current[0] == str(account_id):
        conn.execute("DELETE FROM settings WHERE key = 'default_account_id'")
    else:
        conn.execute(
            """
            INSERT INTO settings (key, value) VALUES ('default_account_id', ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
            """,
            (str(account_id),),
        )
    conn.commit()
    conn.close()
    return redirect(url_for("index"))


@app.route("/connect")
def connect():
    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        redirect_uri=url_for("callback", _external=True),
        autogenerate_code_verifier=False,
    )
    authorization_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    session["state"] = state
    return redirect(authorization_url)


@app.route("/callback")
def callback():
    state = session.get("state")
    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        state=state,
        redirect_uri=url_for("callback", _external=True),
        autogenerate_code_verifier=False,
    )
    flow.fetch_token(authorization_response=request.url)
    credentials = flow.credentials

    service = build("drive", "v3", credentials=credentials)
    email = service.about().get(fields="user").execute()["user"]["emailAddress"]
    encrypted = cipher.encrypt(credentials.to_json().encode()).decode()

    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO accounts (email, credentials_encrypted)
        VALUES (?, ?)
        ON CONFLICT(email) DO UPDATE SET credentials_encrypted=excluded.credentials_encrypted
        """,
        (email, encrypted),
    )
    conn.commit()
    conn.close()
    return redirect(url_for("index"))


@app.route("/upload", methods=["POST"])
def upload():
    if "file" not in request.files or request.files["file"].filename == "":
        return redirect(url_for("index"))

    uploaded_file = request.files["file"]
    file_bytes = uploaded_file.read()
    file_size = len(file_bytes)
    filename = uploaded_file.filename
    mime_type = uploaded_file.mimetype or "application/octet-stream"

    default_account_id = get_default_account_id()

    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    accounts = conn.execute("SELECT * FROM accounts").fetchall()

    best_account = None
    best_service = None

    # 1. Try the default account first if one is selected
    if default_account_id:
        for acc in accounts:
            if acc["id"] == default_account_id:
                try:
                    service = get_drive_service(acc["credentials_encrypted"])
                    q = get_storage_quota(service)
                    if q["free"] > file_size:
                        best_account = acc
                        best_service = service
                except Exception:
                    pass
                break

    # 2. Fallback to the account with the MOST free space
    if not best_account:
        max_free = -1
        for acc in accounts:
            try:
                service = get_drive_service(acc["credentials_encrypted"])
                q = get_storage_quota(service)
                if q["free"] > max_free and q["free"] > file_size:
                    max_free = q["free"]
                    best_account = acc
                    best_service = service
            except Exception:
                continue

    if not best_account:
        conn.close()
        return "No connected account has enough free space!", 400

    media = MediaIoBaseUpload(io.BytesIO(file_bytes), mimetype=mime_type, resumable=True)
    drive_file = (
        best_service.files()
        .create(body={"name": filename}, media_body=media, fields="id")
        .execute()
    )

    conn.execute(
        "INSERT INTO files (name, size, mime_type, drive_file_id, account_id) VALUES (?, ?, ?, ?, ?)",
        (filename, file_size, mime_type, drive_file["id"], best_account["id"]),
    )
    conn.commit()
    conn.close()
    return redirect(url_for("index"))


def _fetch_file_row(file_id):
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        """
        SELECT files.*, accounts.credentials_encrypted
        FROM files JOIN accounts ON files.account_id = accounts.id
        WHERE files.id = ?
        """,
        (file_id,),
    ).fetchone()
    conn.close()
    return row


def _download_bytes(row):
    service = get_drive_service(row["credentials_encrypted"])
    req = service.files().get_media(fileId=row["drive_file_id"])
    fh = io.BytesIO()
    downloader = MediaIoBaseDownload(fh, req)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    fh.seek(0)
    return fh


import mimetypes
from flask import Response, stream_with_context

@app.route("/view/<int:file_id>")
def view_file(file_id):
    row = _fetch_file_row(file_id)
    if not row:
        return "File not found", 404

    service = get_drive_service(row["credentials_encrypted"])

    # Determine MIME type
    mime = row["mime_type"]
    if not mime or mime == "application/octet-stream":
        guessed, _ = mimetypes.guess_type(row["name"])
        if guessed:
            mime = guessed
    if row["name"].lower().endswith(".pdf"):
        mime = "application/pdf"

    # Stream in chunks instead of loading the entire file into RAM first
    def generate():
        req = service.files().get_media(fileId=row["drive_file_id"])
        fh = io.BytesIO()
        downloader = MediaIoBaseDownload(fh, req, chunksize=512 * 1024)  # 512 KB chunks
        done = False
        while not done:
            _, done = downloader.next_chunk()
            fh.seek(0)
            data = fh.read()
            if data:
                yield data
            fh.seek(0)
            fh.truncate(0)

    headers = {
        "Content-Disposition": f'inline; filename="{row["name"]}"',
        "Cache-Control": "public, max-age=3600",
    }
    if row["size"]:
        headers["Content-Length"] = str(row["size"])

    return Response(stream_with_context(generate()), mimetype=mime, headers=headers)

@app.route("/drive-preview/<int:file_id>")
def drive_preview(file_id):
    row = _fetch_file_row(file_id)
    if not row:
        return "File not found", 404
    return redirect(f"https://drive.google.com/file/d/{row['drive_file_id']}/preview")

@app.route("/download/<int:file_id>")
def download(file_id):
    row = _fetch_file_row(file_id)
    if not row:
        return "File not found", 404
    fh = _download_bytes(row)
    return send_file(
        fh,
        download_name=row["name"],
        as_attachment=True,
        mimetype=row["mime_type"],
    )


@app.route("/delete/<int:file_id>", methods=["POST"])
def delete(file_id):
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        """
        SELECT files.*, accounts.credentials_encrypted
        FROM files JOIN accounts ON files.account_id = accounts.id
        WHERE files.id = ?
        """,
        (file_id,),
    ).fetchone()

    if row:
        service = get_drive_service(row["credentials_encrypted"])
        try:
            service.files().delete(fileId=row["drive_file_id"]).execute()
        except Exception:
            pass
        conn.execute("DELETE FROM files WHERE id = ?", (file_id,))
        conn.commit()

    conn.close()
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(port=5000, debug=True)
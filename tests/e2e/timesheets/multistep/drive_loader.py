"""
drive_loader.py
===============
Fetches multistep module input files from Google Drive without saving them locally.

Drive path: Payroll_Automation/{company_day}/Input/{filename}

Returns raw bytes so each module can feed them directly into pandas (BytesIO),
with no local file writes.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Optional

# ── Credential paths (same as scheduler) ─────────────────────────────────────
# multistep/ -> timesheets/ -> e2e/ -> tests/ -> Phase1/
_PROJECT_ROOT = Path(__file__).parents[4]
_GDRIVE_CREDS = _PROJECT_ROOT / "data-driven-files" / "credentials" / "gdrive_credentials.json"
_GDRIVE_TOKEN = _PROJECT_ROOT / "data-driven-files" / "credentials" / "gdrive_token.json"
_GDRIVE_ROOT  = "Payroll_Automation"


# ── Internal helpers ──────────────────────────────────────────────────────────

def _gdrive_service():
    """Return (service, error_str). Mirrors scheduler_utils.gdrive_service()."""
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build

        SCOPES = ["https://www.googleapis.com/auth/drive"]

        if not _GDRIVE_CREDS.exists():
            return None, f"gdrive_credentials.json not found at {_GDRIVE_CREDS}"

        creds = None
        if _GDRIVE_TOKEN.exists():
            creds = Credentials.from_authorized_user_file(str(_GDRIVE_TOKEN), SCOPES)

        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            _GDRIVE_TOKEN.write_text(creds.to_json())

        if not creds or not creds.valid:
            return None, "Google Drive credentials are not valid or not authenticated."

        return build("drive", "v3", credentials=creds), None

    except Exception as e:
        return None, f"Drive service error: {e}"


def _find_folder(svc, name: str, parent_id: Optional[str] = None) -> Optional[str]:
    q = f"name='{name}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
    if parent_id:
        q += f" and '{parent_id}' in parents"
    result = svc.files().list(q=q, fields="files(id)").execute()
    files  = result.get("files", [])
    return files[0]["id"] if files else None


def _find_file(svc, name: str, parent_id: str) -> Optional[str]:
    q = f"name='{name}' and '{parent_id}' in parents and trashed=false"
    result = svc.files().list(q=q, fields="files(id)").execute()
    files  = result.get("files", [])
    return files[0]["id"] if files else None


def _download_bytes(svc, file_id: str) -> bytes:
    from googleapiclient.http import MediaIoBaseDownload
    buf  = io.BytesIO()
    dl   = MediaIoBaseDownload(buf, svc.files().get_media(fileId=file_id))
    done = False
    while not done:
        _, done = dl.next_chunk()
    return buf.getvalue()


# ── Public API ────────────────────────────────────────────────────────────────

def fetch_module_file(
    company_day: str,
    filename: str,
) -> tuple[Optional[bytes], Optional[str]]:
    """
    Fetch a file from:
        Payroll_Automation/{company_day}/Input/{filename}

    Returns:
        (bytes, None)   — file found and downloaded
        (None, reason)  — file not found or an error occurred; caller should skip the module
    """
    svc, err = _gdrive_service()
    if err:
        return None, err

    try:
        root_id = _find_folder(svc, _GDRIVE_ROOT)
        if not root_id:
            return None, f"Root folder '{_GDRIVE_ROOT}' not found in Drive."

        day_id = _find_folder(svc, company_day, root_id)
        if not day_id:
            return None, f"Day folder '{company_day}' not found in '{_GDRIVE_ROOT}'."

        input_id = _find_folder(svc, "Input", day_id)
        if not input_id:
            return None, f"'Input' folder not found inside '{company_day}'."

        file_id = _find_file(svc, filename, input_id)
        if not file_id:
            return None, f"'{filename}' not found in {company_day}/Input/."

        return _download_bytes(svc, file_id), None

    except Exception as e:
        return None, f"Drive error: {e}"
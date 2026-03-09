"""Google Drive fetcher — downloads the latest Strong CSV from a Drive folder.

Graceful degradation: if Drive is unconfigured or fails, returns False
so the existing local CSV fallback still works.
"""

from __future__ import annotations

import os
import time

import requests

import token_manager


# ---------------------------------------------------------------------------
# Token helpers
# ---------------------------------------------------------------------------

def _load_google_tokens(token_path: str = "") -> dict | None:
    """Load Google tokens from system keychain."""
    return token_manager.load_tokens("google")


def _save_google_tokens(token_path: str = "", tokens: dict = None) -> None:
    """Save Google tokens to system keychain."""
    if tokens:
        token_manager.store_tokens("google", tokens)


def _refresh_if_needed(tokens: dict, token_path: str) -> str | None:
    """Return a valid access token, refreshing if expired.

    Returns None if refresh fails (missing refresh_token or API error).
    """
    if time.time() < tokens.get("expires_at", 0) - 60:
        return tokens["access_token"]

    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        print("Google token expired and no refresh_token available. Re-run google_setup.py")
        return None

    import config
    resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "grant_type": "refresh_token",
            "client_id": config.GOOGLE_CLIENT_ID,
            "client_secret": config.GOOGLE_CLIENT_SECRET,
            "refresh_token": refresh_token,
        },
        timeout=15,
    )

    if resp.status_code != 200:
        print(f"Google token refresh failed ({resp.status_code}): {resp.text}")
        return None

    new = resp.json()
    tokens["access_token"] = new["access_token"]
    tokens["expires_at"] = time.time() + new.get("expires_in", 3600)
    # Google doesn't always return a new refresh_token — keep old one
    _save_google_tokens(token_path, tokens)
    return tokens["access_token"]


# ---------------------------------------------------------------------------
# Drive download
# ---------------------------------------------------------------------------

DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"


def download_latest_csv(folder_id: str, dest_path: str) -> bool:
    """Download the most recently modified CSV from a Google Drive folder.

    Args:
        folder_id: Google Drive folder ID containing Strong CSV exports.
        dest_path: Local path to save the downloaded CSV (overwrites existing).

    Returns:
        True if a CSV was downloaded, False on error or empty folder.
    """
    from pathlib import Path
    import config

    token_path = str(config.FITBIT_TOKEN_FILE)
    tokens = _load_google_tokens(token_path)
    if not tokens:
        print("No Google tokens found. Run google_setup.py first.")
        return False

    access_token = _refresh_if_needed(tokens, token_path)
    if not access_token:
        return False

    headers = {"Authorization": f"Bearer {access_token}"}

    # List CSV files in the folder, sorted by most recently modified
    try:
        resp = requests.get(
            DRIVE_FILES_URL,
            headers=headers,
            params={
                "q": f"'{folder_id}' in parents and mimeType='text/csv' and trashed=false",
                "orderBy": "modifiedTime desc",
                "pageSize": 1,
                "fields": "files(id,name,modifiedTime)",
            },
            timeout=15,
        )
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"Google Drive list files error: {e}")
        return False

    files = resp.json().get("files", [])
    if not files:
        print("No CSV files found in the Google Drive folder")
        return False

    file_info = files[0]
    file_id = file_info["id"]
    file_name = file_info["name"]
    modified = file_info.get("modifiedTime", "unknown")
    print(f"Downloading from Drive: {file_name} (modified: {modified})")

    # Download file content
    try:
        resp = requests.get(
            f"{DRIVE_FILES_URL}/{file_id}",
            headers=headers,
            params={"alt": "media"},
            timeout=60,
        )
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"Google Drive download error: {e}")
        return False

    # Write to dest_path (atomic write)
    tmp_path = dest_path + ".tmp"
    with open(tmp_path, "wb") as f:
        f.write(resp.content)
    os.rename(tmp_path, dest_path)

    size_kb = len(resp.content) / 1024
    print(f"Saved {size_kb:.1f} KB to {dest_path}")
    return True


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import config as cfg

    folder_id = cfg.GOOGLE_DRIVE_FOLDER_ID
    if not folder_id:
        print("GOOGLE_DRIVE_FOLDER_ID not set in .env")
        print("Set it to the ID of the Google Drive folder containing your Strong CSV exports.")
        print("(The folder ID is the last part of the folder URL in Google Drive)")
    else:
        dest = cfg.STRONG_CSV_PATH
        ok = download_latest_csv(folder_id, dest)
        if ok:
            print(f"\nSuccess! CSV ready at: {dest}")
        else:
            print("\nDownload failed. Check errors above.")

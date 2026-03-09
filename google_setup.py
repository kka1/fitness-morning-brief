"""One-time Google OAuth2 setup — run this once to authorize and save tokens.

Grants drive.readonly scope for downloading Strong CSV exports from Google Drive,
and gmail.send scope for sending the morning brief email.
"""

import time
import threading
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse, urlencode

import requests

import config
import token_manager

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REDIRECT_URI = "http://127.0.0.1:8090/"
SCOPES = "https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/gmail.send"

# Will be set by the callback handler
_auth_code = None


class _CallbackHandler(BaseHTTPRequestHandler):
    """Handles the OAuth callback from Google."""

    def do_GET(self):
        global _auth_code
        query = parse_qs(urlparse(self.path).query)
        _auth_code = query.get("code", [None])[0]

        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        if _auth_code:
            self.wfile.write(
                b"<h1>Google authorization successful!</h1>"
                b"<p>You can close this tab and return to the terminal.</p>"
            )
        else:
            error = query.get("error", ["Unknown error"])[0]
            self.wfile.write(
                f"<h1>Authorization failed</h1><p>{error}</p>".encode()
            )
        # Shut down server after handling request
        threading.Thread(target=self.server.shutdown).start()

    def log_message(self, format, *args):
        pass  # Suppress HTTP server logs


def main():
    client_id = config.GOOGLE_CLIENT_ID
    client_secret = config.GOOGLE_CLIENT_SECRET

    if not client_id or not client_secret:
        print("ERROR: GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set in .env")
        return

    # Build authorization URL
    auth_params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPES,
        "access_type": "offline",  # get refresh_token
        "prompt": "consent",  # force consent to ensure refresh_token is returned
    }
    auth_url = f"{AUTHORIZE_URL}?{urlencode(auth_params)}"

    print("Opening browser for Google authorization...")
    print(f"If the browser doesn't open, visit:\n{auth_url}\n")

    # Start local server to receive callback (port 8090 — Fitbit uses 8080, Withings uses 8888)
    server = HTTPServer(("127.0.0.1", 8090), _CallbackHandler)
    webbrowser.open(auth_url)
    server.handle_request()  # Handle exactly one request

    if not _auth_code:
        print("ERROR: No authorization code received.")
        return

    print("Authorization code received. Exchanging for tokens...")

    # Exchange code for tokens
    token_data = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": REDIRECT_URI,
        "code": _auth_code,
    }

    resp = requests.post(TOKEN_URL, data=token_data)

    if resp.status_code != 200:
        print(f"ERROR: Token exchange failed ({resp.status_code}):")
        print(resp.text)
        return

    tokens = resp.json()

    if "access_token" not in tokens:
        print(f"ERROR: Unexpected response: {tokens}")
        return

    google_tokens = {
        "access_token": tokens["access_token"],
        "refresh_token": tokens.get("refresh_token", ""),
        "expires_at": time.time() + tokens.get("expires_in", 3600),
        "token_type": tokens.get("token_type", "Bearer"),
    }

    token_manager.store_tokens("google", google_tokens)
    print("\nGoogle tokens saved to system keychain.")
    print("Setup complete! Google Drive CSV sync and Gmail sending are now available.")


if __name__ == "__main__":
    main()

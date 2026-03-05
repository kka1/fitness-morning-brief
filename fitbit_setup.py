"""One-time Fitbit OAuth2 setup — run this once to authorize and save tokens."""

import json
import os
import time
import threading
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse, urlencode

import requests

import config

AUTHORIZE_URL = "https://www.fitbit.com/oauth2/authorize"
TOKEN_URL = "https://api.fitbit.com/oauth2/token"
REDIRECT_URI = "http://127.0.0.1:8080/"
SCOPES = "heartrate sleep activity oxygen_saturation respiratory_rate temperature cardio_fitness electrocardiogram"

# Will be set by the callback handler
_auth_code = None


class _CallbackHandler(BaseHTTPRequestHandler):
    """Handles the OAuth callback from Fitbit."""

    def do_GET(self):
        global _auth_code
        query = parse_qs(urlparse(self.path).query)
        _auth_code = query.get("code", [None])[0]

        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        if _auth_code:
            self.wfile.write(
                b"<h1>Authorization successful!</h1>"
                b"<p>You can close this tab and return to the terminal.</p>"
            )
        else:
            error = query.get("error_description", ["Unknown error"])[0]
            self.wfile.write(
                f"<h1>Authorization failed</h1><p>{error}</p>".encode()
            )
        # Shut down server after handling request
        threading.Thread(target=self.server.shutdown).start()

    def log_message(self, format, *args):
        pass  # Suppress HTTP server logs


def main():
    client_id = config.FITBIT_CLIENT_ID
    client_secret = config.FITBIT_CLIENT_SECRET

    # Build authorization URL
    auth_params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPES,
        "expires_in": "604800",  # 1 week
    }
    auth_url = f"{AUTHORIZE_URL}?{urlencode(auth_params)}"

    print("Opening browser for Fitbit authorization...")
    print(f"If the browser doesn't open, visit:\n{auth_url}\n")

    # Start local server to receive callback
    server = HTTPServer(("127.0.0.1", 8080), _CallbackHandler)
    webbrowser.open(auth_url)
    server.handle_request()  # Handle exactly one request

    if not _auth_code:
        print("ERROR: No authorization code received.")
        return

    print("Authorization code received. Exchanging for tokens...")

    # Exchange code for tokens
    token_data = {
        "client_id": client_id,
        "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI,
        "code": _auth_code,
    }

    # Use Basic auth if client_secret is available, otherwise just client_id
    if client_secret:
        auth = (client_id, client_secret)
    else:
        auth = (client_id, "")

    resp = requests.post(
        TOKEN_URL,
        data=token_data,
        auth=auth,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )

    if resp.status_code != 200:
        print(f"ERROR: Token exchange failed ({resp.status_code}):")
        print(resp.text)
        return

    tokens = resp.json()
    token_store = {
        "access_token": tokens["access_token"],
        "refresh_token": tokens["refresh_token"],
        "expires_at": time.time() + tokens.get("expires_in", 28800),
        "user_id": tokens.get("user_id", ""),
        "token_type": tokens.get("token_type", "Bearer"),
    }

    # Atomic write: write to .tmp, then rename
    tmp_path = str(config.FITBIT_TOKEN_FILE) + ".tmp"
    with open(tmp_path, "w") as f:
        json.dump(token_store, f, indent=2)
    os.rename(tmp_path, str(config.FITBIT_TOKEN_FILE))

    print(f"\nTokens saved to {config.FITBIT_TOKEN_FILE}")
    print("Setup complete! You can now run the pipeline.")


if __name__ == "__main__":
    main()

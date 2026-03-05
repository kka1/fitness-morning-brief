"""One-time Withings OAuth2 setup — run this once to authorize and save tokens."""

import json
import os
import time
import threading
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse, urlencode

import requests

import config

AUTHORIZE_URL = "https://account.withings.com/oauth2_user/authorize2"
TOKEN_URL = "https://wbsapi.withings.net/v2/oauth2"
REDIRECT_URI = "http://localhost:8888/callback"
SCOPE = "user.metrics"

# Will be set by the callback handler
_auth_code = None


class _CallbackHandler(BaseHTTPRequestHandler):
    """Handles the OAuth callback from Withings."""

    def do_GET(self):
        global _auth_code
        query = parse_qs(urlparse(self.path).query)
        _auth_code = query.get("code", [None])[0]

        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        if _auth_code:
            self.wfile.write(
                b"<h1>Withings authorization successful!</h1>"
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
    client_id = config.WITHINGS_CLIENT_ID
    client_secret = config.WITHINGS_CLIENT_SECRET

    # Build authorization URL
    auth_params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPE,
        "state": "withings_setup",
    }
    auth_url = f"{AUTHORIZE_URL}?{urlencode(auth_params)}"

    print("Opening browser for Withings authorization...")
    print(f"If the browser doesn't open, visit:\n{auth_url}\n")

    # Start local server to receive callback (port 8888 to avoid Fitbit's 8080)
    server = HTTPServer(("localhost", 8888), _CallbackHandler)
    webbrowser.open(auth_url)
    server.handle_request()  # Handle exactly one request

    if not _auth_code:
        print("ERROR: No authorization code received.")
        return

    # Exchange code IMMEDIATELY — Withings auth codes expire in 30 seconds!
    print("Authorization code received. Exchanging for tokens (30s expiry)...")

    # Withings uses form-encoded POST to /v2/oauth2 with action=requesttoken
    token_data = {
        "action": "requesttoken",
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

    result = resp.json()

    # Withings wraps responses in {"status": 0, "body": {...}}
    if result.get("status") != 0:
        print(f"ERROR: Withings API error (status={result.get('status')}):")
        print(result)
        return

    body = result["body"]
    withings_tokens = {
        "access_token": body["access_token"],
        "refresh_token": body["refresh_token"],
        "expires_at": time.time() + body["expires_in"],
        "userid": str(body.get("userid", "")),
    }

    # Read existing token_store.json to preserve Fitbit tokens
    token_path = str(config.FITBIT_TOKEN_FILE)
    existing = {}
    if os.path.exists(token_path):
        with open(token_path) as f:
            existing = json.load(f)

    # Add Withings tokens under "withings" key
    existing["withings"] = withings_tokens

    # Atomic write: write to .tmp, then rename
    tmp_path = token_path + ".tmp"
    with open(tmp_path, "w") as f:
        json.dump(existing, f, indent=2)
    os.rename(tmp_path, token_path)

    print(f"\nWithings tokens saved to {config.FITBIT_TOKEN_FILE}")
    print(f"User ID: {withings_tokens['userid']}")
    print("Setup complete! Withings body composition data is now available.")


if __name__ == "__main__":
    main()

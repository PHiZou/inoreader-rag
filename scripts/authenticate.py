"""OAuth 2.0 authentication flow for the Inoreader API.

Run this once to get your access and refresh tokens.
Tokens are saved to .tokens.json and auto-refreshed by other scripts.

Usage:
    python scripts/authenticate.py
"""

import warnings
warnings.filterwarnings("ignore", message=".*urllib3 v2 only supports OpenSSL.*", category=UserWarning)

import json
import os
import sys
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import Optional
from urllib.parse import urlparse, parse_qs

import requests
from dotenv import load_dotenv

load_dotenv()

APP_ID = os.getenv("INOREADER_APP_ID")
APP_KEY = os.getenv("INOREADER_APP_KEY")
REDIRECT_URI = "http://localhost:8080/oauth/redirect"
TOKEN_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".tokens.json")

AUTH_URL = "https://www.inoreader.com/oauth2/auth"
TOKEN_URL = "https://www.inoreader.com/oauth2/token"
SCOPE = "read"


class OAuthCallbackHandler(BaseHTTPRequestHandler):
    """Handle the OAuth redirect callback."""
    
    auth_code = None
    
    def do_GET(self):
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        
        if "code" in params:
            OAuthCallbackHandler.auth_code = params["code"][0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"""
                <html><body style="font-family: sans-serif; text-align: center; padding: 50px;">
                <h2>Authentication successful!</h2>
                <p>You can close this tab and return to the terminal.</p>
                </body></html>
            """)
        else:
            error = params.get("error", ["unknown"])[0]
            self.send_response(400)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(f"<html><body><h2>Error: {error}</h2></body></html>".encode())
    
    def log_message(self, format, *args):
        pass  # Suppress default logging


def save_tokens(access_token: str, refresh_token: str, expires_in: int = 0):
    """Save tokens to .tokens.json file."""
    data = {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_in": expires_in,
    }
    with open(TOKEN_FILE, "w") as f:
        json.dump(data, f, indent=2)
    print(f"Tokens saved to {TOKEN_FILE}")


def load_tokens() -> Optional[dict]:
    """Load tokens from .tokens.json file."""
    if not os.path.exists(TOKEN_FILE):
        return None
    with open(TOKEN_FILE) as f:
        return json.load(f)


def refresh_access_token(refresh_token: str) -> Optional[dict]:
    """Use refresh token to get a new access token."""
    resp = requests.post(TOKEN_URL, data={
        "client_id": APP_ID,
        "client_secret": APP_KEY,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    })
    
    if resp.status_code == 200:
        data = resp.json()
        save_tokens(
            data["access_token"],
            data.get("refresh_token", refresh_token),
            data.get("expires_in", 0),
        )
        return data
    else:
        print(f"Token refresh failed: {resp.status_code} - {resp.text}")
        return None


def get_access_token() -> Optional[str]:
    """Get a valid access token, refreshing if needed.
    
    Call this from other scripts to get the current token.
    """
    tokens = load_tokens()
    if not tokens:
        print("No tokens found. Run `python scripts/authenticate.py` first.")
        return None
    
    # Try the current token first by making a test request
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    test = requests.get(
        "https://www.inoreader.com/reader/api/0/user-info",
        headers=headers,
    )
    
    if test.status_code == 200:
        return tokens["access_token"]
    
    # Token expired, try to refresh
    print("Access token expired, refreshing...")
    refreshed = refresh_access_token(tokens["refresh_token"])
    if refreshed:
        return refreshed["access_token"]
    
    print("Token refresh failed. Run `python scripts/authenticate.py` again.")
    return None


def main():
    if not APP_ID or not APP_KEY:
        print("Error: INOREADER_APP_ID and INOREADER_APP_KEY must be set in .env")
        print("Register an app at: https://www.inoreader.com/developers/register-app")
        sys.exit(1)
    
    # Build the authorization URL
    auth_params = {
        "client_id": APP_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPE,
        "state": "inoreader_rag",
    }
    auth_url = AUTH_URL + "?" + "&".join(f"{k}={v}" for k, v in auth_params.items())
    
    print("Opening browser for Inoreader authorization...")
    print(f"If the browser doesn't open, visit:\n{auth_url}\n")
    webbrowser.open(auth_url)
    
    # Start local server to catch the callback
    server = HTTPServer(("localhost", 8080), OAuthCallbackHandler)
    print("Waiting for authorization callback on http://localhost:8080...")
    
    while OAuthCallbackHandler.auth_code is None:
        server.handle_request()
    
    auth_code = OAuthCallbackHandler.auth_code
    print(f"Authorization code received.")
    
    # Exchange code for tokens
    print("Exchanging code for access token...")
    resp = requests.post(TOKEN_URL, data={
        "client_id": APP_ID,
        "client_secret": APP_KEY,
        "grant_type": "authorization_code",
        "code": auth_code,
        "redirect_uri": REDIRECT_URI,
    })
    
    if resp.status_code != 200:
        print(f"Token exchange failed: {resp.status_code}")
        print(resp.text)
        sys.exit(1)
    
    data = resp.json()
    save_tokens(
        data["access_token"],
        data["refresh_token"],
        data.get("expires_in", 0),
    )
    
    # Verify by fetching user info
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    user_info = requests.get(
        "https://www.inoreader.com/reader/api/0/user-info",
        headers=headers,
    ).json()
    
    print(f"\nAuthenticated as: {user_info.get('userName', 'Unknown')}")
    print(f"User ID: {user_info.get('userId', 'Unknown')}")
    print("\nYou're all set! Next step: python scripts/list_feeds.py")


if __name__ == "__main__":
    main()

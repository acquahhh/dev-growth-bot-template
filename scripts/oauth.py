"""Sign-in flows for LinkedIn and TikTok, shared by the setup and auth scripts.
They open your browser; you approve; you paste back the address you land on."""
import secrets
import webbrowser
from urllib.parse import parse_qs, urlencode, urlparse

from getpass import getpass

import requests


def clean(value: str) -> str:
    """Remove spaces, quotes and invisible characters a Windows paste can add."""
    return "".join(ch for ch in value.strip().strip('"\'') if ch.isprintable() and not ch.isspace())


def _ask_for_code(url: str, state: str) -> str:
    print("\nOpening your browser. After you approve, you land on a page that may not load.")
    print("That's fine: copy the FULL address from the address bar and paste it here.\n")
    print(url, "\n")
    webbrowser.open(url)
    q = parse_qs(urlparse(input("Paste the address: ").strip()).query)
    if q.get("state", [""])[0] != state:
        raise SystemExit("That address doesn't match this sign-in. Start again.")
    if "code" not in q:
        raise SystemExit(f"No code in that address: {q.get('error_description', q)}")
    return q["code"][0]


def linkedin_connect(client_id: str, client_secret: str,
                     redirect: str = "http://localhost:8000/callback") -> dict:
    state = secrets.token_urlsafe(16)
    code = _ask_for_code("https://www.linkedin.com/oauth/v2/authorization?" + urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect,
        "state": state, "scope": "openid profile w_member_social",
    }), state)
    for attempt in range(3):
        tok = requests.post("https://www.linkedin.com/oauth/v2/accessToken", timeout=30, data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": redirect,
            "client_id": client_id, "client_secret": client_secret,
        }).json()
        if "access_token" in tok or tok.get("error") != "invalid_client" or attempt == 2:
            break
        print("\nLinkedIn says the Client Secret is wrong (the Client ID is fine).")
        print("On the Auth tab, click the copy icon next to 'Primary Client Secret' again.")
        client_secret = clean(getpass("  Paste the Client Secret again (right-click to paste, hidden): "))
        print(f"  got {len(client_secret)} characters")
    if "access_token" not in tok:
        raise SystemExit(f"LinkedIn refused: {tok}\n"
                         "If it says invalid_client: on the Auth tab click 'Generate a new Client Secret',\n"
                         "copy it, and run the script again.")
    me = requests.get("https://api.linkedin.com/v2/userinfo", timeout=30,
                      headers={"Authorization": f"Bearer {tok['access_token']}"}).json()
    print(f"Connected LinkedIn as {me.get('name', 'you')}. Token lasts {tok.get('expires_in', 0) // 86400} days.")
    return {"LINKEDIN_ACCESS_TOKEN": tok["access_token"],
            "LINKEDIN_PERSON_URN": f"urn:li:person:{me['sub']}"}


def tiktok_connect(client_key: str, client_secret: str, redirect: str) -> dict:
    state = secrets.token_urlsafe(16)
    code = _ask_for_code("https://www.tiktok.com/v2/auth/authorize/?" + urlencode({
        "client_key": client_key, "response_type": "code", "redirect_uri": redirect,
        "scope": "user.info.basic,video.publish", "state": state,
    }), state)
    tok = requests.post("https://open.tiktokapis.com/v2/oauth/token/", timeout=30, data={
        "client_key": client_key, "client_secret": client_secret, "code": code,
        "grant_type": "authorization_code", "redirect_uri": redirect,
    }).json()
    if "refresh_token" not in tok:
        raise SystemExit(f"TikTok refused: {tok}")
    print("Connected TikTok.")
    return {"TIKTOK_REFRESH_TOKEN": tok["refresh_token"]}

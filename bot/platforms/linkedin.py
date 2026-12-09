"""LinkedIn via the official Posts API (product: "Share on LinkedIn",
scope w_member_social).

Reading/answering comments on a *personal* profile needs the r_member_social
scope, which LinkedIn only grants to approved partners. If your app has it,
replies work; otherwise the bot logs it and skips (posting still works)."""
import logging
import os
from urllib.parse import quote

import requests

NAME = "linkedin"
log = logging.getLogger("bot")
API = "https://api.linkedin.com/rest"


_version = None  # the LinkedIn API version that works, found on the first call


def _headers(version: str | None = None) -> dict:
    return {
        "Authorization": f"Bearer {os.environ['LINKEDIN_ACCESS_TOKEN']}",
        "LinkedIn-Version": version or _version or _candidate_versions()[0],
        "X-Restli-Protocol-Version": "2.0.0",
        "Content-Type": "application/json",
    }


def _candidate_versions() -> list[str]:
    """LinkedIn versions are monthly (YYYYMM) and each is retired after about a year.
    Try LINKEDIN_VERSION if set, then this month going back 11 months."""
    from datetime import date
    d = date.today()
    out = [os.environ["LINKEDIN_VERSION"]] if os.getenv("LINKEDIN_VERSION") else []
    y, m = d.year, d.month
    for _ in range(12):
        out.append(f"{y}{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def _api(method: str, url: str, **kw) -> requests.Response:
    """A call to the versioned API that moves to an accepted version if LinkedIn
    says ours is too new (not released yet) or retired (426)."""
    global _version
    for v in ([_version] if _version else _candidate_versions()):
        r = requests.request(method, url, headers=_headers(v), timeout=kw.pop("timeout", 30), **kw)
        bad_version = r.status_code == 426 or (r.status_code == 400 and "VERSION" in r.text.upper())
        if not bad_version:
            _version = v
            return r
    r.raise_for_status()
    return r


def configured() -> bool:
    return bool(os.getenv("LINKEDIN_ACCESS_TOKEN") and os.getenv("LINKEDIN_PERSON_URN"))


def _upload_image(path) -> str:
    me = os.environ["LINKEDIN_PERSON_URN"]
    r = _api("POST", f"{API}/images?action=initializeUpload",
                      json={"initializeUploadRequest": {"owner": me}})
    r.raise_for_status()
    value = r.json()["value"]
    with open(path, "rb") as f:
        up = requests.put(value["uploadUrl"], data=f.read(), timeout=120,
                          headers={"Authorization": _headers()["Authorization"]})
    up.raise_for_status()
    return value["image"]


def post(content: dict, video_path=None, images=None) -> dict:
    body = {
        "author": os.environ["LINKEDIN_PERSON_URN"],
        "commentary": _escape(content["linkedin_post"]),
        "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    uploaded = []
    for image in (images or [])[:9]:
        try:
            uploaded.append({"id": _upload_image(image["path"]), "altText": image["alt"][:4086]})
        except Exception as e:
            log.warning("linkedin: image upload failed (%s), skipping that image", e)
    if len(uploaded) == 1:
        body["content"] = {"media": uploaded[0]}
    elif uploaded:
        body["content"] = {"multiImage": {"images": uploaded}}
    r = _api("POST", f"{API}/posts", json=body)
    if r.status_code == 401:
        raise RuntimeError("LinkedIn token expired (they last 60 days). Re-run scripts/setup_secrets.py.")
    if r.status_code >= 400:
        raise RuntimeError(f"LinkedIn {r.status_code}: {r.text[:400]}")
    return {"id": r.headers["x-restli-id"], "text": content["linkedin_post"]}


def _escape(text: str) -> str:
    # LinkedIn "little text" format reserves these characters
    for ch in "\\|{}@[]()<>#*_~":
        text = text.replace(ch, "\\" + ch)
    # ...but keep hashtags working
    return text.replace("\\#", "#")


def fetch_comments(record: dict) -> list[dict]:
    urn = quote(record["id"], safe="")
    r = _api("GET", f"{API}/socialActions/{urn}/comments")
    if r.status_code == 403:
        raise PermissionError("LinkedIn app lacks r_member_social; comment replies unavailable.")
    r.raise_for_status()
    me = os.environ["LINKEDIN_PERSON_URN"]
    out = []
    for c in r.json().get("elements", []):
        if c.get("actor") == me or c.get("parentComment"):
            continue
        out.append({"id": c.get("commentUrn") or c.get("$URN") or c["id"],
                    "text": c.get("message", {}).get("text", ""), "author": "a LinkedIn member"})
    return out


def reply(record: dict, comment: dict, text: str) -> None:
    urn = quote(record["id"], safe="")
    body = {
        "actor": os.environ["LINKEDIN_PERSON_URN"],
        "object": record["id"],
        "parentComment": comment["id"],
        "message": {"text": text},
    }
    r = _api("POST", f"{API}/socialActions/{urn}/comments", json=body)
    r.raise_for_status()


def check() -> str:
    """Signs in without posting. Returns who we're signed in as."""
    r = requests.get("https://api.linkedin.com/v2/userinfo", timeout=30,
                     headers={"Authorization": f"Bearer {os.environ['LINKEDIN_ACCESS_TOKEN']}"})
    if r.status_code == 401:
        raise RuntimeError("token expired or wrong (they last 60 days): re-run scripts/setup_secrets.py")
    r.raise_for_status()
    return f"signed in as {r.json().get('name', 'your profile')}"

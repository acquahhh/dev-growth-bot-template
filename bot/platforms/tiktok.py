"""TikTok via the official Content Posting API (Direct Post, scope video.publish).

Until TikTok audits your app, posts can only be private (SELF_ONLY). After the
audit they go public. TikTok offers no API to read or answer comments on your
own videos, so comment replies are not possible on TikTok."""
import os

import requests

from ..state import get_token, set_token

NAME = "tiktok"
API = "https://open.tiktokapis.com/v2"


def configured() -> bool:
    return bool(os.getenv("TIKTOK_CLIENT_KEY") and get_token("TIKTOK_REFRESH_TOKEN"))


def _access_token() -> str:
    r = requests.post(f"{API}/oauth/token/", timeout=30, data={
        "client_key": os.environ["TIKTOK_CLIENT_KEY"],
        "client_secret": os.environ["TIKTOK_CLIENT_SECRET"],
        "grant_type": "refresh_token",
        "refresh_token": get_token("TIKTOK_REFRESH_TOKEN"),
    })
    r.raise_for_status()
    data = r.json()
    if "access_token" not in data:
        raise RuntimeError(f"TikTok token refresh failed: {data}")
    if data.get("refresh_token") and data["refresh_token"] != get_token("TIKTOK_REFRESH_TOKEN"):
        set_token("TIKTOK_REFRESH_TOKEN", data["refresh_token"])  # workflow saves it back to secrets
    return data["access_token"]


def post(content: dict, video_path=None, images=None) -> dict:
    if video_path is None:
        raise ValueError("TikTok needs a video")
    token = _access_token()
    auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"}

    info = requests.post(f"{API}/post/publish/creator_info/query/", headers=auth, timeout=30).json()["data"]
    options = info.get("privacy_level_options", ["SELF_ONLY"])
    privacy = "PUBLIC_TO_EVERYONE" if "PUBLIC_TO_EVERYONE" in options else "SELF_ONLY"

    size = os.path.getsize(video_path)
    # one chunk up to 64 MB (our slide videos are far smaller); otherwise 10 MB chunks
    chunk = size if size <= 64 * 1024 * 1024 else 10 * 1024 * 1024
    chunks = size // chunk
    init = requests.post(f"{API}/post/publish/video/init/", headers=auth, timeout=30, json={
        "post_info": {
            "title": content["tiktok_caption"][:2200],
            "privacy_level": privacy,
            "disable_comment": False,
            "disable_duet": False,
            "disable_stitch": False,
            "video_cover_timestamp_ms": 500,
        },
        "source_info": {"source": "FILE_UPLOAD", "video_size": size,
                        "chunk_size": chunk, "total_chunk_count": chunks},
    })
    init.raise_for_status()
    data = init.json()["data"]

    with open(video_path, "rb") as f:
        for i in range(chunks):
            start = i * chunk
            end = size - 1 if i == chunks - 1 else start + chunk - 1
            f.seek(start)
            part = f.read(end - start + 1)
            up = requests.put(data["upload_url"], data=part, timeout=120, headers={
                "Content-Type": "video/mp4",
                "Content-Length": str(len(part)),
                "Content-Range": f"bytes {start}-{end}/{size}",
            })
            up.raise_for_status()
    return {"id": data["publish_id"], "privacy": privacy, "text": content["tiktok_caption"]}


def fetch_comments(record: dict) -> list[dict]:
    raise NotImplementedError("TikTok has no API for replying to comments on your own videos.")


def reply(record: dict, comment: dict, text: str) -> None:
    raise NotImplementedError


def check() -> str:
    """Signs in without posting. Returns who we're signed in as and whether posts can be public."""
    token = _access_token()
    auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"}
    r = requests.post(f"{API}/post/publish/creator_info/query/", headers=auth, timeout=30).json()
    if r.get("error", {}).get("code", "ok") != "ok":
        raise RuntimeError(r["error"].get("message") or r["error"]["code"])
    info = r["data"]
    public = "PUBLIC_TO_EVERYONE" in info.get("privacy_level_options", [])
    return (f"signed in as @{info.get('creator_username', '?')}; posts will be "
            + ("public" if public else "private (only you) until TikTok approves your app"))

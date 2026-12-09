"""X (Twitter) via the official API v2.

Posting works on X's lowest paid/free write access. Reading replies (needed for
comment replies) uses recent search, which needs the paid Basic tier or
pay-per-use credits. Without it, reply checks are skipped with a warning."""
import logging
import os

import requests
import tweepy

log = logging.getLogger("bot")

NAME = "x"


def _client() -> tweepy.Client:
    return tweepy.Client(
        bearer_token=os.getenv("X_BEARER_TOKEN"),
        consumer_key=os.environ["X_API_KEY"],
        consumer_secret=os.environ["X_API_SECRET"],
        access_token=os.environ["X_ACCESS_TOKEN"],
        access_token_secret=os.environ["X_ACCESS_TOKEN_SECRET"],
    )


def configured() -> bool:
    return all(os.getenv(k) for k in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET"))


def _upload_image(path) -> str | None:
    """Uploads a screenshot with the v2 media endpoint. Returns a media id."""
    from requests_oauthlib import OAuth1  # installed with tweepy

    auth = OAuth1(os.environ["X_API_KEY"], os.environ["X_API_SECRET"],
                  os.environ["X_ACCESS_TOKEN"], os.environ["X_ACCESS_TOKEN_SECRET"])
    with open(path, "rb") as f:
        r = requests.post("https://api.x.com/2/media/upload", auth=auth, timeout=60,
                          files={"media": f}, data={"media_category": "tweet_image"})
    r.raise_for_status()
    media_id = r.json()["data"]["id"]
    return media_id


def post(content: dict, video_path=None, images=None) -> dict:
    media_ids = []
    for image in (images or [])[:4]:  # X allows 4 images per post
        try:
            media_ids.append(_upload_image(image["path"]))
        except Exception as e:  # still post the text if an image upload fails
            log.warning("x: image upload failed (%s), skipping that image", e)
    media_ids = media_ids or None
    resp = _client().create_tweet(text=content["x_post"], media_ids=media_ids)
    tweet_id = resp.data["id"]
    return {"id": tweet_id, "text": content["x_post"]}


def fetch_comments(record: dict) -> list[dict]:
    """Replies to our tweet, from other people."""
    client = _client()
    me = client.get_me(user_auth=True).data
    resp = client.search_recent_tweets(
        query=f"conversation_id:{record['id']} -from:{me.username} -is:retweet",
        tweet_fields=["author_id", "in_reply_to_user_id"],
        expansions=["author_id"],
        max_results=50,
        user_auth=True,
    )
    users = {u.id: u.username for u in (resp.includes or {}).get("users", [])}
    return [
        {"id": t.id, "text": t.text, "author": users.get(t.author_id, "someone")}
        for t in (resp.data or [])
        if str(t.in_reply_to_user_id) == str(me.id)  # direct replies to us only
    ]


def reply(record: dict, comment: dict, text: str) -> None:
    _client().create_tweet(text=text[:280], in_reply_to_tweet_id=comment["id"])


def check() -> str:
    """Signs in without posting. Returns who we're signed in as."""
    me = _client().get_me(user_auth=True).data
    return f"signed in as @{me.username}"

"""Small JSON-file state: what was posted, which comments were answered,
and OAuth tokens that rotate (TikTok refresh tokens)."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HISTORY_FILE = ROOT / "state" / "history.json"
TOKENS_FILE = ROOT / ".tokens.json"  # never committed (see .gitignore)


def _load(path: Path, default):
    if path.exists():
        return json.loads(path.read_text())
    return default


def _save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    os.replace(tmp, path)


class State:
    def __init__(self):
        self.data = _load(HISTORY_FILE, {"posts": [], "replied": []})

    # ---- posts --------------------------------------------------------------
    def add_post(self, record: dict) -> None:
        self.data["posts"].append(record)
        self.save()

    def recent_topics(self, n: int = 25) -> list[str]:
        return [p["topic"] for p in self.data["posts"][-n:]]

    def next_pillar(self, pillars: list[str]) -> str:
        used = [p.get("pillar") for p in self.data["posts"]]
        # pick the pillar used least recently
        def last_used(p):
            return max((i for i, u in enumerate(used) if u == p), default=-1)
        return min(pillars, key=last_used)

    def recent_posts(self, days: int) -> list[dict]:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        return [p for p in self.data["posts"]
                if datetime.fromisoformat(p["created_at"]) >= cutoff]

    def already_posted_slot(self, slot_key: str) -> bool:
        return any(p.get("slot") == slot_key for p in self.data["posts"])

    # ---- replies -----------------------------------------------------------
    def has_replied(self, comment_id: str) -> bool:
        return comment_id in self.data["replied"]

    def mark_replied(self, comment_id: str) -> None:
        self.data["replied"].append(comment_id)
        self.data["replied"] = self.data["replied"][-2000:]
        self.save()

    def save(self) -> None:
        _save(HISTORY_FILE, self.data)


def get_token(name: str) -> str | None:
    """Rotated tokens in .tokens.json win over the environment variable."""
    return _load(TOKENS_FILE, {}).get(name) or os.getenv(name)


def set_token(name: str, value: str) -> None:
    tokens = _load(TOKENS_FILE, {})
    tokens[name] = value
    _save(TOKENS_FILE, tokens)

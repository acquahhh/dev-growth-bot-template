"""Reconnect TikTok. Run on your own computer:

    python scripts/tiktok_auth.py

Easiest: run scripts/setup_secrets.py instead, which also saves the result
to GitHub. This one only prints the value."""
import os
import sys

from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(__file__))
from oauth import tiktok_connect  # noqa: E402

load_dotenv()
values = tiktok_connect(os.environ["TIKTOK_CLIENT_KEY"], os.environ["TIKTOK_CLIENT_SECRET"],
                        os.environ["TIKTOK_REDIRECT_URI"])
print("\nAdd this as a GitHub secret (and to .env for local runs):\n")
for k, v in values.items():
    print(f"{k}={v}")

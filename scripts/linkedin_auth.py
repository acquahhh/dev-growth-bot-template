"""Reconnect LinkedIn (its tokens last 60 days). Run on your own computer:

    python scripts/linkedin_auth.py

Easiest: run scripts/setup_secrets.py instead, which also saves the result
to GitHub. This one only prints the values."""
import os
import sys

from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(__file__))
from oauth import linkedin_connect  # noqa: E402

load_dotenv()
values = linkedin_connect(os.environ["LINKEDIN_CLIENT_ID"], os.environ["LINKEDIN_CLIENT_SECRET"],
                          os.getenv("LINKEDIN_REDIRECT_URI", "http://localhost:8000/callback"))
print("\nAdd these as GitHub secrets (and to .env for local runs):\n")
for k, v in values.items():
    print(f"{k}={v}")

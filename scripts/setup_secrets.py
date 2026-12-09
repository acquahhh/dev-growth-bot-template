"""One-command setup: asks for each key (typing is hidden), checks it works,
runs the LinkedIn and TikTok sign-ins, and saves everything as GitHub secrets
on your repo. Run it on your own computer, in the repo folder:

    pip install -r requirements.txt
    python scripts/setup_secrets.py

Needs the GitHub CLI, signed in once:  winget install GitHub.cli ; gh auth login
Press Enter on any question to skip that platform; run the script again later
to add it. Values never go to the screen, to a file, or anywhere but GitHub."""
import os
import shutil
import subprocess
import sys
from getpass import getpass

sys.path.insert(0, os.path.dirname(__file__))
from oauth import clean, linkedin_connect, tiktok_connect  # noqa: E402

def _detect_repo() -> str:
    """owner/name of the GitHub repo this folder was cloned from (your own copy)."""
    if os.getenv("BOT_REPO"):
        return os.environ["BOT_REPO"]
    try:
        url = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True,
                             cwd=os.path.dirname(os.path.abspath(__file__))).stdout.strip()
    except OSError:
        url = ""
    if "github.com" not in url:
        raise SystemExit("Run this inside your own copy of the bot (git clone https://github.com/<you>/<repo>),\n"
                         "or set BOT_REPO=<you>/<repo> first.")
    return url.split("github.com", 1)[1].lstrip(":/").removesuffix(".git").rstrip("/")


REPO = _detect_repo()
saved: list[str] = []


def find_gh() -> str | None:
    """gh on PATH, or where winget installs it (a PowerShell window opened before
    the install doesn't see it on PATH until it's reopened)."""
    found = shutil.which("gh")
    if found:
        return found
    for base in (os.getenv("ProgramFiles"), os.getenv("ProgramFiles(x86)"), os.getenv("LOCALAPPDATA")):
        for sub in ("GitHub CLI", r"Programs\GitHub CLI"):
            exe = os.path.join(base or "", sub, "gh.exe")
            if base and os.path.exists(exe):
                return exe
    return None


GH = find_gh()


def gh(*args, value=None) -> subprocess.CompletedProcess:
    return subprocess.run([GH, *args], input=value, text=True, capture_output=True)


def save(name: str, value: str) -> None:
    # the value goes through stdin, so it never appears in the process list
    r = gh("secret", "set", name, "--repo", REPO, value=value)
    if r.returncode != 0:
        raise SystemExit(f"Couldn't save {name}: {r.stderr.strip()}")
    saved.append(name)
    print(f"  ✓ saved {name}")


def secret(prompt: str) -> str:
    value = clean(getpass(f"  {prompt} (hidden, right-click to paste, Enter to skip): "))
    if value:
        print(f"    got {len(value)} characters")
    return value


def heading(title: str, where: str) -> None:
    print(f"\n=== {title} ===\n{where}\n")


def gemini_step() -> None:
    heading("1. Google Gemini (writes the posts) - FREE",
            "Go to https://aistudio.google.com/apikey , sign in with Google, click 'Create API key',\n"
            "and copy it. No card needed. (Free tier: Google may use what the bot sends to improve\n"
            "its products, so keep using demo data in screenshots.)")
    key = secret("GEMINI_API_KEY")
    if not key:
        return
    import requests
    r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                     headers={"x-goog-api-key": key}, timeout=30)
    if r.status_code != 200:
        raise SystemExit(f"  Google rejected that key ({r.status_code}). Copy it again from AI Studio.")
    print("  key works")
    save("GEMINI_API_KEY", key)


def anthropic_step() -> None:
    heading("Optional: Claude (better writing, paid)",
            "Only if you have API credit: https://console.anthropic.com/settings/keys\n"
            "Already saved earlier? Press Enter to keep it. To use Claude, set model: claude-opus-5-5 in config.yaml.")
    key = secret("ANTHROPIC_API_KEY")
    if not key:
        return
    import anthropic
    try:
        anthropic.Anthropic(api_key=key).models.retrieve("claude-opus-5-5")
    except anthropic.AuthenticationError:
        raise SystemExit("  That key was rejected. Copy it again from the console.")
    print("  key works")
    save("ANTHROPIC_API_KEY", key)


def x_step() -> None:
    heading("2. X / Twitter",
            "developer.x.com > Projects & Apps > your app:\n"
            " - User authentication settings: App permissions = Read and write\n"
            " - Keys and tokens: API Key and Secret, then generate Access Token and Secret\n"
            "   (generate the access token AFTER setting Read and write).")
    vals = {k: secret(k) for k in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET")}
    if not all(vals.values()):
        print("  skipped X (all four are needed)")
        return
    import tweepy
    try:
        me = tweepy.Client(consumer_key=vals["X_API_KEY"], consumer_secret=vals["X_API_SECRET"],
                           access_token=vals["X_ACCESS_TOKEN"],
                           access_token_secret=vals["X_ACCESS_TOKEN_SECRET"]).get_me(user_auth=True)
        print(f"  connected as @{me.data.username}")
    except tweepy.Unauthorized:
        raise SystemExit("  X rejected those keys. Check you copied all four.")
    except tweepy.TweepyException as e:
        print(f"  couldn't verify ({e}); saving anyway")
    for k, v in vals.items():
        save(k, v)
    bearer = secret("X_BEARER_TOKEN (optional, needed to read replies)")
    if bearer:
        save("X_BEARER_TOKEN", bearer)


def linkedin_step() -> None:
    heading("3. LinkedIn",
            "linkedin.com/developers/apps > Create app (needs a LinkedIn Page; any page you manage works).\n"
            "Products tab: add 'Share on LinkedIn' and 'Sign In with LinkedIn using OpenID Connect'.\n"
            "Auth tab: add redirect URL  http://localhost:8000/callback  and copy Client ID / Secret.")
    cid = secret("LinkedIn Client ID")
    if not cid:
        return
    csec = secret("LinkedIn Client Secret")
    for k, v in linkedin_connect(cid, csec).items():
        save(k, v)
    print("  LinkedIn logins last 60 days. Re-run this script then (skip the other steps).")


def tiktok_step() -> None:
    heading("4. TikTok",
            "developers.tiktok.com > Manage apps > Connect an app.\n"
            "Add products 'Login Kit' and 'Content Posting API' (turn on Direct Post),\n"
            "scopes user.info.basic + video.publish, and a redirect URI (any https page you own,\n"
            "e.g. your GitHub Pages portfolio). Posts stay private until TikTok approves the app.")
    key = secret("TikTok Client Key")
    if not key:
        return
    sec = secret("TikTok Client Secret")
    redirect = input("  Redirect URI exactly as registered: ").strip()
    for k, v in tiktok_connect(key, sec, redirect).items():
        save(k, v)
    save("TIKTOK_CLIENT_KEY", key)
    save("TIKTOK_CLIENT_SECRET", sec)
    heading("TikTok token refresh (optional)",
            "TikTok's login token changes over time. To let the bot save the new one itself, create a\n"
            "fine-grained token at https://github.com/settings/personal-access-tokens/new with\n"
            f"access to {REPO} only and permission 'Secrets: Read and write'.")
    pat = secret("GH_PAT")
    if pat:
        save("GH_PAT", pat)


def main() -> None:
    if not GH:
        raise SystemExit("Install the GitHub CLI first: winget install GitHub.cli\n"
                         "Then close this window, open a new PowerShell, and run: gh auth login")
    if gh("auth", "status").returncode != 0:
        print("You're not signed in to GitHub yet. Signing in now (follow the prompts)...\n")
        subprocess.run([GH, "auth", "login", "--hostname", "github.com", "--git-protocol", "https", "--web"])
        if gh("auth", "status").returncode != 0:
            raise SystemExit("Still not signed in. Run: gh auth login")
    print(f"Saving secrets to {REPO}. Press Enter on any question to skip it.")
    for step in (gemini_step, x_step, linkedin_step, tiktok_step, anthropic_step):
        step()
    print(f"\nDone. Saved: {', '.join(saved) or 'nothing'}")
    platform_saved = any(k.startswith(("X_", "LINKEDIN_", "TIKTOK_")) for k in saved)
    if platform_saved:
        question, command = "Check the connections now (signs in, posts nothing)?", "check"
    elif {"GEMINI_API_KEY", "ANTHROPIC_API_KEY"} & set(saved):
        question, command = "Run a test now (writes a post, publishes nothing)?", "post --dry-run --with-code"
    else:
        return
    if input(f"\n{question} [Y/n] ").strip().lower() != "n":
        r = gh("workflow", "run", "bot.yml", "--repo", REPO, "--ref", "main", "-f", f"command={command}")
        print("Started. Watch it at" if r.returncode == 0 else f"Couldn't start it: {r.stderr}",
              f"https://github.com/{REPO}/actions")


if __name__ == "__main__":
    main()

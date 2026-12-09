# dev-growth-bot

**A bot that posts your real developer work to LinkedIn twice a day, so recruiters
see you building, while you keep building.**

Each post is one small snippet of one of your projects ("My App build log #1",
"#2", ...) with a screenshot, and every other post shows a short piece of your real
code as an editor-style image. It never posts a whole project at once, so people
follow the series. It runs for free on GitHub Actions and keeps going until you set
`paused: true`.

Built with [Claude Code](https://claude.com/claude-code). It can also post to X and
TikTok (see the platform table below).

```
projects/<your-app>/   project.yaml (your real notes) + screenshots/ + code/
        │
        ▼  twice a day (GitHub Actions)
  AI writer (Google Gemini free tier, or Claude)
  ├─ checks the screenshot for personal data, skips it if unsafe
  ├─ scans the code excerpt for keys / emails / URLs, skips it if unsafe
  └─ writes build log #N using ONLY facts from your notes
        ├─ LinkedIn: short story + code card + screenshot
        ├─ X: short post + images                      (optional, paid API)
        └─ TikTok: vertical video with zoom-ins + music (optional)
every 4th post: a general dev post (TIL, tip, career) for variety
```

## Get your own copy (about 30 minutes)

You need: a GitHub account, a LinkedIn account, a Google account, and Python 3.11+
on your computer.

### 1. Copy this repo
Click **Use this template → Create a new repository**. Make it **Private**
(your posts history and notes live in it). Then on your computer:

```powershell
git clone https://github.com/<you>/<your-repo>
cd <your-repo>
pip install -r requirements.txt
```

### 2. Tell it about you and your projects
- `profile.yaml`: your name, skills, links, the roles you want, and how you sound.
- `projects/my-project/project.yaml`: what the project does, the stack, and real
  notes on features, decisions and hard bugs. **This is what the posts are made of.**
  Then delete the `status: paused` line. Copy the folder for each extra project.
- `projects/<name>/screenshots/`: screenshots with **demo data**, named `01-...`,
  `02-...` (used once each, in order). Optional `01-....txt` next to each one
  saying what it shows.
- `projects/<name>/code/`: optional short code excerpts (see `projects/README.md`).
- `journal.md`: a few lines a week on what you built or learned.
- `config.yaml`: `timezone` and `post_times`. If you change them, change the UTC
  times in `.github/workflows/bot.yml` too. Default: 10:00 and 17:00 in Kigali (UTC+2).

Commit and push.

### 3. Connect the AI and LinkedIn (one command)
1. **Gemini key (free, no card):** aistudio.google.com/apikey → Create API key.
2. **LinkedIn app:** linkedin.com/developers/apps → Create app.
   - LinkedIn Page: pick the default company page it offers, or create a free Page.
   - Logo: any square image.
   - **Products** tab: add **Share on LinkedIn** and **Sign In with LinkedIn using OpenID Connect**.
   - **Auth** tab: add the redirect URL `http://localhost:8000/callback`.
3. Run the setup (installs nothing on GitHub, just saves secrets to *your* repo):

   ```powershell
   winget install GitHub.cli     # once (Mac: brew install gh)
   python scripts/setup_secrets.py
   ```
   It signs you in to GitHub, asks for each key (typing is hidden, right-click to
   paste), opens LinkedIn so you can click **Allow**, then asks you to paste the
   address you land on (the page itself won't load; that's expected).
   Press Enter to skip anything you don't use.

### 4. Test, then let it run
GitHub → **Actions** → **dev-growth-bot** → **Run workflow**, with:
- `check`: signs in to everything, posts nothing.
- `post --dry-run --with-code`: writes a post and renders the images, publishes nothing.
- `post --force --only linkedin`: your first real post.

After that it posts by itself at your `post_times`.

## What each platform allows

| | Auto-post | Auto-reply to comments | Cost |
|---|---|---|---|
| **LinkedIn** | ✅ | ⚠️ Only if LinkedIn gives your app `r_member_social` (partners only); otherwise skipped | Free |
| **X** | ✅ | ✅ but reading replies costs extra | Paid API: prepaid credits, roughly $0.015/post in 2026. Check developer.x.com |
| **TikTok** | ✅ via Content Posting API; **private until TikTok approves your app** | ❌ no API | Free |
| **AI writer** | Google Gemini (default) or Claude | | Gemini free tier (Google may use the inputs to improve its products: use demo data). Claude needs API credit |

X and TikTok are off by default. Connect them with `scripts/setup_secrets.py`, then
set them to `true` under `platforms:` in `config.yaml`.

## Safety built in
- The writer may only use facts from your notes: no invented features, users or numbers,
  and it only teases features that are already built.
- Screenshots are checked for personal data; code excerpts are scanned for secrets,
  emails, phone numbers, URLs and IPs, then checked again by the AI. Anything flagged
  is never posted.
- Keys live only in GitHub secrets. The setup script never prints them or writes them to disk.
- It never reads or sends DMs.

## Maintenance
- **Every ~55 days:** LinkedIn logins expire after 60 days. Run
  `python scripts/setup_secrets.py` and redo only the LinkedIn part.
- **Weekly (5 min):** add a few screenshots and a line in `journal.md`.
- **Got the job:** set `paused: true` in `config.yaml`. 🎉

## Commands
```
python -m bot.main check                      # sign in to each connected platform, post nothing
python -m bot.main post --dry-run --with-code # write a post + images/video, publish nothing
python -m bot.main post --force --only linkedin
python -m bot.main reply                      # answer new comments (where the platform allows)
python -m bot.main run                        # stay running on your own PC / server instead of Actions
```

## Files
```
bot/main.py          commands, posting flow, duplicate-post guard
bot/generator.py     prompts and the AI writer (Gemini or Claude)
bot/projects.py      picks the project, screenshot and code excerpt
bot/codeshots.py     secret scanner + code card renderer
bot/render.py        TikTok video: zoom/pan on screenshots, code card, cross-fades
bot/music.py         original background music for each video
bot/platforms/       linkedin.py, x.py, tiktok.py (official APIs only)
scripts/             setup_secrets.py (one-command setup), sign-in helpers
```

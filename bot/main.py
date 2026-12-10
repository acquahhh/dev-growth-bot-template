"""Entry point.

  python -m bot.main post            # write + publish one post on all platforms
  python -m bot.main post --dry-run  # write it and render the video, publish nothing
  python -m bot.main reply           # answer new comments on recent bot posts
  python -m bot.main check           # sign in to each connected platform, post nothing
  python -m bot.main post --force --only x   # a real post now, on X only
  python -m bot.main run             # stay running and do both on schedule (for a VPS / PC)
"""
import argparse
import logging
import os
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from . import codeshots, generator, projects, render
from .platforms import linkedin, tiktok, x
from .state import State

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bot")

PLATFORMS = {"x": x, "linkedin": linkedin, "tiktok": tiktok}


def _slot_key(cfg: dict) -> str:
    """Identifies the current posting slot (e.g. 2026-12-08@10:00) so a
    delayed or repeated run never posts twice for the same slot."""
    tz = ZoneInfo(cfg["timezone"])
    now = datetime.now(tz)
    minutes_now = now.hour * 60 + now.minute
    def mins(t):
        h, m = map(int, t.split(":"))
        return h * 60 + m
    nearest = min(cfg["post_times"], key=lambda t: abs(mins(t) - minutes_now))
    return f"{now.date()}@{nearest}"


def _pick_code(cfg, project, state, episode, dry_run):
    """On every Nth snippet, the next code excerpt that passes the secret scan.
    Returns (path, text, note, label, paired screenshot)."""
    every = cfg.get("code_snippet_every", 0)
    if not every or episode % every:
        return None, "", "", "", None
    for path in projects.unused_code(project, state):
        text = path.read_text()
        issues = codeshots.check_code(text)
        if issues:
            log.warning("Not showing %s, it looks like it contains: %s", path.name, "; ".join(issues))
            if not dry_run:
                projects.mark_code_blocked(state, path, "; ".join(issues))
            continue
        note, screen, label = codeshots.snippet_note(path)
        return path, text, note, label, projects.screenshot_named(project, screen)
    return None, "", "", "", None


def cmd_post(cfg: dict, dry_run: bool = False, force: bool = False) -> int:
    state = State()
    slot = _slot_key(cfg)
    if state.already_posted_slot(slot) and not (force or dry_run):
        log.info("Already posted for slot %s, skipping.", slot)
        return 0

    need = "GEMINI_API_KEY" if cfg["model"].startswith("gemini:") else "ANTHROPIC_API_KEY"
    if not os.getenv(need):
        log.warning("%s isn't set, so nothing was posted. Run scripts/setup_secrets.py "
                    "or add it under Settings > Secrets and variables > Actions.", need)
        return 0

    if cfg.get("paused"):
        log.info("Bot is paused in config.yaml (congrats on the job?). Not posting.")
        return 0

    project, screenshot, episode = None, None, None
    code_path, code_text, code_label = None, "", ""
    every = cfg.get("general_post_every", 0)
    all_projects = projects.load_projects()
    general_turn = not all_projects or (every and (len(state.data["posts"]) + 1) % every == 0)

    if general_turn:
        pillar = state.next_pillar(cfg["pillars"])
        log.info("Writing a general '%s' post...", pillar)
        content = generator.write_post(cfg["model"], pillar, state.recent_topics())
    else:
        pillar = "project_snippet"
        project = projects.pick_project(all_projects, state)
        episode = projects.episode_number(project, state)
        past = projects.past_snippets(project, state)
        log.info("Writing %s snippet #%d...", project.name, episode)
        code_path, code_text, code_note, code_label, paired = _pick_code(cfg, project, state, episode, dry_run)
        for _ in range(3):  # try up to 3 screenshots in case some show private data
            candidates = projects.unused_screenshots(project, state)
            if paired is not None and paired not in candidates:
                candidates = [paired] + candidates  # the screen this code powers (may repeat)
            elif paired is not None:
                candidates = [paired] + [c for c in candidates if c != paired]
            if not candidates:
                try:
                    shot = projects.capture_live_page(project, state)
                    candidates = [shot] if shot else []
                except Exception as e:
                    log.warning("Couldn't screenshot the live site: %s", e)
            screenshot = candidates[0] if candidates else None
            content = generator.write_project_snippet(
                cfg["model"], project.info, episode, past, screenshot,
                projects.screenshot_note(screenshot) if screenshot else "",
                code_text, code_note)
            if code_path is not None and not content.get("code_safe", True):
                log.warning("Not showing %s: %s", code_path.name, content.get("code_issue"))
                if not dry_run:
                    projects.mark_code_blocked(state, code_path, content.get("code_issue", ""))
                code_path, code_text, code_note, paired = None, "", "", None
                continue  # rewrite without the code
            if screenshot is None or content["screenshot_safe"]:
                break
            log.warning("Skipping %s: shows private info (%s)", screenshot.name, content["privacy_issue"])
            if not dry_run:
                projects.mark_blocked(state, screenshot, content["privacy_issue"])
            if screenshot == paired:
                paired = None
            screenshot = None
        if screenshot is None:
            log.info("No usable screenshot for %s, posting text only. Add some to %s/screenshots/",
                     project.name, project.path.relative_to(generator.ROOT))
    log.info("Topic: %s", content["topic"])

    enabled = [n for n, on in cfg["platforms"].items() if on]
    name = slot.replace(":", "").replace("@", "_")
    images, card = [], None
    if code_path is not None:
        card = codeshots.render_code_card(code_text, code_label, render.OUT / f"{name}_code.png")
        images.append({"path": render.web_image(card),
                       "alt": f"Code from {project.name}: {content.get('code_caption') or code_path.stem}"})
    if screenshot is not None:
        images.append({"path": render.web_image(screenshot), "alt": content.get("alt_text", "")})
    video = None
    if "tiktok" in enabled:
        handle = generator.yaml.safe_load((generator.ROOT / "profile.yaml").read_text()).get("name", "")
        video = render.slides_to_video(
            content["tiktok_slides"], handle, name,
            screenshot=screenshot, caption=content.get("screenshot_caption", ""),
            focus=content.get("focus_box"), code_card=card, code_caption=content.get("code_caption", ""),
            seed=len(state.data["posts"]))
        log.info("Rendered %s", video)

    if dry_run:
        print("\n===== X =====\n" + content["x_post"])
        print("\n===== LinkedIn =====\n" + content["linkedin_post"])
        print("\n===== TikTok caption =====\n" + content["tiktok_caption"])
        print("\n===== TikTok slides =====\n" + "\n".join(f"- {s}" for s in content["tiktok_slides"]))
        if screenshot:
            print(f"\nScreenshot: {screenshot}  (alt: {content.get('alt_text')})")
        if card:
            print(f"\nCode: {code_path}  (caption: {content.get('code_caption')})")
        if video:
            print(f"\nVideo: {video}")
        return 0

    record = {"slot": slot, "pillar": pillar, "topic": content["topic"],
              "project": project.slug if project else None, "episode": episode,
              "screenshot": str(screenshot.relative_to(generator.ROOT)) if screenshot else None,
              "code": str(code_path.relative_to(generator.ROOT)) if code_path else None,
              "created_at": datetime.now(timezone.utc).isoformat(), "platforms": {}}
    failures = 0
    for name in enabled:
        mod = PLATFORMS[name]
        if not mod.configured():
            log.warning("%s: not connected (missing secrets), skipping.", name)
            continue
        try:
            record["platforms"][name] = mod.post(content, video, images)
            log.info("%s: posted %s", name, record["platforms"][name]["id"])
        except Exception as e:  # keep going on other platforms
            failures += 1
            log.error("%s: post failed: %s", name, e)
    if record["platforms"]:
        state.add_post(record)
        if screenshot is not None and screenshot in projects.unused_screenshots(project, state):
            projects.mark_used(state, screenshot)
        if code_path is not None:
            projects.mark_code_used(state, code_path)
    return 1 if failures and not record["platforms"] else 0


def cmd_reply(cfg: dict) -> int:
    rcfg = cfg["replies"]
    if not rcfg["enabled"]:
        return 0
    state = State()
    for name in ("x", "linkedin"):  # TikTok has no comment API
        mod = PLATFORMS[name]
        if not cfg["platforms"].get(name) or not mod.configured():
            continue
        sent = 0
        for post in state.recent_posts(rcfg["lookback_days"]):
            rec = post["platforms"].get(name)
            if not rec or sent >= rcfg["max_replies_per_run"]:
                continue
            try:
                comments = mod.fetch_comments(rec)
            except (PermissionError, NotImplementedError) as e:
                log.warning("%s: %s", name, e)
                break
            except Exception as e:
                log.warning("%s: couldn't read comments (%s). On X this needs the paid Basic tier.", name, e)
                break
            for c in comments:
                key = f"{name}:{c['id']}"
                if state.has_replied(key) or sent >= rcfg["max_replies_per_run"]:
                    continue
                decision = generator.draft_reply(cfg["model"], rec["text"], c["text"], c["author"])
                if decision["should_reply"]:
                    try:
                        mod.reply(rec, c, decision["reply"])
                        sent += 1
                        log.info("%s: replied to %s: %s", name, c["author"], decision["reply"])
                    except Exception as e:
                        log.error("%s: reply failed: %s", name, e)
                        continue
                else:
                    log.info("%s: skipped comment by %s (%s)", name, c["author"], decision["reason"])
                state.mark_replied(key)  # never consider the same comment twice
    return 0


def cmd_run(cfg: dict) -> None:
    """Simple always-on scheduler, if you'd rather host it on a server/PC
    than GitHub Actions. Posts at post_times, checks comments every 30 min."""
    tz = ZoneInfo(cfg["timezone"])
    log.info("Scheduler running (%s, posts at %s)", cfg["timezone"], ", ".join(cfg["post_times"]))
    last_reply_check = 0.0
    while True:
        now = datetime.now(tz)
        if now.strftime("%H:%M") in cfg["post_times"]:
            cmd_post(cfg)
        if time.time() - last_reply_check > 1800:
            cmd_reply(cfg)
            last_reply_check = time.time()
        time.sleep(60 - datetime.now().second)


def cmd_auto(cfg: dict) -> int:
    """What the schedule runs. GitHub can start scheduled runs late or mix them up,
    so decide by the clock: post if a posting time passed less than 3 hours ago and
    that slot has no post yet; always check comments too."""
    tz = ZoneInfo(cfg["timezone"])
    now = datetime.now(tz)
    state = State()
    for t in cfg["post_times"]:
        h, m = map(int, t.split(":"))
        due = now.replace(hour=h, minute=m, second=0, microsecond=0)
        late = (now - due).total_seconds() / 60
        if 0 <= late <= 180 and not state.already_posted_slot(f"{now.date()}@{t}"):
            log.info("Posting for the %s slot (%d min after it).", t, late)
            rc = cmd_post(cfg)
            cmd_reply(cfg)
            return rc
    log.info("No post due at %s; checking comments only.", now.strftime("%H:%M"))
    return cmd_reply(cfg)


def cmd_check(cfg: dict) -> int:
    """Signs in to every connected platform and to the AI, without posting anything."""
    ok = True
    need = "GEMINI_API_KEY" if cfg["model"].startswith("gemini:") else "ANTHROPIC_API_KEY"
    print(f"AI writer ({cfg['model']}): " + ("key set" if os.getenv(need) else f"MISSING {need}"))
    ok &= bool(os.getenv(need))
    for name, mod in PLATFORMS.items():
        if not cfg["platforms"].get(name):
            print(f"{name}: switched off in config.yaml")
        elif not mod.configured():
            print(f"{name}: not connected yet (run scripts/setup_secrets.py)")
        else:
            try:
                print(f"{name}: OK, {mod.check()}")
            except Exception as e:
                ok = False
                print(f"{name}: FAILED: {e}")
    return 0 if ok else 1


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["post", "reply", "run", "check", "auto"])
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true", help="post even if this slot already has a post")
    p.add_argument("--only", help="post to just these platforms, e.g. --only x or --only x,linkedin")
    p.add_argument("--with-code", action="store_true", help="show a code snippet in this post (handy with --dry-run)")
    args = p.parse_args()
    cfg = generator.load_config()
    if args.command == "post":
        if args.only:
            wanted = {n.strip() for n in args.only.split(",")}
            cfg["platforms"] = {n: on and n in wanted for n, on in cfg["platforms"].items()}
        if args.with_code:
            cfg["code_snippet_every"] = 1
        sys.exit(cmd_post(cfg, args.dry_run, args.force))
    elif args.command == "auto":
        sys.exit(cmd_auto(cfg))
    elif args.command == "check":
        sys.exit(cmd_check(cfg))
    elif args.command == "reply":
        sys.exit(cmd_reply(cfg))
    else:
        cmd_run(cfg)


if __name__ == "__main__":
    main()

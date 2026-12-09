"""Loads projects/ and decides which project + screenshot today's snippet is about."""
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

from .state import ROOT, State

PROJECTS_DIR = ROOT / "projects"
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
CAPTURE_DIR_NAME = "auto"


@dataclass
class Project:
    slug: str
    path: Path
    info: dict
    screenshots: list[Path] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.info.get("name", self.slug)


def load_projects() -> list[Project]:
    out = []
    for d in sorted(PROJECTS_DIR.iterdir() if PROJECTS_DIR.exists() else []):
        f = d / "project.yaml"
        if not f.exists():
            continue
        info = yaml.safe_load(f.read_text()) or {}
        if info.get("status") == "paused":
            continue
        shots = sorted(
            (p for p in (d / "screenshots").rglob("*") if p.suffix.lower() in IMAGE_EXT),
            key=lambda p: str(p.relative_to(d)),  # filename order: name them 01-..., 02-... to set the order
        )
        out.append(Project(d.name, d, info, shots))
    return out


def _key(path: Path) -> str:
    return str(path.relative_to(ROOT))


def pick_project(projects: list[Project], state: State) -> Project:
    """The project that was featured least recently."""
    order = [p.get("project") for p in state.data["posts"]]
    def last_used(proj):
        return max((i for i, s in enumerate(order) if s == proj.slug), default=-1)
    return min(projects, key=last_used)


def unused_screenshots(project: Project, state: State) -> list[Path]:
    used = set(state.data.get("used_screenshots", [])) | set(state.data.get("blocked_screenshots", []))
    return [s for s in project.screenshots if _key(s) not in used]


def screenshot_note(path: Path) -> str:
    note = path.with_suffix(".txt")
    return note.read_text().strip() if note.exists() else ""


def capture_live_page(project: Project, state: State) -> Path | None:
    """Screenshot the next page from project.yaml `capture`, if any.
    Needs Playwright (installed in the GitHub workflow)."""
    pages = project.info.get("capture") or []
    if not pages:
        return None
    count = sum(1 for p in state.data["posts"] if p.get("project") == project.slug)
    page = pages[count % len(pages)]
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise RuntimeError("Playwright isn't installed (pip install playwright && "
                           "python -m playwright install chromium)")
    out_dir = project.path / "screenshots" / CAPTURE_DIR_NAME
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{datetime.now():%Y%m%d-%H%M}.png"
    with sync_playwright() as pw:
        exe = os.getenv("CHROMIUM_PATH")  # optional: use an existing Chrome/Chromium
        browser = pw.chromium.launch(executable_path=exe) if exe else pw.chromium.launch()
        pg = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=2)
        pg.goto(page["url"], wait_until="networkidle", timeout=45000)
        pg.screenshot(path=str(out))
        browser.close()
    if page.get("caption"):
        out.with_suffix(".txt").write_text(page["caption"])
    project.screenshots.append(out)
    return out


def mark_used(state: State, path: Path) -> None:
    state.data.setdefault("used_screenshots", []).append(_key(path))
    state.save()


def mark_blocked(state: State, path: Path, reason: str) -> None:
    state.data.setdefault("blocked_screenshots", []).append(_key(path))
    state.data.setdefault("blocked_reasons", {})[_key(path)] = reason
    state.save()


def episode_number(project: Project, state: State) -> int:
    return 1 + sum(1 for p in state.data["posts"] if p.get("project") == project.slug)


def past_snippets(project: Project, state: State) -> list[str]:
    return [p["topic"] for p in state.data["posts"] if p.get("project") == project.slug]


# --- code snippets (projects/<slug>/code/) ----------------------------------

def unused_code(project: Project, state: State) -> list[Path]:
    from .codeshots import load_snippets
    used = set(state.data.get("used_code", [])) | set(state.data.get("blocked_code", []))
    return [c for c in load_snippets(project.path) if _key(c) not in used]


def mark_code_used(state: State, path: Path) -> None:
    state.data.setdefault("used_code", []).append(_key(path))
    state.save()


def mark_code_blocked(state: State, path: Path, reason: str) -> None:
    state.data.setdefault("blocked_code", []).append(_key(path))
    state.data.setdefault("blocked_reasons", {})[_key(path)] = reason
    state.save()


def screenshot_named(project: Project, name: str | None) -> Path | None:
    if not name:
        return None
    return next((s for s in project.screenshots if s.name == name), None)

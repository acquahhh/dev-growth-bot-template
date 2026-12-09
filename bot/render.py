"""Turns a list of text slides into a 1080x1920 MP4 for TikTok."""
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .state import ROOT

W, H = 1080, 1920
BG = (13, 17, 23)
FG = (230, 237, 243)
ACCENT = (88, 166, 255)
OUT = ROOT / "out"

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


def _font(size: int):
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def _slide(text: str, index: int, total: int, handle: str) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    big = index == 0
    font = _font(96 if big else 68)
    lines = textwrap.wrap(text, width=16 if big else 24)
    line_h = font.size + 24
    y = (H - line_h * len(lines)) // 2
    for line in lines:
        w = d.textlength(line, font=font)
        d.text(((W - w) / 2, y), line, font=font, fill=ACCENT if big else FG)
        y += line_h
    small = _font(40)
    d.text((80, H - 200), handle, font=small, fill=(139, 148, 158))
    d.text((W - 200, H - 200), f"{index + 1}/{total}", font=small, fill=(139, 148, 158))
    # progress bar
    d.rectangle([0, 0, int(W * (index + 1) / total), 14], fill=ACCENT)
    return img


def web_image(path: Path, max_side: int = 2048) -> Path:
    """JPEG copy small enough for X (5 MB) and LinkedIn uploads."""
    OUT.mkdir(exist_ok=True)
    img = Image.open(path).convert("RGB")
    img.thumbnail((max_side, max_side))
    out = OUT / f"upload_{path.stem}.jpg"
    img.save(out, "JPEG", quality=90)
    return out


FPS = 30
FADE = 0.3  # seconds of cross-fade between slides
AREA = (40, 230, W - 40, H - 430)  # where screenshots / code sit (x0, y0, x1, y1)


def _frame_base(index: int, total: int, handle: str) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    small = _font(40)
    d.text((80, H - 200), handle, font=small, fill=(139, 148, 158))
    d.text((W - 200, H - 200), f"{index + 1}/{total}", font=small, fill=(139, 148, 158))
    d.rectangle([0, 0, int(W * (index + 1) / total), 14], fill=ACCENT)
    return img


def _caption(img: Image.Image, text: str, y: int) -> None:
    if not text:
        return
    d = ImageDraw.Draw(img)
    font = _font(56)
    for line in textwrap.wrap(text, width=28)[:2]:
        w = d.textlength(line, font=font)
        d.text(((W - w) / 2, y), line, font=font, fill=ACCENT)
        y += 72


def _content_box(img: Image.Image) -> tuple[int, int, int, int]:
    """Bounding box of the non-background part of a screenshot (trims empty margins)."""
    from PIL import ImageChops
    bg = Image.new("RGB", img.size, img.getpixel((img.width - 1, img.height - 1)))
    diff = ImageChops.difference(img, bg).convert("L").point(lambda v: 255 if v > 18 else 0)
    box = diff.getbbox()
    return box or (0, 0, img.width, img.height)


def _focus_windows(img: Image.Image, focus: dict | None):
    """Two crop windows (start, end of a slow pan) over the important part of a
    screenshot, zoomed enough to read on a phone."""
    aw, ah = AREA[2] - AREA[0], AREA[3] - AREA[1]
    cx0, cy0, cx1, cy1 = _content_box(img)
    if focus:
        try:
            fx0, fy0, fx1, fy1 = (max(0.0, min(1.0, float(focus[k]))) for k in ("x0", "y0", "x1", "y1"))
            if fx1 - fx0 > 0.03 and fy1 - fy0 > 0.03 and (fx1 - fx0) * (fy1 - fy0) < 0.9:
                cx0, cy0, cx1, cy1 = fx0 * img.width, fy0 * img.height, fx1 * img.width, fy1 * img.height
        except (KeyError, TypeError, ValueError):
            pass
    else:  # no hint: the top part of the content, where headings and key numbers usually are
        cy1 = cy0 + (cy1 - cy0) * 0.5
    bw, bh = cx1 - cx0, cy1 - cy0
    aspect = max(aw / ah, min(bw / max(bh, 1), 1.0))  # portrait-ish to square window
    wh = bh
    ww = wh * aspect
    if ww < aw / 1.6:  # don't zoom past ~1.6x native pixels (stays sharp)
        ww = aw / 1.6
        wh = ww / aspect
    if ww > img.width:
        ww, wh = img.width, img.width / aspect
    if wh > img.height:
        wh, ww = img.height, img.height * aspect
    y = max(0, min(img.height - wh, (cy0 + cy1) / 2 - wh / 2))
    if ww >= bw:  # whole box fits: no pan
        x = max(0, min(img.width - ww, (cx0 + cx1) / 2 - ww / 2))
        win = (x, y, x + ww, y + wh)
        return win, win
    xs = max(0, min(img.width - ww, cx0))
    xe = max(0, min(img.width - ww, cx1 - ww))
    return (xs, y, xs + ww, y + wh), (xe, y, xe + ww, y + wh)


def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _place(base: Image.Image, crop: Image.Image) -> int:
    """Fit `crop` into AREA (centred, rounded corners). Returns the bottom y."""
    aw, ah = AREA[2] - AREA[0], AREA[3] - AREA[1]
    s = min(aw / crop.width, ah / crop.height)
    im = crop.resize((max(1, int(crop.width * s)), max(1, int(crop.height * s))), Image.LANCZOS)
    x = AREA[0] + (aw - im.width) // 2
    y = AREA[1] + (ah - im.height) // 2
    d = ImageDraw.Draw(base)
    d.rounded_rectangle([x - 10, y - 10, x + im.width + 10, y + im.height + 10], radius=26, fill=(48, 54, 61))
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, *im.size], radius=18, fill=255)
    base.paste(im, (x, y), mask)
    return y + im.height


class _Segment:
    def __init__(self, duration: float, draw):
        self.duration, self.draw = duration, draw
        self._static = None

    def frame(self, t: float) -> Image.Image:
        return self.draw(t)


def _text_segment(text, i, total, handle):
    img = _slide(text, i, total, handle)
    seconds = 2.5 if i == 0 else max(3.0, len(text.split()) * 0.4)
    return _Segment(seconds, lambda t: img)


def _screenshot_segment(path, caption, focus, i, total, handle):
    """Show the whole screen, zoom into the important part, then pan slowly across it."""
    shot = Image.open(path).convert("RGB")
    full = (0, 0, shot.width, shot.height)
    start, end = _focus_windows(shot, focus)
    base = _frame_base(i, total, handle)
    hold_full, zoom, pan = 1.2, 1.3, 4.0
    duration = hold_full + zoom + pan + 1.2
    cache = {}

    def draw(t):
        if t < hold_full:
            key, box = "full", full
        elif t < hold_full + zoom:
            k = _ease((t - hold_full) / zoom)
            key, box = None, tuple(a + (b - a) * k for a, b in zip(full, start))
        elif start != end and t < hold_full + zoom + pan:
            k = _ease((t - hold_full - zoom) / pan)
            key, box = None, tuple(a + (b - a) * k for a, b in zip(start, end))
        else:
            key, box = "end", end
        if key and key in cache:
            return cache[key]
        img = base.copy()
        bottom = _place(img, shot.crop(tuple(int(v) for v in box)))
        _caption(img, caption, bottom + 50)
        if key:
            cache[key] = img
        return img
    return _Segment(duration, draw)


def _code_segment(card_path, caption, i, total, handle):
    card = Image.open(card_path).convert("RGB")
    card = card.crop((34, 34, card.width - 34, card.height - 34))  # drop the outer margin: bigger code
    aw, ah = AREA[2] - AREA[0], AREA[3] - AREA[1]
    s = aw / card.width
    scaled_h = card.height * s
    base = _frame_base(i, total, handle)
    duration = 8.0
    if scaled_h <= ah:  # fits: show it whole
        img = base.copy()
        bottom = _place(img, card)
        _caption(img, caption, bottom + 50)
        return _Segment(duration, lambda t: img)
    # too tall: scroll slowly from top to bottom
    win_h = ah / s
    def draw(t):
        k = _ease((t - 1.5) / (duration - 3.0))
        y = (card.height - win_h) * k
        img = base.copy()
        bottom = _place(img, card.crop((0, int(y), card.width, int(y + win_h))))
        _caption(img, caption, bottom + 50)
        return img
    return _Segment(duration, draw)


def slides_to_video(slides: list[str], handle: str, name: str,
                    screenshot: Path | None = None, caption: str = "", focus: dict | None = None,
                    code_card: Path | None = None, code_caption: str = "", seed: int = 0) -> Path:
    """Hook slide, then the code card and/or screenshot, then the rest; with music."""
    from . import music

    OUT.mkdir(exist_ok=True)
    items = [("text", s) for s in slides]
    visuals = []
    if code_card is not None:
        visuals.append(("code", None))
    if screenshot is not None:
        visuals.append(("shot", None))
    for k, v in enumerate(visuals):  # first visual after the hook, the second after slide 2
        items.insert(min(1 + k * 2, len(items)), v)
    total = len(items)
    segs = []
    for i, (kind, text) in enumerate(items):
        if kind == "shot":
            segs.append(_screenshot_segment(screenshot, caption, focus, i, total, handle))
        elif kind == "code":
            segs.append(_code_segment(code_card, code_caption, i, total, handle))
        else:
            segs.append(_text_segment(text, i, total, handle))
    length = sum(s.duration for s in segs)

    track = music.user_track(seed)
    audio = track or music.compose(length, seed, OUT / f"{name}_music.wav")
    mp4 = OUT / f"{name}.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-stream_loop", "-1", "-i", str(audio),
           "-map", "0:v", "-map", "1:a", "-t", f"{length:.2f}",
           "-af", f"afade=t=in:d=1,afade=t=out:st={max(0, length - 1.5):.2f}:d=1.5,volume=0.8",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(mp4)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for si, seg in enumerate(segs):
            nxt = segs[si + 1] if si + 1 < len(segs) else None
            frames = int(round(seg.duration * FPS))
            for f in range(frames):
                t = f / FPS
                img = seg.frame(t)
                into_fade = t - (seg.duration - FADE)
                if nxt is not None and into_fade > 0:
                    img = Image.blend(img, nxt.frame(0), into_fade / FADE)
                proc.stdin.write(img.tobytes())
    finally:
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed to build the video")
    return mp4

"""Code snippets for posts: loads the hand-picked excerpts in projects/<slug>/code/,
refuses anything that looks like a secret or personal data, and renders a
syntax-highlighted code card image."""
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

CODE_EXT = {".ts", ".tsx", ".js", ".jsx", ".py", ".sql", ".go", ".rs", ".java", ".kt",
            ".dart", ".swift", ".rb", ".php", ".cs", ".css", ".html", ".sh", ".yaml", ".yml"}

# Anything matching these is never posted.
SECRET_PATTERNS = [
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private key"),
    (r"\bAKIA[0-9A-Z]{16}\b", "AWS key"),
    (r"\bsk-[A-Za-z0-9_\-]{16,}", "API key (sk-...)"),
    (r"\bgh[pousr]_[A-Za-z0-9]{20,}", "GitHub token"),
    (r"\bxox[abprs]-[A-Za-z0-9\-]{10,}", "Slack token"),
    (r"\bAIza[0-9A-Za-z_\-]{30,}", "Google API key"),
    (r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}", "JWT / Supabase key"),
    (r"\b(sk|pk|rk)_(live|test)_[A-Za-z0-9]{10,}", "payment API key"),
    (r"(?i)(api[_-]?key|secret|token|passw(or)?d|pwd)\s*[:=]\s*[\"'][^\"'\s]{6,}[\"']", "hard-coded secret"),
    (r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", "email address"),
    (r"\+?\b\d[\d \-]{8,}\d\b", "phone-like number"),
    (r"https?://(?!localhost|127\.0\.0\.1|example\.)[^\s\"'`)]+", "URL"),
    (r"\b[A-Za-z0-9+/_\-]{40,}={0,2}", "long random string"),
    (r"\b\d{1,3}(\.\d{1,3}){3}\b", "IP address"),
]


def check_code(text: str) -> list[str]:
    """Problems that block posting this code (empty list = ok)."""
    issues = []
    for pattern, label in SECRET_PATTERNS:
        for m in re.finditer(pattern, text):
            if label == "long random string" and re.fullmatch(r"[A-Za-z_]+", m.group(0)):
                continue  # a long identifier, not a key
            issues.append(f"{label}: {m.group(0)[:12]}...")
            break
    return issues


def load_snippets(project_dir: Path) -> list[Path]:
    d = project_dir / "code"
    if not d.exists():
        return []
    return sorted(p for p in d.iterdir() if p.suffix.lower() in CODE_EXT)


def snippet_note(path: Path) -> tuple[str, str | None, str]:
    """From the .txt next to a snippet: (note for the writer, paired screenshot
    file name or None, file name shown on the code card)."""
    note = path.with_suffix(".txt")
    text, screen, label = [], None, path.name
    if note.exists():
        for line in note.read_text().splitlines():
            key = line.split(":", 1)[0].strip().lower()
            if key == "screen" and ":" in line:
                screen = line.split(":", 1)[1].strip() or None
            elif key == "file" and ":" in line:
                label = line.split(":", 1)[1].strip() or label
            else:
                text.append(line)
    return "\n".join(text).strip(), screen, label


# --- rendering ---------------------------------------------------------------

MONO = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Menlo.ttc",
    "C:/Windows/Fonts/consola.ttf",
]
SANS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
]

BG_OUTER = (13, 17, 23)
BG_CARD = (22, 27, 34)
BAR = (33, 38, 45)
DEFAULT_FG = (230, 237, 243)
# GitHub-dark-like colours by Pygments token type (most specific first)
COLORS = [
    ("Comment", (139, 148, 158)),
    ("Literal.String", (165, 214, 255)),
    ("Literal.Number", (121, 192, 255)),
    ("Keyword.Constant", (121, 192, 255)),
    ("Keyword", (255, 123, 114)),
    ("Name.Function", (210, 168, 255)),
    ("Name.Class", (255, 166, 87)),
    ("Name.Builtin", (121, 192, 255)),
    ("Name.Tag", (126, 231, 135)),
    ("Name.Attribute", (121, 192, 255)),
    ("Operator", (255, 123, 114)),
    ("Punctuation", (201, 209, 217)),
]


def _font(paths, size):
    for p in paths:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def _color(ttype) -> tuple:
    name = str(ttype).removeprefix("Token.")
    for prefix, col in COLORS:
        if name == prefix or name.startswith(prefix + "."):
            return col
    return DEFAULT_FG


def _tokens(code: str, filename: str):
    """Lines of (text, colour). Falls back to plain text without Pygments."""
    try:
        from pygments.lexers import get_lexer_for_filename, TextLexer
        try:
            lexer = get_lexer_for_filename(filename, stripnl=False)
        except Exception:
            lexer = TextLexer()
        lines, cur = [], []
        for ttype, value in lexer.get_tokens(code):
            parts = value.split("\n")
            for i, part in enumerate(parts):
                if i > 0:
                    lines.append(cur)
                    cur = []
                if part:
                    cur.append((part, _color(ttype)))
        if cur:
            lines.append(cur)
        while lines and not lines[-1]:
            lines.pop()
        return lines
    except ImportError:
        return [[(l, DEFAULT_FG)] for l in code.rstrip("\n").split("\n")]


def render_code_card(code: str, filename: str, out: Path, font_size: int = 32) -> Path:
    """A dark editor-style card with window dots and the file name. Sized to the code."""
    code = code.expandtabs(2).rstrip()
    lines = _tokens(code + "\n", filename)
    font = _font(MONO, font_size)
    char_w = font.getlength("M")
    line_h = int(font_size * 1.5)
    cols = max((sum(len(t) for t, _ in l) for l in lines), default=20)
    pad, bar_h, margin = 48, 76, 40
    card_w = int(max(cols, 40) * char_w + pad * 2)
    card_h = bar_h + pad + line_h * len(lines) + pad
    img = Image.new("RGB", (card_w + margin * 2, card_h + margin * 2), BG_OUTER)
    d = ImageDraw.Draw(img)
    x0, y0 = margin, margin
    d.rounded_rectangle([x0, y0, x0 + card_w, y0 + card_h], radius=22, fill=BG_CARD, outline=(48, 54, 61), width=2)
    d.rounded_rectangle([x0, y0, x0 + card_w, y0 + bar_h], radius=22, fill=BAR)
    d.rectangle([x0, y0 + bar_h - 22, x0 + card_w, y0 + bar_h], fill=BAR)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        cx = x0 + 40 + i * 36
        d.ellipse([cx - 11, y0 + bar_h / 2 - 11, cx + 11, y0 + bar_h / 2 + 11], fill=c)
    label = _font(SANS, 26)
    tw = d.textlength(filename, font=label)
    d.text((x0 + (card_w - tw) / 2, y0 + bar_h / 2 - 15), filename, font=label, fill=(139, 148, 158))
    y = y0 + bar_h + pad
    for line in lines:
        x = x0 + pad
        for text, col in line:
            d.text((x, y), text, font=font, fill=col)
            x += font.getlength(text)
        y += line_h
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out

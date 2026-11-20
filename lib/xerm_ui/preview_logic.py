"""File browsing and preview decisions without GTK (unit-tested)."""
import os
import re
import stat

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", ".ruff_cache", "dist", "build", ".next", ".cache"}
MAX_TEXT = 512 * 1024
MAX_IMAGE = 8 * 1024 * 1024
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}
MARKDOWN_EXT = {".md", ".markdown", ".mdx"}
HTML_EXT = {".html", ".htm"}


def list_dir(path, show_hidden=False):
    """[(name, is_dir)] folders first, then files, each A to Z. Heavy build folders, hidden entries and
    anything unreadable are left out; a symlink to a folder is listed as a file so it is never followed."""
    try:
        entries = list(os.scandir(path))
    except OSError:
        return []
    out = []
    for e in entries:
        if (not show_hidden and e.name.startswith(".")) or e.name in SKIP_DIRS:
            continue
        try:
            is_dir = e.is_dir(follow_symlinks=False)
        except OSError:
            continue
        out.append((e.name, is_dir))
    return sorted(out, key=lambda x: (not x[1], x[0].lower()))


def classify(path):
    """'markdown', 'html', 'image', 'text', 'binary' or 'large' for a file."""
    ext = os.path.splitext(path)[1].lower()
    try:
        st = os.stat(path)
    except OSError:
        return "binary"
    if not stat.S_ISREG(st.st_mode):  # a pipe, socket or device: opening it could block the window forever
        return "binary"
    size = st.st_size
    if ext in IMAGE_EXT:
        return "image" if size <= MAX_IMAGE else "large"
    if size > MAX_TEXT:
        return "large"
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return "binary"
    if b"\x00" in head:
        return "binary"
    if ext in MARKDOWN_EXT:
        return "markdown"
    if ext in HTML_EXT:
        return "html"
    return "text"


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


_CODE_BG = "#1b2128"


def _inline(s):
    out = []
    for i, part in enumerate(re.split(r"(`[^`\n]+`)", s)):
        if i % 2:
            out.append('<tt><span background="%s"> %s </span></tt>' % (_CODE_BG, esc(part[1:-1])))
            continue
        p = esc(part)
        p = re.sub(r"\*\*([^*\n]+?)\*\*", r"<b>\1</b>", p)
        p = re.sub(r"(?<![\w*])\*([^*\s][^*\n]*?)\*(?![\w*])", r"<i>\1</i>", p)
        p = re.sub(r'\[([^\]\n]+)\]\((https?://[^)\s"<>]+)\)', r'<a href="\2">\1</a>', p)
        out.append(p)
    return "".join(out)


_SIZE = {1: "xx-large", 2: "x-large", 3: "large"}


def md_to_pango(text):
    """Markdown as Pango markup for a wrapping Gtk.Label: headings, bold, italic, code, fenced code, lists,
    quotes, links and tables (as aligned monospace). Anything else is shown as plain text, and every piece
    of the document is escaped, so it can never inject markup."""
    lines = text.replace("\r\n", "\n").split("\n")
    out, i = [], 0
    while i < len(lines):
        ln = lines[i]
        if ln.strip().startswith("```"):
            j, block = i + 1, []
            while j < len(lines) and not lines[j].strip().startswith("```"):
                block.append(lines[j])
                j += 1
            out.append('<tt><span background="%s">%s</span></tt>' % (_CODE_BG, esc("\n".join(block)) or " "))
            i = j + 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", ln)
        if m:
            lvl = len(m.group(1))
            body = _inline(m.group(2))
            out.append('\n<span size="%s" weight="bold">%s</span>' % (_SIZE[lvl], body) if lvl <= 3 else "\n<b>%s</b>" % body)
        elif re.match(r"^\s*([-*_])(\s*\1){2,}\s*$", ln):
            out.append("<span foreground='#4a5666'>" + "─" * 48 + "</span>")
        elif ln.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                if not re.match(r"^\s*\|[\s:|-]+\|?\s*$", lines[i]):
                    rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            widths = [max(len(r[k]) if k < len(r) else 0 for r in rows) for k in range(max(len(r) for r in rows))]
            out.append("<tt>%s</tt>" % esc("\n".join("  ".join((r[k] if k < len(r) else "").ljust(widths[k]) for k in range(len(widths))).rstrip() for r in rows)))
            continue
        elif re.match(r"^\s*>\s?", ln):
            out.append("<i><span foreground='#9aa7b6'>▎ %s</span></i>" % _inline(re.sub(r"^\s*>\s?", "", ln)))
        elif re.match(r"^\s*[-*+]\s+", ln):
            indent = len(ln) - len(ln.lstrip())
            out.append("%s• %s" % (" " * (indent + 1), _inline(re.sub(r"^\s*[-*+]\s+", "", ln))))
        else:
            out.append(_inline(ln))
        i += 1
    return "\n".join(out).strip("\n")

"""Turn documents into safe, readable HTML pages for a document tab (no GTK; run it off the main thread).

Pdf, Word, Excel, PowerPoint, OpenDocument, CSV, JSON, notebooks, code and plain text are all converted here, so a
document is only ever shown as inert HTML (scripts are blocked by the page's own policy) and never touches an agent's tab.
"""
import base64
import csv
import hashlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from xml.etree import ElementTree as ET

MAX_ZIP_PART = 40 << 20      # one unpacked part of an office file
MAX_TEXT = 2 << 20           # source and text shown up to this much
MAX_ROWS, MAX_COLS = 2000, 60
MAX_PDF_PAGES = 60
NATIVE = {".html", ".htm", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".md", ".markdown", ".mdx", ".ico", ".avif"}
LEGACY = {".doc", ".xls", ".ppt", ".rtf", ".odg", ".odf", ".pages", ".numbers", ".key", ".wpd", ".vsdx", ".pub", ".dot", ".xlt", ".pot"}
CONVERTED = {".pdf", ".docx", ".docm", ".dotx", ".xlsx", ".xlsm", ".pptx", ".odt", ".ods", ".odp", ".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".ipynb",
             ".epub"} | LEGACY

PAGED = {".docx", ".docm", ".dotx", ".odt", ".odp", ".pptx", ".rtf", ".doc", ".dot", ".ppt", ".pot", ".odg", ".pages", ".key", ".wpd", ".pub", ".vsdx"}

CSS = """:root{color-scheme:light}*{box-sizing:border-box}body{margin:0;background:#e9ecf0;color:#1d2126;font:15px/1.6 system-ui,'Segoe UI',sans-serif}
main{max-width:900px;margin:24px auto;background:#fff;padding:36px 44px;border-radius:6px;box-shadow:0 2px 14px rgba(0,0,0,.12);overflow-wrap:anywhere}
h1,h2,h3,h4,h5,h6{line-height:1.25;margin:1.4em 0 .5em}h1{font-size:1.9em}h2{font-size:1.5em}h3{font-size:1.25em}p{margin:.6em 0}
table{border-collapse:collapse;margin:1em 0;font-size:13px;max-width:100%;display:block;overflow:auto}td,th{border:1px solid #cfd5dc;padding:4px 8px;vertical-align:top}
th{background:#eef1f5;position:sticky;top:0}pre{background:#f5f7fa;padding:12px;border-radius:6px;overflow:auto;font:13px/1.5 ui-monospace,monospace;white-space:pre-wrap}
.slide{border:1px solid #d5dbe2;border-radius:8px;padding:12px 24px;margin:18px 0;background:#fbfcfd}.slide>h2{margin-top:.4em}
.note{background:#fff7e0;border:1px solid #ecd9a0;padding:8px 12px;border-radius:6px;font-size:13px}.page{display:block;margin:14px auto;max-width:100%;box-shadow:0 1px 8px rgba(0,0,0,.25)}
.src{font:12px ui-monospace,monospace;color:#5b6570;margin:-8px 0 14px}li{margin:.15em 0}.cell-n{color:#5b6570;background:#eef1f5;text-align:right}"""
CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"


def e(s):
    return html.escape(str(s), quote=True)


def page(title, body, src=""):
    return ("<!doctype html><html><head><meta charset=utf-8><meta http-equiv=\"Content-Security-Policy\" content=\"%s\"><title>%s</title><style>%s</style></head>"
            "<body><main>%s<h1>%s</h1>%s</main></body></html>" % (CSP, e(title), CSS, "", e(title), (("<div class=src>%s</div>" % e(src)) if src else "") + body))


def message(title, text):
    return page(title, "<p class=note>%s</p>" % e(text))


def kind(path):
    """'native' (xerm shows it as it is), 'convert' (made into a page here), 'text' (shown as text or code), or 'unknown'."""
    ext = os.path.splitext(path)[1].lower()
    if ext in NATIVE:
        return "native"
    if ext in CONVERTED:
        return "convert"
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return "unknown"
    return "unknown" if b"\x00" in head else "text"


def cache_name(path):
    st = os.stat(path)
    return hashlib.sha1(("%s|%d|%d" % (os.path.realpath(path), st.st_mtime_ns, st.st_size)).encode()).hexdigest()[:20] + ".html"


def prune(outdir, keep=60, days=14, max_bytes=200 << 20):
    """Keep the newest converted pages: at most `keep` files, none older than `days`, and no more than `max_bytes` in all
    (a 60-page document is several MB of page pictures)."""
    try:
        files = sorted((os.path.join(outdir, n) for n in os.listdir(outdir) if n.endswith(".html")), key=os.path.getmtime, reverse=True)
    except OSError:
        return
    total = 0
    for i, f in enumerate(files):
        try:
            total += os.path.getsize(f)
            if i >= keep or total > max_bytes or time.time() - os.path.getmtime(f) > days * 86400:
                os.unlink(f)
        except OSError:
            pass


def convert(path, outdir):
    """The cached page for `path` (made if needed). Returns (name, "") or ("", reason). Blocks: call from a thread."""
    try:
        name = cache_name(path)
    except OSError:
        return "", "That file is not there any more."
    out = os.path.join(outdir, name)
    if os.path.isfile(out):
        os.utime(out)
        return name, ""
    os.makedirs(outdir, mode=0o700, exist_ok=True)
    title = os.path.basename(path)
    try:
        body = render(path)
    except Exception as ex:  # a damaged or unusual file: say so on the page instead of failing silently
        body = message(title, "xerm could not read this file (%s: %s)." % (type(ex).__name__, str(ex)[:160]))
    tmp = out + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(body)
    os.replace(tmp, out)
    prune(outdir)
    return name, ""


def render(path):
    ext = os.path.splitext(path)[1].lower()
    title = os.path.basename(path)
    size = os.path.getsize(path)
    if size > 300 << 20:
        return message(title, "This file is %d MB, too large to open here." % (size >> 20))
    if ext in PAGED:  # pages exactly as the author set them: fonts, colours, images, page breaks (LibreOffice makes the pdf)
        return office_pages(path, title, {".docx": docx, ".docm": docx, ".dotx": docx, ".pptx": pptx, ".odt": odf, ".odp": odf}.get(ext))
    fn = {".pdf": pdf, ".xlsx": xlsx, ".xlsm": xlsx, ".ods": odf, ".csv": delimited, ".tsv": delimited, ".json": jsonfile, ".jsonl": jsonfile,
          ".ndjson": jsonfile, ".ipynb": notebook, ".epub": epub}.get(ext)
    if fn:
        return fn(path, title)
    if ext in LEGACY:
        return office_via_libreoffice(path, title)
    return source(path, title)


# --- text and code ----------------------------------------------------------------------------------------------
def read_text(path, cap=MAX_TEXT):
    with open(path, "rb") as f:
        raw = f.read(cap + 1)
    cut = len(raw) > cap
    raw = raw[:cap]
    for enc in ("utf-8-sig", "utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig",):
        try:
            return raw.decode(enc), cut
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace"), cut


def highlight(text, name):
    try:
        from pygments import highlight as hl
        from pygments.formatters import HtmlFormatter
        from pygments.lexers import get_lexer_for_filename, guess_lexer
        try:
            lex = get_lexer_for_filename(name, text[:2000])
        except Exception:
            lex = guess_lexer(text[:4000]) if len(text) > 40 else None
        if lex is not None and lex.name.lower() not in ("text only",):
            out = hl(text, lex, HtmlFormatter(noclasses=True, style="friendly", nowrap=False))
            return re.sub(r"<div class=\"highlight\" style=\"[^\"]*\">", "<div class=\"highlight\">", out)
    except Exception:
        pass
    return "<pre>%s</pre>" % e(text)


def source(path, title):
    text, cut = read_text(path)
    note = "<p class=note>Showing the first %d MB.</p>" % (MAX_TEXT >> 20) if cut else ""
    return page(title, note + highlight(text, title))


def jsonfile(path, title):
    text, cut = read_text(path)
    if not cut and path.lower().endswith(".json"):
        try:
            text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
        except ValueError:
            pass
    return page(title, ("<p class=note>Showing the first %d MB.</p>" % (MAX_TEXT >> 20) if cut else "") + highlight(text, "x.json"))


def notebook(path, title):
    text, _cut = read_text(path, 40 << 20)
    nb = json.loads(text)
    out = []
    for c in nb.get("cells", []):
        src = "".join(c.get("source", [])) if isinstance(c.get("source"), list) else c.get("source", "")
        if c.get("cell_type") == "markdown":
            out.append("<div>%s</div>" % markdown_html(src))
        elif c.get("cell_type") == "code":
            out.append(highlight(src, "x.py"))
            for o in c.get("outputs", []):
                data = o.get("data") or {}
                if "image/png" in data:
                    out.append("<img class=page src=\"data:image/png;base64,%s\">" % re.sub(r"\s", "", "".join(data["image/png"])))
                elif "text/plain" in data or "text" in o:
                    t = data.get("text/plain", o.get("text", ""))
                    out.append("<pre>%s</pre>" % e("".join(t) if isinstance(t, list) else t))
                elif o.get("output_type") == "error":
                    out.append("<pre>%s</pre>" % e("%s: %s" % (o.get("ename"), o.get("evalue"))))
        else:
            out.append("<pre>%s</pre>" % e(src))
    return page(title, "".join(out) or "<p>No cells.</p>")


def markdown_html(text):
    try:
        from markdown_it import MarkdownIt
        return MarkdownIt("commonmark", {"html": False}).enable("table").render(text)
    except Exception:
        return "<pre>%s</pre>" % e(text)


# --- tables -----------------------------------------------------------------------------------------------------
def table(rows, header=True):
    if not rows:
        return "<p>Empty.</p>"
    cols = min(max(len(r) for r in rows), MAX_COLS)
    out = ["<table>"]
    for i, r in enumerate(rows):
        tag = "th" if header and i == 0 else "td"
        out.append("<tr>%s</tr>" % "".join("<%s>%s</%s>" % (tag, e(c), tag) for c in (list(r) + [""] * cols)[:cols]))
    out.append("</table>")
    return "".join(out)


def delimited(path, title):
    text, cut = read_text(path)
    delim = "\t" if path.lower().endswith(".tsv") else None
    if delim is None:
        try:
            delim = csv.Sniffer().sniff(text[:8192], delimiters=",;|\t").delimiter
        except csv.Error:
            delim = ","
    rows = []
    for row in csv.reader(io.StringIO(text), delimiter=delim):
        rows.append(row)
        if len(rows) > MAX_ROWS:
            cut = True
            break
    note = "<p class=note>Showing the first %d rows.</p>" % MAX_ROWS if cut else ""
    return page(title, note + table(rows[:MAX_ROWS]))


def xlsx(path, title):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    out = []
    try:
        for ws in wb.worksheets:
            rows, cut = [], False
            for r in ws.iter_rows(values_only=True):
                rows.append(["" if v is None else v for v in r[:MAX_COLS]])
                if len(rows) > MAX_ROWS:
                    cut = True
                    break
            while rows and not any(str(c).strip() for c in rows[-1]):
                rows.pop()
            out.append("<h2>%s</h2>%s%s" % (e(ws.title), "<p class=note>Showing the first %d rows.</p>" % MAX_ROWS if cut else "", table(rows[:MAX_ROWS], header=False)))
    finally:
        wb.close()
    return page(title, "".join(out) or "<p>Empty workbook.</p>")


# --- office files (zip + xml) -----------------------------------------------------------------------------------
def part(zf, name):
    with zf.open(name) as f:  # read with a hard limit: the size in a zip header can be made up
        data = f.read(MAX_ZIP_PART + 1)
    if len(data) > MAX_ZIP_PART:
        raise ValueError("%s is too large to read" % name)
    return data


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def docx_runs(p):
    out = []
    for r in p.iter():
        if r.tag == W + "r":
            pr = r.find(W + "rPr")
            txt = []
            for c in r:
                if c.tag == W + "t":
                    txt.append(e(c.text or ""))
                elif c.tag == W + "tab":
                    txt.append("&emsp;")
                elif c.tag in (W + "br", W + "cr"):
                    txt.append("<br>")
                elif c.tag in (W + "drawing", W + "pict"):
                    txt.append("<em>[image]</em>")
            s = "".join(txt)
            if pr is not None and s:
                for tag, mark in (("b", "b"), ("i", "i"), ("u", "u"), ("strike", "s")):
                    el = pr.find(W + tag)
                    if el is not None and el.get(W + "val", "true") not in ("0", "false", "none"):
                        s = "<%s>%s</%s>" % (mark, s, mark)
            out.append(s)
    return "".join(out)


def docx_block(el, out):
    if el.tag == W + "p":
        ppr = el.find(W + "pPr")
        style = ""
        listed = False
        if ppr is not None:
            ps = ppr.find(W + "pStyle")
            style = (ps.get(W + "val") if ps is not None else "") or ""
            listed = ppr.find(W + "numPr") is not None
        text = docx_runs(el)
        m = re.match(r"(?i)heading\s*([1-6])", style)
        if style.lower() == "title":
            out.append("<h1>%s</h1>" % text)
        elif m:
            out.append("<h%s>%s</h%s>" % (m.group(1), text, m.group(1)))
        elif listed:
            out.append("<ul><li>%s</li></ul>" % text)
        elif text.strip():
            out.append("<p>%s</p>" % text)
    elif el.tag == W + "tbl":
        rows = []
        for tr in el.findall(W + "tr"):
            rows.append(["".join(docx_runs(p) for p in tc.iter(W + "p")) for tc in tr.findall(W + "tc")])
        out.append("<table>%s</table>" % "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % c for c in r) for r in rows))
    elif el.tag in (W + "sdt", W + "sdtContent"):
        for c in el:
            docx_block(c, out)


def docx(path, title):
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(part(zf, "word/document.xml"))
    out = []
    body = root.find(W + "body")
    for el in body if body is not None else []:
        docx_block(el, out)
    return page(title, re.sub(r"</ul>\s*<ul>", "", "".join(out)) or "<p>Empty document.</p>")


def pptx(path, title):
    with zipfile.ZipFile(path) as zf:
        names = sorted((n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.findall(r"\d+", n)[0]))
        out = []
        for i, n in enumerate(names, 1):
            root = ET.fromstring(part(zf, n))
            paras = ["".join(t.text or "" for t in p.iter(A + "t")) for p in root.iter(A + "p")]
            paras = [p for p in paras if p.strip()]
            body = "".join("<p>%s</p>" % e(p) for p in paras[1:])
            out.append("<div class=slide><h2>%d. %s</h2>%s</div>" % (i, e(paras[0] if paras else "(no text)"), body))
        notes = len([n for n in zf.namelist() if n.startswith("ppt/notesSlides/") and n.endswith(".xml")])
    return page(title, "".join(out) or "<p>No slides.</p>", "%d slides%s" % (len(names), "" if not notes else ", %d with notes (not shown)" % notes))


T = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
TB = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
D = "{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}"


def odf_text(el):
    out = [el.text or ""]
    for c in el:
        if c.tag == T + "s":
            out.append(" " * min(int(c.get(T + "c", "1")), 20))
        elif c.tag == T + "tab":
            out.append("\t")
        elif c.tag == T + "line-break":
            out.append("\n")
        else:
            out.append(odf_text(c))
        out.append(c.tail or "")
    return "".join(out)


def odf_walk(el, out, depth=0):
    if depth > 40:
        return
    for c in el:
        if c.tag == T + "h":
            lvl = min(max(int(c.get(T + "outline-level", "1") or 1), 1), 6)
            out.append("<h%d>%s</h%d>" % (lvl, e(odf_text(c)), lvl))
        elif c.tag == T + "p":
            t = odf_text(c)
            if t.strip():
                out.append("<p>%s</p>" % e(t).replace("\n", "<br>"))
        elif c.tag == T + "list":
            out.append("<ul>")
            odf_walk(c, out, depth + 1)
            out.append("</ul>")
        elif c.tag == T + "list-item":
            inner = []
            odf_walk(c, inner, depth + 1)
            out.append("<li>%s</li>" % "".join(inner))
        elif c.tag == TB + "table":
            rows = []
            for tr in c.iter(TB + "table-row"):
                cells = []
                for tc in tr.findall(TB + "table-cell"):
                    cells.append(odf_text(tc).strip())
                while cells and not cells[-1]:
                    cells.pop()
                rows.append(cells)
                if len(rows) > MAX_ROWS:
                    break
            while rows and not rows[-1]:
                rows.pop()
            out.append("<h2>%s</h2>%s" % (e(c.get(TB + "name", "")), table(rows[:MAX_ROWS], header=False)))
        elif c.tag == D + "page":
            inner = []
            odf_walk(c, inner, depth + 1)
            out.append("<div class=slide><h2>%s</h2>%s</div>" % (e(c.get(D + "name", "")), "".join(inner)))
        else:
            odf_walk(c, out, depth + 1)


def odf(path, title):
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(part(zf, "content.xml"))
    out = []
    odf_walk(root, out)
    return page(title, "".join(out) or "<p>Empty document.</p>")


def epub(path, title):
    with zipfile.ZipFile(path) as zf:
        names = sorted(n for n in zf.namelist() if n.lower().endswith((".xhtml", ".html", ".htm")) and not n.lower().endswith(("nav.xhtml", "toc.xhtml")))
        out = []
        for n in names[:300]:
            raw = part(zf, n).decode("utf-8", errors="replace")
            m = re.search(r"<body[^>]*>(.*)</body>", raw, re.S | re.I)
            chunk = m.group(1) if m else raw
            chunk = re.sub(r"<(script|style|svg|iframe|object|embed|form)[\s\S]*?</\1>|<img[^>]*>|<link[^>]*>", "", chunk, flags=re.I)
            chunk = re.sub(r"\s(on\w+|style|class|id|href|src)=(\"[^\"]*\"|'[^']*')", "", chunk, flags=re.I)
            out.append(chunk)
    return page(title, "<hr>".join(out) or "<p>Empty book.</p>")


# --- pdf and legacy office via the tools already on the machine -------------------------------------------------
def run(cmd, timeout):
    return subprocess.run(["nice", "-n", "10"] + cmd, capture_output=True, timeout=timeout, text=True, stdin=subprocess.DEVNULL)


def pdf(path, title):
    if not shutil.which("pdftoppm"):
        text = run(["pdftotext", "-layout", path, "-"], 60).stdout if shutil.which("pdftotext") else ""
        return page(title, "<pre>%s</pre>" % e(text)) if text.strip() else message(title, "Install poppler-utils to read pdf files here.")
    pages = 0
    if shutil.which("pdfinfo"):
        m = re.search(r"Pages:\s+(\d+)", run(["pdfinfo", path], 20).stdout)
        pages = int(m.group(1)) if m else 0
    with tempfile.TemporaryDirectory() as d:
        r = run(["pdftoppm", "-jpeg", "-jpegopt", "quality=78", "-r", "110", "-l", str(MAX_PDF_PAGES), path, os.path.join(d, "p")], 120)
        files = sorted(f for f in os.listdir(d) if f.endswith(".jpg"))
        if not files:
            why = (r.stderr or "").strip().splitlines()[-1:] or ["no pages came out"]
            return message(title, "xerm could not read this pdf (%s)." % why[0][:160])
        imgs = []
        for f in files:
            with open(os.path.join(d, f), "rb") as fh:
                imgs.append("<img class=page alt=\"page %d\" src=\"data:image/jpeg;base64,%s\">" % (len(imgs) + 1, base64.b64encode(fh.read()).decode()))
    note = ""
    if pages > len(files):
        note = "<p class=note>Showing the first %d of %d pages.</p>" % (len(files), pages)
    text = ""
    try:  # the words too, for searching with Ctrl+F (kept out of sight)
        text = run(["pdftotext", "-l", str(MAX_PDF_PAGES), path, "-"], 60).stdout[:400000]
    except (OSError, subprocess.SubprocessError):
        pass
    hidden = "<div style=\"position:absolute;left:-9999px;top:0;width:1px;height:1px;overflow:hidden\">%s</div>" % e(text) if text.strip() else ""
    return page(title, note + "".join(imgs) + hidden, "%d page%s" % (pages or len(files), "" if (pages or len(files)) == 1 else "s"))


def office_via_libreoffice(path, title):
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        return message(title, "This format needs LibreOffice to open here, and it is not installed.")
    with tempfile.TemporaryDirectory() as d:
        profile = os.path.join(d, "profile")
        r = run([exe, "-env:UserInstallation=file://" + profile, "--headless", "--norestore", "--convert-to", "html", "--outdir", d, path], 120)
        out = os.path.join(d, os.path.splitext(os.path.basename(path))[0] + ".html")
        if not os.path.isfile(out):
            return message(title, "LibreOffice could not open this file (%s)." % ((r.stderr or r.stdout or "no output").strip().splitlines() or ["no output"])[-1][:160])
        raw = open(out, encoding="utf-8", errors="replace").read()
        m = re.search(r"<body[^>]*>(.*)</body>", raw, re.S | re.I)
        body = m.group(1) if m else raw
        body = re.sub(r"<(script|iframe|object|embed|form)[\s\S]*?</\1>", "", body, flags=re.I)
        body = re.sub(r"\son\w+=(\"[^\"]*\"|'[^']*')", "", body, flags=re.I)

        def inline(mm):
            f = os.path.join(d, os.path.basename(mm.group(1)))
            if os.path.isfile(f) and os.path.getsize(f) < 3 << 20:
                kind_ = "png" if f.lower().endswith(".png") else "jpeg" if f.lower().endswith((".jpg", ".jpeg")) else "gif" if f.lower().endswith(".gif") else None
                if kind_:
                    return 'src="data:image/%s;base64,%s"' % (kind_, base64.b64encode(open(f, "rb").read()).decode())
            return 'src=""'
        body = re.sub(r'src="([^"]+)"', inline, body)
    return page(title, body)


def office_pages(path, title, fallback=None):
    """A word-processor or slide file as page pictures (via LibreOffice), so fonts, colours, images and page breaks are right.
    Without LibreOffice, or when it fails, the plain converter (text, headings, tables) is used instead."""
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if exe:
        try:
            with tempfile.TemporaryDirectory() as d:
                run([exe, "-env:UserInstallation=file://" + os.path.join(d, "profile"), "--headless", "--norestore", "--convert-to", "pdf", "--outdir", d, path], 150)
                out = os.path.join(d, os.path.splitext(os.path.basename(path))[0] + ".pdf")
                if os.path.isfile(out):
                    return pdf(out, title)
        except (OSError, subprocess.SubprocessError):
            pass
    if fallback:
        return fallback(path, title)
    return office_via_libreoffice(path, title)


def tex_engine(source=""):
    """The TeX program to compile with (tectonic, or pdflatex/xelatex/lualatex), or None when TeX is not installed."""
    if shutil.which("tectonic"):
        return "tectonic"
    pick = "xelatex" if re.search(r"\\usepackage(\[[^\]]*\])?\{(fontspec|unicode-math)\}", source) else "pdflatex"
    for name in (pick, "pdflatex", "xelatex", "lualatex"):
        if shutil.which(name):
            return name
    return None


def compile_tex(path, source=None):
    """Compile a .tex file and return its pages as HTML (the finished pdf), or an error page with the first TeX error. Blocks."""
    title = os.path.basename(path)
    if source is None:
        source = read_text(path)[0]
    eng = tex_engine(source)
    if eng is None:
        return None
    with tempfile.TemporaryDirectory() as d:
        job = "doc"
        if eng == "tectonic":
            cmd = ["tectonic", "-X", "compile", "--outdir", d, "--keep-logs", path]
            out = os.path.join(d, os.path.splitext(title)[0] + ".pdf")
        else:
            cmd = [eng, "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "-jobname", job, "-output-directory", d, path]
            out = os.path.join(d, job + ".pdf")
        log = ""
        try:
            for _ in range(2 if eng != "tectonic" else 1):  # twice, so references and the table of contents settle
                r = subprocess.run(["nice", "-n", "10"] + cmd, capture_output=True, text=True, timeout=120, cwd=os.path.dirname(path) or ".", stdin=subprocess.DEVNULL)
                log = r.stdout + r.stderr
        except subprocess.TimeoutExpired:
            return message(title, "TeX took longer than 2 minutes and was stopped.")
        if os.path.isfile(out):
            return pdf(out, title)
        lines = log.splitlines()
        err = next((i for i, l in enumerate(lines) if l.startswith("!")), None)
        shown = "\n".join(lines[err:err + 8]) if err is not None else "\n".join(lines[-8:])
        return page(title, "<p class=note>TeX could not build this file.</p><pre>%s</pre>" % e(shown))


SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", "dist", "build", ".cache", ".idea", ".next", "target"}


def project_files(root, limit=4000):
    """Files under `root` for Go to File: [(relative path, full path)], shallow ones first, skipping hidden folders and build output."""
    out = []
    root = os.path.realpath(root)
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for f in sorted(files):
            if f.startswith("."):
                continue
            full = os.path.join(dirpath, f)
            out.append((os.path.relpath(full, root), full))
            if len(out) >= limit:
                return sorted(out, key=lambda x: (x[0].count(os.sep), x[0]))
    return sorted(out, key=lambda x: (x[0].count(os.sep), x[0]))


def search_files(root, query, case=False, limit=300, include_hidden=False, max_bytes=1_000_000):
    """Find `query` in the text files under `root`: [(relative path, line number, line text)], in path order, at most `limit`.
    Binary and very large files, build folders and (unless asked) hidden ones are skipped."""
    q = query if case else query.lower()
    out = []
    if not q:
        return out
    root = os.path.realpath(root)
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and (include_hidden or not d.startswith(".")))
        for f in sorted(files):
            if f.startswith(".") and not include_hidden:
                continue
            full = os.path.join(dirpath, f)
            try:
                if os.path.getsize(full) > max_bytes:
                    continue
                with open(full, "rb") as fh:
                    raw = fh.read()
            except OSError:
                continue
            if b"\0" in raw[:2048]:
                continue
            for n, line in enumerate(raw.decode("utf-8", "replace").splitlines(), 1):
                if q in (line if case else line.lower()):
                    out.append((os.path.relpath(full, root), n, line.strip()[:200]))
                    if len(out) >= limit:
                        return out
    return out


import re as _re

_OUTLINE = {
    ".md": [(_re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$"), lambda m: (len(m.group(1)) - 1, m.group(2)))],
    ".markdown": [(_re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$"), lambda m: (len(m.group(1)) - 1, m.group(2)))],
    ".tex": [(_re.compile(r"^\\(chapter|section|subsection|subsubsection)\*?\{(.+?)\}"), lambda m: ({"chapter": 0, "section": 0, "subsection": 1, "subsubsection": 2}[m.group(1)], m.group(2)))],
    ".py": [(_re.compile(r"^(\s*)(def|class)\s+(\w+)"), lambda m: (len(m.group(1).expandtabs(4)) // 4, ("class " if m.group(2) == "class" else "") + m.group(3)))],
    ".go": [(_re.compile(r"^func\s+(?:\([^)]*\)\s*)?(\w+)"), lambda m: (0, m.group(1))), (_re.compile(r"^type\s+(\w+)\s+(struct|interface)"), lambda m: (0, "type " + m.group(1)))],
    ".rs": [(_re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+(\w+)"), lambda m: (0, m.group(1))), (_re.compile(r"^\s*(?:pub\s+)?(struct|enum|trait|impl)\s+(\w+)"), lambda m: (0, m.group(1) + " " + m.group(2)))],
    ".js": [(_re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\*?\s+(\w+)"), lambda m: (0, m.group(1))), (_re.compile(r"^\s*(?:export\s+)?class\s+(\w+)"), lambda m: (0, "class " + m.group(1))),
            (_re.compile(r"^\s*(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>"), lambda m: (0, m.group(1)))],
    ".sh": [(_re.compile(r"^(?:function\s+)?(\w+)\s*\(\)\s*\{?"), lambda m: (0, m.group(1)))],
}
_OUTLINE[".ts"] = _OUTLINE[".tsx"] = _OUTLINE[".jsx"] = _OUTLINE[".mjs"] = _OUTLINE[".js"]
_OUTLINE[".bash"] = _OUTLINE[".sh"]


def outline(text, ext):
    """[(line number, depth, title)] for Go to Symbol: headings in Markdown and LaTeX, functions and types in code. Empty for other files."""
    rules = _OUTLINE.get((ext or "").lower())
    if not rules:
        return []
    out, fence = [], False
    for n, line in enumerate((text or "").splitlines(), 1):
        if (ext or "").lower() in (".md", ".markdown") and line.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        for rx, fn in rules:
            m = rx.match(line)
            if m:
                depth, title = fn(m)
                out.append((n, depth, title.strip()))
                break
    return out

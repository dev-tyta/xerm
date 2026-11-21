"""LaTeX to a readable HTML page, without GTK or a TeX installation (unit-tested).

This covers what most documents are made of: sections, lists, emphasis, tables, figures, footnotes, code listings and all the math
(drawn by MathJax when its file is present). It is not TeX: packages that change layout, custom macros and exact pagination are not
reproduced. With a real TeX engine installed (docs_logic.compile_tex) the document is compiled instead and shown as pages."""
import base64
import html
import mimetypes
import os
import re

MAX_IMG = 4 << 20
SECTIONS = {"chapter": "h1", "section": "h2", "subsection": "h3", "subsubsection": "h4", "paragraph": "h5", "subparagraph": "h6"}
MATH_ENVS = ("equation", "align", "gather", "multline", "eqnarray", "displaymath", "flalign", "alignat")
CSS = """body{margin:0;background:#e9ecf0;color:#111;font:17px/1.6 'Latin Modern Roman','STIX Two Text','Times New Roman',Georgia,serif}
main{max-width:800px;margin:24px auto;background:#fff;padding:56px 64px;border-radius:3px;box-shadow:0 2px 14px rgba(0,0,0,.14);overflow-wrap:anywhere}
h1,h2,h3,h4,h5,h6{line-height:1.25;margin:1.5em 0 .5em}h1{font-size:1.9em}h2{font-size:1.45em}h3{font-size:1.2em}h4,h5,h6{font-size:1em}
h5,h6{font-style:italic}p{margin:.7em 0;text-align:justify;hyphens:auto}.title{text-align:center;margin-bottom:2em}.title h1{margin:0 0 .3em}.title div{margin:.2em 0}
.abstract{margin:1.5em 3em;font-size:.95em}.abstract>b{display:block;text-align:center}table{border-collapse:collapse;margin:1em auto}td,th{padding:3px 10px}
table.ruled td{border:1px solid #999}.hline td{border-top:1px solid #333}figure{margin:1.2em auto;text-align:center}figure img{max-width:100%}figcaption{font-size:.92em;margin-top:.4em}
pre{background:#f5f6f8;padding:10px 12px;border-radius:4px;overflow:auto;font:13.5px/1.45 ui-monospace,monospace;text-align:left}code{font-family:ui-monospace,monospace;font-size:.92em}
blockquote{margin:1em 2.5em}hr.pagebreak{border:0;border-top:1px dashed #b5bcc5;margin:2.5em -64px}.toc{margin:1em 0 2em}.toc a{color:inherit;text-decoration:none}
sup.fn{color:#555;cursor:help}.note{background:#fff7e0;padding:6px 10px;border-radius:4px;font:13px system-ui}"""


def _grab(s, i):
    """The balanced {...} group starting at s[i] == '{': (inside text, index after it), or (None, i) when there is none."""
    if i >= len(s) or s[i] != "{":
        return None, i
    depth, j = 0, i
    while j < len(s):
        c = s[j]
        if c == "\\":
            j += 2
            continue
        depth += c == "{"
        depth -= c == "}"
        if depth == 0:
            return s[i + 1:j], j + 1
        j += 1
    return s[i + 1:], len(s)


def _cmd(s, name, fn, opt=False, nargs=1):
    """Replace every \\name[opt]{a}{b}... with fn(args...) (arguments may contain nested braces)."""
    out, i, pat = [], 0, re.compile(r"\\" + name + r"(?![A-Za-z])")
    while True:
        m = pat.search(s, i)
        if not m:
            out.append(s[i:])
            return "".join(out)
        out.append(s[i:m.start()])
        j = m.end()
        o = None
        while j < len(s) and s[j] == " ":
            j += 1
        if opt and j < len(s) and s[j] == "[":
            k = s.find("]", j)
            if k > 0:
                o, j = s[j + 1:k], k + 1
        args = []
        for _ in range(nargs):
            while j < len(s) and s[j] == " ":
                j += 1
            a, j2 = _grab(s, j)
            if a is None:
                break
            args.append(a)
            j = j2
        out.append(fn(*(([o] if opt else []) + args)) if len(args) == nargs else "")
        i = j


INLINE = (("textbf", "<b>%s</b>"), ("textit", "<i>%s</i>"), ("emph", "<em>%s</em>"), ("texttt", "<code>%s</code>"), ("underline", "<u>%s</u>"),
          ("textsc", "<span style='font-variant:small-caps'>%s</span>"), ("textsf", "<span style='font-family:sans-serif'>%s</span>"),
          ("textrm", "%s"), ("mbox", "%s"), ("text", "%s"), ("textsuperscript", "<sup>%s</sup>"), ("textsubscript", "<sub>%s</sub>"))


def _inline(s):
    for name, fmt in INLINE:
        s = _cmd(s, name, lambda a, f=fmt: f % a)
    return s


def _link(url, text):
    """A link only for web and mail addresses, with the address fully escaped: a document must not be able to open a
    javascript: link or break out of the attribute and add script."""
    u = html.unescape(url).strip()
    if not re.match(r"(https?://|mailto:)", u, re.I):
        return text
    return '<a href="%s">%s</a>' % (html.escape(u, quote=True), text)


def _data_uri(base, name):
    for cand in (name, name + ".png", name + ".jpg", name + ".jpeg", name + ".gif", name + ".svg"):
        p = os.path.normpath(os.path.join(base or "", cand))
        if base and os.path.isfile(p) and os.path.getsize(p) <= MAX_IMG:
            mime = mimetypes.guess_type(p)[0] or ""
            if mime.startswith("image/"):
                return "data:%s;base64,%s" % (mime, base64.b64encode(open(p, "rb").read()).decode())
    return ""


def _lists(s):
    def repl(m):
        env, body = m.group(1), m.group(2)
        items = re.split(r"\\item(?![A-Za-z])", body)[1:]
        if env == "description":
            parts = []
            for it in items:
                mm = re.match(r"\s*\[(.*?)\]\s*(.*)", it, re.S)
                parts.append("<dt>%s</dt><dd>%s</dd>" % ((mm.group(1), mm.group(2)) if mm else ("", it)))
            return "<dl>%s</dl>" % "".join(parts)
        tag = "ol" if env == "enumerate" else "ul"
        return "<%s>%s</%s>" % (tag, "".join("<li>%s</li>" % re.sub(r"^\s*\[.*?\]", "", i.strip()) for i in items), tag)
    prev = None
    while prev != s:  # innermost first, so nested lists work
        prev = s
        s = re.sub(r"\\begin\{(itemize|enumerate|description)\}((?:(?!\\begin\{(?:itemize|enumerate|description)\}).)*?)\\end\{\1\}", repl, s, flags=re.S)
    return s


def _tabular(s):
    def repl(m):
        body = m.group(2)
        ruled = "\\hline" in body
        rows = []
        for line in re.split(r"\\\\(?:\[[^\]]*\])?", body):
            line = line.strip()
            if not line:
                continue
            top = "\\hline" in line
            line = re.sub(r"\\(hline|cline\{[^}]*\}|toprule|midrule|bottomrule)", "", line).strip()
            if line:
                rows.append("<tr%s>%s</tr>" % (' class="hline"' if top else "", "".join("<td>%s</td>" % c.strip() for c in line.split("&amp;"))))
        return '<table class="%s">%s</table>' % ("ruled" if ruled else "", "".join(rows))
    return re.sub(r"\\begin\{(tabular\*?|array)\}(?:\{[^}]*\})?(?:\{[^}]*\})?(.*?)\\end\{\1\}", repl, s, flags=re.S)


def render_body(src, base_dir=None):
    """(html body, headings, has_math): the document text turned into HTML."""
    src = re.sub(r"(?<!\\)%.*", "", src)
    meta = {}
    for key in ("title", "author", "date"):
        found = []
        _cmd(src, key, lambda a, f=found: f.append(a) or "")
        meta[key] = found[-1] if found else ""
    m = re.search(r"\\begin\{document\}(.*)\\end\{document\}", src, re.S)
    body = m.group(1) if m else src
    # keep verbatim and math out of the way
    keep = []

    def hold(text):
        keep.append(text)
        return "\x00%d\x00" % (len(keep) - 1)
    body = re.sub(r"\\begin\{(verbatim|lstlisting|minted)\}(?:\[[^\]]*\])?(?:\{[^}]*\})?(.*?)\\end\{\1\}", lambda mm: hold("<pre>%s</pre>" % html.escape(mm.group(2).strip("\n"))), body, flags=re.S)
    body = re.sub(r"\\verb(.)(.*?)\1", lambda mm: hold("<code>%s</code>" % html.escape(mm.group(2))), body)
    env_pat = "|".join(MATH_ENVS)
    body = re.sub(r"\\begin\{((?:%s)\*?)\}(.*?)\\end\{\1\}" % env_pat, lambda mm: hold("\\[%s\\]" % html.escape(mm.group(0))), body, flags=re.S)
    body = re.sub(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]", lambda mm: hold("\\[%s\\]" % html.escape(mm.group(1) or mm.group(2))), body, flags=re.S)
    body = re.sub(r"\\\((.+?)\\\)|(?<!\\)\$([^$\n]+?)\$", lambda mm: hold("\\(%s\\)" % html.escape(mm.group(1) or mm.group(2))), body, flags=re.S)
    has_math = any(k.startswith("\\") for k in keep)
    body = html.escape(body, quote=False)
    heads = []

    def section(name):
        tag = SECTIONS[name]
        return lambda *a: "\n\n\x02%s\x03%s\x04\n\n" % (tag, a[-1])
    for name in SECTIONS:
        body = re.sub(r"\\%s\*(?=\{)" % name, "\\\\%s" % name, body)
        body = _cmd(body, name, section(name), opt=True)

    def number(mm):  # headings are numbered in the order they appear in the document
        heads.append((mm.group(1), re.sub(r"\\[A-Za-z]+\*?|[{}]", "", mm.group(2))))
        return "<%s id=\"s%d\">%s</%s>" % (mm.group(1), len(heads), mm.group(2), mm.group(1))
    body = re.sub(r"\x02(\w+)\x03(.*?)\x04", number, body, flags=re.S)
    body = _inline(body)
    body = _cmd(body, "footnote", lambda a: "<sup class=fn title=\"%s\">\u2020</sup>" % re.sub(r"<[^>]+>", "", a).replace('"', "'"))
    body = _cmd(body, "href", _link, nargs=2)
    body = _cmd(body, "url", lambda u: _link(u, u))
    body = _cmd(body, "cite", lambda o, a: "[%s]" % a, opt=True)
    body = _cmd(body, "ref", lambda a: "?")
    body = _cmd(body, "eqref", lambda a: "(?)")
    body = _cmd(body, "label", lambda a: "")
    body = _cmd(body, "caption", lambda o, a: "<figcaption>%s</figcaption>" % a, opt=True)
    body = _cmd(body, "includegraphics", lambda o, a: ('<img src="%s" alt="%s">' % (_data_uri(base_dir, html.unescape(a)), a)) if _data_uri(base_dir, html.unescape(a)) else "<span class=note>[figure: %s]</span>" % a, opt=True)
    body = re.sub(r"\\begin\{(figure|table)\*?\}(?:\[[^\]]*\])?(.*?)\\end\{\1\*?\}", lambda mm: "<figure>%s</figure>" % mm.group(2), body, flags=re.S)
    body = re.sub(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", lambda mm: "<div class=abstract><b>Abstract</b>%s</div>" % mm.group(1), body, flags=re.S)
    body = re.sub(r"\\begin\{(quote|quotation)\}(.*?)\\end\{\1\}", lambda mm: "<blockquote>%s</blockquote>" % mm.group(2), body, flags=re.S)
    body = re.sub(r"\\begin\{center\}(.*?)\\end\{center\}", lambda mm: "<div style='text-align:center'>%s</div>" % mm.group(1), body, flags=re.S)
    body = _lists(body)
    body = _tabular(body)
    for cmd in ("newpage", "clearpage", "pagebreak", "cleardoublepage"):
        body = body.replace("\\" + cmd, "<hr class=pagebreak>")
    title = ""
    if "\\maketitle" in body:
        meta = {k: _inline(html.escape(v, quote=False)) for k, v in meta.items()}
        title = "<div class=title><h1>%s</h1><div>%s</div><div>%s</div></div>" % (meta["title"], meta["author"].replace("\\and", " \u00b7 ").replace("\\\\", "<br>"), meta["date"].replace("\\today", ""))
        body = body.replace("\\maketitle", title)
    body = body.replace("\\tableofcontents", "\x01TOC\x01")
    body = body.replace("\\LaTeX", "LaTeX").replace("\\TeX", "TeX").replace("\\ldots", "\u2026").replace("\\dots", "\u2026")
    body = re.sub(r"\\\\(?:\[[^\]]*\])?", "<br>", body)
    body = re.sub(r"\\[,;:! ]", " ", body)
    body = re.sub(r"\\([&%$#_{}])", r"\1", body)
    body = re.sub(r"\\(documentclass|usepackage|setlength|setcounter|pagestyle|thispagestyle|bibliographystyle|bibliography|vspace|hspace|centering|noindent|small|large|Large|LARGE|huge|normalsize|footnotesize|tiny|raggedright|raggedleft|bigskip|medskip|smallskip|hline|item|newline|linebreak)\*?(\[[^\]]*\])?(\{[^}]*\})?", "", body)
    body = re.sub(r"\\begin\{[^}]*\}|\\end\{[^}]*\}", "", body)
    body = re.sub(r"\\[A-Za-z]+\*?(\[[^\]]*\])?", "", body)  # any other command: its text stays, the command goes
    body = body.replace("{", "").replace("}", "").replace("~", "\u00a0").replace("---", "\u2014").replace("--", "\u2013").replace("``", "\u201c").replace("''", "\u201d")
    paras = []
    for chunk in re.split(r"\n\s*\n", body):
        chunk = chunk.strip()
        if not chunk:
            continue
        paras.append(chunk if re.match(r"<(h\d|ul|ol|dl|table|figure|pre|div|blockquote|hr)", chunk) else "<p>%s</p>" % chunk)
    out = "\n".join(paras)
    if "\x01TOC\x01" in out:
        toc = "<div class=toc>%s</div>" % "".join("<div style='margin-left:%dem'><a href=\"#s%d\">%s</a></div>" % (max(0, int(t[1]) - 2), i, h) for i, (t, h) in enumerate(heads, 1))
        out = out.replace("<p>\x01TOC\x01</p>", toc).replace("\x01TOC\x01", toc)
    out = re.sub(r"\x00(\d+)\x00", lambda mm: keep[int(mm.group(1))], out)
    return out, heads, has_math


def render_page(src, base_dir=None, math_js=None):
    body, _heads, has_math = render_body(src, base_dir)
    drawn = has_math and math_js and os.path.isfile(math_js)
    script = ""
    if drawn:
        script = ('<script>window.MathJax={tex:{inlineMath:[["\\\\(","\\\\)"]],displayMath:[["\\\\[","\\\\]"]],packages:{"[+]":["ams"]}},svg:{fontCache:"global"}};</script>'
                  '<script src="%s"></script>' % html.escape("file://" + math_js, quote=True))
    note = "<p class=note>Formulas are shown as written until the formula renderer has been downloaded.</p>" if has_math and not drawn else ""
    return "<!doctype html><html><head><meta charset=utf-8><style>%s</style></head><body><main>%s%s</main>%s</body></html>" % (CSS, note, body, script)

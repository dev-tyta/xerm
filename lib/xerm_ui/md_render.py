"""Markdown to a self-contained dark HTML page, without GTK (unit-tested).

CommonMark plus GitHub's tables, strikethrough and task lists, heading anchors, front matter, syntax
highlighting (pygments) and Mermaid diagrams. Raw HTML inside the document is escaped, never passed through,
so a document can never run script; the only script on the page is Mermaid, and only when the document has a
diagram and the renderer file is present."""
import html
import os
import re

try:
    from markdown_it import MarkdownIt
except ImportError:  # the caller falls back to the plain renderer
    MarkdownIt = None

try:
    from pygments import highlight
    from pygments.formatters import HtmlFormatter
    from pygments.lexers import get_lexer_by_name, guess_lexer
    from pygments.util import ClassNotFound
except ImportError:
    highlight = None

AVAILABLE = MarkdownIt is not None
_FRONT = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.S)
_FENCE_MERMAID = re.compile(r"^\s*(`{3,}|~{3,})\s*mermaid\b", re.M)


def _uri(path):
    """A file:// URL with '#', '%', spaces and other special characters escaped."""
    from urllib.parse import quote
    return "file://" + quote(path, safe="/")


def has_mermaid(text):
    return bool(_FENCE_MERMAID.search(text))


def _slug(s):
    s = re.sub(r"[^\w\- ]", "", s.lower()).strip().replace(" ", "-")
    return s or "section"


def _highlight(code, lang):
    if highlight is None:
        return html.escape(code)
    try:
        lexer = get_lexer_by_name(lang) if lang else guess_lexer(code)
    except ClassNotFound:
        return html.escape(code)
    return highlight(code, lexer, HtmlFormatter(nowrap=True))


def _fence(tokens, idx, options, env):
    tok = tokens[idx]
    lang = (tok.info or "").strip().split()[0] if (tok.info or "").strip() else ""
    if lang == "mermaid":
        env["mermaid"] = True
        return '<pre class="mermaid">%s</pre>\n' % html.escape(tok.content)
    body = _highlight(tok.content, lang) if lang else html.escape(tok.content)
    label = '<span class="lang">%s</span>' % html.escape(lang) if lang else ""
    return '<div class="code">%s<pre><code class="hl">%s</code></pre></div>\n' % (label, body)


def _new_md():
    md = MarkdownIt("commonmark", {"html": False, "linkify": False, "breaks": False}).enable(["table", "strikethrough"])
    md.renderer.rules["fence"] = _fence
    return md


def _anchors(tokens):
    seen = {}
    for i, t in enumerate(tokens):
        if t.type == "heading_open" and i + 1 < len(tokens):
            s = _slug(tokens[i + 1].content)
            n = seen.get(s, 0)
            seen[s] = n + 1
            t.attrSet("id", s if not n else "%s-%d" % (s, n))


_TASK = re.compile(r"<li>(<p>)?\[( |x|X)\]\s")


def _tasks(out):
    def sub(m):
        box = '<input type="checkbox" disabled%s> ' % ("" if m.group(2) == " " else " checked")
        return '<li class="task">%s%s' % (m.group(1) or "", box)
    return _TASK.sub(sub, out)


_CSS = """
:root { color-scheme: dark; }
body { background:#0f1419; color:#dfe6ee; font:15px/1.65 system-ui,-apple-system,'Segoe UI',sans-serif; margin:0; }
main { max-width: 920px; margin: 0 auto; padding: 28px 36px 60px; }
h1,h2,h3,h4,h5,h6 { color:#f2f6fa; line-height:1.25; margin:1.6em 0 .6em; font-weight:650; }
h1 { font-size:2em; border-bottom:1px solid #26303b; padding-bottom:.3em; } h2 { font-size:1.5em; border-bottom:1px solid #26303b; padding-bottom:.25em; }
h3 { font-size:1.25em; } a { color:#6cb6ff; text-decoration:none; } a:hover { text-decoration:underline; }
p, ul, ol, blockquote, table, pre, .code { margin: 0 0 1em; }
code { background:#1b2430; padding:.15em .4em; border-radius:5px; font:13px/1.5 'Ubuntu Sans Mono','DejaVu Sans Mono',monospace; }
.code { position:relative; } .code pre { background:#151c25; border:1px solid #26303b; border-radius:8px; padding:14px 16px; overflow:auto; margin:0; }
.code pre code { background:none; padding:0; } .lang { position:absolute; right:10px; top:6px; font-size:11px; color:#7f8c9b; }
blockquote { border-left:3px solid #3b4a5c; margin-left:0; padding:.1em 1em; color:#a9b6c4; }
table { border-collapse:collapse; display:block; overflow:auto; } th,td { border:1px solid #2b3744; padding:6px 12px; } th { background:#17202a; }
tr:nth-child(2n) td { background:#121921; } hr { border:0; border-top:1px solid #26303b; margin:2em 0; }
img { max-width:100%; } li.task { list-style:none; margin-left:-1.4em; } li.task input { margin-right:.5em; }
pre.mermaid { background:#151c25; border:1px solid #26303b; border-radius:8px; padding:16px; text-align:center; white-space:pre; overflow:auto; }
details.front { color:#7f8c9b; margin-bottom:1.5em; } details.front pre { background:#151c25; padding:10px 14px; border-radius:8px; }
.note { color:#f0b54a; font-size:13px; margin-bottom:8px; }
"""

_HL_CSS = ""
if highlight is not None:
    _HL_CSS = HtmlFormatter(style="monokai").get_style_defs(".hl")


_FENCES = re.compile(r"(^(?:`{3,}|~{3,}).*?^(?:`{3,}|~{3,})[ \t]*$)|(`[^`\n]*`)", re.M | re.S)
_MATH = re.compile(r"(?<!\\)\$\$(.+?)\$\$|(?<![\\$])\$(?=[^\s$])([^$\n]+?)(?<=[^\s\\])\$(?![\d$])", re.S)


def has_math(text):
    return bool(_MATH.search(_FENCES.sub("", text)))


def _hide_math(text):
    """Formulas are lifted out before Markdown sees them (it would turn the underscores and stars inside into emphasis) and put back after."""
    found = []

    def keep(m):
        if m.group(1) is not None:
            found.append(("\\[", m.group(1), "\\]", "$$"))
        else:
            found.append(("\\(", m.group(2), "\\)", "$"))
        return "XERMMATH%dX" % (len(found) - 1)

    def outside(m):  # leave code fences and code spans exactly as written
        return m.group(0)
    out, pos = [], 0
    for m in _FENCES.finditer(text):
        out.append(_MATH.sub(keep, text[pos:m.start()]))
        out.append(m.group(0))
        pos = m.end()
    out.append(_MATH.sub(keep, text[pos:]))
    return "".join(out), found


def _show_math(body, found, drawn):
    def put(m):
        o, c, e, raw = found[int(m.group(1))]
        if not drawn:
            return html.escape(raw + c + raw)
        return html.escape(o + c + e)
    return re.sub(r"XERMMATH(\d+)X", put, body)


def render_page(text, base_dir=None, mermaid_js=None, math_js=None):
    """The full HTML page for a Markdown document. mermaid_js and math_js are the paths of the Mermaid and MathJax scripts (or None)."""
    if not AVAILABLE:
        raise RuntimeError("markdown-it is not installed")
    front = ""
    m = _FRONT.match(text)
    if m:
        front = '<details class="front"><summary>front matter</summary><pre>%s</pre></details>' % html.escape(m.group(1))
        text = text[m.end():]
    text, found = _hide_math(text) if has_math(text) else (text, [])
    md = _new_md()
    env = {}
    tokens = md.parse(text, env)
    _anchors(tokens)
    body = _tasks(md.renderer.render(tokens, md.options, env))
    drawn = bool(found and math_js and os.path.isfile(math_js))
    if found:
        body = _show_math(body, found, drawn)
    scripts, note = "", ""
    if drawn:
        scripts += ('<script>window.MathJax={tex:{inlineMath:[["\\\\(","\\\\)"]],displayMath:[["\\\\[","\\\\]"]]},svg:{fontCache:"global"}};</script><script src="%s"></script>'
                    % html.escape(_uri(math_js), quote=True))
    if env.get("mermaid"):
        if mermaid_js and os.path.isfile(mermaid_js):
            scripts += ('<script src="%s"></script><script>mermaid.initialize({startOnLoad:true,theme:"dark",securityLevel:"strict"});</script>'
                       % html.escape(_uri(mermaid_js), quote=True))
        else:
            note = '<div class="note">Diagrams are shown as text: the diagram renderer is not available yet.</div>'
    base = '<base href="%s">' % html.escape(_uri(base_dir.rstrip("/") + "/"), quote=True) if base_dir else ""
    return ('<!doctype html><html><head><meta charset="utf-8">%s<style>%s%s</style></head><body><main>%s%s%s</main>%s</body></html>'
            % (base, _CSS, _HL_CSS, note, front, body, scripts))

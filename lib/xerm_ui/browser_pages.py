"""The pages xerm draws itself inside the browser: the new tab page and the "can't load this page" page. Pure Python
that returns HTML; the browser hands it to the web view. No GTK here, so it is unit-tested."""
import html
import re
import socket
import subprocess
import time
from urllib.parse import urlparse

from . import browser_theme as bt

E = html.escape

STACK = 'system-ui, "Ubuntu Sans", "Noto Sans", sans-serif'

BASE_CSS = """
*{box-sizing:border-box}
html{background:var(--bg);overflow-x:hidden}
body{margin:0;min-width:0;overflow-wrap:anywhere;background:var(--bg);color:var(--text);font:14px/1.5 %s;-webkit-font-smoothing:antialiased}
::selection{background:var(--accent);color:var(--on-accent)}
::-webkit-scrollbar{width:10px;height:10px}::-webkit-scrollbar-thumb{background:var(--line);border-radius:6px}::-webkit-scrollbar-track{background:transparent}
a{color:inherit;text-underline-offset:3px;text-decoration-color:var(--faint)}
a:hover{text-decoration-color:var(--accent)}
button{font:inherit;color:inherit}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:6px}
svg{display:block;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
""" % STACK

ICONS = {
    "search": '<path d="M10.5 10.5 14 14"/><circle cx="7" cy="7" r="4.5"/>',
    "x": '<path d="M4 4l8 8M12 4l-8 8"/>',
    "plus": '<path d="M8 3v10M3 8h10"/>',
    "ok": '<path d="M3 8.5l3.2 3.2L13 5"/>',
    "no": '<path d="M4 4l8 8M12 4l-8 8"/>',
    "skip": '<path d="M4 8h8"/>',
    "dns": '<path d="M6.5 9.5l-2 2a2.1 2.1 0 0 1-3-3l2-2M9.5 6.5l2-2a2.1 2.1 0 0 1 3 3l-2 2M5.5 10.5l5-5"/><path d="M2 14l12-12" stroke-dasharray="1 2.6"/>',
    "offline": '<path d="M1.5 6.2A9 9 0 0 1 8 4c.9 0 1.8.1 2.6.4M13.5 8a6 6 0 0 0-1.6-1.2M4.4 9.2A4.2 4.2 0 0 1 8 8M8 12.2h.01"/><path d="M2 14L14 2"/>',
    "timeout": '<circle cx="8" cy="8.5" r="5.5"/><path d="M8 5.5v3.2l2 1.3M6 1.5h4"/>',
    "tls": '<path d="M8 1.5l5 1.8v4.2c0 3-2.1 5-5 6-2.9-1-5-3-5-6V3.3z"/><path d="M8 5.5v3M8 10.6h.01"/>',
    "refused": '<circle cx="8" cy="8" r="6"/><path d="M4 12L12 4"/>',
    "vpn": '<path d="M8 1.5l5 1.8v4.2c0 3-2.1 5-5 6-2.9-1-5-3-5-6V3.3z"/><path d="M5.5 8l2 2 3-3.5"/>',
    "other": '<circle cx="8" cy="8" r="6"/><path d="M8 5v3.4M8 11h.01"/>',
}


def icon(name, size=16):
    return '<svg width="%d" height="%d" viewBox="0 0 16 16" aria-hidden="true">%s</svg>' % (size, size, ICONS[name])


def _hue(text):
    return sum(ord(c) * (i + 3) for i, c in enumerate(text)) % 360


def _logo(theme, height=22):
    from . import logo
    return '<img class="logo" alt="xerm" height="%d" src="%s">' % (height, logo.data_uri("lockup", bt.get(theme)["scheme"]))


def _page(theme, title, body, script="", bg="theme", has_image=False):
    fx_css, fx_html = bt.motion_layer(theme, bg, has_image)
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>%s</title>'
            '<meta name="color-scheme" content="%s"><style>%s%s%s</style></head><body>%s%s<script>'
            'const send=(m)=>window.webkit.messageHandlers.xerm.postMessage(JSON.stringify(m));'
            'document.addEventListener("visibilitychange",()=>document.body.classList.toggle("paused",document.hidden));%s</script></body></html>'
            % (E(title), bt.get(theme)["scheme"], bt.page_vars(theme), BASE_CSS, fx_css, fx_html, body, script))


# --- new tab ----------------------------------------------------------------------------------------------------

HOME_CSS = """
main{width:min(880px,100%);margin:0 auto;padding:56px 40px 72px}
.logo{display:block;margin:0 0 22px;opacity:.95}
.search{position:relative}
.search svg{position:absolute;left:18px;top:18px;color:var(--faint)}
.search input{width:100%;height:52px;padding:0 64px 0 48px;font-size:16px;color:var(--text);background:color-mix(in srgb,var(--panel) 88%,transparent);border:1px solid var(--line);border-radius:14px;transition:border-color .18s,box-shadow .18s,background .18s;box-shadow:0 1px 0 color-mix(in srgb,#fff 4%,transparent) inset,0 8px 24px -12px rgba(0,0,0,.5)}
.search kbd{position:absolute;right:14px;top:14px;height:24px;min-width:24px;padding:0 7px;display:grid;place-items:center;font:12px system-ui;color:var(--faint);border:1px solid var(--line);border-radius:6px;background:var(--bg)}
.search input::placeholder{color:var(--faint)}
.search input:hover{border-color:color-mix(in srgb,var(--accent) 35%,var(--line))}
.search input:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 22%,transparent)}
.agents{display:inline-flex;gap:8px;align-items:center;margin:14px 2px 0;font-size:13px;color:var(--dim);text-decoration:none;background:none;border:0;padding:2px 0;cursor:pointer}
.agents:hover{color:var(--text)}
.agents b{font-weight:600;color:var(--text)}
.agents .need{color:var(--accent)}
h2{margin:48px 0 14px;font-size:13px;font-weight:600;color:var(--dim);letter-spacing:.01em}
.pins{display:grid;grid-template-columns:repeat(auto-fill,minmax(132px,1fr));gap:10px}
.tile{position:relative;display:flex;flex-direction:column;justify-content:space-between;height:96px;padding:14px;text-align:left;background:color-mix(in srgb,var(--panel) 90%,transparent);border:1px solid var(--line);border-radius:14px;cursor:pointer;transition:transform .18s cubic-bezier(.2,.7,.2,1),background .18s,border-color .18s,box-shadow .18s}
.tile:hover{transform:translateY(-2px);background:var(--raised);border-color:color-mix(in srgb,var(--accent) 50%,var(--line));box-shadow:0 10px 24px -14px rgba(0,0,0,.6)}
.tile:active{transform:translateY(0)}
.tile .name{font-size:13px;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;width:100%}
.ico{position:relative;flex:none;width:32px;height:32px;border-radius:9px;display:grid;place-items:center;font-size:13px;font-weight:700;color:#fff;overflow:hidden}
.ico img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;background:var(--panel)}
.un{position:absolute;top:8px;right:8px;width:22px;height:22px;display:grid;place-items:center;border:0;border-radius:6px;background:transparent;color:var(--faint);opacity:0;cursor:pointer}
.tile:hover .un,.un:focus-visible{opacity:1}
.un:hover{background:var(--line);color:var(--text)}
.add{border-style:dashed;background:transparent;color:var(--dim);align-items:flex-start}
.add .ico{background:var(--raised)!important;color:var(--dim)}
.recent{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:1fr 1fr;gap:2px 20px}
.recent a{display:flex;gap:12px;align-items:center;padding:8px 10px;border-radius:8px;text-decoration:none;min-width:0}
.recent a:hover{background:var(--panel)}
.recent .t{min-width:0}
.recent .t div{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.recent .sub{font-size:12px;color:var(--faint)}
.empty{color:var(--faint);margin:0}
#addf{display:none;margin-top:12px;gap:8px;grid-template-columns:1fr 2fr auto auto}
#addf.open{display:grid}
#addf input{height:36px;padding:0 10px;color:var(--text);background:var(--panel);border:1px solid var(--line);border-radius:8px;font-size:13px}
#addf input:focus{outline:none;border-color:var(--accent)}
.btn{height:36px;padding:0 14px;border-radius:8px;border:1px solid var(--line);background:var(--panel);cursor:pointer}
.btn.primary{background:var(--accent);border-color:var(--accent);color:var(--on-accent);font-weight:600}
@media (max-width:640px){.recent{grid-template-columns:1fr}main{padding:32px 20px}}
"""


def _ago(ts, now=None):
    d = max(0, int((now or time.time()) - ts))
    if d < 90:
        return "just now"
    if d < 3600:
        return "%d min ago" % (d // 60)
    if d < 86400:
        return "%d h ago" % (d // 3600)
    return "%d d ago" % (d // 86400)


def _disc(name, host):
    letter = E((name or host or "?").strip()[:1].upper() or "?")
    img = '<img src="xerm://icon/%s" alt="" onerror="this.remove()">' % E(host, quote=True) if host else ""
    return '<span class="ico" style="background:hsl(%d 42%% 38%%)">%s%s</span>' % (_hue(host or name or "?"), letter, img)


def home_html(theme, pins, recent, status=None, engine="DuckDuckGo", now=None, bg="theme", has_image=False):
    """pins: [(name, url)]; recent: [(title, url, ts)]; status: {"working": n, "waiting": n} from the agent daemon."""
    tiles = []
    for name, url in pins:
        host = urlparse(url).netloc.lower()
        tiles.append('<div class="tile" role="link" tabindex="0" data-url="%s" title="%s">%s<span class="name">%s</span>'
                     '<button class="un" data-unpin="%s" aria-label="Unpin %s">%s</button></div>'
                     % (E(url, True), E(url, True), _disc(name, host), E(name), E(url, True), E(name, True), icon("x", 12)))
    tiles.append('<button class="tile add" id="addbtn"><span class="ico">%s</span><span class="name">Pin a site</span></button>' % icon("plus", 14))
    rows = []
    for title, url, ts in recent:
        host = urlparse(url).netloc.lower()
        rows.append('<li><a href="%s">%s<span class="t"><div>%s</div><div class="sub">%s &middot; %s</div></span></a></li>'
                    % (E(url, True), _disc(title, host), E(title or url), E(host), E(_ago(ts, now))))
    recent_html = '<ul class="recent">%s</ul>' % "".join(rows) if rows else '<p class="empty">Pages you visit show up here.</p>'
    st = status or {}
    w, n = int(st.get("working", 0)), int(st.get("waiting", 0))
    agents = ""
    if st:
        agents = ('<button class="agents" data-board><span><b>%d</b> working</span><span class="%s"><b>%d</b> need%s you</span></button>'
                  % (w, "need" if n else "", n, "" if n != 1 else "s"))
    body = ('<main>%s<form class="search" id="f" role="search">%s<input id="q" type="text" autocomplete="off" spellcheck="false" autofocus '
            'placeholder="Search with %s or enter an address" aria-label="Search or enter an address"><kbd aria-hidden="true">/</kbd></form>%s'
            '<h2>Pinned</h2><div class="pins">%s</div>'
            '<form id="addf" autocomplete="off"><input id="an" placeholder="Name" aria-label="Name"><input id="au" placeholder="Address" aria-label="Address">'
            '<button class="btn primary" type="submit">Pin</button><button class="btn" type="button" id="ac">Cancel</button></form>'
            '<h2>Pick up where you left off</h2>%s</main>' % (_logo(theme), icon("search"), E(engine), agents, "".join(tiles), recent_html))
    script = """
const q=document.getElementById('q');document.addEventListener('keydown',e=>{if(e.key==='/'&&document.activeElement!==q&&!/INPUT|TEXTAREA/.test(document.activeElement.tagName)){e.preventDefault();q.focus()}});
document.getElementById('f').addEventListener('submit',e=>{e.preventDefault();if(q.value.trim())send({a:'go',q:q.value})});
document.querySelectorAll('.tile[data-url]').forEach(t=>{
  const go=()=>send({a:'go',q:t.dataset.url});
  t.addEventListener('click',e=>{if(e.target.closest('.un'))return;go()});
  t.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();go()}});
});
document.querySelectorAll('[data-unpin]').forEach(b=>b.addEventListener('click',e=>{e.stopPropagation();send({a:'unpin',url:b.dataset.unpin})}));
const f=document.getElementById('addf');
document.getElementById('addbtn').addEventListener('click',()=>{f.classList.add('open');document.getElementById('an').focus()});
document.getElementById('ac').addEventListener('click',()=>f.classList.remove('open'));
f.addEventListener('submit',e=>{e.preventDefault();const u=document.getElementById('au').value.trim();if(u)send({a:'pin',name:document.getElementById('an').value.trim(),url:u})});
const b=document.querySelector('[data-board]');if(b)b.addEventListener('click',()=>send({a:'board'}));
"""
    return _page(theme, "New tab", "<style>%s</style>%s" % (HOME_CSS, body), script, bg, has_image)


# --- when a page cannot load ------------------------------------------------------------------------------------

ERR_CSS = """
main{width:min(600px,100%);margin:0 auto;padding:12vh 32px 64px}
.mark{width:56px;height:56px;border-radius:14px;display:grid;place-items:center;background:var(--raised);border:1px solid var(--line);color:var(--danger)}
.mark svg{width:26px;height:26px}
h1{margin:20px 0 8px;font-size:28px;line-height:1.2;font-weight:650;letter-spacing:-.01em;overflow-wrap:anywhere;text-wrap:balance}
.lead{margin:0;font-size:16px;color:var(--dim);max-width:60ch;text-wrap:pretty}
.actions{display:flex;flex-wrap:wrap;gap:10px;margin:24px 0 0}
.btn{height:38px;padding:0 16px;border-radius:8px;border:1px solid var(--line);background:var(--panel);cursor:pointer;font-weight:500}
.btn:hover{background:var(--raised)}
.btn.primary{background:var(--accent);border-color:var(--accent);color:var(--on-accent);font-weight:600}
.btn.primary:hover{filter:brightness(1.08)}
h2{margin:36px 0 8px;font-size:13px;font-weight:600;color:var(--dim)}
.checks{list-style:none;margin:0;padding:0;border-top:1px solid var(--line)}
.checks li{display:grid;grid-template-columns:20px 1fr auto;gap:12px;align-items:center;padding:10px 0;border-bottom:1px solid var(--line)}
.checks .detail{color:var(--faint);font-size:13px;text-align:right}
.s-ok{color:var(--ok)}.s-no{color:var(--danger)}.s-skip{color:var(--faint)}
.tips{margin:0;padding-left:20px;color:var(--dim)}
.tips li{margin:4px 0;max-width:62ch}
.foot{margin-top:44px;opacity:.7}
details{margin-top:28px;color:var(--faint);font-size:13px}
summary{cursor:pointer;width:max-content}
pre{margin:8px 0 0;padding:12px;background:var(--panel);border:1px solid var(--line);border-radius:8px;white-space:pre-wrap;overflow-wrap:anywhere;color:var(--dim);font:12px/1.5 ui-monospace,"Ubuntu Sans Mono",monospace}
"""

_STATE_LABEL = {"ok": "Passed", "no": "Failed", "skip": "Not tested"}


def classify(message, online=True, dns_ok=None):
    """What kind of failure this is, from the engine's message and the checks xerm ran."""
    m = (message or "").lower()
    if not online:
        return "offline"
    if any(s in m for s in ("proxy", "socks")):
        return "vpn"
    if dns_ok is False or any(s in m for s in ("resolving", "name or service not known", "no such host", "temporary failure in name", "dns")):
        return "dns"
    if any(s in m for s in ("timed out", "timeout", "cancelled", "canceled")):
        return "timeout"
    if any(s in m for s in ("refused", "unreachable", "reset")):
        return "refused"
    if any(s in m for s in ("tls", "certificate", "ssl", "handshake")):
        return "tls"
    return "other"


def diagnose(host, connect=None, resolve=None, resolver=None, budget=3.0):
    """Quick, bounded checks: is the network up, does the name resolve, does the server answer.
    Returns {"online","dns","reach","resolver","ip"}; each check is True, False or None (not run)."""
    import threading

    def _connect(addr, port, t=1.5):
        try:
            socket.create_connection((addr, port), t).close()
            return True
        except OSError:
            return False

    def _resolve(h):
        try:
            return socket.getaddrinfo(h, None, proto=socket.IPPROTO_TCP)[0][4][0]
        except OSError:
            return None

    def _resolver():
        try:
            out = subprocess.run(["resolvectl", "status"], capture_output=True, text=True, timeout=1.5).stdout
            m = re.search(r"Current DNS Server:\s*(\S+)", out)
            if m:
                return m.group(1)
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            for line in open("/etc/resolv.conf"):
                if line.startswith("nameserver"):
                    return line.split()[1]
        except OSError:
            pass
        return ""

    connect, resolve, resolver = connect or _connect, resolve or _resolve, resolver or _resolver
    res = {"online": None, "dns": None, "reach": None, "resolver": "", "ip": ""}
    box = {}

    def run():
        box["online"] = connect("1.1.1.1", 443) or connect("8.8.8.8", 53)
        box["resolver"] = resolver()
        if host:
            ip = resolve(host)
            box["dns"], box["ip"] = ip is not None, ip or ""
            if ip and box["online"]:
                box["reach"] = connect(ip, 443, 3.0) or connect(ip, 80, 3.0)
    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(budget)
    res.update(box)
    return res


def build_info(url, raw, diag):
    """Everything the error page says, from the failed address, the engine's message and the checks."""
    host = urlparse(url).hostname or url
    kind = classify(raw, online=diag.get("online") is not False, dns_ok=diag.get("dns"))
    res = diag.get("resolver") or "your DNS server"
    info = {"kind": kind, "host": host, "url": url, "raw": raw}
    if kind == "offline":
        info.update(title="You're offline", lead="xerm can't reach the internet from this computer, so %s can't load." % host,
                    tips=["Check that Wi-Fi or the network cable is connected.", "Try again once the connection is back; xerm retries by itself when it returns."])
    elif kind == "vpn":
        info.update(title="The VPN isn't connected", lead="This profile is set to use the VPN, so xerm will not load %s without it." % host,
                    tips=["Open the shield menu in the toolbar and connect to a location.", "Or turn off \u201cUse the VPN in this profile\u201d there."])
    elif kind == "dns":
        info.update(title="Can't find %s" % host,
                    lead="Your connection works, but %s couldn't find this address." % ("the DNS server at " + res if diag.get("resolver") else "your DNS server"),
                    tips=["Try again. A DNS server sometimes answers wrongly for a moment.", "Check the address for typing mistakes.",
                          "If other sites load, change your DNS server (for example 1.1.1.1 or 8.8.8.8) in your network settings.",
                          "Open the page in Chrome to see whether the problem is only here."])
    elif kind == "timeout":
        tips = ["Try again in a moment; the site may be busy or down.", "Check your connection if other sites are slow too."]
        if str(diag.get("ip", "")).endswith(".0"):  # some networks drop traffic to addresses ending in .0, which Cloudflare sites use
            tips.insert(0, "Your network may be blocking this server's address (%s). The site usually works through a VPN or another network." % diag["ip"])
        info.update(title="%s isn't answering" % host, lead="The address was found, but the server didn't respond in time.", tips=tips)
    elif kind == "refused":
        info.update(title="%s refused the connection" % host, lead="The server was reached but won't accept the connection.",
                    tips=["If this is a local app, check that it is running and on the right port.", "Try again later if it is a public site."])
    elif kind == "tls":
        info.update(title="Can't make a secure connection to %s" % host, lead="The site's security certificate couldn't be trusted, so xerm stopped before sending anything.",
                    tips=["Check that your computer's date and time are right.", "Don't continue if this is a site where you sign in or pay."])
    else:
        info.update(title="Can't load %s" % host, lead="Something went wrong while loading this page.", tips=["Try again.", "Open the page in Chrome to compare."])
    st = lambda v: "ok" if v else ("no" if v is False else "skip")
    info["checks"] = [
        ("Internet connection", st(diag.get("online")), "Reachable" if diag.get("online") else ("Not reachable" if diag.get("online") is False else "")),
        ("DNS lookup", st(diag.get("dns")), (diag.get("ip") or "") if diag.get("dns") else (("Failed via " + diag["resolver"]) if diag.get("dns") is False and diag.get("resolver") else ("Failed" if diag.get("dns") is False else ""))),
        ("Site answers", st(diag.get("reach")), "Connected" if diag.get("reach") else ("No answer" if diag.get("reach") is False else "")),
    ]
    return info


def error_html(theme, info):
    rows = "".join('<li><span class="s-%s">%s</span><span>%s</span><span class="detail">%s</span></li>'
                   % (s, icon(s), E(label), E(detail or _STATE_LABEL[s])) for label, s, detail in info["checks"])
    tips = "".join("<li>%s</li>" % E(t) for t in info["tips"])
    body = ('<main><div class="mark">%s</div><h1>%s</h1><p class="lead">%s</p>'
            '<div class="actions"><button class="btn primary" id="retry">Try again</button><button class="btn" id="back">Go back</button>'
            '<button class="btn" id="chrome">Open in Chrome</button></div>'
            '<h2>What xerm checked</h2><ul class="checks">%s</ul><h2>Things to try</h2><ul class="tips">%s</ul>'
            '<details><summary>Technical details</summary><pre>%s\n%s</pre></details><div class="foot">%s</div></main>'
            % (icon(info["kind"] if info["kind"] in ICONS else "other"), E(info["title"]), E(info["lead"]), rows, tips, E(info["url"]), E(info["raw"] or ""), _logo(theme, 16)))
    script = """
document.getElementById('retry').addEventListener('click',()=>send({a:'retry'}));
document.getElementById('back').addEventListener('click',()=>send({a:'back'}));
document.getElementById('chrome').addEventListener('click',()=>send({a:'chrome',url:%s}));
%s
""" % (_js(info["url"]), "window.addEventListener('online',()=>send({a:'retry'}));" if info["kind"] == "offline" else "")
    return _page(theme, info["title"], "<style>%s</style>%s" % (ERR_CSS, body), script)


def _js(s):
    import json
    return json.dumps(s).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")

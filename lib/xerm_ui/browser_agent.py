"""Lets agents use the xerm browser. Agents call tools (through xerm's MCP server and the daemon); this runs them
on the page the user sees: read it as text with numbered controls, click, type, scroll, take a screenshot. Every
agent is asked once before it may touch the browser, and each action shows on the Hub."""
import base64
import os
import io
import json
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from . import browser_logic as bl

# --- the page side ----------------------------------------------------------------------------------------------

SNAPSHOT_JS = r"""(() => {
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && r.bottom > 0 && r.right > 0; };
  const sel = 'a[href],button,input,textarea,select,summary,[role=button],[role=link],[role=checkbox],[role=tab],[role=menuitem],[role=switch],[role=option],[contenteditable=true],[onclick]';
  document.querySelectorAll('[data-xerm]').forEach(e => e.removeAttribute('data-xerm'));
  const out = []; let n = 0;
  for (const e of document.querySelectorAll(sel)) {
    if (!vis(e) || out.length >= %(limit)d) continue;
    n += 1; e.setAttribute('data-xerm', String(n));
    const name = (e.getAttribute('aria-label') || e.innerText || e.value || e.placeholder || e.title || e.alt || '').replace(/\s+/g, ' ').trim().slice(0, 80);
    out.push({ref: n, tag: e.tagName.toLowerCase(), role: e.getAttribute('role') || '', type: e.type || '', name,
              value: ('value' in e && e.type !== 'password') ? String(e.value).slice(0, 60) : '', href: e.href ? e.href.slice(0, 120) : '',
              checked: e.checked === undefined ? undefined : !!e.checked, disabled: !!e.disabled});
  }
  const text = (document.body ? document.body.innerText : '').replace(/\n{3,}/g, '\n\n').slice(0, %(text)d);
  return JSON.stringify({url: location.href, title: document.title, text, elements: out, scrollY: Math.round(scrollY), height: document.documentElement.scrollHeight});
})()"""

CLICK_JS = r"""(() => {
  const e = document.querySelector('[data-xerm="%(ref)d"]');
  if (!e) return JSON.stringify({error: 'no element with that number: take a new snapshot'});
  e.scrollIntoView({block: 'center', inline: 'center'});
  const r = e.getBoundingClientRect(); const o = {bubbles: true, cancelable: true, view: window, clientX: r.x + r.width / 2, clientY: r.y + r.height / 2};
  for (const t of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click']) e.dispatchEvent(new MouseEvent(t, o));
  if (e.focus) e.focus();
  return JSON.stringify({ok: true});
})()"""

TYPE_JS = r"""(() => {
  const e = document.querySelector('[data-xerm="%(ref)d"]');
  if (!e) return JSON.stringify({error: 'no element with that number: take a new snapshot'});
  e.scrollIntoView({block: 'center'}); e.focus();
  const text = %(text)s;
  if (e.isContentEditable) { e.textContent = text; e.dispatchEvent(new InputEvent('input', {bubbles: true, data: text})); }
  else {
    const proto = e.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const set = Object.getOwnPropertyDescriptor(proto, 'value'); (set && set.set ? set.set : (v) => { e.value = v; }).call(e, text);
    e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true}));
  }
  if (%(submit)s) {
    for (const t of ['keydown', 'keypress', 'keyup']) e.dispatchEvent(new KeyboardEvent(t, {key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true}));
    if (e.form && e.form.requestSubmit) { try { e.form.requestSubmit(); } catch (x) {} }
  }
  return JSON.stringify({ok: true});
})()"""

PRESS_JS = r"""(() => {
  const e = document.activeElement || document.body; const k = %(key)s;
  for (const t of ['keydown', 'keypress', 'keyup']) e.dispatchEvent(new KeyboardEvent(t, {key: k, bubbles: true, cancelable: true}));
  return JSON.stringify({ok: true});
})()"""

SCROLL_JS = r"""(() => { window.scrollBy({top: %(dy)d, behavior: 'instant'}); return JSON.stringify({scrollY: Math.round(scrollY), height: document.documentElement.scrollHeight}); })()"""

WAIT_TEXT_JS = r"""(() => JSON.stringify({found: (document.body ? document.body.innerText : '').includes(%(text)s)}))()"""


def snapshot_js(limit=150, text=3000):
    return SNAPSHOT_JS % {"limit": max(1, min(limit, 300)), "text": max(200, min(text, 12000))}


def click_js(ref):
    return CLICK_JS % {"ref": int(ref)}


def type_js(ref, text, submit=False):
    return TYPE_JS % {"ref": int(ref), "text": json.dumps(text), "submit": "true" if submit else "false"}


def press_js(key):
    return PRESS_JS % {"key": json.dumps(str(key)[:30])}


def scroll_js(dy):
    return SCROLL_JS % {"dy": int(dy)}


def wait_text_js(text):
    return WAIT_TEXT_JS % {"text": json.dumps(text)}


def render_snapshot(s):
    """The page as plain text for an agent: header, numbered controls, then the visible text."""
    lines = ["%s\n%s" % (s.get("title", ""), s.get("url", "")), ""]
    for e in s.get("elements") or []:
        kind = e.get("role") or e.get("type") or e.get("tag")
        bits = ["[%d] %s" % (e["ref"], kind)]
        if e.get("name"):
            bits.append('"%s"' % e["name"])
        if e.get("value"):
            bits.append("value=%r" % e["value"])
        if e.get("checked") is not None and (e.get("type") in ("checkbox", "radio") or e.get("role") in ("checkbox", "switch")):
            bits.append("checked" if e["checked"] else "unchecked")
        if e.get("disabled"):
            bits.append("(disabled)")
        if e.get("href") and e["tag"] == "a":
            bits.append("-> " + e["href"])
        lines.append(" ".join(bits))
    lines += ["", "--- page text ---", s.get("text", "")]
    return "\n".join(lines)


def render_console(entries):
    """What the page logged since the last read, as plain lines."""
    if isinstance(entries, dict):
        return "console not readable: %s" % entries.get("error", "unknown")
    if not entries:
        return "no errors, warnings or failed files since the last check"
    return "\n".join("[%s] %s" % (e.get("k", "?"), e.get("m", "")) for e in entries)


def render_audit(issues):
    """A front-end review of the page, grouped by kind."""
    if isinstance(issues, dict):
        return "audit not possible: %s" % issues.get("error", "unknown")
    if not issues:
        return "no issues found by the quick audit (layout overflow, images, control names, labels, contrast, tap size, document basics)"
    groups = {}
    for i in issues:
        groups.setdefault(i.get("type", "other"), []).append(i)
    lines = ["%d issues" % len(issues)]
    for kind, items in groups.items():
        lines.append("")
        lines.append("%s (%d)" % (kind, len(items)))
        for i in items:
            lines.append("- %s%s" % (i.get("detail", ""), "  [%s]" % i["at"] if i.get("at") else ""))
    return "\n".join(lines)


# --- the browser side -------------------------------------------------------------------------------------------

class AgentBridge:
    """Carries out agent requests on a BrowserView. Requests arrive from the daemon one at a time (a long poll);
    each is run on the window's main thread and answered with a result or an error message."""

    def __init__(self, get_view, client, window=None):
        self.get_view, self.client, self.window = get_view, client, window
        # agent name -> True / False for this run of xerm. XERM_BROWSER_ALLOW (a comma list, or *) pre-approves agents for
        # unattended runs such as tests.
        self.allowed = {a.strip(): True for a in os.environ.get("XERM_BROWSER_ALLOW", "").split(",") if a.strip()}
        self.allow_all = "*" in self.allowed
        self.stop = False

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while not self.stop:
            try:
                req = self.client.call("browser.next", None, timeout=35) or {}
            except RuntimeError:
                time.sleep(3)  # the daemon is restarting: try again shortly
                continue
            if req.get("id"):
                GLib.idle_add(self.execute, req)

    def _reply(self, rid, result=None, error=""):
        def send():
            try:
                self.client.call("browser.reply", {"id": rid, "result": result, "error": error}, timeout=10)
            except RuntimeError:
                pass
        threading.Thread(target=send, daemon=True).start()

    @property
    def view(self):
        return self.get_view()

    def execute(self, req):
        rid, action, args, agent = req["id"], req.get("action"), req.get("args") or {}, req.get("agent") or "an agent"
        if not self._permitted(agent):
            self._reply(rid, error="the user did not allow %s to use the xerm browser" % agent)
            return False
        try:
            self.run(action, args, lambda res=None, err="": self._reply(rid, res, err))
        except Exception as e:  # a bad argument must come back as a message, never as a stuck request
            self._reply(rid, error="%s: %s" % (type(e).__name__, e))
        return False

    def _permitted(self, agent):
        if self.allow_all:
            return True
        if agent not in self.allowed:
            dlg = Gtk.MessageDialog(transient_for=self.window, message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.NONE,
                                    text="Let %s use the xerm browser?" % agent)
            dlg.format_secondary_text("It will be able to open pages, read them, click and type in them, with your logins. "
                                      "Every action shows on the Hub. You are asked once while xerm runs.")
            dlg.add_buttons("Block", Gtk.ResponseType.NO, "Allow", Gtk.ResponseType.YES)
            self.allowed[agent] = dlg.run() == Gtk.ResponseType.YES
            dlg.destroy()
        return self.allowed[agent]

    # --- actions ---------------------------------------------------------------------------------------------
    def run(self, action, a, done):
        v = self.view
        if action == "tabs":
            return done([{"index": i, "title": t.title, "url": t.url, "current": t is v.cur, "loaded": t.web is not None} for i, t in enumerate(v.tabs)])
        if action == "open":
            url = bl.normalize(a.get("url", ""))
            if not url:
                return done(err="that is not an address the browser opens")
            tab = v.new_tab(url=url, select=True) if a.get("new_tab", True) or v.cur is None else v.cur
            v._go(url)
            return self._after_load(tab, lambda: done({"url": tab.url, "title": tab.title}))
        if action == "switch":
            i = int(a.get("index", -1))
            if not 0 <= i < len(v.tabs):
                return done(err="no tab with that index")
            v.list.select_row(v.tabs[i].row)
            return done({"url": v.cur.url, "title": v.cur.title})
        if action == "close":
            i = a.get("index")
            tab = v.tabs[int(i)] if i is not None and 0 <= int(i) < len(v.tabs) else v.cur
            if tab is None:
                return done(err="no tab to close")
            v.close_tab(tab)
            return done()
        tab = v.cur
        if tab is None or tab.web is None:
            return done(err="no page is open in the browser: open one first")
        web = tab.web
        if action == "back":
            web.go_back()
            return self._after_load(tab, lambda: done({"url": tab.url}))
        if action == "forward":
            web.go_forward()
            return self._after_load(tab, lambda: done({"url": tab.url}))
        if action == "reload":
            web.reload()
            return self._after_load(tab, lambda: done({"url": tab.url}))
        if action == "snapshot":
            return self._js(web, snapshot_js(a.get("limit", 150), a.get("text", 3000)), lambda r: done(render_snapshot(r) if "error" not in r else None, r.get("error", "")))
        if action == "click":
            return self._js(web, click_js(a["ref"]), lambda r: self._settle(tab, r, done))
        if action == "type":
            return self._js(web, type_js(a["ref"], str(a.get("text", "")), bool(a.get("submit"))), lambda r: self._settle(tab, r, done))
        if action == "press":
            return self._js(web, press_js(a.get("key", "Enter")), lambda r: self._settle(tab, r, done))
        if action == "scroll":
            return self._js(web, scroll_js(a.get("dy", 600)), lambda r: done(r))
        if action == "wait":
            return self._wait(web, a, done)
        if action == "eval":
            return self._js(web, "(() => { try { return JSON.stringify({value: String((%s))}); } catch (e) { return JSON.stringify({error: String(e)}); } })()" % a.get("script", "null"),
                            lambda r: done(r.get("value") if "error" not in r else None, r.get("error", "")))
        if action == "console":
            return self._js(web, bl.CONSOLE_JS, lambda r: done(render_console(r)))
        if action == "audit":
            return self._js(web, bl.AUDIT_JS, lambda r: done(render_audit(r)))
        if action == "screenshot":
            return self._shot(web, done)
        return done(err="unknown action: %s" % action)

    def _js(self, web, script, cb):
        def finished(w, res, _d):
            try:
                val = w.evaluate_javascript_finish(res).to_string()
                cb(json.loads(val) if val else {})
            except Exception as e:
                cb({"error": "the page refused the script: %s" % e})
        web.evaluate_javascript(script, -1, None, None, None, finished, None)

    def _settle(self, tab, r, done):
        """After a click or typing the page may load something new: wait a moment, then report where we are."""
        if "error" in r:
            return done(err=r["error"])
        GLib.timeout_add(700, lambda: (done({"ok": True, "url": tab.url, "title": tab.title}), False)[1])

    def _after_load(self, tab, then, limit=20):
        """Call then() when the tab has finished loading (or after `limit` seconds)."""
        start = time.time()

        def check():
            loading = tab.web is not None and tab.web.is_loading()
            if loading and time.time() - start < limit:
                return True
            then()
            return False
        GLib.timeout_add(300, check)

    def _wait(self, web, a, done):
        deadline = time.time() + min(float(a.get("seconds", 10)), 30)
        if not a.get("text"):
            return GLib.timeout_add(int(min(float(a.get("seconds", 1)), 30) * 1000), lambda: (done({"ok": True}), False)[1])

        def poll():
            self._js(web, wait_text_js(a["text"]), lambda r: done({"found": True}) if r.get("found") else (done({"found": False}) if time.time() > deadline else GLib.timeout_add(500, poll)))
            return False
        poll()

    def _shot(self, web, done):
        gi.require_version("WebKit2", "4.1")
        from gi.repository import WebKit2

        def finished(w, res, _d):
            try:
                surf = w.get_snapshot_finish(res)
                buf = io.BytesIO()
                surf.write_to_png(buf)
                done({"png": base64.b64encode(buf.getvalue()).decode(), "width": surf.get_width(), "height": surf.get_height()})
            except Exception as e:
                done(err="could not take a screenshot: %s" % e)
        web.get_snapshot(WebKit2.SnapshotRegion.VISIBLE, WebKit2.SnapshotOptions.NONE, None, finished, None)

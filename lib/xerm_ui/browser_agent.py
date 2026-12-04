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
  const prev = e.style.outline; e.style.outline = '3px solid #5aa9ff'; e.style.outlineOffset = '2px'; setTimeout(() => { e.style.outline = prev; }, 1100);
  const r = e.getBoundingClientRect(); const o = {bubbles: true, cancelable: true, view: window, clientX: r.x + r.width / 2, clientY: r.y + r.height / 2};
  for (const t of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click']) e.dispatchEvent(new MouseEvent(t, o));
  if (e.focus) e.focus();
  return JSON.stringify({ok: true});
})()"""

TYPE_JS = r"""(() => {
  const e = document.querySelector('[data-xerm="%(ref)d"]');
  if (!e) return JSON.stringify({error: 'no element with that number: take a new snapshot'});
  e.scrollIntoView({block: 'center'}); e.focus();
  const prev = e.style.outline; e.style.outline = '3px solid #5aa9ff'; e.style.outlineOffset = '2px'; setTimeout(() => { e.style.outline = prev; }, 1100);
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


def summarize(action, a):
    """What an agent step is, in a few words, for the activity list. Typed text is never shown (it may be a password)."""
    a = a or {}
    if action == "capture_screenshot":
        return "screenshot of %s" % ("the whole screen" if a.get("target") == "screen" else "xerm")
    if action == "capture_record_start":
        return "start recording %s%s" % ("the whole screen" if a.get("target") == "screen" else "xerm", " with voice" if a.get("microphone") else "")
    if action in ("capture_record_stop", "capture_list"):
        return "stop recording" if action == "capture_record_stop" else "list captures"
    if action == "open":
        return "open " + str(a.get("url", ""))[:90]
    if action == "type":
        return "type %d characters into [%s]%s" % (len(str(a.get("text", ""))), a.get("ref", "?"), " and press Enter" if a.get("submit") else "")
    if action == "click":
        return "click [%s]" % a.get("ref", "?")
    if action == "press":
        return "press " + str(a.get("key", ""))
    if action == "scroll":
        return "scroll %s px" % a.get("dy", "")
    if action == "wait":
        return "wait for " + (repr(a["text"])[:50] if a.get("text") else "%s s" % a.get("seconds", 1))
    if action == "eval":
        return "run script: " + " ".join(str(a.get("script", "")).split())[:70]
    if action == "viewport":
        return "device size " + str(a.get("preset") or "%sx%s" % (a.get("width"), a.get("height")))
    if action == "switch":
        return "switch to tab %s" % a.get("index", "?")
    if action == "network" and a.get("problems_only"):
        return "network: problems only"
    return {"snapshot": "read the page", "screenshot": "screenshot" + (" (full page)" if a.get("full") else ""), "console": "read the console",
            "audit": "front-end audit", "responsive": "responsive review", "tabs": "list tabs", "close": "close a tab", "back": "back",
            "forward": "forward", "reload": "reload", "network": "network requests"}.get(action, action)


def brief(res, err):
    """A short plain text of a step's result for the list."""
    if err:
        return str(err)[:200]
    if isinstance(res, str):
        return " ".join(res.split())[:200]
    if isinstance(res, dict):
        return ", ".join("%s: %s" % (k, str(v)[:60]) for k, v in res.items() if k != "png")[:200]
    if isinstance(res, list):
        return "%d items" % len(res)
    return ""


# --- the browser side -------------------------------------------------------------------------------------------

class AgentBridge:
    """Carries out agent requests on a BrowserView. Requests arrive from the daemon one at a time (a long poll);
    each is run on the window's main thread and answered with a result or an error message."""

    def __init__(self, get_view, client, window=None):
        self.get_view, self.client, self.window = get_view, client, window
        # agent name -> True / False for this run of xerm. XERM_BROWSER_ALLOW (a comma list, or *) pre-approves agents for
        # unattended test runs only: it does nothing unless XERM_TEST_MODE=1 is set too, so a stray variable never skips the prompt.
        pre = os.environ.get("XERM_BROWSER_ALLOW", "") if os.environ.get("XERM_TEST_MODE") == "1" else ""
        self.allowed = {a.strip(): True for a in pre.split(",") if a.strip()}
        self.allow_all = "*" in self.allowed
        self.resolve = None  # session id -> {"project", "title"}, set by the window so agents are named by their project
        self.paused_keys = set()
        self.log = []  # every step agents took: {t, agent, action, summary, state, ms, result}
        self.listeners = []  # called (no arguments) whenever the log or the paused flag changes
        self.paused = False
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
        if str(action).startswith("capture_"):
            if not self._permitted_capture(agent):
                self._reply(rid, error="the user did not allow %s to capture their screen" % agent)
                return False
        elif not self._permitted(agent):
            self._reply(rid, error="the user did not allow %s to use the xerm browser (it can be changed in the xerm browser settings)" % agent)
            return False
        session = str(req.get("session") or "")
        entry = {"t": time.time(), "agent": agent, "session": session, "key": "%s|%s" % (agent, session), "action": action,
                 "summary": summarize(action, args), "state": "running", "ms": 0, "result": "", "text": "", "tab": None}
        self.log.append(entry)
        del self.log[:-300]
        self._notify()

        def finish(res=None, err=""):
            if entry["state"] != "running":
                return
            entry.update(state="error" if err else "ok", ms=int((time.time() - entry["t"]) * 1000), result=brief(res, err))
            if isinstance(res, str):
                entry["text"] = res[:6000]
            cur = self.view.cur if action not in ("tabs", "close") else None
            if cur is not None:  # the tab this agent is working in is marked as its own
                entry["tab"] = cur
                cur.agent = entry["key"]
            self._notify()
            self._reply(rid, res, err)
        if self.paused or entry["key"] in self.paused_keys:
            return finish(err="the user paused agents in xerm: ask them to press Resume in the browser's agent bar") or False
        if action in ("viewport", "responsive") and self.window is not None and hasattr(self.window, "buttons"):
            self.window.buttons["browser"].set_active(True)  # a device size needs the page on screen
        try:
            self.run(action, args, finish)
        except Exception as e:  # a bad argument must come back as a message, never as a stuck request
            finish(err="%s: %s" % (type(e).__name__, e))
        return False

    def _notify(self):
        for cb in list(self.listeners):
            try:
                cb()
            except Exception:
                pass

    def set_paused(self, on, key=None):
        """Pause every agent, or just the one with this key; agents then get a message telling them so."""
        if key is None:
            self.paused = bool(on)
        elif on:
            self.paused_keys.add(key)
        else:
            self.paused_keys.discard(key)
        self._notify()

    def is_paused(self, key):
        return self.paused or key in self.paused_keys

    def agents(self, within=1800):
        """[{key, agent, session, last, steps, text, tabs}] for agents active in the last half hour, oldest first."""
        now, out, order = time.time(), {}, []
        for e in self.log:
            if now - e["t"] > within:
                continue
            a = out.get(e["key"])
            if a is None:
                a = out[e["key"]] = {"key": e["key"], "agent": e["agent"], "session": e["session"], "steps": [], "text": "", "tabs": []}
                order.append(e["key"])
            a["steps"].append(e)
            a["last"] = e
            if e["text"]:
                a["text"] = e["text"]
        view = self.view
        for a in out.values():
            a["tabs"] = [t for t in view.tabs if getattr(t, "agent", None) == a["key"]] if view is not None else []
        return [out[k] for k in order]

    def display(self, a):
        """'claude \u00b7 xerm': the agent and the project of its conversation."""
        info = self.resolve(a["session"]) if self.resolve and a["session"] else None
        proj = (info or {}).get("project")
        return "%s \u00b7 %s" % (a["agent"], proj) if proj else a["agent"]

    def active(self, within=8):
        """True while an agent step is running or finished in the last few seconds."""
        return any(e["state"] == "running" or time.time() - e["t"] - e["ms"] / 1000.0 < within for e in self.log[-3:])

    def _permitted(self, agent):
        """May this agent use the browser? Agents you chose "Always allow" for are never asked again; the others are asked
        once while xerm runs."""
        from . import browser_store as bs
        cur = bs.settings()
        if agent in cur["agents_never"]:  # blocked for good: no question, and the agent is told so
            return False
        if self.allow_all or agent in cur["agents_always"]:
            return True
        if agent not in self.allowed:
            answer = self._ask(agent)
            if answer in ("always", "never"):
                key = "agents_always" if answer == "always" else "agents_never"
                cur[key] = sorted(set(cur[key]) | {agent})
                bs.save_settings(cur)
            self.allowed[agent] = answer in ("once", "always")
        return self.allowed[agent]

    def _permitted_capture(self, agent):
        """Screenshots and recordings show everything on screen, so they have their own question, asked separately from the browser."""
        from . import browser_store as bs
        cur = bs.settings()
        if agent in cur["capture_never"]:
            return False
        if agent in cur["capture_always"] or self.allow_all:
            return True
        key = "capture|" + agent
        if key not in self.allowed:
            dlg = Gtk.MessageDialog(transient_for=self.window, message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.NONE,
                                    text="Let %s capture your screen?" % agent)
            dlg.format_secondary_text("It can take screenshots of xerm or your whole screen, and record the screen (with your voice only if it asks and you "
                                      "allow it). Files are saved in Pictures/xerm-captures. A recording shows a red button in xerm the whole time.")
            dlg.add_button("Never allow", Gtk.ResponseType.REJECT)
            dlg.add_button("Block now", Gtk.ResponseType.NO)
            dlg.add_button("Allow this time", Gtk.ResponseType.YES)
            dlg.add_button("Always allow", Gtk.ResponseType.APPLY)
            ans = dlg.run()
            dlg.destroy()
            answer = {Gtk.ResponseType.YES: "once", Gtk.ResponseType.APPLY: "always", Gtk.ResponseType.REJECT: "never"}.get(ans, "no")
            if answer in ("always", "never"):
                k = "capture_always" if answer == "always" else "capture_never"
                cur[k] = sorted(set(cur[k]) | {agent})
                bs.save_settings(cur)
            self.allowed[key] = answer in ("once", "always")
        return self.allowed[key]

    def _ask(self, agent):
        """The permission dialog. Returns "no", "never", "once" or "always"."""
        dlg = Gtk.MessageDialog(transient_for=self.window, message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.NONE,
                                text="Let %s use the xerm browser?" % agent)
        dlg.format_secondary_text("It will be able to open pages, read them, click and type in them, with your logins. Every step shows "
                                  "in the browser's agent bar and on the Hub. \u201cAlways allow\u201d remembers %s; change it in the browser settings." % agent)
        dlg.add_button("Never allow", Gtk.ResponseType.REJECT)
        dlg.add_button("Block now", Gtk.ResponseType.NO)
        dlg.add_button("Allow this time", Gtk.ResponseType.YES)
        dlg.add_button("Always allow", Gtk.ResponseType.APPLY)
        ans = dlg.run()
        dlg.destroy()
        return {Gtk.ResponseType.YES: "once", Gtk.ResponseType.APPLY: "always", Gtk.ResponseType.REJECT: "never"}.get(ans, "no")

    # --- actions ---------------------------------------------------------------------------------------------
    def _capture(self, action, a, done):
        """Screenshots and recordings for agents (demos, launch videos). Runs on the window's main thread."""
        import os
        from . import capture_logic as cl
        cap = getattr(self.window, "capture", None)
        if cap is None:
            return done(err="capturing is not available in this window")
        target = "screen" if a.get("target") == "screen" else "xerm"
        if action == "capture_list":
            d = cl.folder()
            files = sorted((os.path.join(d, n) for n in os.listdir(d)), key=os.path.getmtime, reverse=True)[:max(1, min(int(a.get("limit") or 10), 50))] if os.path.isdir(d) else []
            return done({"files": files})
        if action == "capture_screenshot":
            if target == "screen":
                return cap.shot("screen", lambda p: done({"path": p, "target": target}) if p else done(err="the screenshot failed"))
            p = cap.shot_xerm()
            return done({"path": p, "target": target}) if p else done(err="the screenshot failed")
        if action == "capture_record_start":
            if cap.proc is not None:
                return done(err="a recording is already running: call capture_record_stop first")
            cap.mic, cap.sound = bool(a.get("microphone")), bool(a.get("computer_sound"))
            secs = max(5, min(int(a.get("max_seconds") or 120), 300))
            cap.record(target == "xerm", limit=secs)
            if cap.proc is None:
                return done(err="the recording could not be started (ffmpeg is needed)")
            return done({"note": "recording %s for up to %d seconds; call capture_record_stop when the demo is done" % (target, secs), "target": target, "seconds": secs})
        if action == "capture_record_stop":
            if cap.proc is None:
                return done(err="no recording is running")
            return cap.stop_recording(lambda p: done({"path": p}) if p else done(err="the recording could not be saved"))
        return done(err="unknown capture action")

    def run(self, action, a, done):
        if str(action).startswith("capture_"):
            return self._capture(action, a, done)
        v = self.view
        if v.private:
            return done(err="the browser is showing a private window right now, which agents do not use; try again in a moment")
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
        if action == "viewport":
            try:
                size = bl.viewport_arg(a)
            except (ValueError, TypeError) as e:
                return done(err=str(e))
            v.set_viewport(tab, size)
            return GLib.timeout_add(600, lambda: self._js(web, "JSON.stringify({w: innerWidth, h: innerHeight})", lambda r: done("viewport %s: the page sees %sx%s" % ("full window" if size is None else "%dx%d" % size, r.get("w"), r.get("h")))) and False)
        if action == "responsive":
            return self._responsive(tab, web, done)
        if action == "network":
            lines = bl.network_lines(list(getattr(tab, "netlog", [])), bool(a.get("problems_only")), int(a.get("slow_ms", 800)))
            return done("\n".join(lines[:120]) if lines else "no requests recorded for this page yet")
        if action == "console":
            return self._js(web, bl.CONSOLE_JS, lambda r: done(render_console(r)))
        if action == "audit":
            return self._js(web, bl.AUDIT_JS, lambda r: done(render_audit(r)))
        if action == "screenshot":
            return self._shot(web, done, bool(a.get("full")))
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

    def _responsive(self, tab, web, done):
        """Look at the page at phone, tablet and laptop width: sideways overflow and tiny tap targets at each, then restore."""
        v = self.view
        report, sizes = [], list(bl.VIEWPORTS.items())
        before = getattr(tab, "viewport", None)

        def step():
            if not sizes:
                v.set_viewport(tab, before)
                return done("\n".join(report))
            name, (w, h) = sizes.pop(0)
            v.set_viewport(tab, (w, h))
            GLib.timeout_add(700, lambda: (self._js(web, bl.AUDIT_JS, lambda r: collect(name, w, h, r)), False)[1])

        def collect(name, w, h, issues):
            issues = issues if isinstance(issues, list) else []
            keep = [i for i in issues if i.get("type") in ("overflow", "tap-target", "image")]
            report.append("%s %dx%d: %s" % (name, w, h, "no layout problems" if not keep else "%d problems" % len(keep)))
            report.extend("  - %s%s" % (i["detail"], "  [%s]" % i["at"] if i.get("at") else "") for i in keep[:8])
            step()
        step()

    def _shot(self, web, done, full=False):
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
        web.get_snapshot(WebKit2.SnapshotRegion.FULL_DOCUMENT if full else WebKit2.SnapshotRegion.VISIBLE, WebKit2.SnapshotOptions.NONE, None, finished, None)

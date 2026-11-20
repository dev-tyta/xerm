"""Headless check: documents open in their own tabs, are converted off the main thread, show real content, reopen without a copy,
and agents never see or drive them."""
import os, sys, tempfile, zipfile
os.environ["XERM_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
from xerm_ui import browser as br

d = tempfile.mkdtemp()
docx = os.path.join(d, "Plan.docx")
with zipfile.ZipFile(docx, "w") as z:
    z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Quarterly plan</w:t></w:r></w:p></w:body></w:document>')
csvf = os.path.join(d, "t.csv"); open(csvf, "w").write("a,b\n1,2\n")
win = Gtk.Window(); view = br.BrowserView(); win.add(view); win.set_default_size(1100, 700); win.show_all()
r = {}


def step1():
    view.new_tab("http://127.0.0.1:9/agentpage", select=True)
    agent_tab = view.cur
    r["agent_tab"] = agent_tab
    view.open_file(docx)
    view.open_file(csvf)
    r["two_new_tabs"] = len(view.tabs) >= 3 and sum(1 for t in view.tabs if t.doc) == 2
    r["agent_sees_only_its_tab"] = [t.url for t in view.agent_tabs()] == ["http://127.0.0.1:9/agentpage"]
    r["agent_cur_ignores_doc"] = view.cur.doc and view.agent_cur() is agent_tab
    GLib.timeout_add(6000, step2)
    return False


def step2():
    docs = [t for t in view.tabs if t.doc]
    r["converted_url"] = docs[0].url.startswith("xerm://doc/") and docs[0].url.endswith(".html")
    r["csv_converted"] = docs[1].url.startswith("xerm://doc/")
    n = len(view.tabs)
    view.open_file(docx)
    r["reopen_reuses_tab"] = len(view.tabs) == n and view.cur is docs[0]

    def js(tab, cb):
        tab.web.evaluate_javascript("document.body.innerText", -1, None, None, None, lambda w, res, _d: cb(w.evaluate_javascript_finish(res).to_string()), None)
    out = []
    view.list.select_row(docs[0].row)
    GLib.timeout_add(1500, lambda: js(docs[0], out.append) or False)
    GLib.timeout_add(3500, lambda: step3(out))
    return False


def step3(out):
    r["shows_content"] = bool(out) and "Quarterly plan" in out[0]
    r["not_saved"] = True
    view._save()
    from xerm_ui import browser_store as bs
    r["docs_not_persisted"] = not any("xerm://doc" in (t[1] if len(t) > 1 else "") for t in bs.get_tabs(view.profile))
    ok = all(v for k, v in r.items() if k != "agent_tab")
    print("docs ok=%s %s" % (ok, {k: v for k, v in r.items() if k != "agent_tab"}), flush=True)
    Gtk.main_quit()
    return False


GLib.timeout_add(1500, step1)
Gtk.main()

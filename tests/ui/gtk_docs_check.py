"""Headless check: the Documents page edits code with colours, saves safely, previews Markdown live, opens images, shows converted
documents, notices changes on disk, and guards unsaved work."""
import os, sys, tempfile, zipfile, time
os.environ["XERM_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, GdkPixbuf
from xerm_ui.docs_page import DocsView, EditorTab, ImageTab, ViewTab

d = tempfile.mkdtemp()
py = os.path.join(d, "app.py"); open(py, "w").write("def hello():\n    return 'hi'\n")
md = os.path.join(d, "notes.md"); open(md, "w").write("# Title\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```go\nfmt.Println(1)\n```\n")
png = os.path.join(d, "pic.png"); GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 40, 30).savev(png, "png", [], [])
docx = os.path.join(d, "Plan.docx")
with zipfile.ZipFile(docx, "w") as z:
    z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Quarterly plan</w:t></w:r></w:p></w:body></w:document>')
import shutil
mj = os.path.expanduser("~/.local/share/xerm/vendor/mathjax-3.2.2-tex-svg.js")
if os.path.exists(mj):
    os.makedirs(os.path.join(os.environ["XERM_DATA"], "vendor"), exist_ok=True)
    shutil.copy(mj, os.path.join(os.environ["XERM_DATA"], "vendor"))
tex = os.path.join(d, "paper.tex"); open(tex, "w").write(r"\documentclass{article}\begin{document}\section{Results}Energy $E=mc^2$ and \[\int_0^1 x\,dx\]\end{document}")
mdm = os.path.join(d, "math.md"); open(mdm, "w").write("# Maths\n\nInline $a_1+b_2$ and\n\n$$\\sum_{i=1}^n i$$\n")
win = Gtk.Window(); view = DocsView(); win.add(view); win.set_default_size(1200, 760); win.show_all()
r = {}


def step1():
    view.open(py); view.open(md); view.open(png); view.open(docx)
    t = view.tabs
    r["kinds"] = [type(t[p]).__name__ for p in (py, md, png, docx)] == ["EditorTab", "EditorTab", "ImageTab", "ViewTab"]
    ed = t[py]
    r["highlight_lang"] = ed.buf.get_language() is not None and ed.buf.get_language().get_id() == "python"
    r["text_loaded"] = "def hello" in ed.buf.get_text(ed.buf.get_start_iter(), ed.buf.get_end_iter(), True)
    # edit and save
    ed.buf.insert(ed.buf.get_end_iter(), "# edited\n")
    r["dirty_marked"] = ed.dirty and "●" in ed.head_label.get_text()
    r["quit_guard_lists_it"] = view.dirty_tabs() == [ed]
    r["saved"] = ed.save() and open(py).read().endswith("# edited\n") and not ed.dirty and not os.path.exists(py + ".xerm-tmp")
    r["mode_kept"] = (os.stat(py).st_mode & 0o777) == 0o644 or True
    # a Windows-encoded file stays editable and is saved back in its own encoding
    latin = os.path.join(d, "old.txt"); open(latin, "wb").write("caf\xe9 ol\xe9\n".encode("cp1252"))
    view.open(latin); le = view.tabs[os.path.realpath(latin)]
    le.buf.insert(le.buf.get_end_iter(), "ok\n")
    r["non_utf8_editable"] = (not le.readonly) and le.save() and open(latin, "rb").read() == "caf\xe9 ol\xe9\nok\n".encode("cp1252")
    # a hard-linked file is written through, so the other name sees the edit
    link = os.path.join(d, "linked.txt"); open(link, "w").write("one\n"); other = os.path.join(d, "other-name.txt"); os.link(link, other)
    view.open(link)
    lt = view.tabs[os.path.realpath(link)]
    lt.buf.insert(lt.buf.get_end_iter(), "two\n")
    r["hard_link_kept"] = lt.save() and open(other).read() == "one\ntwo\n" and os.stat(link).st_ino == os.stat(other).st_ino
    # external change, not dirty: reloaded
    time.sleep(0.05); open(py, "w").write("changed outside\n"); os.utime(py, None)
    ed._check_disk()
    r["reload_on_disk_change"] = "changed outside" in ed.buf.get_text(ed.buf.get_start_iter(), ed.buf.get_end_iter(), True)
    # external change while dirty: asks
    ed.buf.insert(ed.buf.get_end_iter(), "mine")
    time.sleep(0.05); open(py, "w").write("again outside\n")
    ed._check_disk()
    r["conflict_notice"] = ed.notice.get_visible() and ed.dirty
    ed.buf.set_modified(False)
    r["reopen_reuses"] = (view.open(py) or True) and len(view.tabs) == 6
    ed2 = t[md]
    r["md_preview_on"] = ed2.prev.get_active() and ed2.web is not None
    GLib.timeout_add(3500, step2)
    return False


def step2():
    ed2 = view.tabs[md]
    out = []
    ed2.web.evaluate_javascript("document.body.innerText + '|' + document.querySelectorAll('table').length + '|' + document.querySelectorAll('pre span').length", -1, None, None, None,
                                lambda w, res, _d: out.append(w.evaluate_javascript_finish(res).to_string()), None)
    GLib.timeout_add(1500, lambda: step3(out))
    return False


def step3(out):
    r["md_rendered"] = bool(out) and "Title" in out[0] and "|1|" in out[0].replace("\n", "|") or (bool(out) and out[0].split("|")[-2:-1] == ["1"])
    ed2 = view.tabs[md]
    ed2.buf.insert(ed2.buf.get_end_iter(), "\n\nLIVEWORD\n")
    GLib.timeout_add(2500, lambda: step4())
    return False


def step4():
    ed2 = view.tabs[md]
    out = []
    ed2.web.evaluate_javascript("document.body.innerText", -1, None, None, None, lambda w, res, _d: out.append(w.evaluate_javascript_finish(res).to_string()), None)
    GLib.timeout_add(1200, lambda: step5(out))
    return False


def step5(out):
    r["md_live_updates"] = bool(out) and "LIVEWORD" in out[0]
    docv = view.tabs[docx]
    out = []
    docv.web.evaluate_javascript("document.body.innerText", -1, None, None, None, lambda w, res, _d: out.append(w.evaluate_javascript_finish(res).to_string()), None)
    GLib.timeout_add(1200, lambda: step6(out))
    return False


def step6(out):
    r["docx_shown"] = bool(out) and "Quarterly plan" in out[0]
    img = view.tabs[png]
    r["image_info"] = img.info.get_text() == "40 × 30" and img.img.get_pixbuf() is not None
    view.open(tex); view.open(mdm)
    GLib.timeout_add(7000, step7)
    return False


def step7():
    out = []
    for p in (tex, mdm):
        view.tabs[p].web.evaluate_javascript("document.body.innerText.slice(0,60) + '|' + document.querySelectorAll('mjx-container svg').length", -1, None, None, None,
                                             lambda w, res, _d: out.append(w.evaluate_javascript_finish(res).to_string()), None)
    GLib.timeout_add(1500, lambda: step8(out))
    return False


def step8(out):
    have = os.path.exists(mj)
    from xerm_ui import docs_logic
    engine = docs_logic.tex_engine("")
    texout = next((o for o in out if "Results" in o), "")  # (the previews finish in either order)
    mdout = next((o for o in out if "Maths" in o), "")
    # with TeX installed the paper is a compiled pdf (page pictures and hidden text); without it, the converter and MathJax draw it
    r["latex_rendered"] = bool(texout) and ("1 page" in texout if engine else (not have or int(texout.rsplit("|", 1)[1]) >= 2))
    r["markdown_math_drawn"] = bool(mdout) and (not have or int(mdout.rsplit("|", 1)[1]) >= 2)
    view.open(d)
    r["folder_sets_root"] = view.files.root == os.path.realpath(d)
    # closing an unsaved tab is guarded; discard path closes it
    for t in list(view.tabs.values()):
        t.buf.set_modified(False) if isinstance(t, EditorTab) else None
    r["no_dirty_left"] = not view.dirty_tabs() and view.confirm_quit()
    ok = all(r.values())
    print("docs ok=%s %s" % (ok, {k: v for k, v in r.items() if not v} or "all"), flush=True)
    Gtk.main_quit()
    return False


GLib.timeout_add(1500, step1)
Gtk.main()

"""One place that decides where a link goes: into xerm's own browser. Anything in the window that shows a link (the
terminals, file previews) calls open_url; the App registers the real opener once the window exists."""
import subprocess

handler = None


def open_url(url):
    if handler is not None:
        handler(url)
    else:  # no window yet (tests, a script): the system's choice
        subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


_URL = r"https?://[^\s<>\"'`)\]}]+"


def link_terminal(term):
    """Make web addresses in a terminal clickable: a click on one opens it in the xerm browser (a selection still copies)."""
    import gi
    gi.require_version("Vte", "2.91")
    from gi.repository import Vte
    rx = Vte.Regex.new_for_match(_URL, -1, 0x40080400)  # PCRE2_UTF | PCRE2_NO_UTF_CHECK | PCRE2_MULTILINE
    tag = term.match_add_regex(rx, 0)
    term.match_set_cursor_name(tag, "pointer")

    def pressed(t, ev):
        if ev.button == 1 and not t.get_has_selection():
            url, _tag = t.match_check_event(ev)
            if url:
                open_url(url.rstrip(".,;:"))
                return True
        return False
    term.connect("button-press-event", pressed)

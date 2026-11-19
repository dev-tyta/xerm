"""Closing running sessions: wording and choices without GTK (unit-tested)."""

REAP_CHOICES = (("0", "Off"), ("30", "30 min"), ("60", "1 hour"), ("120", "2 hours"), ("240", "4 hours"))


def idle_button_text(info):
    """'Close idle (3 · 640 MB)', or '' when no session is idle."""
    n = len((info or {}).get("sessions") or [])
    if not n:
        return ""
    mb = (info or {}).get("mem_mb") or 0
    return "Close idle (%d · %d MB)" % (n, mb) if mb else "Close idle (%d)" % n


def can_close(v):
    return bool(v.get("live"))


def close_label(v, armed):
    """The button's text: 'Close', then the confirmation once clicked."""
    if not armed:
        return "Close"
    return "Stop it?" if v.get("status") == "working" else "Sure?"


def close_tooltip(v):
    mb = v.get("mem_mb") or 0
    base = "Stop this agent's process and free its memory" + (" (about %d MB)" % mb if mb else "")
    return base + ". The conversation is kept and can be resumed."


def reap_active_id(minutes):
    ids = [c[0] for c in REAP_CHOICES]
    return str(minutes) if str(minutes) in ids else "0"


def reap_tooltip(minutes):
    if not minutes:
        return "Idle sessions are left running"
    return "A finished session nobody is looking at is closed after %s idle, to free memory" % dict(REAP_CHOICES).get(str(minutes), "%s min" % minutes).lower()

"""Decisions about the browser's VPN (no GTK): which profiles use it, which proxy they get, what to say."""

DEAD = "socks5://127.0.0.1:9"  # nothing listens here: a profile set to use the VPN fails closed instead of leaking


def proxy_for(status, profile_uses_vpn):
    """The proxy address a profile should use, or None for the system's own settings.
    A profile that uses the VPN while it is not connected gets a dead address, so nothing goes out unprotected."""
    if not profile_uses_vpn:
        return None
    if (status or {}).get("state") == "on" and status.get("port"):
        return "socks5://127.0.0.1:%d" % status["port"]
    return DEAD


def describe(status):
    """One line for the toolbar tooltip and the menu."""
    s = status or {}
    st = s.get("state", "off")
    if st == "on":
        return "Connected · %s" % s.get("name", "")
    if st == "connecting":
        return "Connecting to %s…" % s.get("name", "")
    if st == "failed":
        return "Could not connect: %s" % (s.get("err") or "unknown error")
    return "Off"


def toggle_profile(profiles, pid, on):
    """The new list of profile ids that use the VPN."""
    rest = [p for p in profiles if p != pid]
    return rest + [pid] if on else rest


def group_locations(locs):
    """[(heading, [location])]: WireGuard files you added first (they are real VPN servers), then Tor countries."""
    wg = [l for l in locs if l.get("kind") == "wg"]
    tor = [l for l in locs if l.get("kind") == "tor"]
    out = []
    if wg:
        out.append(("Your WireGuard servers", wg))
    if tor:
        out.append(("Tor exit countries", tor))
    return out

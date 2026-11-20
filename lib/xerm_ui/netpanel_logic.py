"""Text for the network readout (no GTK): live rates and speed-test results."""


def fmt_rate(bps):
    """Bytes per second as a short readable rate."""
    b = float(max(0, bps))
    if b >= 1e6:
        return "%.1f MB/s" % (b / 1e6)
    if b >= 1e3:
        return "%.0f KB/s" % (b / 1e3)
    return "%.0f B/s" % b


def fmt_mbps(v):
    return "%.0f Mbps" % v if v >= 100 else "%.1f Mbps" % v


def live_text(net):
    net = net or {}
    return "↓ %s  ↑ %s" % (fmt_rate(net.get("rx_bps", 0)), fmt_rate(net.get("tx_bps", 0)))


def phase_text(res):
    """One line saying where a speed test is."""
    res = res or {}
    ph = res.get("phase", "idle")
    if ph == "ping":
        return "Reaching the test server…"
    if ph == "download":
        return "Measuring download…"
    if ph == "upload":
        return "Measuring upload…"
    if ph == "done" and res.get("err"):
        return res["err"][0].upper() + res["err"][1:]
    if ph == "done":
        return "Done"
    return "Not run yet"


def running(res):
    return (res or {}).get("phase") in ("ping", "download", "upload")

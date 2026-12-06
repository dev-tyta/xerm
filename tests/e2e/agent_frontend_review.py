"""End to end: an agent reviews a deliberately flawed page through xerm's browser, the same way Claude Code would:
MCP tools -> `xerm mcp` -> daemon -> the xerm window's browser bridge. Run it with tests/e2e/run.sh."""
import json, os, subprocess, sys, time

xerm = sys.argv[1]
url = sys.argv[2]
p = subprocess.Popen([xerm, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env={**os.environ, "XERM_AGENT": os.environ.get("XERM_AGENT", "claude-e2e")})
n = [0]


def rpc(method, params=None):
    n[0] += 1
    p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params or {}}) + "\n")
    p.stdin.flush()
    return json.loads(p.stdout.readline())


def tool(name, **args):
    t = time.time()
    r = rpc("tools/call", {"name": name, "arguments": args})
    res = r.get("result", {})
    text = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
    img = any(c.get("type") == "image" for c in res.get("content", []))
    print("=== %s %s  (%.1fs)%s" % (name, json.dumps(args) if args else "", time.time() - t, "  [ERROR]" if res.get("isError") else ""))
    print(("<image returned>" if img else text)[:1800])
    return text, bool(res.get("isError")), img


rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "e2e", "version": "1"}})
names = [t["name"] for t in rpc("tools/list")["result"]["tools"]]
need = {"browser_open", "browser_snapshot", "browser_click", "browser_type", "browser_screenshot", "browser_console", "browser_audit", "browser_tabs", "browser_eval"}
def chk(cond, label):
    cond = bool(cond)
    if not cond:
        print("  CHECK FAILED:", label)
    return cond


ok = chk(need <= set(names), "all browser tools are offered")
print("tools present:", sorted(need & set(names)), "" if ok else "MISSING %s" % sorted(need - set(names)))
out, err, _ = tool("browser_open", url=url)
ok &= chk(not err and "Acme Shop" in out, "not err and 'Acme Shop' in out")
time.sleep(1.5)
snap, err, _ = tool("browser_snapshot")
ok &= chk(not err and "Acme Shop" in snap and "Join" in snap, "not err and 'Acme Shop' in snap and 'Join' in snap")
console, err, _ = tool("browser_console")
ok &= chk("Cart service unavailable" in console, "the console shows the page's own error")  # the missing app.js is checked through browser_network below: only WebKit also logs it to the console
audit, err, _ = tool("browser_audit")
for want in ("overflow", "no alt text", "failed to load", "no accessible name", "no label", "contrast", "tap-target", "no lang", "no viewport", "2 h1", 'duplicate id "dup"'):
    hit = want in audit
    ok &= hit
    print("  audit finds %-22s %s" % (want, "yes" if hit else "NO"))
ref_email = ref_join = None
for line in snap.splitlines():
    if "Your email" in line:
        ref_email = int(line.split("]")[0].strip("["))
    if '"Join"' in line:
        ref_join = int(line.split("]")[0].strip("["))
if ref_email and ref_join:
    tool("browser_type", ref=ref_email, text="ada@example.com")
    tool("browser_click", ref=ref_join)
    after, err, _ = tool("browser_snapshot")
    ok &= "Thanks ada@example.com" in after
else:
    ok = False
    print("could not find the form controls in the snapshot")
net, err, _ = tool("browser_network", problems_only=True)
ok &= chk("404" in net and "app.js" in net, "'404' in net and 'app.js' in net")
resp, err, _ = tool("browser_responsive")
ok &= chk("phone 390x844" in resp and "tablet 820x1180" in resp and "laptop 1280x800" in resp and "overflow" in resp or "past the right edge" in resp, "'phone 390x844' in resp and 'tablet 820x1180' in resp and 'laptop 1280x800' in resp and 'o")
vp, err, _ = tool("browser_viewport", preset="phone")
ok &= chk("390" in vp, "'390' in vp")
_, err, img = tool("browser_screenshot", full=True)
ok &= chk(img and not err, "img and not err")
tool("browser_viewport", preset="fit")
_, err, img = tool("browser_screenshot")
ok &= chk(img and not err, "img and not err")
tabs, _, _ = tool("browser_tabs")
print("\nE2E", "PASS" if ok else "FAIL")
p.terminate()
sys.exit(0 if ok else 1)

# xerm browser

A Browser page inside the xerm window (WebKitGTK, loaded only when opened).

- Vertical tabs, one profile per Chrome identity (separate logins), tabs idle for 15 min are unloaded (never one on a call or playing audio).
- Import from Chrome: history, bookmarks, logins (cookies decrypted with the keyring's "Chrome Safe Storage" key, staged in a 0600 file, handed to the engine, then wiped) and the pages that were open. Chrome's files are only copied and read, never changed.
- Address bar searches your history and bookmarks first; other text goes to DuckDuckGo.
- Camera, microphone and screen sharing ask per site. WebRTC and media stream are on.
- Agents: `browser_open`, `browser_snapshot` (numbered controls + text), `browser_click`, `browser_type`, `browser_press`, `browser_scroll`, `browser_wait`, `browser_screenshot`, `browser_tabs`, `browser_switch_tab`, `browser_close_tab`, `browser_navigate`, `browser_eval`. Path: MCP → daemon broker (`browser.call`) → window long poll (`browser.next`/`browser.reply`). Each agent is asked once per run; calls show on the Hub.

## Probe results (headless, 2026-11-20)
Meet, Figma, GCP console, AWS console, WhatsApp Web and Gmail all load and render their sign-in pages. A real call on Meet still needs a manual test with a camera.

## Calls
This WebKit build has no WebRTC, so Meet, Zoom and Teams links run in Chrome (`google-chrome --app=URL --profile-directory=<matching profile>`, already signed in) and Chrome's window is placed inside a xerm tab (`embed.py`: unmap, XReparentWindow, resize with the tab, close with WM_DELETE_WINDOW). Verified live on Cinnamon/X11 with the Meet home page. Not X11, or setting "Calls open: Chrome window": it stays a separate Chrome window.

## Not done
VPN with country switching (WireGuard via wireproxy; free tiers limit countries), extensions (WebKit has none), Pake-style standalone site apps.

## Pake
Pake (Tauri) wraps a site in a small window using the same system WebKitGTK. It would add nothing to the engine and cannot be embedded as a xerm tab or driven by agents. Only use: pop a site out as its own window, which the xerm browser can do itself later.

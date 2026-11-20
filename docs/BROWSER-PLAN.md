# xerm browser: plan for the next phases

Where it stands: tabs per profile, Chrome import (history, bookmarks, sessions, saved logins), new tab and error pages, themes, sign-in cards inside xerm, right-click menus, agent control over MCP, calls and DRM video handed to Chrome inside a tab. The engine is WebKitGTK (no WebRTC, no Widevine, no extensions).

## Phase 1: make daily use solid (next)
1. **Find in page** (`Ctrl+F`): a slim bar over the page using WebKit's find controller, with count and next/previous.
2. **Zoom** per site (`Ctrl+plus/minus/0`), remembered by host.
3. **Downloads**: a download tray in the toolbar (progress, open, show in folder, cancel) instead of only a message line.
4. **Save a login when you sign in**: detect a submitted password form, ask once in a card, store it in the encrypted vault.
5. **Passkeys / security keys**: check WebKitGTK's WebAuthn support on this build; if missing, send those sign-ins to Chrome like calls.
6. **Reader view** for articles, rendered with xerm's markdown styles.

## Phase 2: speed and memory
1. Measure the cost of each tab (page process RSS) and show it on the tab tooltip; unload the heaviest first when RAM is low (the daemon already knows the pressure).
2. Pre-warm nothing: keep zero page processes until a tab is opened (already true for restored tabs).
3. Ad and tracker blocking with WebKit content rules (a small bundled list; it also saves memory and bandwidth).
4. HTTP cache and DNS prefetch limits tuned for an 8 GB laptop.

## Phase 3: accounts and privacy
1. Per-profile proxy / VPN: WireGuard through `wireproxy`, country picker, one profile per exit. Free tiers limit countries, so this needs the user's own provider.
2. Per-site permissions page (camera, microphone, location, notifications) with revoke.
3. Clear data per site, not only per profile.

## Phase 4: work features that make it xerm and not Chrome
1. **Agent-aware tabs**: tabs an agent opened are marked with the agent's name; the user can take over or hand a tab back.
2. **Page to task**: select text or a page, one click drafts a task for an agent with the page attached.
3. **Local app preview**: tabs for `localhost` dev servers appear on the project in the Board, with the agent's last console error beside it.
4. **Shared research**: pages an agent read go into the shared memory notes, so the next agent does not fetch them again.

## Phase 5: the engine question
WebRTC and DRM are the two gaps. Options, in order of cost: keep handing calls to Chrome inside a tab (done); build WebKitGTK with WebRTC and ship it with xerm (large, slow to maintain); embed CEF (adds hundreds of MB, breaks the lightweight goal). Revisit when WebKitGTK's packaged build gains WebRTC.

## Design
Operate surface inside xerm's dark world. The new tab page is pins first, then the places you left off; the error page says what failed, what was checked, and what to try. Themes: xerm, Graphite, Moss, Ember, Daylight, High contrast, plus two with background motion (Aurora, Grid drift); motion pauses when the page is hidden and is off under reduced-motion. Next design steps: a themed settings page at `xerm://settings` instead of the popover, per-profile accent colour in the tab list.

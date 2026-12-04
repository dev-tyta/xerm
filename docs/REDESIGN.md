# xerm redesign plan (Apple HIG, adapted to Linux)

Scope: GTK window, Chromium browser window, phone page. Pages read: design-principles, accessibility, layout, typography, color, dark-mode, designing-for-macos, windows, sidebars, toolbars, settings, tab-bars, the-menu-bar, keyboards. Each phase below opens the component pages it touches before building (buttons, menus, sheets, alerts, lists-and-tables, search-fields, notifications, feedback, loading, modality, undo-and-redo, gestures, virtual-keyboards, writing).

Thesis: **xerm is a calm control room for several agents at once.** One signature: the Board, a single glance that says which agent needs you. Everything else stays quiet.

## Audit of today (measured)

| Finding | Evidence | HIG | Sev |
| --- | --- | --- | --- |
| Base text 12.5 px; 10, 10.5, 11 px text in use | style.py | typography.md: macOS default 13 pt, min 10 pt; avoid small text | High |
| Dim text `#5f6c7a` on `#151a20` = 3.26:1 | computed | accessibility.md: 4.5:1 up to 17 pt | Critical |
| Dark only, no light or Increase Contrast answer | style.py | dark-mode.md: look good in both; no app appearance switch | High |
| Colours hard-coded hex, not roles | style.py | color.md: semantic colours, don't hard-code | Medium |
| No menu bar: commands live only in sidebar, palette, buttons | app.py | the-menu-bar.md: every command reachable; toolbar items too | High |
| Settings is a sidebar page, not a Settings window with Ctrl+, | app.py | settings.md: settings item in app menu, fixed-toolbar window, restore last pane | Medium |
| Window title is the app name | app.py | toolbars.md: don't title windows with the app name; under 15 chars | Low |
| Some controls under 28 px, icon-only buttons without text labels for screen readers | board/tasks | accessibility.md: 28 default, 20 min; label every icon | High |
| Phone page: touch targets and text size unmeasured | page.go | accessibility.md: 44 pt default | High (to measure) |
| Critical actions at the bottom of sidebar (gear, capture) | app.py | sidebars.md: no critical actions at the bottom | Medium |
| Two browsers with different chrome | browser.py, electron | designing-for-macos.md: consistent, platform-intentional | Medium |

## Adaptations (platform limits, said once)

- GTK3/Electron cannot use Liquid Glass or SF; use flat opaque surfaces, one elevation step, system UI font (Inter or Cantarell stays: system-like, not a brand font), Adwaita-style symbolic icons at one weight. Reduced transparency is satisfied by default (no blur).
- Linux has no global menu bar: ship an in-window menu button (hamburger) with the full command tree, plus Ctrl+, Settings, Ctrl+Q, Ctrl+W, Ctrl+K palette. HIG says every command is in a menu; this is the nearest honest equivalent.
- Dynamic Type has no GTK equivalent: read the desktop `text-scaling-factor` and size everything in `rem`-style multiples of it; layouts must survive 200 percent.
- Follow the desktop appearance (dark or light) and accent colour; no app switch.

## Token system (draft)

Type (13 pt default, nothing below 11 pt): Title 20 semibold, Headline 15 semibold, Body 13 regular, Callout 12 (secondary only), Caption 11 minimum. Mono 12 for terminal-like data only.

Colour roles, dark / light, contrast against the surface:
- surface `#0F1216` / `#F6F7F9`; raised `#171C22` / `#FFFFFF`; separator `#2A323C` / `#D7DCE3`
- label `#E7ECF2` / `#14181D` (16:1); secondary `#A3AFBD` / `#4A5563` (7:1, 7:1); tertiary `#8794A3` / `#636E7B` (5:1, 4.9:1: the old `#5f6c7a` goes)
- accent `#6EA8FF` / `#1D5FD1` (8:1 / 6.1:1): selection, focus, primary action only
- status: needs-you amber `#F0B54A` / `#8A5A00`, error `#FF7A70` / `#B3261E`, ok `#5CC98B` / `#1B7A47`; each paired with a glyph and a word, never colour alone
- Spacing 4-pt grid, 8/12/16/24; controls 28 px default, 24 min; rows 32; focus ring 2 px accent on every keyboard-reachable control.

Motion: none by default except a 150 ms fade for page change; honour reduced motion (`gtk-enable-animations`).

## Structure

Sidebar (Board, Agents, Tasks, Hours, Documents, Browser, Tools; two levels max, hideable, user-reorderable). Settings leaves the sidebar: Ctrl+, opens a Settings window with a fixed pane toolbar (General, Accounts, Browser, Phone, Capture, Agents), last pane restored. Toolbar per page: title of the page (not the app name), at most three groups, one prominent action, overflow in a More menu. Capture and Glance move from the bottom of the rail into the toolbar and menu. Bottom of any window holds nothing critical.

## Phases (each ends with tests, a screenshot pass, and a commit)

1. **Foundations**: tokens, light and dark, text scale, focus rings, 28 px targets, accessible names on every icon button. Fix contrast first (Critical).
2. **Shell**: window title per page, menu button with the full command tree and shortcuts, Settings window, sidebar rules.
3. **Board and Agent** (signature): Board rebuilt around "who needs me"; agent view toolbar; approve flows with Cancel and undo where possible.
4. **Tasks, Hours, Documents, Tools**: lists and tables per lists-and-tables.md, empty states that invite the next action, writing pass on every label.
5. **Chromium browser**: same tokens and toolbar rules in `electron/ui.*`, then port the remaining browser features (tab groups, private, VPN, history).
6. **Phone page**: 44 px targets, 17 px body, safe areas, bottom-reachable actions, swipe approve plus a button alternative, light and dark.
7. **Review**: run the apple-design checklist on screenshots of every page at default and 200 percent text, in both appearances.

## Decisions I need

1. Light mode: build it now (recommended, HIG requires both) or dark only for v1?
2. Settings out of the sidebar into a window (recommended) or keep as a page?

## Status (end of the first redesign pass)

| Item | State |
| --- | --- |
| Tokens, light and dark, 4.5:1 contrast on every palette (tested) | Done |
| 13 px text, 11 px floor, text scale follows the desktop (icons scale too) | Done; checked at 200 percent on the Board |
| Reduced motion (theme transitions, animated backgrounds, phone page) | Done |
| High-contrast theme | Done; looked at on Board and Tasks |
| Sidebar with labels, window titled by page, settings as fixed panes with last pane restored | Done |
| Menu: xerm, File, Edit, View, Go, Agent, Help from the Commands button, Ctrl+Q, shortcuts list | Done |
| Screen-reader names for icon-only buttons and search fields | Done (swept on every page build) |
| Board, Agent, Tasks, Hours, Conversations, Map, Tools, Documents, Glance | Redesigned |
| Charts follow light or dark (Hours, Map) | Done |
| Chromium browser: same tokens, profiles, settings page, extensions, agent tools | Done |
| Phone page: text at least 13 px, 46 px targets | Done; not tried on a phone |
| Known gaps | Not yet looked at: 200 percent text on every page, increased-contrast on every page, Wayland embedding of the browser |

process.on('uncaughtException', e => console.error(e)); process.on('unhandledRejection', e => console.error(e));
// xerm's Chromium browser. The window is one chrome view (tabs, address bar, profile and menu) over one web view per tab.
// The xerm daemon and agents drive it through bridge.js. With --xerm-embed it has no frame and prints its window id, so the
// xerm window can host it on its Browser page.
const { app, BrowserWindow, WebContentsView, ipcMain, session, nativeTheme, Menu, clipboard, dialog, shell, net } = require('electron');
const path = require('path');
const { pathToFileURL } = require('url');
const { spawn } = require('child_process');
const { Bridge } = require('./bridge');
const { normalize } = require('./urlbar');
const profiles = require('./profiles');
const newtab = require('./newtab');
const settings = require('./settings');
const bookmarks = require('./bookmarks');
const history = require('./history');
const tabsstore = require('./tabsstore');
const adblock = require('./adblock');
const vpn = require('./vpn');
const extensions = require('./extensions');
const daemon = require('./daemon');

const EMBED = process.argv.includes('--xerm-embed');
const BAR_H = 84, FIND_H = 44;
const PAGES = pathToFileURL(path.join(__dirname, 'pages.html')).href;
const INTERNAL = ['settings', 'history', 'extensions', 'downloads'];
const ENGINES = { DuckDuckGo: 'https://duckduckgo.com/?q=', Google: 'https://www.google.com/search?q=', Bing: 'https://www.bing.com/search?q=', Brave: 'https://search.brave.com/search?q=', Ecosia: 'https://www.ecosia.org/search?q=', Startpage: 'https://www.startpage.com/do/search?q=', Yahoo: 'https://search.yahoo.com/search?p=', Kagi: 'https://kagi.com/search?q=' };
let CHROME_H = BAR_H, win, chrome, bridge, overlay = false, profile = null, findOpen = false, nextId = 1, themeOverride = null, vpnStatus = null;
const tabs = [], activeOf = {}, groupsOf = {}, closed = [], downloads = [], wired = new Map(); // wired: profile id -> session
let agent = { name: '', busy: false, paused: false }, ask = null;

app.commandLine.appendSwitch('renderer-process-limit', '8'); // many tabs share renderer processes instead of one each: far less memory
if (process.env.XERM_BROWSER_USERDATA) { require('fs').mkdirSync(process.env.XERM_BROWSER_USERDATA, { recursive: true }); app.setPath('userData', process.env.XERM_BROWSER_USERDATA); }
if (!app.requestSingleInstanceLock()) { app.quit(); process.exit(0); }
app.on('second-instance', (_e, argv) => { show(); urlsOf(argv).forEach(u => open(u, true)); });

function followTheme() { const t = theme(); if (t && t.scheme) nativeTheme.themeSource = t.scheme === 'light' ? 'light' : 'dark'; } // sites see the same light or dark as xerm
const theme = () => themeOverride || (() => { try { return JSON.parse(process.env.XERM_THEME || ''); } catch { return null; } })();
const urlsOf = argv => argv.filter(a => /^(https?|file):/.test(a) && !a.startsWith(PAGES.split('#')[0] + '?'));
const mine = () => tabs.filter(t => t.profile === profile);
const cur = () => tabs.find(t => t.id === activeOf[profile]);
const cfg = () => settings.load();

// ---- internal pages (xerm://settings, history, extensions, downloads) ----
const internalUrl = name => `${PAGES}#${name}`;
const internalName = u => (String(u).startsWith(PAGES + '#') ? String(u).slice(PAGES.length + 1) : null);
const shown = u => { const n = internalName(u); return n ? `xerm://${n}` : /^data:/.test(u) ? '' : u; };
/** The search engine in use: a built-in one, or the user's own address with %s where the words go. */
function engine() {
  const s = cfg();
  if (s.search === 'Custom' && /^https?:\/\/.+%s/.test(s.search_custom || '')) return { name: 'Custom', custom: s.search_custom, base: s.search_custom.replace('%s', '') };
  const name = ENGINES[s.search] ? s.search : 'DuckDuckGo';
  return { name, base: ENGINES[name] };
}
function resolve(text) {
  const e = engine(), PROBE = 'https://xerm.invalid/?q=';
  let u = normalize(text, e.custom ? PROBE : e.base);
  if (e.custom && u.startsWith(PROBE)) u = e.custom.replace('%s', u.slice(PROBE.length));
  const m = /^xerm:\/\/([a-z]+)/.exec(u);
  return m ? (INTERNAL.includes(m[1]) ? internalUrl(m[1]) : '') : u;
}
const trusted = e => !!(e.senderFrame && String(e.senderFrame.url).startsWith(PAGES));

// ---- state pushed to the chrome page ----
function tabInfo(t) {
  const w = t.view.webContents;
  return { id: t.id, title: t.pending ? t.savedTitle : (internalName(w.getURL()) ? titleOf(internalName(w.getURL())) : w.getTitle()), url: t.pending ? t.pending : shown(w.getURL()), loading: !t.pending && w.isLoading(), favicon: t.favicon,
    canBack: w.navigationHistory.canGoBack(), canFwd: w.navigationHistory.canGoForward(), pinned: !!t.pinned, audible: !t.pending && w.isCurrentlyAudible(), muted: !t.pending && w.audioMuted, group: t.group || '' };
}
const titleOf = n => ({ settings: 'Settings', history: 'History', extensions: 'Extensions', downloads: 'Downloads' }[n] || n);
let extCache = null, extAt = 0;
function extList() { const n = Date.now(); if (!extCache || n - extAt > 3000) { extCache = extensions.list().map(extensions.describe); extAt = n; } return extCache; }
function groups() { return groupsOf[profile] || (groupsOf[profile] = tabsstore.loadGroups(profile)); }
let pushTimer = null;
function push() { // many events fire together while a page loads: send one update
  if (pushTimer) return;
  pushTimer = setTimeout(() => { pushTimer = null; pushNow(); }, 40);
}
function pushNow() {
  if (!chrome || chrome.webContents.isDestroyed()) return;
  const c = cur(), url = c ? c.view.webContents.getURL() : '';
  chrome.webContents.send('state', {
    tabs: mine().map(tabInfo), active: activeOf[profile], profile, private: profile === profiles.PRIVATE, groups: groups(),
    marked: !!(c && !c.pending && bookmarks.has(profile, url)), find: findOpen, ask, agent, theme: theme(), dark: nativeTheme.shouldUseDarkColors,
    steps: bridge ? bridge.log.slice(-25) : [], extensions: extList().filter(e => e.popup || e.options).slice(0, 8), profiles: profiles.list().map(p => ({ ...p, avatar: profiles.avatar(p.id) })), downloads: downloads.slice(0, 20), vpn: { ...(vpnStatus || { state: 'off' }), uses: (cfg().vpn_profiles || []).includes(profile) },
  });
}
function layout() {
  if (!win || win.isDestroyed()) return;
  const [w, h] = win.getContentSize();
  chrome.setBounds({ x: 0, y: 0, width: w, height: overlay ? h : CHROME_H });
  for (const t of tabs) {
    const on = t.profile === profile && t.id === activeOf[profile];
    t.view.setBounds(on ? { x: 0, y: CHROME_H, width: w, height: Math.max(0, h - CHROME_H) } : { x: 0, y: 0, width: 0, height: 0 });
    if (on) t.lastActive = Date.now();
    if (on && t.pending) { const u = t.pending; t.pending = null; t.view.webContents.loadURL(u).catch(() => {}); }
  }
}
function show() { if (!win) return; if (win.isMinimized()) win.restore(); win.show(); win.focus(); }
let saveTimer = null;
function persist() { // tabs are remembered per profile; private ones never
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    for (const id of new Set(tabs.map(t => t.profile))) {
      if (id === profiles.PRIVATE) continue;
      try { tabsstore.saveTabs(id, tabs.filter(t => t.profile === id).map(t => ({ title: t.pending ? t.savedTitle : t.view.webContents.getTitle(), url: t.pending || t.view.webContents.getURL(), group: t.group, pinned: t.pinned }))); if (groupsOf[id]) tabsstore.saveGroups(id, groupsOf[id]); } catch { /* disk full or gone */ }
    }
  }, 700);
}
const changed = () => { push(); persist(); };
// A tab nobody has looked at for a while gives its page memory back; it reloads when selected.
function discardIdle() {
  const limit = Math.max(2, Number(cfg().idle_minutes) || 10) * 60000, now = Date.now();
  for (const t of tabs) {
    if (t.pending || t.pinned || (t.id === activeOf[t.profile] && t.profile === profile)) continue;
    const w = t.view.webContents, url = w.getURL();
    if (!/^https?:/.test(url) || w.isLoading() || w.isCurrentlyAudible() || now - (t.lastActive || now) < limit) continue;
    t.pending = url; t.savedTitle = w.getTitle(); w.loadURL('about:blank').catch(() => {});
  }
  push();
}

// ---- sessions: one per profile ----
function sessionFor(id) {
  if (wired.has(id)) return wired.get(id);
  const ses = session.fromPartition(profiles.partition(id));
  wired.set(id, ses);
  ses.setPermissionRequestHandler((_wc, p, cb) => cb(['media', 'clipboard-read', 'clipboard-sanitized-write', 'notifications', 'fullscreen', 'display-capture'].includes(p)));
  const started = new Map();
  const record = (d, failed) => { // what each tab's page requested, for browser_network
    const tab = tabs.find(x => !x.view.webContents.isDestroyed() && x.view.webContents.id === d.webContentsId); if (!tab) return;
    const t0 = started.get(d.id); started.delete(d.id);
    tab.net.push({ url: d.url, status: failed ? 0 : d.statusCode, ms: t0 ? Date.now() - t0 : 0, bytes: Number(((d.responseHeaders || {})['content-length'] || [0])[0]) || 0, failed });
    if (tab.net.length > 300) tab.net.shift();
  };
  ses.webRequest.onCompleted({ urls: ['<all_urls>'] }, d => record(d, false));
  ses.webRequest.onErrorOccurred({ urls: ['<all_urls>'] }, d => record(d, true));
  ses.webRequest.onBeforeRequest({ urls: ['http://*/*', 'https://*/*'] }, (d, cb) => { started.set(d.id, Date.now()); if (started.size > 2000) started.clear(); cb({ cancel: cfg().block_ads !== false && adblock.blocked(d.url, d.referrer || (d.webContents && d.webContents.getURL()) || '') }); });
  ses.on('will-download', (_e, item) => track(item));
  applyStaged(id, ses); applyProxy(id); loadExtensions(ses);
  return ses;
}
async function applyStaged(id, ses) { for (const c of profiles.takeStaged(id)) { try { await ses.cookies.set(c); } catch { /* expired or malformed */ } } }
const proxyOf = new Map();
function applyProxy(id) { // only when the rule changed: resetting the proxy drops open connections and stalls pages
  const ses = wired.get(id); if (!ses) return;
  const rule = vpn.proxyFor(vpnStatus, (cfg().vpn_profiles || []).includes(id)) || '';
  if (proxyOf.get(id) === rule) return; proxyOf.set(id, rule);
  ses.setProxy(rule ? { proxyRules: rule } : { mode: 'system' }).catch(() => {});
}
async function pollVpn() {
  try { const r = await daemon.call('vpn.status', null, 4000); vpnStatus = r && r.state && r.state !== 'off' ? r : null; } catch { /* daemon away: keep the last state */ }
  for (const id of wired.keys()) applyProxy(id);
  push();
}
function loadExtensions(ses) { for (const e of extensions.list()) ses.extensions.loadExtension(e.path, { allowFileAccess: true }).catch(() => {}); }
function track(item) {
  const d = { id: nextId++, name: item.getFilename(), path: path.join(app.getPath('downloads'), item.getFilename()), state: 'running', received: 0, total: item.getTotalBytes() };
  item.setSavePath(d.path); downloads.unshift(d);
  item.on('updated', () => { d.received = item.getReceivedBytes(); d.total = item.getTotalBytes(); d.state = item.isPaused() ? 'paused' : 'running'; push(); });
  item.once('done', (_e, st) => { d.state = st; d.received = item.getReceivedBytes(); push(); });
  push();
}

// ---- tabs ----
function make(url, id, opts = {}) {
  const view = new WebContentsView({ webPreferences: { session: sessionFor(id), preload: path.join(__dirname, 'pages-preload.js'), contextIsolation: true, sandbox: true } });
  const t = { id: nextId++, profile: id, view, favicon: '', consoleLog: [], net: [], pinned: !!opts.pinned, group: opts.group || '', pending: opts.pending || null, savedTitle: opts.title || '' };
  const w = view.webContents;
  for (const ev of ['did-navigate-in-page', 'did-start-loading', 'did-stop-loading', 'audio-state-changed']) w.on(ev, push);
  w.on('did-start-navigation', (e) => { if (e.isMainFrame && !e.isSameDocument) t.net.length = 0; });
  w.on('did-navigate', (_e, u) => { history.visit(t.profile, u, w.getTitle()); changed(); });
  w.on('page-title-updated', (_e, title) => { history.setTitle(t.profile, w.getURL(), title); changed(); });
  w.on('page-favicon-updated', (_e, f) => { t.favicon = f[0] || ''; push(); });
  w.on('console-message', (e) => { const lvl = e.level, msg = String(e.message || ''); if (lvl === 'warning' || lvl === 'error') t.consoleLog.push(lvl + ': ' + msg.slice(0, 300)); if (t.consoleLog.length > 100) t.consoleLog.shift(); });
  w.setWindowOpenHandler(({ url: u }) => { open(u, true, t.profile); return { action: 'deny' }; });
  w.on('context-menu', (_e, p) => pageMenu(t, p));
  w.on('before-input-event', (e, input) => shortcut(e, input, t));
  win.contentView.addChildView(view);
  win.contentView.addChildView(chrome); // the chrome stays on top so its menus can cover the page
  tabs.push(t);
  if (!t.pending) w.loadURL(url || homeUrl(id)).catch(() => {});
  return t;
}
function homeUrl(id) {
  const eng = engine(), priv = id === profiles.PRIVATE;
  return newtab.url({ theme: theme(), pins: cfg().pins || [], recent: priv ? [] : history.recent(id, '', 6), profile: (profiles.list().find(p => p.id === id) || {}).name, engine: eng.name === 'Custom' ? (new URL(eng.custom.replace('%s', 'x')).hostname.replace(/^www\./, '')) : eng.name, search: eng.custom ? eng.custom.replace('%s', '') : eng.base, priv });
}
function shortcut(e, input, t) {
  if (input.type !== 'keyDown' || !input.control) return;
  const k = input.key.toLowerCase(), w = t.view.webContents, stop = () => e.preventDefault();
  if (k === 't' && !input.shift) { stop(); open('', true); }
  else if (k === 't' && input.shift) { stop(); reopen(); }
  else if (k === 'n' && input.shift) { stop(); open('', true, profiles.PRIVATE); }
  else if (k === 'w') { stop(); closeTab(t.id); }
  else if (k === 'l') { stop(); focusAddress(); }
  else if (k === 'f') { stop(); setFind(true); chrome.webContents.focus(); chrome.webContents.send('focus-find'); }
  else if (k === 'd') { stop(); ipcMain.emit('bookmark-toggle'); }
  else if (k === 'p') { stop(); w.print(); }
  else if (k === 'h') { stop(); open(internalUrl('history'), true); }
  else if (k === ',') { stop(); open(internalUrl('settings'), true); }
  else if (k === 'r') { stop(); w.reload(); }
  else if (k === 'i' && input.shift) { stop(); w.openDevTools({ mode: 'detach' }); }
  else if (k === '=' || k === '+') { stop(); w.setZoomLevel(w.getZoomLevel() + 0.5); }
  else if (k === '-') { stop(); w.setZoomLevel(w.getZoomLevel() - 0.5); }
  else if (k === '0') { stop(); w.setZoomLevel(0); }
  else if (k === 'tab' || k === 'pagedown' || k === 'pageup') { stop(); step(k === 'pageup' || input.shift ? -1 : 1); }
  else if (/^[1-9]$/.test(k)) { stop(); const l = mine(), i = k === '9' ? l.length - 1 : Number(k) - 1; if (l[i]) select(l[i].id); }
}
function step(d) { const l = mine(); if (l.length < 2) return; const i = l.findIndex(t => t.id === activeOf[profile]); select(l[(i + d + l.length) % l.length].id); }
function select(id) { activeOf[profile] = id; layout(); changed(); }
function focusAddress() { chrome.webContents.focus(); chrome.webContents.send('focus-address'); }
function open(url, newTab = true, id = profile) {
  if (id !== profile) switchProfile(id, false);
  const u = url && /^(https?|file|data):/.test(url) && !internalName(url) ? url : resolve(url);
  let t = !newTab && cur();
  if (t) { if (u) { if (t.pending) t.pending = null; t.view.webContents.loadURL(u).catch(() => {}); } } else t = make(u, profile);
  activeOf[profile] = t.id; layout(); changed(); show();
  if (!u) focusAddress();
  return t;
}
function closeTab(id) {
  const t = tabs.find(x => x.id === id); if (!t) return;
  const before = tabs.filter(x => x.profile === t.profile), idx = before.indexOf(t);
  const url = t.pending || t.view.webContents.getURL();
  if (t.profile !== profiles.PRIVATE && /^https?:/.test(url)) { closed.unshift({ url, profile: t.profile, group: t.group, pinned: t.pinned }); closed.length = Math.min(closed.length, 15); }
  tabs.splice(tabs.indexOf(t), 1); win.contentView.removeChildView(t.view); t.view.webContents.close();
  const rest = tabs.filter(x => x.profile === t.profile);
  if (activeOf[t.profile] === id) activeOf[t.profile] = rest.length ? rest[Math.min(idx, rest.length - 1)].id : undefined;
  if (t.profile === profiles.PRIVATE && !rest.length) switchProfile(profiles.list()[0].id, false);
  if (!mine().length) open('', true); else { layout(); changed(); }
}
function reopen() { const c = closed.shift(); if (!c) return; const t = open(c.url, true, c.profile); t.group = c.group; t.pinned = c.pinned; changed(); }
function switchProfile(id, relayout = true) {
  profile = id; settings.merge({ last_profile: id });
  if (!mine().length) {
    const saved = id === profiles.PRIVATE || cfg().restore_tabs === false ? [] : tabsstore.loadTabs(id);
    if (saved.length) saved.forEach((s, i) => { const t = make('', id, { pending: s.url, title: s.title, group: s.group, pinned: s.pinned }); if (i === 0 || (!activeOf[id])) activeOf[id] = t.id; });
    else { const t = make('', id); activeOf[id] = t.id; }
  } else if (!activeOf[id]) activeOf[id] = mine()[0].id;
  if (relayout) { layout(); push(); }
}
function move(id, beforeId) {
  const t = tabs.find(x => x.id === id); if (!t) return;
  tabs.splice(tabs.indexOf(t), 1);
  const b = beforeId == null ? null : tabs.find(x => x.id === beforeId);
  if (b && b.profile === t.profile) { tabs.splice(tabs.indexOf(b), 0, t); if (b.group !== t.group && !t.pinned) t.group = b.group; if (!!b.pinned !== !!t.pinned) t.pinned = b.pinned; }
  else { const last = tabs.filter(x => x.profile === t.profile).pop(); tabs.splice(last ? tabs.indexOf(last) + 1 : tabs.length, 0, t); }
  changed();
}
function setPinned(t, on) { t.pinned = on; if (on) t.group = ''; const m = mine().filter(x => x.pinned && x !== t); tabs.splice(tabs.indexOf(t), 1); const at = m.length ? tabs.indexOf(m[m.length - 1]) + 1 : tabs.findIndex(x => x.profile === t.profile); tabs.splice(on ? at : tabs.indexOf(m[m.length - 1]) + 1 || tabs.length, 0, t); changed(); }
function newGroup(t) { const g = groups(), n = Object.keys(g).length; let name = 'Group ' + (n + 1); while (g[name]) name += '+'; g[name] = { color: tabsstore.GROUP_COLORS[n % tabsstore.GROUP_COLORS.length], collapsed: false }; t.group = name; t.pinned = false; changed(); }
function pruneGroups() { const g = groups(), used = new Set(mine().map(t => t.group)); for (const k of Object.keys(g)) if (!used.has(k)) delete g[k]; }

function pageMenu(t, p) {
  const w = t.view.webContents, items = [];
  if (p.linkURL) items.push({ label: 'Open Link in New Tab', click: () => open(p.linkURL, true, t.profile) }, { label: 'Copy Link Address', click: () => clipboard.writeText(p.linkURL) }, { type: 'separator' });
  if (p.mediaType === 'image' && p.srcURL) items.push({ label: 'Open Image in New Tab', click: () => open(p.srcURL, true, t.profile) }, { label: 'Copy Image Address', click: () => clipboard.writeText(p.srcURL) }, { type: 'separator' });
  if (p.isEditable) items.push({ role: 'undo' }, { role: 'redo' }, { type: 'separator' }, { role: 'cut' }, { role: 'copy' }, { role: 'paste' }, { role: 'selectAll' }, { type: 'separator' });
  else if (p.selectionText) items.push({ role: 'copy' }, { label: 'Search for “' + p.selectionText.slice(0, 24).trim() + '”', click: () => open(resolve(p.selectionText), true, t.profile) }, { type: 'separator' });
  items.push({ label: 'Back', enabled: w.navigationHistory.canGoBack(), click: () => w.navigationHistory.goBack() }, { label: 'Forward', enabled: w.navigationHistory.canGoForward(), click: () => w.navigationHistory.goForward() }, { label: 'Reload', click: () => w.reload() },
    { type: 'separator' }, { label: 'Inspect', click: () => w.inspectElement(p.x, p.y) });
  Menu.buildFromTemplate(items).popup({ window: win });
}
function tabMenu(id) {
  const t = tabs.find(x => x.id === id); if (!t) return;
  const w = t.view.webContents, l = mine(), i = l.indexOf(t), g = groups();
  const groupItems = Object.keys(g).map(n => ({ label: n, type: 'radio', checked: t.group === n, click: () => { t.group = n; t.pinned = false; changed(); } }));
  Menu.buildFromTemplate([
    { label: 'Reload', click: () => w.reload() },
    { label: t.pinned ? 'Unpin Tab' : 'Pin Tab', click: () => setPinned(t, !t.pinned) },
    { label: w.audioMuted ? 'Unmute Site' : 'Mute Site', click: () => { w.setAudioMuted(!w.audioMuted); push(); } },
    { type: 'separator' },
    { label: 'Add to Group', submenu: [...groupItems, ...(groupItems.length ? [{ type: 'separator' }] : []), { label: 'New Group', click: () => newGroup(t) }] },
    { label: 'Remove from Group', enabled: !!t.group, click: () => { t.group = ''; pruneGroups(); changed(); } },
    { type: 'separator' },
    { label: 'Duplicate', click: () => open(w.getURL(), true, t.profile) },
    { label: 'Copy Address', click: () => clipboard.writeText(w.getURL()) },
    { type: 'separator' },
    { label: 'Close Tab', click: () => closeTab(id) },
    { label: 'Close Other Tabs', enabled: l.length > 1, click: () => l.filter(x => x !== t && !x.pinned).forEach(x => closeTab(x.id)) },
    { label: 'Close Tabs to the Right', enabled: i < l.length - 1, click: () => l.slice(i + 1).filter(x => !x.pinned).forEach(x => closeTab(x.id)) },
    { label: 'Reopen Closed Tab', enabled: closed.length > 0, click: reopen },
  ]).popup({ window: win });
}
function groupMenu(name) {
  const g = groups(); if (!g[name]) return;
  Menu.buildFromTemplate([
    { label: g[name].collapsed ? 'Expand Group' : 'Collapse Group', click: () => { g[name].collapsed = !g[name].collapsed; changed(); } },
    { label: 'Color', submenu: tabsstore.GROUP_COLORS.map((c, i) => ({ label: ['Blue', 'Green', 'Amber', 'Red', 'Purple', 'Teal', 'Pink'][i], type: 'radio', checked: g[name].color === c, click: () => { g[name].color = c; changed(); } })) },
    { label: 'Ungroup', click: () => { mine().filter(t => t.group === name).forEach(t => { t.group = ''; }); pruneGroups(); changed(); } },
    { label: 'Close Group', click: () => mine().filter(t => t.group === name).forEach(t => closeTab(t.id)) },
  ]).popup({ window: win });
}
function setFind(on) { findOpen = on; CHROME_H = BAR_H + (on ? FIND_H : 0); if (!on && cur()) cur().view.webContents.stopFindInPage('clearSelection'); layout(); push(); }
async function confirm(message, detail, button) {
  const r = await dialog.showMessageBox(win, { type: 'warning', message, detail, buttons: [button, 'Cancel'], defaultId: 1, cancelId: 1 });
  return r.response === 0;
}

// ---- what an agent sees (see actions.js) ----
function agentTab(t) {
  const w = t.view.webContents;
  const key = (k) => { const map = { Enter: 'Return', ArrowDown: 'Down', ArrowUp: 'Up', ArrowLeft: 'Left', ArrowRight: 'Right' }; const kc = map[k] || k; w.sendInputEvent({ type: 'keyDown', keyCode: kc }); w.sendInputEvent({ type: 'keyUp', keyCode: kc }); };
  return {
    id: t.id, url: () => w.getURL(), title: () => w.getTitle(), consoleLog: t.consoleLog,
    eval: (js) => w.executeJavaScript(js, true), key,
    click: async (x, y) => { w.sendInputEvent({ type: 'mouseMove', x, y }); w.sendInputEvent({ type: 'mouseDown', x, y, button: 'left', clickCount: 1 }); w.sendInputEvent({ type: 'mouseUp', x, y, button: 'left', clickCount: 1 }); },
    type: async (s) => { await w.insertText(s); },
    scrollBy: (dy) => w.executeJavaScript(`window.scrollBy(0, ${Number(dy) || 0})`),
    screenshot: async () => { const img = await w.capturePage(); const s = img.getSize(); return { png: img.toPNG().toString('base64'), width: s.width, height: s.height }; },
    back: () => w.navigationHistory.goBack(), forward: () => w.navigationHistory.goForward(), reload: () => w.reload(),
    network: () => t.net,
    viewport: async (size) => { // show the page at a device size so its responsive styles apply; null restores the full view
      if (!size) { w.disableDeviceEmulation(); return; }
      const [width, height] = size;
      w.enableDeviceEmulation({ screenPosition: width < 800 ? 'mobile' : 'desktop', screenSize: { width, height }, viewPosition: { x: 0, y: 0 }, deviceScaleFactor: 0, viewSize: { width, height }, scale: 1 });
    },
  };
}
const waitLoad = (w) => new Promise(r => { if (!w.isLoading()) return r(); w.once('did-stop-loading', () => r()); setTimeout(r, 20000); });
const agentBrowser = {
  tabs: () => mine().map(agentTab), current: () => (cur() ? agentTab(cur()) : null),
  open: async (url, nt) => { const t = open(url, nt); await waitLoad(t.view.webContents); return agentTab(t); },
  switchTo: (i) => { const t = mine()[i]; if (!t) throw new Error('no tab with that index'); select(t.id); },
  close: (i) => closeTab(i == null ? activeOf[profile] : (mine()[i] || {}).id),
};

// ---- messages from the chrome page ----
ipcMain.on('go', (_e, text) => { const u = resolve(text); if (!u) return; const c = cur(); if (c) { c.pending = null; c.view.webContents.loadURL(u).catch(() => {}); c.view.webContents.focus(); } else open(u, false); });
ipcMain.on('new-tab', (_e, priv) => open('', true, priv ? profiles.PRIVATE : profile));
ipcMain.on('close-tab', (_e, id) => closeTab(id));
ipcMain.on('switch-tab', (_e, id) => select(id));
ipcMain.on('switch-profile', (_e, id) => switchProfile(id));
ipcMain.on('move-tab', (_e, id, before) => move(id, before));
ipcMain.on('tab-menu', (_e, id) => tabMenu(id));
ipcMain.on('group-menu', (_e, name) => groupMenu(name));
ipcMain.on('group-toggle', (_e, name) => { const g = groups(); if (g[name]) { g[name].collapsed = !g[name].collapsed; changed(); } });
ipcMain.on('mute-tab', (_e, id) => { const t = tabs.find(x => x.id === id); if (t) { t.view.webContents.setAudioMuted(!t.view.webContents.audioMuted); push(); } });
ipcMain.on('nav', (_e, what) => { const c = cur(); if (!c) return; const w = c.view.webContents; if (what === 'back') w.navigationHistory.goBack(); else if (what === 'forward') w.navigationHistory.goForward(); else if (what === 'stop') w.stop(); else w.reload(); });
ipcMain.on('zoom', (_e, d) => { const c = cur(); if (c) { const w = c.view.webContents; w.setZoomLevel(d === 0 ? 0 : w.getZoomLevel() + d); } });
ipcMain.on('find', (_e, text, forward) => { const c = cur(); if (!c) return; if (!text) c.view.webContents.stopFindInPage('clearSelection'); else c.view.webContents.findInPage(text, { forward: forward !== false, findNext: false }); });
ipcMain.on('find-open', (_e, on) => setFind(!!on));
ipcMain.on('devtools', () => { const c = cur(); if (c) c.view.webContents.openDevTools({ mode: 'detach' }); });
ipcMain.on('print', () => { const c = cur(); if (c) c.view.webContents.print(); });
ipcMain.on('copy-url', () => { const c = cur(); if (c) clipboard.writeText(c.view.webContents.getURL()); });
ipcMain.on('open-page', (_e, name) => { if (INTERNAL.includes(name)) open(internalUrl(name), true); });
ipcMain.on('reopen', () => reopen());
ipcMain.on('show-download', (_e, id) => { const d = downloads.find(x => x.id === id); if (d) shell.showItemInFolder(d.path); });
ipcMain.on('bookmark-toggle', () => { const c = cur(); if (c && !c.pending) { const w = c.view.webContents; if (profile !== profiles.PRIVATE) bookmarks.toggle(profile, w.getTitle(), w.getURL()); push(); } });
ipcMain.on('vpn-toggle', () => { const on = (cfg().vpn_profiles || []).includes(profile); settings.merge({ vpn_profiles: on ? cfg().vpn_profiles.filter(x => x !== profile) : [...(cfg().vpn_profiles || []), profile] }); applyProxy(profile); push(); });
ipcMain.handle('bookmarks', (_e, q) => (profile === profiles.PRIVATE ? [] : bookmarks.search(profile, q)));
ipcMain.handle('suggest', (_e, q) => {
  if (profile === profiles.PRIVATE) return [];
  const seen = new Set(), out = [];
  for (const b of bookmarks.search(profile, q, 4)) { seen.add(b.url); out.push({ title: b.title, url: b.url, kind: 'bookmark' }); }
  for (const h of history.suggest(profile, q, 6)) if (!seen.has(h.url)) { seen.add(h.url); out.push({ title: h.title, url: h.url, kind: 'history' }); }
  return out.slice(0, 7);
});
ipcMain.on('overlay', (_e, on) => { overlay = !!on; layout(); if (!on && cur()) cur().view.webContents.focus(); });
ipcMain.on('agent-pause', (_e, on) => { agent.paused = !!on; push(); });
ipcMain.on('answer', (_e, a) => { if (ask) { const f = ask.resolve; ask = null; push(); f(a); } });
ipcMain.on('install-from-page', async (_e, url) => {
  const id = extensions.idOf(url); if (!id) return;
  try { const to = await extensions.installFromStore(url, fetchBuf, process.versions.chrome); await extReload(to); const m = extensions.list().find(x => x.id === id); dialog.showMessageBox(win, { type: 'info', message: `Added ${m ? m.name : 'the extension'}`, detail: 'It runs in every profile. Reload open pages to use it. Manage it in Extensions.', buttons: ['OK'] }); }
  catch (err) { dialog.showMessageBox(win, { type: 'error', message: 'Could not add the extension', detail: String(err.message || err), buttons: ['OK'] }); }
});
ipcMain.on('ext-open', (_e, id, kind) => {
  const e = extList().find(x => x.id === id); if (!e) return;
  const page = kind === 'options' ? e.options : e.popup; if (!page) return;
  const u = `chrome-extension://${id}/${page.replace(/^\//, '')}`;
  if (kind === 'options') return void open(u, true);
  const w = new BrowserWindow({ parent: win, width: 400, height: 580, title: e.name, autoHideMenuBar: true, webPreferences: { session: sessionFor(profile), contextIsolation: true, sandbox: true } });
  w.setMenu(null); w.loadURL(u).catch(() => {}); w.on('blur', () => { if (!w.isDestroyed()) w.close(); });
});
ipcMain.on('import-logins', (_e, id) => importLogins(id || profile));

// ---- the internal pages' API (only the pages.html file may call these) ----
function importLogins(id) {
  const all = id === 'all' ? profiles.list().filter(p => p.chrome) : profiles.list().filter(p => p.id === id && p.chrome);
  const lib = [path.join(__dirname, '..', 'lib'), path.join(__dirname, '..', '..', 'lib')].find(d => require('fs').existsSync(path.join(d, 'xerm_ui')));
  return Promise.all(all.map(p => new Promise(res => {
    const py = spawn('python3', ['-m', 'xerm_ui.stage_cookies', p.id], { env: { ...process.env, PYTHONPATH: lib || '' }, stdio: 'ignore' });
    py.on('exit', async code => { if (code === 0) await applyStaged(p.id, sessionFor(p.id)); res({ id: p.id, name: p.name, ok: code === 0 }); });
    py.on('error', () => res({ id: p.id, name: p.name, ok: false }));
  }))).then(r => { const c = cur(); if (c && !c.pending && /^https?:/.test(c.view.webContents.getURL())) c.view.webContents.reload(); return r; });
}
ipcMain.handle('cfg:get', e => {
  if (!trusted(e)) return null;
  const s = cfg();
  return { search: s.search || 'DuckDuckGo', search_custom: s.search_custom || '', engines: Object.keys(ENGINES), block_ads: s.block_ads !== false, restore_tabs: s.restore_tabs !== false, browser_warm: s.browser_warm !== false, pins: s.pins || [],
    agents_always: s.agents_always || [], agents_never: s.agents_never || [], vpn_profiles: s.vpn_profiles || [], vpn: vpnStatus, vpn_text: vpn.describe(vpnStatus),
    profiles: profiles.list().map(p => ({ ...p, avatar: profiles.avatar(p.id), vpn: (s.vpn_profiles || []).includes(p.id), bookmarks: bookmarks.list(p.id).length, history: history.recent(p.id, '', 100000).length })),
    extensions: extensions.list(), downloads: app.getPath('downloads'), versions: { app: app.getVersion(), chromium: process.versions.chrome, electron: process.versions.electron } };
});
ipcMain.handle('cfg:set', (e, patch) => {
  if (!trusted(e)) return false;
  const ok = ['search', 'search_custom', 'block_ads', 'restore_tabs', 'browser_warm', 'pins', 'vpn_profiles'], clean = {};
  for (const k of ok) if (k in patch) clean[k] = patch[k];
  if (clean.search && !ENGINES[clean.search] && clean.search !== 'Custom') delete clean.search;
  if ('search_custom' in clean && clean.search_custom && !/^https?:\/\/[^\s]+%s/.test(clean.search_custom)) delete clean.search_custom;
  settings.merge(clean); if ('vpn_profiles' in clean) for (const id of wired.keys()) applyProxy(id);
  return true;
});
ipcMain.handle('agents:remove', (e, name) => { if (!trusted(e)) return false; const s = cfg(); settings.merge({ agents_always: (s.agents_always || []).filter(x => x !== name), agents_never: (s.agents_never || []).filter(x => x !== name) }); if (bridge) bridge.allowed.delete(name); return true; });
ipcMain.handle('profile:import', (e, id) => (trusted(e) ? importLogins(id) : []));
ipcMain.handle('profile:clear', async (e, id) => {
  if (!trusted(e)) return false;
  const p = profiles.list().find(x => x.id === id); if (!p) return false;
  if (!(await confirm(`Clear browsing data for ${p.name}?`, 'Cookies, saved site data and the cache are removed, so you are signed out of sites. Bookmarks and history are kept.', 'Clear Data'))) return false;
  const ses = sessionFor(id); await ses.clearStorageData(); await ses.clearCache(); return true;
});
ipcMain.handle('history:list', (e, q) => (trusted(e) ? history.recent(profile, q, 300) : []));
ipcMain.handle('history:remove', (e, url) => { if (trusted(e)) history.remove(profile, url); return true; });
ipcMain.handle('history:clear', async (e, range) => {
  if (!trusted(e)) return false;
  const since = { hour: 3600, day: 86400, all: 0 }[range]; if (since === undefined) return false;
  if (!(await confirm('Clear browsing history?', range === 'all' ? 'All history for this profile is removed.' : 'History from the chosen period is removed.', 'Clear History'))) return false;
  history.clear(profile, since ? Math.floor(Date.now() / 1000) - since : 0); return true;
});
ipcMain.handle('downloads:list', e => (trusted(e) ? downloads.slice(0, 100) : []));
ipcMain.handle('downloads:show', (e, id) => { if (trusted(e)) { const d = downloads.find(x => x.id === id); if (d) shell.showItemInFolder(d.path); } return true; });
const fetchBuf = async url => { const r = await net.fetch(url); if (!r.ok) throw new Error(`the Chrome Web Store answered ${r.status}`); return Buffer.from(await r.arrayBuffer()); };
async function extReload(to) { for (const ses of wired.values()) { try { await ses.extensions.loadExtension(to, { allowFileAccess: true }); } catch (err) { throw new Error('Chromium could not load it: ' + err.message); } } }
ipcMain.handle('ext:install', async (e, text) => { if (!trusted(e)) return { error: 'not allowed' }; try { const to = await extensions.installFromStore(text, fetchBuf, process.versions.chrome); await extReload(to); return { ok: true }; } catch (err) { return { error: String(err.message || err) }; } });
ipcMain.handle('ext:folder', async e => {
  if (!trusted(e)) return { error: 'not allowed' };
  const r = await dialog.showOpenDialog(win, { properties: ['openDirectory'], title: 'Choose an unpacked extension folder' });
  if (r.canceled || !r.filePaths[0]) return { cancelled: true };
  try { const to = extensions.installFromFolder(r.filePaths[0]); await extReload(to); return { ok: true }; } catch (err) { return { error: String(err.message || err) }; }
});
ipcMain.handle('ext:chrome-list', e => (trusted(e) ? extensions.chromeList().map(({ id, name, version, profile, mv }) => ({ id, name, version, profile, mv, installed: extensions.list().some(x => x.id === id) })) : []));
ipcMain.handle('ext:chrome-add', async (e, id) => { if (!trusted(e)) return { error: 'not allowed' }; try { const to = extensions.installFromChrome(id); await extReload(to); extCache = null; return { ok: true }; } catch (err) { return { error: String(err.message || err) }; } });
ipcMain.handle('ext:remove', async (e, id) => { if (!trusted(e)) return false; for (const ses of wired.values()) { try { await ses.extensions.removeExtension(id); } catch { /* not loaded */ } } extensions.remove(id); extCache = null; return true; });
ipcMain.on('open-tab', (e, u) => { if (trusted(e) && /^https:\/\//.test(u)) open(u, true); });
ipcMain.handle('about:theme', e => (trusted(e) ? theme() : null));

app.whenReady().then(() => {
  followTheme();
  const dark = nativeTheme.shouldUseDarkColors, th = theme();
  win = new BrowserWindow({ width: 1280, height: 860, show: !EMBED, frame: !EMBED, skipTaskbar: EMBED, backgroundColor: (th && th.bg) || (dark ? '#0f141a' : '#f4f6f9'), title: 'Browser', icon: path.join(__dirname, '..', 'share', 'icons', 'hicolor', '256x256', 'apps', 'xerm.png') });
  win.setMenu(null);
  chrome = new WebContentsView({ webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true } });
  chrome.setBackgroundColor('#00000000');
  win.contentView.addChildView(chrome);
  chrome.webContents.loadFile(path.join(__dirname, 'ui.html'));
  win.on('resize', layout);
  chrome.webContents.once('did-finish-load', () => {
    const first = urlsOf(process.argv.slice(2));
    profile = (profiles.list().find(p => p.id === cfg().last_profile) || profiles.list()[0]).id;
    if (first.length) { switchProfile(profile, false); first.forEach(u => open(u, true)); } else switchProfile(profile, false);
    layout(); push();
    if (EMBED) {
      process.stdin.setEncoding('utf8');
      process.stdin.on('data', d => String(d).split('\n').forEach(line => {
        if (line.trim() === 'embedded') { win.show(); layout(); }
        else if (line.startsWith('theme ')) { try { themeOverride = JSON.parse(line.slice(6)); followTheme(); push(); } catch { /* ignore a bad line */ } }
      }));
      process.stdin.on('end', () => app.quit()); // xerm closed or crashed: the browser goes with it
      const b = win.getNativeWindowHandle(); process.stdout.write('XERM-XID ' + (b.length >= 8 ? Number(b.readBigUInt64LE(0)) : b.readUInt32LE(0)) + '\n');
    }
    for (const p of profiles.list()) if (require('fs').existsSync(profiles.stagedFile(p.id))) sessionFor(p.id); // imported logins go into their profile now and the plain-text file is wiped
    pollVpn(); setInterval(pollVpn, 6000); setInterval(discardIdle, 60000);
  });
  bridge = new Bridge(agentBrowser, (name) => new Promise(resolve => { agent.name = name; ask = { agent: name, resolve }; show(); push(); }), {
    onBusy: (name, busy) => { agent = { ...agent, name, busy }; push(); }, isPaused: () => agent.paused });
  bridge.loop();
});
app.on('before-quit', () => { history.close(); });
app.on('window-all-closed', () => { if (bridge) bridge.stopped = true; app.quit(); });

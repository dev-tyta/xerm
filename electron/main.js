process.on('uncaughtException', e => console.error(e)); process.on('unhandledRejection', e => console.error(e));
// xerm's Chromium browser. The window is one chrome view (tabs, address bar, profile and menu) over one web view per tab.
// The xerm daemon and agents drive it through bridge.js. With --xerm-embed it has no frame and prints its window id, so the
// xerm window can host it on its Browser page.
const { app, BrowserWindow, WebContentsView, ipcMain, session, nativeTheme, Menu, clipboard, dialog, shell } = require('electron');
const path = require('path');
const { spawn } = require('child_process');
const { Bridge } = require('./bridge');
const { normalize } = require('./urlbar');
const profiles = require('./profiles');
const newtab = require('./newtab');
const settings = require('./settings');
const bookmarks = require('./bookmarks');

const EMBED = process.argv.includes('--xerm-embed');
const BAR_H = 84, FIND_H = 44;
let CHROME_H = BAR_H, win, chrome, bridge, overlay = false, profile = null;
const tabs = [], activeOf = {}; // activeOf[profileId] = tab id
let findOpen = false, nextId = 1, agent = { name: '', busy: false, paused: false }, ask = null;

if (process.env.XERM_BROWSER_USERDATA) { require('fs').mkdirSync(process.env.XERM_BROWSER_USERDATA, { recursive: true }); app.setPath('userData', process.env.XERM_BROWSER_USERDATA); } // tests and side-by-side runs
if (!app.requestSingleInstanceLock()) { app.quit(); process.exit(0); }
app.on('second-instance', (_e, argv) => { show(); argv.filter(a => /^(https?|file):/.test(a)).forEach(u => open(u, true)); });

const theme = () => { try { return JSON.parse(process.env.XERM_THEME || ''); } catch { return null; } };
const urlsOf = argv => argv.filter(a => /^(https?|file):/.test(a));
const mine = () => tabs.filter(t => t.profile === profile);
const cur = () => tabs.find(t => t.id === activeOf[profile]);

function tabInfo(t) {
  const w = t.view.webContents;
  return { id: t.id, title: w.getTitle(), url: w.getURL(), loading: w.isLoading(), favicon: t.favicon, canBack: w.navigationHistory.canGoBack(), canFwd: w.navigationHistory.canGoForward() };
}
function push() {
  if (!chrome || chrome.webContents.isDestroyed()) return;
  const list = profiles.list();
  chrome.webContents.send('state', {
    tabs: mine().map(tabInfo), active: activeOf[profile], profile, private: profile === profiles.PRIVATE,
    marked: !!(cur() && bookmarks.has(profile, cur().view.webContents.getURL())), find: findOpen,
    profiles: list.map(p => ({ ...p, avatar: profiles.avatar(p.id) })), agent, ask, theme: theme(), dark: nativeTheme.shouldUseDarkColors,
  });
}
function layout() {
  if (!win || win.isDestroyed()) return;
  const [w, h] = win.getContentSize();
  chrome.setBounds({ x: 0, y: 0, width: w, height: overlay ? h : CHROME_H });
  for (const t of tabs) t.view.setBounds(t.id === activeOf[profile] ? { x: 0, y: CHROME_H, width: w, height: Math.max(0, h - CHROME_H) } : { x: 0, y: 0, width: 0, height: 0 });
}
function show() { if (!win) return; if (win.isMinimized()) win.restore(); win.show(); win.focus(); }

const wired = new Set();
function sessionFor(id) {
  const ses = session.fromPartition(profiles.partition(id));
  if (wired.has(id)) return ses;
  wired.add(id);
  ses.setPermissionRequestHandler((_wc, p, cb) => cb(['media', 'clipboard-read', 'clipboard-sanitized-write', 'notifications', 'fullscreen', 'display-capture'].includes(p)));
  ses.on('will-download', (_e, item) => item.setSavePath(path.join(app.getPath('downloads'), item.getFilename())));
  applyStaged(id, ses);
  return ses;
}
async function applyStaged(id, ses) {
  for (const c of profiles.takeStaged(id)) { try { await ses.cookies.set(c); } catch { /* an expired or malformed cookie */ } }
}

function make(url, id) {
  const view = new WebContentsView({ webPreferences: { session: sessionFor(id), contextIsolation: true, sandbox: true } });
  const t = { id: nextId++, profile: id, view, favicon: '', consoleLog: [] };
  const w = view.webContents;
  for (const ev of ['page-title-updated', 'did-navigate', 'did-navigate-in-page', 'did-start-loading', 'did-stop-loading']) w.on(ev, push);
  w.on('page-favicon-updated', (_e, f) => { t.favicon = f[0] || ''; push(); });
  w.on('console-message', (e) => { const d = e.level !== undefined ? e : {}; const lvl = d.level; const msg = String(d.message || ''); if (lvl === 'warning' || lvl === 'error') t.consoleLog.push(lvl + ': ' + msg.slice(0, 300)); if (t.consoleLog.length > 100) t.consoleLog.shift(); });
  w.setWindowOpenHandler(({ url: u }) => { open(u, true, t.profile); return { action: 'deny' }; });
  w.on('before-input-event', (e, input) => {
    if (input.type !== 'keyDown' || !input.control) return;
    const k = input.key.toLowerCase();
    if (k === 't' && !input.shift) { e.preventDefault(); open('', true); }
    else if (k === 'n' && input.shift) { e.preventDefault(); open('', true, profiles.PRIVATE); }
    else if (k === 'w') { e.preventDefault(); closeTab(t.id); }
    else if (k === 'l') { e.preventDefault(); focusAddress(); }
    else if (k === 'f') { e.preventDefault(); setFind(true); chrome.webContents.focus(); chrome.webContents.send('focus-find'); }
    else if (k === 'd') { e.preventDefault(); ipcMain.emit('bookmark-toggle'); }
    else if (k === 'p') { e.preventDefault(); w.print(); }
    else if (k === 'i' && input.shift) { e.preventDefault(); w.openDevTools({ mode: 'detach' }); }
    else if (k === 'r') { e.preventDefault(); w.reload(); }
    else if (k === '=' || k === '+') { e.preventDefault(); w.setZoomLevel(w.getZoomLevel() + 0.5); }
    else if (k === '-') { e.preventDefault(); w.setZoomLevel(w.getZoomLevel() - 0.5); }
    else if (k === '0') { e.preventDefault(); w.setZoomLevel(0); }
  });
  w.on('context-menu', (_e, p) => pageMenu(t, p));
  win.contentView.addChildView(view);
  win.contentView.addChildView(chrome); // the chrome stays on top so its menus can cover the page
  tabs.push(t);
  w.loadURL(url || newtab.url({ theme: theme(), pins: settings.load().pins || [], profile: id === profiles.PRIVATE ? 'Private' : (profiles.list().find(p => p.id === id) || {}).name })).catch(() => {});
  return t;
}
function focusAddress() { chrome.webContents.focus(); chrome.webContents.send('focus-address'); }
function open(url, newTab = true, id = profile) {
  if (id !== profile) switchProfile(id, false);
  const u = normalize(url);
  let t = !newTab && cur();
  if (t) { if (u) t.view.webContents.loadURL(u).catch(() => {}); } else t = make(u, profile);
  activeOf[profile] = t.id; layout(); push(); show();
  if (!u) focusAddress();
  return t;
}
function closeTab(id) {
  const t = tabs.find(x => x.id === id); if (!t) return;
  const before = tabs.filter(x => x.profile === t.profile), idx = before.indexOf(t);
  tabs.splice(tabs.indexOf(t), 1); win.contentView.removeChildView(t.view); t.view.webContents.close();
  const rest = tabs.filter(x => x.profile === t.profile);
  if (activeOf[t.profile] === id) activeOf[t.profile] = rest.length ? rest[Math.min(idx, rest.length - 1)].id : undefined;
  if (t.profile === profiles.PRIVATE && !rest.length) { switchProfile(profiles.list()[0].id, false); }
  if (!mine().length) open('', true); else { layout(); push(); }
}
function switchProfile(id, relayout = true) {
  profile = id;
  if (!mine().length) { make('', id); activeOf[id] = tabs[tabs.length - 1].id; } else if (!activeOf[id]) activeOf[id] = mine()[0].id;
  if (relayout) { layout(); push(); }
}

function pageMenu(t, p) {
  const w = t.view.webContents, items = [];
  if (p.linkURL) items.push({ label: 'Open Link in New Tab', click: () => open(p.linkURL, true, t.profile) }, { label: 'Copy Link Address', click: () => clipboard.writeText(p.linkURL) }, { type: 'separator' });
  if (p.mediaType === 'image' && p.srcURL) items.push({ label: 'Open Image in New Tab', click: () => open(p.srcURL, true, t.profile) }, { label: 'Copy Image Address', click: () => clipboard.writeText(p.srcURL) }, { type: 'separator' });
  if (p.isEditable) items.push({ role: 'undo' }, { role: 'redo' }, { type: 'separator' }, { role: 'cut' }, { role: 'copy' }, { role: 'paste' }, { role: 'selectAll' }, { type: 'separator' });
  else if (p.selectionText) items.push({ role: 'copy' }, { label: 'Search for “' + p.selectionText.slice(0, 24).trim() + '”', click: () => open('https://duckduckgo.com/?q=' + encodeURIComponent(p.selectionText), true, t.profile) }, { type: 'separator' });
  items.push({ label: 'Back', enabled: w.navigationHistory.canGoBack(), click: () => w.navigationHistory.goBack() }, { label: 'Forward', enabled: w.navigationHistory.canGoForward(), click: () => w.navigationHistory.goForward() }, { label: 'Reload', click: () => w.reload() },
    { type: 'separator' }, { label: 'Inspect', click: () => w.inspectElement(p.x, p.y) });
  Menu.buildFromTemplate(items).popup({ window: win });
}
function tabMenu(id) {
  const t = tabs.find(x => x.id === id); if (!t) return;
  const others = tabs.filter(x => x.profile === t.profile && x !== t);
  Menu.buildFromTemplate([
    { label: 'Reload', click: () => t.view.webContents.reload() },
    { label: 'Duplicate', click: () => open(t.view.webContents.getURL(), true, t.profile) },
    { label: 'Copy Address', click: () => clipboard.writeText(t.view.webContents.getURL()) },
    { type: 'separator' }, { label: 'Close Tab', click: () => closeTab(id) },
    { label: 'Close Other Tabs', enabled: others.length > 0, click: () => others.forEach(x => closeTab(x.id)) },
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
  };
}
const waitLoad = (w) => new Promise(r => { if (!w.isLoading()) return r(); w.once('did-stop-loading', () => r()); setTimeout(r, 20000); });
const agentBrowser = {
  tabs: () => mine().map(agentTab), current: () => (cur() ? agentTab(cur()) : null),
  open: async (url, nt) => { const t = open(url, nt); await waitLoad(t.view.webContents); return agentTab(t); },
  switchTo: (i) => { const t = mine()[i]; if (!t) throw new Error('no tab with that index'); activeOf[profile] = t.id; layout(); push(); },
  close: (i) => closeTab(i == null ? activeOf[profile] : (mine()[i] || {}).id),
};

// ---- messages from the chrome page ----
ipcMain.on('go', (_e, text) => { const u = normalize(text); if (!u) return; const c = cur(); if (c) c.view.webContents.loadURL(u).catch(() => {}); else open(u, false); c && c.view.webContents.focus(); });
ipcMain.on('new-tab', (_e, priv) => open('', true, priv ? profiles.PRIVATE : profile));
ipcMain.on('close-tab', (_e, id) => closeTab(id));
ipcMain.on('switch-tab', (_e, id) => { activeOf[profile] = id; layout(); push(); });
ipcMain.on('switch-profile', (_e, id) => switchProfile(id));
ipcMain.on('nav', (_e, what) => { const c = cur(); if (!c) return; const w = c.view.webContents; if (what === 'back') w.navigationHistory.goBack(); else if (what === 'forward') w.navigationHistory.goForward(); else if (what === 'stop') w.stop(); else w.reload(); });
ipcMain.on('zoom', (_e, d) => { const c = cur(); if (c) { const w = c.view.webContents; w.setZoomLevel(d === 0 ? 0 : w.getZoomLevel() + d); } });
ipcMain.on('tab-menu', (_e, id) => tabMenu(id));
ipcMain.on('find', (_e, text, forward) => { const c = cur(); if (!c) return; if (!text) c.view.webContents.stopFindInPage('clearSelection'); else c.view.webContents.findInPage(text, { forward: forward !== false, findNext: false }); });
ipcMain.on('find-open', (_e, on) => setFind(!!on));
ipcMain.on('devtools', () => { const c = cur(); if (c) c.view.webContents.openDevTools({ mode: 'detach' }); });
ipcMain.on('print', () => { const c = cur(); if (c) c.view.webContents.print(); });
ipcMain.on('copy-url', () => { const c = cur(); if (c) clipboard.writeText(c.view.webContents.getURL()); });
ipcMain.on('open-downloads', () => shell.openPath(app.getPath('downloads')));
ipcMain.on('bookmark-toggle', () => { const c = cur(); if (c) { const w = c.view.webContents; if (profile !== profiles.PRIVATE) bookmarks.toggle(profile, w.getTitle(), w.getURL()); push(); } });
ipcMain.handle('bookmarks', (_e, q) => (profile === profiles.PRIVATE ? [] : bookmarks.search(profile, q)));
ipcMain.on('clear-data', async () => {
  if (!(await confirm('Clear browsing data for this profile?', 'Cookies, saved site data and the cache are removed, so you are signed out of sites. Bookmarks are kept.', 'Clear Data'))) return;
  const ses = sessionFor(profile); await ses.clearStorageData(); await ses.clearCache(); const c = cur(); if (c) c.view.webContents.reload();
});
ipcMain.on('reset-agents', async () => {
  if (!(await confirm('Reset agent access?', 'Agents you allowed or blocked will ask again the next time they use the browser.', 'Reset'))) return;
  const s = settings.load(); s.agents_always = []; s.agents_never = []; settings.save(s); bridge.allowed.clear();
});
ipcMain.on('overlay', (_e, on) => { overlay = !!on; layout(); if (!on && cur()) cur().view.webContents.focus(); });
ipcMain.on('agent-pause', (_e, on) => { agent.paused = !!on; push(); });
ipcMain.on('answer', (_e, a) => { if (ask) { const f = ask.resolve; ask = null; push(); f(a); } });
ipcMain.on('import-logins', () => {
  const p = profiles.list().find(x => x.id === profile); if (!p || !p.chrome) return;
  const lib = [path.join(__dirname, '..', 'lib'), path.join(__dirname, '..', '..', 'lib')].find(d => require('fs').existsSync(path.join(d, 'xerm_ui')));
  const py = spawn('python3', ['-m', 'xerm_ui.stage_cookies', p.id], { env: { ...process.env, PYTHONPATH: lib || '' }, stdio: 'ignore' });
  py.on('exit', async (code) => { if (code === 0) { await applyStaged(p.id, sessionFor(p.id)); const c = cur(); if (c) c.view.webContents.reload(); } });
});

app.whenReady().then(() => {
  const dark = nativeTheme.shouldUseDarkColors, th = theme();
  win = new BrowserWindow({ width: 1280, height: 860, show: !EMBED, frame: !EMBED, skipTaskbar: EMBED, backgroundColor: (th && th.bg) || (dark ? '#0f141a' : '#f4f6f9'), title: 'Browser', icon: path.join(__dirname, '..', 'share', 'icons', 'hicolor', '256x256', 'apps', 'xerm.png') });
  win.setMenu(null);
  chrome = new WebContentsView({ webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true } });
  chrome.setBackgroundColor('#00000000');
  win.contentView.addChildView(chrome);
  chrome.webContents.loadFile(path.join(__dirname, 'ui.html'));
  win.on('resize', layout);
  chrome.webContents.once('did-finish-load', () => {
    profile = profiles.list()[0].id;
    const first = urlsOf(process.argv.slice(2));
    (first.length ? first : ['']).forEach(u => open(u, true));
    layout();
    if (EMBED) { process.stdin.on('data', d => { if (String(d).includes('embedded')) { win.show(); layout(); } }); process.stdin.on('end', () => app.quit()); const b = win.getNativeWindowHandle(); process.stdout.write('XERM-XID ' + (b.length >= 8 ? Number(b.readBigUInt64LE(0)) : b.readUInt32LE(0)) + '\n'); }
  });
  bridge = new Bridge(agentBrowser, (name) => new Promise(resolve => { agent.name = name; ask = { agent: name, resolve }; show(); push(); }), {
    onBusy: (name, busy) => { agent = { ...agent, name, busy }; push(); }, isPaused: () => agent.paused });
  bridge.loop();
});
app.on('window-all-closed', () => { if (bridge) bridge.stopped = true; app.quit(); });

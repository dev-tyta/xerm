// xerm's Chromium browser. One window: a small chrome page (tabs, address bar) and one web view per tab.
// The xerm daemon and agents drive it through bridge.js; the GTK window opens and focuses it.
const { app, BrowserWindow, WebContentsView, ipcMain, session, dialog, shell } = require('electron');
const path = require('path');
const { Bridge } = require('./bridge');
const { normalize } = require('./urlbar');

const CHROME_H = 78;
const PARTITION = 'persist:xerm';
let win, tabs = [], active = null, nextId = 1, bridge;

if (!app.requestSingleInstanceLock()) { app.quit(); process.exit(0); }
app.on('second-instance', (_e, argv) => { const urls = argv.filter(a => /^(https?|file):/.test(a)); show(); urls.forEach(u => open(u, true)); });
app.commandLine.appendSwitch('enable-features', 'WebRTCPipeWireCapturer');

function tabInfo(t) {
  const w = t.view.webContents;
  return { id: t.id, title: w.getTitle(), url: w.getURL(), loading: w.isLoading(), favicon: t.favicon, canBack: w.navigationHistory.canGoBack(), canFwd: w.navigationHistory.canGoForward() };
}
function push() { if (win && !win.isDestroyed()) win.webContents.send('state', { tabs: tabs.map(tabInfo), active }); }
function layout() {
  if (!win) return; const [w, h] = win.getContentSize();
  for (const t of tabs) t.view.setBounds(t.id === active ? { x: 0, y: CHROME_H, width: w, height: h - CHROME_H } : { x: 0, y: CHROME_H, width: 0, height: 0 });
}
function show() { if (!win) return; if (win.isMinimized()) win.restore(); win.show(); win.focus(); }

function make(url) {
  const view = new WebContentsView({ webPreferences: { partition: PARTITION, contextIsolation: true, sandbox: true } });
  const t = { id: nextId++, view, favicon: '', consoleLog: [] };
  const w = view.webContents;
  for (const ev of ['page-title-updated', 'did-navigate', 'did-navigate-in-page', 'did-start-loading', 'did-stop-loading']) w.on(ev, push);
  w.on('page-favicon-updated', (_e, f) => { t.favicon = f[0] || ''; push(); });
  w.on('console-message', (_e, level, message) => { if (level >= 2) t.consoleLog.push((level === 3 ? 'error: ' : 'warning: ') + message.slice(0, 300)); if (t.consoleLog.length > 100) t.consoleLog.shift(); });
  w.setWindowOpenHandler(({ url }) => { open(url, true); return { action: 'deny' }; });
  w.on('before-input-event', (e, input) => {
    if (input.type !== 'keyDown' || !input.control) return;
    if (input.key === 't') { e.preventDefault(); open('', true); } else if (input.key === 'w') { e.preventDefault(); closeTab(t.id); }
    else if (input.key === 'l') { e.preventDefault(); win.webContents.focus(); win.webContents.executeJavaScript("document.getElementById('addr').focus()"); }
    else if (input.key === 'r') { e.preventDefault(); w.reload(); }
  });
  win.contentView.addChildView(view);
  tabs.push(t);
  if (url) w.loadURL(url).catch(() => {});
  return t;
}
function open(url, newTab = true) {
  const u = normalize(url);
  let t = !newTab && tabs.find(x => x.id === active);
  if (t) { if (u) t.view.webContents.loadURL(u).catch(() => {}); } else t = make(u);
  active = t.id; layout(); push(); show();
  return t;
}
function closeTab(id) {
  const i = tabs.findIndex(t => t.id === id); if (i < 0) return;
  const [t] = tabs.splice(i, 1); win.contentView.removeChildView(t.view); t.view.webContents.close();
  if (active === id) active = tabs.length ? tabs[Math.min(i, tabs.length - 1)].id : null;
  if (!tabs.length) open('', true); else { layout(); push(); }
}
const cur = () => tabs.find(t => t.id === active);

// the agent-facing view of a tab (see actions.js)
function agentTab(t) {
  const w = t.view.webContents;
  const key = (k) => { const map = { Enter: 'Return', ArrowDown: 'Down', ArrowUp: 'Up', ArrowLeft: 'Left', ArrowRight: 'Right', Escape: 'Escape', Tab: 'Tab' }; const kc = map[k] || k; w.sendInputEvent({ type: 'keyDown', keyCode: kc }); w.sendInputEvent({ type: 'keyUp', keyCode: kc }); };
  return {
    url: () => w.getURL(), title: () => w.getTitle(), consoleLog: t.consoleLog,
    eval: (js) => w.executeJavaScript(js, true), key,
    click: async (x, y) => { w.sendInputEvent({ type: 'mouseMove', x, y }); w.sendInputEvent({ type: 'mouseDown', x, y, button: 'left', clickCount: 1 }); w.sendInputEvent({ type: 'mouseUp', x, y, button: 'left', clickCount: 1 }); },
    type: async (s) => { await w.insertText(s); },
    scrollBy: (dy) => w.executeJavaScript(`window.scrollBy(0, ${Number(dy) || 0})`),
    screenshot: async () => { const img = await w.capturePage(); const s = img.getSize(); return { png: img.toPNG().toString('base64'), width: s.width, height: s.height }; },
    back: () => w.navigationHistory.goBack(), forward: () => w.navigationHistory.goForward(), reload: () => w.reload(),
  };
}
const waitLoad = (w) => new Promise(r => { if (!w.isLoading()) return r(); const done = () => r(); w.once('did-stop-loading', done); setTimeout(done, 20000); });
const agentBrowser = {
  tabs: () => tabs.map(agentTab), current: () => (cur() ? agentTab(cur()) : null),
  open: async (url, nt) => { const t = open(url, nt); await waitLoad(t.view.webContents); return agentTab(t); },
  switchTo: (i) => { const t = tabs[i]; if (!t) throw new Error('no tab with that index'); active = t.id; layout(); push(); },
  close: (i) => closeTab(i == null ? active : (tabs[i] || {}).id),
};

ipcMain.on('go', (_e, text) => { const u = normalize(text); if (u && cur()) cur().view.webContents.loadURL(u).catch(() => {}); else open(u, false); });
ipcMain.on('new-tab', () => open('', true));
ipcMain.on('close-tab', (_e, id) => closeTab(id));
ipcMain.on('switch-tab', (_e, id) => { active = id; layout(); push(); });
ipcMain.on('nav', (_e, what) => { const c = cur(); if (!c) return; const w = c.view.webContents; if (what === 'back') w.navigationHistory.goBack(); else if (what === 'forward') w.navigationHistory.goForward(); else w.reload(); });

app.whenReady().then(() => {
  win = new BrowserWindow({ width: 1280, height: 860, backgroundColor: '#0b0d10', title: 'xerm browser', icon: path.join(__dirname, '..', 'share', 'icons', 'hicolor', '256x256', 'apps', 'xerm.png'),
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true } });
  win.setMenu(null);
  win.loadFile(path.join(__dirname, 'ui.html'));
  win.on('resize', layout);
  win.webContents.on('did-finish-load', () => { const first = process.argv.slice(2).filter(a => /^(https?|file):/.test(a)); (first.length ? first : ['']).forEach(u => open(u, true)); });
  const ses = session.fromPartition(PARTITION);
  ses.setPermissionRequestHandler((_wc, permission, cb) => cb(['media', 'clipboard-read', 'clipboard-sanitized-write', 'notifications', 'fullscreen', 'display-capture'].includes(permission)));
  ses.on('will-download', (_e, item) => { item.setSavePath(path.join(app.getPath('downloads'), item.getFilename())); });
  bridge = new Bridge(agentBrowser, async (agent) => {
    const r = await dialog.showMessageBox(win, { type: 'question', title: 'Allow an agent?', message: `Let ${agent} use the xerm browser?`, detail: 'It can open pages, read them, click and type, with your logins.',
      buttons: ['Allow this time', 'Always allow', 'Never allow', 'Block now'], defaultId: 0, cancelId: 3 });
    return ['once', 'always', 'never', 'no'][r.response];
  });
  bridge.loop();
});
app.on('window-all-closed', () => { if (bridge) bridge.stopped = true; app.quit(); });

const $ = s => document.querySelector(s), app = $('#app');
const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const btn = (text, fn, cls = '') => { const b = mk('button', 'btn ' + cls, text); b.onclick = fn; return b; };
const hue = s => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) % 360; return `hsl(${h} 45% 38%)`; };
function theme(t) { if (!t) return; const m = { bg: 'bg', panel: 'panel', raised: 'raised', line: 'line', text: 'text', dim: 'dim', faint: 'faint', accent: 'accent', on_accent: 'on-accent', danger: 'danger', ok: 'ok', warn: 'warn' }; for (const k in m) if (t[k]) document.documentElement.style.setProperty('--' + m[k], t[k]); document.documentElement.style.colorScheme = t.scheme || ''; }
const head = (title, sub) => { app.append(mk('h1', '', title)); if (sub) app.append(mk('p', '', sub)); };
const group = (title) => { if (title) app.append(mk('h2', '', title)); const g = mk('div', 'group'); app.append(g); return g; };
function row(g, label, sub, ...controls) { const r = mk('div', 'row'), c = mk('div', 'grow'); c.append(mk('span', 'name', label)); if (sub) c.append(mk('span', 'sub', sub)); r.append(c, ...controls); g.append(r); return r; }
function toggle(on, fn, label) { const w = mk('label', 'sw'), i = mk('input'); i.type = 'checkbox'; i.checked = on; i.setAttribute('aria-label', label); i.onchange = () => fn(i.checked); w.append(i, mk('i')); return w; }
const ago = s => { const d = Date.now() / 1000 - s; return d < 3600 ? Math.max(1, Math.round(d / 60)) + ' min' : d < 86400 ? Math.round(d / 3600) + ' h' : new Date(s * 1000).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }); };
const size = n => (n > 1e9 ? (n / 1e9).toFixed(1) + ' GB' : n > 1e6 ? (n / 1e6).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1e3)) + ' KB');

async function settings() {
  document.title = 'Settings'; const c = await window.xp.cfg(); app.textContent = '';
  head('Settings', 'Changes apply right away.');
  let g = group('Search and start');
  const picker = mk('div', 'engines'); picker.setAttribute('role', 'radiogroup'); picker.setAttribute('aria-label', 'Search engine');
  const HOSTS = { DuckDuckGo: 'duckduckgo.com', Google: 'google.com', Bing: 'bing.com', Brave: 'search.brave.com', Ecosia: 'ecosia.org', Startpage: 'startpage.com', Yahoo: 'search.yahoo.com', Kagi: 'kagi.com' };
  for (const e of c.engines) {
    const b = mk('button', 'eng'); b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', String(e === c.search));
    b.append(mk('span', 'ic', e[0]), mk('span', 'en', e), mk('span', 'sub', HOSTS[e] || ''));
    b.style.setProperty('--h', [...e].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) % 360, 0));
    b.onclick = async () => { await window.xp.set({ search: e }); picker.querySelectorAll('.eng').forEach(x => x.setAttribute('aria-checked', String(x === b))); };
    picker.append(b);
  }
  { // your own search address
    const b = mk('button', 'eng'); b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', String(c.search === 'Custom')); b.style.setProperty('--h', 200);
    b.append(mk('span', 'ic', '+'), mk('span', 'en', 'Custom'), mk('span', 'sub', 'Your own address'));
    const field = mk('input'); field.type = 'text'; field.placeholder = 'https://example.com/search?q=%s'; field.value = c.search_custom; field.setAttribute('aria-label', 'Custom search address, with %s where the words go'); field.style.cssText = 'grid-column:1/-1;width:100%;margin-top:4px';
    const msg = mk('span', 'sub', 'Use %s where the search words go.'); msg.style.cssText = 'grid-column:1/-1';
    field.hidden = msg.hidden = c.search !== 'Custom';
    b.onclick = () => { picker.querySelectorAll('.eng').forEach(x => x.setAttribute('aria-checked', String(x === b))); field.hidden = msg.hidden = false; field.focus(); };
    field.onchange = async () => { const ok = /^https?:\/\/\S+%s/.test(field.value.trim()); msg.textContent = ok ? 'Saved.' : 'The address must start with https:// and contain %s.'; if (ok) await window.xp.set({ search_custom: field.value.trim(), search: 'Custom' }); };
    picker.append(b, field, msg);
  }
  const rg = mk('div', 'row'); rg.style.display = 'block'; rg.append(mk('div', 'name', 'Search engine'), mk('span', 'sub', 'Used by the address bar and the New Tab page'), picker); g.append(rg);
  row(g, 'Reopen tabs when the browser starts', 'Each profile keeps the tabs it had', toggle(c.restore_tabs, v => window.xp.set({ restore_tabs: v }), 'Reopen tabs'));
  row(g, 'Start the browser with xerm', 'Keeps it ready so the Browser page opens instantly (uses memory while xerm runs)', toggle(c.browser_warm, v => window.xp.set({ browser_warm: v }), 'Start with xerm'));
  g = group('Privacy');
  row(g, 'Block ads and trackers', 'Third-party ad and tracking hosts are blocked; a site’s own pages are untouched', toggle(c.block_ads, v => window.xp.set({ block_ads: v }), 'Block ads and trackers'));
  row(g, 'History', 'Pages you visited, per profile', btn('Open History', () => (location.hash = 'history')));
  row(g, 'VPN', c.vpn_text + ' · start or stop it from the xerm window');
  g = group('Profiles');
  for (const p of c.profiles) {
    const av = mk('span', 'av'); if (p.avatar) av.style.backgroundImage = `url("${p.avatar}")`; else { av.textContent = (p.name || '?')[0].toUpperCase(); av.style.background = hue(p.id); }
    const r = row(g, p.name, [p.email, `${p.bookmarks} bookmarks`, `${p.history} pages`].filter(Boolean).join(' · '));
    r.prepend(av);
    const v = toggle(p.vpn, async on => { const list = new Set(c.vpn_profiles); on ? list.add(p.id) : list.delete(p.id); c.vpn_profiles = [...list]; await window.xp.set({ vpn_profiles: c.vpn_profiles }); }, 'Use the VPN for ' + p.name);
    const lab = mk('span', 'sub', 'VPN'); r.append(lab, v);
    if (p.chrome) r.append(btn('Import Chrome logins', async e => { e.target.disabled = true; e.target.textContent = 'Importing…'; const res = await window.xp.importLogins(p.id); e.target.disabled = false; e.target.textContent = res[0] && res[0].ok ? 'Imported' : 'Could not import'; }));
    r.append(btn('Clear data…', () => window.xp.clearProfile(p.id), 'danger'));
  }
  if (c.profiles.some(p => p.chrome)) { const r = mk('div', 'row'); r.append(btn('Import Chrome logins for every profile', async e => { e.target.disabled = true; e.target.textContent = 'Importing… (your desktop may ask to unlock the keyring)'; const res = await window.xp.importLogins('all'); e.target.disabled = false; const n = res.filter(x => x.ok).length; e.target.textContent = `Imported ${n} of ${res.length}`; })); g.append(r); }
  g = group('Agents');
  const names = [...new Set([...c.agents_always, ...c.agents_never])];
  if (!names.length) g.append(mk('div', 'msg', 'No agent has been allowed or blocked yet. They ask the first time they use the browser.'));
  for (const n of names) row(g, n, c.agents_always.includes(n) ? 'Always allowed' : 'Blocked', btn('Ask again', async () => { await window.xp.removeAgent(n); settings(); }));
  g = group('Extensions'); row(g, 'Chrome extensions', `${c.extensions.length} installed`, btn('Manage Extensions', () => (location.hash = 'extensions')));
  g = group('About'); row(g, 'xerm browser', `Chromium ${c.versions.chromium} · Electron ${c.versions.electron}`); row(g, 'Downloads go to', c.downloads);
}
async function history() {
  document.title = 'History'; app.textContent = ''; head('History');
  const bar = mk('div', 'tools'), q = mk('input'); q.type = 'search'; q.placeholder = 'Search history'; q.setAttribute('aria-label', 'Search history'); bar.append(q);
  for (const [l, r] of [['Last hour', 'hour'], ['Last day', 'day'], ['All time', 'all']]) bar.append(btn('Clear ' + l.toLowerCase() + '…', async () => { if (await window.xp.clearHistory(r)) fill(); }, 'danger'));
  app.append(bar); const box = mk('div'); app.append(box);
  const fill = async () => {
    const rows = await window.xp.history(q.value); box.textContent = ''; const g = mk('div', 'group hist'); box.append(g);
    if (!rows.length) g.append(mk('div', 'msg', q.value ? 'No pages match.' : 'Nothing here yet. Pages you visit appear here.'));
    for (const r of rows) { const row_ = mk('div', 'row'), when = mk('span', 'when', ago(r.last)), c = mk('div', 'grow'), a = mk('a', 'name', r.title); a.href = '#'; a.onclick = e => { e.preventDefault(); window.xp.open(r.url); }; a.style.color = 'var(--text)'; a.style.textDecoration = 'none'; c.append(a, mk('span', 'sub', r.url)); row_.append(when, c, btn('Remove', async () => { await window.xp.removeHistory(r.url); fill(); })); g.append(row_); }
  };
  q.oninput = fill; fill(); q.focus();
}
async function downloads() {
  document.title = 'Downloads'; app.textContent = ''; head('Downloads');
  const list = await window.xp.downloads(), g = group();
  if (!list.length) g.append(mk('div', 'msg', 'Files you download appear here.'));
  for (const d of list) { const r = row(g, d.name, d.state === 'completed' ? size(d.total || d.received) : d.state === 'running' ? `${size(d.received)} of ${d.total ? size(d.total) : '?'}` : d.state); if (d.state === 'running' && d.total) { const b = mk('div', 'bar'), i = mk('i'); i.style.width = Math.round(100 * d.received / d.total) + '%'; b.append(i); r.firstChild.append(b); } if (d.state === 'completed') r.append(btn('Show in Folder', () => window.xp.showDownload(d.id))); }
}
async function extensions() {
  document.title = 'Extensions'; const c = await window.xp.cfg(); app.textContent = '';
  head('Extensions', 'Chrome extensions run in every profile. Content scripts and background workers work; Chromium here has no toolbar buttons for them.');
  let g = group('Add');
  row(g, 'Browse the Chrome Web Store', 'Open it in a tab. On an extension\u2019s page, press Add Extension in the address bar.', btn('Open Web Store', () => window.xp.openTab('https://chromewebstore.google.com/category/extensions'), 'primary'));
  const input = mk('input'); input.type = 'text'; input.placeholder = 'Chrome Web Store address or extension id'; input.setAttribute('aria-label', 'Extension address or id');
  const out = mk('div', 'msg'); out.hidden = true;
  const say = (t, cls) => { out.hidden = !t; out.className = 'msg ' + (cls || ''); out.textContent = t; };
  const add = btn('Add from Web Store', async e => { if (!input.value.trim()) return; e.target.disabled = true; say('Downloading…'); const r = await window.xp.installExtension(input.value); e.target.disabled = false; if (r.error) say(r.error, 'err'); else { say('Added.', 'ok'); input.value = ''; setTimeout(extensions, 600); } }, 'primary');
  const r1 = row(g, 'From the Chrome Web Store', 'Paste the extension’s page address or its 32-letter id', input, add);
  row(g, 'From a folder', 'An unpacked extension (a folder with manifest.json)', btn('Choose Folder…', async () => { const r = await window.xp.installFolder(); if (r.error) say(r.error, 'err'); else if (r.ok) { say('Added.', 'ok'); setTimeout(extensions, 600); } }));
  g.append(out);
  g = group('Installed in Chrome');
  const ch = await window.xp.chromeExtensions();
  if (!ch.length) g.append(mk('div', 'msg', 'No Chrome extensions found on this computer.'));
  for (const e of ch) row(g, e.name, `Version ${e.version} \u00b7 from Chrome profile ${e.profile}`, e.installed ? mk('span', 'sub', 'Added') : btn('Add to xerm', async b => { b.target.disabled = true; const r = await window.xp.addChromeExtension(e.id); if (r.error) { say(r.error, 'err'); b.target.disabled = false; } else extensions(); }));
  g = group('Installed');
  if (!c.extensions.length) g.append(mk('div', 'msg', 'No extensions yet.'));
  for (const e of c.extensions) row(g, e.name, `Version ${e.version} · Manifest V${e.mv} · ${e.id}`, btn('Remove', async () => { await window.xp.removeExtension(e.id); extensions(); }, 'danger'));
  app.append(mk('p', 'note', 'Extensions that need a toolbar popup, or that use Chrome features Electron does not provide, will load but may not work. Manifest V2 extensions run; Chrome has retired them but Chromium here still allows them.'));
}
const routes = { settings, history, downloads, extensions };
async function route() { const n = location.hash.slice(1) || 'settings'; (Object.hasOwn(routes, n) ? routes[n] : settings)(); }
window.addEventListener('hashchange', route);
(async () => { theme(await window.xp.theme()); route(); })();

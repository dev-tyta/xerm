const $ = s => document.querySelector(s);
const addr = $('#addr'), pop = $('#pop'), scrim = $('#scrim'), askBox = $('#ask');
let S = { tabs: [], active: null, profiles: [], profile: null, agent: {}, ask: null };
let openMenu = null, lastFocus = null;

const initial = n => (n || '?').trim().charAt(0).toUpperCase();
const hue = s => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) % 360; return `hsl(${h} 45% 38%)`; };
function avatar(el, p) {
  el.textContent = ''; el.style.backgroundImage = '';
  if (p.avatar) el.style.backgroundImage = `url("${p.avatar}")`;
  else { el.textContent = initial(p.name); el.style.background = p.id === 'private' ? 'var(--private)' : hue(p.id); }
}
function applyTheme(t) {
  if (!t) return;
  const m = { bg: 'bg', panel: 'panel', raised: 'raised', line: 'line', text: 'text', dim: 'dim', faint: 'faint', accent: 'accent', on_accent: 'on-accent', danger: 'danger', ok: 'ok', warn: 'warn', private: 'private' };
  for (const k in m) if (t[k]) document.documentElement.style.setProperty('--' + m[k], t[k]);
  document.documentElement.style.colorScheme = t.scheme || '';
}
const mk = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

const SVG_SPK = '<svg viewBox="0 0 16 16"><path d="M2.5 6v4h2.5L8.5 13V3L5 6zM11 5.5a3.5 3.5 0 0 1 0 5"/></svg>', SVG_MUTE = '<svg viewBox="0 0 16 16"><path d="M2.5 6v4h2.5L8.5 13V3L5 6zM11 6l3 4M14 6l-3 4"/></svg>';
let dragId = null;
function renderTabs() {
  const box = $('#tabs'); box.textContent = ''; let last = '\u0000';
  for (const t of S.tabs) {
    const g = t.group && S.groups && S.groups[t.group];
    if (t.group !== last) { last = t.group; if (g) { const c = mk('button', 'gchip', t.group); c.style.background = g.color; c.setAttribute('aria-label', `Group ${t.group}, ${g.collapsed ? 'collapsed' : 'expanded'}`); c.onclick = () => window.xb.groupToggle(t.group); c.oncontextmenu = e => { e.preventDefault(); window.xb.groupMenu(t.group); }; box.appendChild(c); } }
    if (g && g.collapsed && t.id !== S.active) continue;
    const d = mk('div', 'tab' + (t.pinned ? ' pinned' : '')); d.setAttribute('role', 'tab'); d.setAttribute('aria-selected', String(t.id === S.active)); d.tabIndex = t.id === S.active ? 0 : -1; d.draggable = true; d.dataset.id = t.id;
    d.setAttribute('aria-label', (t.pinned ? 'Pinned, ' : '') + (t.title || t.url || 'New Tab')); d.title = t.title || t.url || 'New Tab';
    if (g) { const b = mk('span', 'bar-g'); b.style.background = g.color; d.appendChild(b); }
    if (t.loading) d.appendChild(mk('span', 'spin')); else if (t.favicon) { const i = mk('img'); i.src = t.favicon; i.alt = ''; d.appendChild(i); } else d.appendChild(mk('span', 'av', '')).style.cssText = 'width:16px;height:16px;border-radius:4px;background:var(--line)';
    d.appendChild(mk('span', 't', t.title || t.url || 'New Tab'));
    if (t.audible || t.muted) { const a = mk('button', 'au'); a.innerHTML = t.muted ? SVG_MUTE : SVG_SPK; a.setAttribute('aria-label', t.muted ? 'Unmute tab' : 'Mute tab'); a.onclick = e => { e.stopPropagation(); window.xb.muteTab(t.id); }; d.appendChild(a); }
    const x = mk('button', 'x', '\u00d7'); x.setAttribute('aria-label', 'Close tab'); x.title = 'Close tab (Ctrl+W)'; x.onclick = e => { e.stopPropagation(); window.xb.closeTab(t.id); }; d.appendChild(x);
    d.onclick = () => window.xb.switchTab(t.id); d.oncontextmenu = e => { e.preventDefault(); window.xb.tabMenu(t.id); };
    d.onauxclick = e => { if (e.button === 1) window.xb.closeTab(t.id); };
    d.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { window.xb.switchTab(t.id); e.preventDefault(); } if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { const i = S.tabs.indexOf(t) + (e.key === 'ArrowRight' ? 1 : -1); if (S.tabs[i]) window.xb.switchTab(S.tabs[i].id); } if (e.key === 'Delete') window.xb.closeTab(t.id); };
    d.ondragstart = e => { dragId = t.id; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(t.id)); d.classList.add('dragging'); };
    d.ondragend = () => { dragId = null; document.querySelectorAll('.drop-before,.drop-after,.dragging').forEach(n => n.classList.remove('drop-before', 'drop-after', 'dragging')); };
    d.ondragover = e => { if (dragId == null || dragId === t.id) return; e.preventDefault(); const r = d.getBoundingClientRect(), left = e.clientX < r.left + r.width / 2; d.classList.toggle('drop-before', left); d.classList.toggle('drop-after', !left); };
    d.ondragleave = () => d.classList.remove('drop-before', 'drop-after');
    d.ondrop = e => { e.preventDefault(); if (dragId == null) return; const r = d.getBoundingClientRect(), left = e.clientX < r.left + r.width / 2, i = S.tabs.indexOf(t); const before = left ? t.id : (S.tabs[i + 1] ? S.tabs[i + 1].id : null); window.xb.moveTab(dragId, before); };
    box.appendChild(d);
  }
  const p = mk('button', '', '+'); p.id = 'newtab'; p.setAttribute('aria-label', 'New tab'); p.title = 'New tab (Ctrl+T)'; p.onclick = () => window.xb.newTab(false); box.appendChild(p);
  const on = box.querySelector('[aria-selected=true]'); if (on) on.scrollIntoView({ inline: 'nearest', block: 'nearest' });
}
function render() {
  applyTheme(S.theme);
  document.body.classList.toggle('private', !!S.private);
  renderTabs();
  const a = S.tabs.find(x => x.id === S.active);
  if (document.activeElement !== addr) addr.value = a && a.url && !/^(about|data):/.test(a.url) ? a.url : '';
  $('#back').disabled = !(a && a.canBack); $('#fwd').disabled = !(a && a.canFwd);
  $('#rel').setAttribute('aria-label', a && a.loading ? 'Stop' : 'Reload');
  $('#prog').classList.toggle('on', !!(a && a.loading));
  const store = a && /^https:\/\/(chromewebstore\.google\.com\/detail\/|chrome\.google\.com\/webstore\/detail\/)[^?#]*[a-p]{32}/.test(a.url || '');
  $('#addext').hidden = !store; $('#addext').onclick = () => window.xb.installFromPage(a.url);
  const ex = $('#exts'); ex.textContent = ''; for (const e of S.extensions || []) { const b = mk('button', 'ib'); b.title = e.name; b.setAttribute('aria-label', e.name + (e.popup ? '' : ' options')); if (e.icon) { const i = mk('img'); i.src = e.icon; i.alt = ''; i.style.cssText = 'width:18px;height:18px'; b.appendChild(i); } else b.textContent = e.name[0]; b.onclick = () => window.xb.extOpen(e.id, e.popup ? 'popup' : 'options'); ex.appendChild(b); }
  const dl = $('#dl'); dl.hidden = !(S.downloads && S.downloads.length); dl.classList.toggle('active', !!(S.downloads || []).some(d => d.state === 'running'));
  const st = $('#star'); st.setAttribute('aria-pressed', String(!!S.marked)); st.setAttribute('aria-label', S.marked ? 'Remove bookmark' : 'Bookmark this page'); st.disabled = !!S.private || !a || !/^https?:/.test(a.url || '');
  document.body.classList.toggle('finding', !!S.find); $('#findbar').hidden = !S.find;
  const cp = S.private ? { id: 'private', name: 'Private' } : S.profiles.find(p => p.id === S.profile) || { id: S.profile, name: S.profile };
  avatar($('#prof-av'), cp); $('#prof-n').textContent = cp.name;
  $('#prof').setAttribute('aria-label', 'Profile: ' + cp.name);
  const ag = $('#agent'); const on = !!(S.agent && (S.agent.busy || S.agent.paused));
  ag.hidden = !on; ag.classList.toggle('busy', !!S.agent.busy); ag.classList.toggle('paused', !!S.agent.paused);
  if (on) { $('#agent-t').textContent = S.agent.paused ? `${S.agent.name} paused` : `${S.agent.name} is browsing`; $('#agent-b').textContent = S.agent.paused ? 'Resume' : 'Pause'; }
  if (S.ask && askBox.hidden) { lastFocus = document.activeElement; $('#ask-t').textContent = `Let ${S.ask.agent} use this browser?`; askBox.hidden = false; scrim.hidden = false; window.xb.overlay(true); $('#ask-once').focus(); }
  if (!S.ask && !askBox.hidden) { askBox.hidden = true; if (!openMenu) { scrim.hidden = true; window.xb.overlay(false); } }
}
function menuItem(label, opts = {}) {
  const b = mk('button', 'mi'); b.setAttribute('role', 'menuitem');
  if (opts.check !== undefined) b.appendChild(mk('span', 'ck', opts.check ? '✓' : ''));
  if (opts.avatar) { const av = mk('span', 'av'); avatar(av, opts.avatar); b.appendChild(av); }
  const t = mk('span', '', label); if (opts.sub) t.appendChild(mk('span', 'sub', opts.sub)); b.appendChild(t);
  if (opts.key) b.appendChild(mk('span', 'k', opts.key));
  if (opts.disabled) b.disabled = true; else b.onclick = () => { closeMenu(); opts.run(); };
  return b;
}
function showMenu(kind) {
  closeMenu(true); lastFocus = document.activeElement; pop.textContent = ''; pop.classList.remove('wide'); openMenu = kind;
  pop.classList.toggle('left', kind === 'prof');
  if (kind === 'prof') {
    pop.appendChild(mk('div', 'h', 'Profiles'));
    for (const p of S.profiles) pop.appendChild(menuItem(p.name, { avatar: p, sub: p.email, check: !S.private && p.id === S.profile, run: () => window.xb.switchProfile(p.id) }));
    pop.appendChild(mk('hr')); pop.appendChild(menuItem('Private', { avatar: { id: 'private', name: 'Private' }, sub: 'Nothing is kept when xerm closes', check: !!S.private, run: () => window.xb.newTab(true) }));
  } else if (kind === 'steps') {
    pop.classList.add('wide'); pop.appendChild(mk('div', 'h', 'What agents did in this browser'));
    const steps = (S.steps || []).slice().reverse();
    if (!steps.length) pop.appendChild(mk('div', 'empty', 'No agent has used the browser yet. When one does, each step shows here.'));
    const ago = t => { const s = Math.max(0, Math.round((Date.now() - t) / 1000)); return s < 60 ? s + ' s ago' : Math.round(s / 60) + ' min ago'; };
    for (const s of steps) {
      const it = menuItem(s.summary || s.action, { sub: `${s.agent} \u00b7 ${ago(s.t)}${s.state === 'error' ? ' \u00b7 failed: ' + (s.error || '') : ''}`, check: s.state === 'ok' ? true : s.state === 'error' ? false : undefined, disabled: true });
      if (s.state === 'error') it.classList.add('danger'); pop.appendChild(it);
    }
    pop.hidden = false; scrim.hidden = false; window.xb.overlay(true); return;
  } else if (kind === 'marks') {
    pop.classList.add('wide');
    const f = mk('input', 'filter'); f.type = 'search'; f.placeholder = 'Search bookmarks'; f.setAttribute('aria-label', 'Search bookmarks'); pop.appendChild(f);
    const box = mk('div', 'list'); pop.appendChild(box);
    const fill = async () => {
      const rows = await window.xb.bookmarks(f.value); box.textContent = '';
      if (!rows.length) box.appendChild(mk('div', 'empty', f.value ? 'No bookmarks match.' : (S.private ? 'Private tabs keep no bookmarks.' : 'No bookmarks yet. Press Ctrl+D on a page to add one.')));
      for (const r of rows) box.appendChild(menuItem(r.title, { sub: r.url, run: () => window.xb.go(r.url) }));
    };
    f.oninput = fill; fill(); pop.hidden = false; scrim.hidden = false; window.xb.overlay(true); f.focus(); return;
  } else {
    const grp = (...items) => { items.forEach(i => pop.appendChild(i)); pop.appendChild(mk('hr')); };
    grp(menuItem('New Tab', { key: 'Ctrl+T', run: () => window.xb.newTab(false) }), menuItem('New Private Tab', { key: 'Ctrl+Shift+N', run: () => window.xb.newTab(true) }), menuItem('Reopen Closed Tab', { key: 'Ctrl+Shift+T', run: () => window.xb.reopen() }));
    const a = S.tabs.find(x => x.id === S.active), web = a && /^https?:/.test(a.url || '');
    grp(menuItem(S.marked ? 'Remove Bookmark' : 'Bookmark This Page', { key: 'Ctrl+D', disabled: !web || !!S.private, run: () => window.xb.bookmark() }),
      menuItem('Agent Steps\u2026', { sub: 'What agents did in this browser', disabled: !(S.steps && S.steps.length), run: () => setTimeout(() => showMenu('steps'), 0) }),
      menuItem('Bookmarks\u2026', { run: () => setTimeout(() => showMenu('marks'), 0) }),
      menuItem('History', { key: 'Ctrl+H', run: () => window.xb.openPage('history') }), menuItem('Downloads', { run: () => window.xb.openPage('downloads') }), menuItem('Extensions', { run: () => window.xb.openPage('extensions') }));
    grp(menuItem('Find in Page\u2026', { key: 'Ctrl+F', disabled: !web, run: () => { window.xb.findOpen(true); } }), menuItem('Print\u2026', { key: 'Ctrl+P', disabled: !web, run: () => window.xb.print() }),
      menuItem('Copy Page Address', { disabled: !web, run: () => window.xb.copyUrl() }));
    grp(menuItem('Zoom In', { key: 'Ctrl++', run: () => window.xb.zoom(0.5) }), menuItem('Zoom Out', { key: 'Ctrl+\u2212', run: () => window.xb.zoom(-0.5) }), menuItem('Actual Size', { key: 'Ctrl+0', run: () => window.xb.zoom(0) }));
    const cp = S.profiles.find(p => p.id === S.profile);
    grp(menuItem('Import Logins from Chrome\u2026', { sub: cp && cp.chrome ? 'For ' + cp.name + '; your desktop may ask to unlock the keyring' : 'This profile has no Chrome profile', disabled: !(cp && cp.chrome) || !!S.private, run: () => window.xb.importLogins(S.profile) }),
      menuItem(S.vpn && S.vpn.uses ? 'VPN: On for This Profile' : 'Use VPN in This Profile', { sub: S.vpn && S.vpn.state === 'on' ? 'Connected \u00b7 ' + (S.vpn.name || '') : 'Start the VPN from the xerm window; this profile is blocked until it connects', disabled: !!S.private, check: !!(S.vpn && S.vpn.uses), run: () => window.xb.vpnToggle() }));
    pop.appendChild(menuItem('Settings', { key: 'Ctrl+,', run: () => window.xb.openPage('settings') }));
    pop.appendChild(menuItem('Developer Tools', { key: 'Ctrl+Shift+I', disabled: !web, run: () => window.xb.devtools() }));
  }
  pop.hidden = false; scrim.hidden = false; window.xb.overlay(true);
  $(kind === 'prof' ? '#prof' : '#menu').setAttribute('aria-expanded', 'true');
  pop.querySelector('.mi:not(:disabled)').focus();
}
function closeMenu(keep) {
  if (!openMenu) return;
  $('#prof').setAttribute('aria-expanded', 'false'); $('#menu').setAttribute('aria-expanded', 'false');
  pop.hidden = true; openMenu = null;
  if (!keep) { scrim.hidden = true; window.xb.overlay(false); }
}
window.xb.onState(s => { S = s; render(); });
window.xb.onFocusAddress(() => { addr.focus(); addr.select(); });
addr.addEventListener('keydown', e => { if (e.key === 'Enter') { window.xb.go(addr.value); addr.blur(); } if (e.key === 'Escape') { addr.blur(); render(); } });
addr.addEventListener('focus', () => addr.select());
$('#back').onclick = () => window.xb.nav('back'); $('#fwd').onclick = () => window.xb.nav('forward');
$('#rel').onclick = () => window.xb.nav($('#rel').getAttribute('aria-label') === 'Stop' ? 'stop' : 'reload');
$('#prof').onclick = () => (openMenu === 'prof' ? closeMenu() : showMenu('prof'));
$('#menu').onclick = () => (openMenu === 'menu' ? closeMenu() : showMenu('menu'));
const find = $('#find');
window.xb.onFocusFind(() => { find.focus(); find.select(); });
find.oninput = () => window.xb.find(find.value, true);
find.onkeydown = e => { if (e.key === 'Enter') { window.xb.find(find.value, !e.shiftKey); e.preventDefault(); } if (e.key === 'Escape') window.xb.findOpen(false); };
$('#fnext').onclick = () => window.xb.find(find.value, true); $('#fprev').onclick = () => window.xb.find(find.value, false); $('#fdone').onclick = () => window.xb.findOpen(false);
$('#star').onclick = () => window.xb.bookmark();
$('#dl').onclick = () => { if (openMenu === 'dl') return closeMenu(); closeMenu(true); openMenu = 'dl'; pop.textContent = ''; pop.classList.remove('wide'); pop.classList.remove('left');
  pop.appendChild(mk('div', 'h', 'Downloads'));
  for (const d of S.downloads.slice(0, 6)) { const r = mk('div', 'dli'); r.appendChild(mk('div', 't', d.name)); r.appendChild(mk('div', 'sub', d.state === 'running' ? 'Downloading\u2026' : d.state === 'completed' ? 'Done' : d.state)); if (d.state === 'running' && d.total) { const b = mk('div', 'b'), i = mk('i'); i.style.width = Math.round(100 * d.received / d.total) + '%'; b.appendChild(i); r.appendChild(b); } if (d.state === 'completed') { r.style.cursor = 'default'; r.onclick = () => { closeMenu(); window.xb.showDownload(d.id); }; } pop.appendChild(r); }
  pop.appendChild(mk('hr')); pop.appendChild(menuItem('Show All Downloads', { run: () => window.xb.openPage('downloads') }));
  pop.hidden = false; scrim.hidden = false; window.xb.overlay(true); };
// address suggestions
const sug = $('#sug'); let sugItems = [], sugAt = -1, sugOpen = false, sugSeq = 0;
function sugClose() { if (!sugOpen) return; sugOpen = false; sug.hidden = true; if (!openMenu && !S.ask) { scrim.hidden = true; window.xb.overlay(false); } }
function sugRender() { sug.textContent = ''; sugItems.forEach((s, i) => { const b = mk('button', 'sg'); b.setAttribute('role', 'option'); b.setAttribute('aria-selected', String(i === sugAt)); b.appendChild(mk('span', 't', s.title)); b.appendChild(mk('span', 'u', s.kind === 'bookmark' ? '\u2605 ' + s.url : s.url)); b.onmousedown = e => { e.preventDefault(); window.xb.go(s.url); addr.blur(); sugClose(); }; sug.appendChild(b); }); }
addr.addEventListener('input', async () => { const q = addr.value.trim(), n = ++sugSeq; if (!q || /^https?:\/\/\S*$/.test(q) && q.length > 60) return sugClose(); const r = await window.xb.suggest(q); if (n !== sugSeq || document.activeElement !== addr) return; sugItems = r; sugAt = -1; if (!r.length) return sugClose(); sugRender(); if (!sugOpen) { sugOpen = true; sug.hidden = false; scrim.hidden = false; scrim.style.background = 'transparent'; window.xb.overlay(true); addr.focus(); } });
addr.addEventListener('keydown', e => { if (!sugOpen) return; if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { sugAt = (sugAt + (e.key === 'ArrowDown' ? 1 : -1) + sugItems.length + 1) % (sugItems.length + 1); if (sugAt === sugItems.length) sugAt = -1; sugRender(); e.preventDefault(); e.stopImmediatePropagation(); } else if (e.key === 'Enter' && sugAt >= 0) { window.xb.go(sugItems[sugAt].url); addr.blur(); sugClose(); e.preventDefault(); e.stopImmediatePropagation(); } else if (e.key === 'Escape') { sugClose(); } }, true);
addr.addEventListener('blur', () => setTimeout(sugClose, 120));
scrim.onclick = () => { if (!S.ask) { sugClose(); closeMenu(); } scrim.style.background = ''; };
$('#agent-b').onclick = () => window.xb.pause(!S.agent.paused);
$('#agent-t').onclick = () => (openMenu === 'steps' ? closeMenu() : showMenu('steps'));
for (const [id, a] of [['#ask-once', 'once'], ['#ask-always', 'always'], ['#ask-no', 'never']]) $(id).onclick = () => window.xb.answer(a);
window.addEventListener('keydown', e => {
  if (e.key === 'Escape') { if (S.ask) window.xb.answer('no'); else if (openMenu) closeMenu(); }
  if (e.ctrlKey && e.key === 'l') { addr.focus(); e.preventDefault(); }
  if (e.ctrlKey && e.key === 'f') { window.xb.findOpen(true); setTimeout(() => { find.focus(); find.select(); }, 50); e.preventDefault(); }
  if (e.ctrlKey && e.key === 'd') { window.xb.bookmark(); e.preventDefault(); }
  if (e.ctrlKey && e.key === 'h') { window.xb.openPage('history'); e.preventDefault(); }
  if (e.ctrlKey && e.key === ',') { window.xb.openPage('settings'); e.preventDefault(); }
  if (e.ctrlKey && e.key === 't' && !e.shiftKey) { window.xb.newTab(false); e.preventDefault(); }
  if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === 'n') { window.xb.newTab(true); e.preventDefault(); }
  if (e.altKey && e.key === 'ArrowLeft') window.xb.nav('back'); if (e.altKey && e.key === 'ArrowRight') window.xb.nav('forward');
  if (openMenu && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
    const items = [...pop.querySelectorAll('.mi:not(:disabled)')], i = items.indexOf(document.activeElement);
    items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length].focus(); e.preventDefault();
  }
  if (S.ask && e.key === 'Tab') { const b = [...askBox.querySelectorAll('button')], i = b.indexOf(document.activeElement); b[(i + (e.shiftKey ? -1 : 1) + b.length) % b.length].focus(); e.preventDefault(); }
});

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

function renderTabs() {
  const box = $('#tabs'); box.textContent = '';
  for (const t of S.tabs) {
    const d = mk('div', 'tab'); d.setAttribute('role', 'tab'); d.setAttribute('aria-selected', String(t.id === S.active)); d.tabIndex = t.id === S.active ? 0 : -1;
    if (t.favicon) { const i = mk('img'); i.src = t.favicon; i.alt = ''; d.appendChild(i); }
    d.appendChild(mk('span', 't', (t.loading ? 'Loading… ' : '') + (t.title || t.url || 'New Tab')));
    const x = mk('button', 'x', '×'); x.setAttribute('aria-label', 'Close tab'); x.title = 'Close tab (Ctrl+W)';
    x.onclick = e => { e.stopPropagation(); window.xb.closeTab(t.id); }; d.appendChild(x);
    d.onclick = () => window.xb.switchTab(t.id); d.oncontextmenu = e => { e.preventDefault(); window.xb.tabMenu(t.id); };
    d.onauxclick = e => { if (e.button === 1) window.xb.closeTab(t.id); };
    d.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { window.xb.switchTab(t.id); e.preventDefault(); } if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { const i = S.tabs.indexOf(t) + (e.key === 'ArrowRight' ? 1 : -1); if (S.tabs[i]) window.xb.switchTab(S.tabs[i].id); } };
    box.appendChild(d);
  }
  const p = mk('button', '', '+'); p.id = 'newtab'; p.setAttribute('aria-label', 'New tab'); p.title = 'New tab (Ctrl+T)'; p.onclick = () => window.xb.newTab(false); box.appendChild(p);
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
    grp(menuItem('New Tab', { key: 'Ctrl+T', run: () => window.xb.newTab(false) }), menuItem('New Private Tab', { key: 'Ctrl+Shift+N', run: () => window.xb.newTab(true) }));
    const a = S.tabs.find(x => x.id === S.active), web = a && /^https?:/.test(a.url || '');
    grp(menuItem(S.marked ? 'Remove Bookmark' : 'Bookmark This Page', { key: 'Ctrl+D', disabled: !web || !!S.private, run: () => window.xb.bookmark() }),
      menuItem('Bookmarks\u2026', { run: () => setTimeout(() => showMenu('marks'), 0) }),
      menuItem('Downloads Folder', { run: () => window.xb.openDownloads() }));
    grp(menuItem('Find in Page\u2026', { key: 'Ctrl+F', disabled: !web, run: () => { window.xb.findOpen(true); } }), menuItem('Print\u2026', { key: 'Ctrl+P', disabled: !web, run: () => window.xb.print() }),
      menuItem('Copy Page Address', { disabled: !web, run: () => window.xb.copyUrl() }));
    grp(menuItem('Zoom In', { key: 'Ctrl++', run: () => window.xb.zoom(0.5) }), menuItem('Zoom Out', { key: 'Ctrl+\u2212', run: () => window.xb.zoom(-0.5) }), menuItem('Actual Size', { key: 'Ctrl+0', run: () => window.xb.zoom(0) }));
    const cp = S.profiles.find(p => p.id === S.profile);
    grp(menuItem('Import Logins from Chrome\u2026', { sub: cp && cp.chrome ? 'For ' + cp.name + '; your desktop may ask to unlock the keyring' : 'This profile has no Chrome profile', disabled: !(cp && cp.chrome) || !!S.private, run: () => window.xb.importLogins() }),
      menuItem('Clear Browsing Data\u2026', { run: () => window.xb.clearData() }), menuItem('Reset Agent Access\u2026', { sub: 'Agents ask again before using the browser', run: () => window.xb.resetAgents() }));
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
scrim.onclick = () => { if (!S.ask) closeMenu(); };
$('#agent-b').onclick = () => window.xb.pause(!S.agent.paused);
for (const [id, a] of [['#ask-once', 'once'], ['#ask-always', 'always'], ['#ask-no', 'never']]) $(id).onclick = () => window.xb.answer(a);
window.addEventListener('keydown', e => {
  if (e.key === 'Escape') { if (S.ask) window.xb.answer('no'); else if (openMenu) closeMenu(); }
  if (e.ctrlKey && e.key === 'l') { addr.focus(); e.preventDefault(); }
  if (e.ctrlKey && e.key === 'f') { window.xb.findOpen(true); setTimeout(() => { find.focus(); find.select(); }, 50); e.preventDefault(); }
  if (e.ctrlKey && e.key === 'd') { window.xb.bookmark(); e.preventDefault(); }
  if (e.ctrlKey && e.key === 't' && !e.shiftKey) { window.xb.newTab(false); e.preventDefault(); }
  if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === 'n') { window.xb.newTab(true); e.preventDefault(); }
  if (e.altKey && e.key === 'ArrowLeft') window.xb.nav('back'); if (e.altKey && e.key === 'ArrowRight') window.xb.nav('forward');
  if (openMenu && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
    const items = [...pop.querySelectorAll('.mi:not(:disabled)')], i = items.indexOf(document.activeElement);
    items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length].focus(); e.preventDefault();
  }
  if (S.ask && e.key === 'Tab') { const b = [...askBox.querySelectorAll('button')], i = b.indexOf(document.activeElement); b[(i + (e.shiftKey ? -1 : 1) + b.length) % b.length].focus(); e.preventDefault(); }
});

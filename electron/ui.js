const $ = s => document.querySelector(s);
const addr = $('#addr');
let state = { tabs: [], active: null };
function render() {
  const t = $('#tabs'); t.innerHTML = '';
  for (const tab of state.tabs) {
    const d = document.createElement('div'); d.className = 'tab' + (tab.id === state.active ? ' on' : '');
    if (tab.favicon) { const i = document.createElement('img'); i.src = tab.favicon; d.appendChild(i); }
    const s = document.createElement('span'); s.textContent = (tab.loading ? '… ' : '') + (tab.title || tab.url || 'New tab'); d.appendChild(s);
    const x = document.createElement('b'); x.textContent = '×'; x.onclick = e => { e.stopPropagation(); window.xb.closeTab(tab.id); }; d.appendChild(x);
    d.onclick = () => window.xb.switchTab(tab.id); d.onauxclick = e => { if (e.button === 1) window.xb.closeTab(tab.id); };
    t.appendChild(d);
  }
  const p = document.createElement('button'); p.id = 'plus'; p.textContent = '+'; p.onclick = () => window.xb.newTab(); t.appendChild(p);
  const a = state.tabs.find(x => x.id === state.active);
  if (document.activeElement !== addr) addr.value = a && a.url && !a.url.startsWith('about:') ? a.url : '';
  $('#back').disabled = !(a && a.canBack); $('#fwd').disabled = !(a && a.canFwd);
  $('#prog').style.width = a && a.loading ? '60%' : '0';
}
window.xb.onState(s => { state = s; render(); });
addr.addEventListener('keydown', e => { if (e.key === 'Enter') { window.xb.go(addr.value); addr.blur(); } if (e.key === 'Escape') addr.blur(); });
addr.addEventListener('focus', () => addr.select());
$('#back').onclick = () => window.xb.nav('back'); $('#fwd').onclick = () => window.xb.nav('forward'); $('#rel').onclick = () => window.xb.nav('reload');
window.addEventListener('keydown', e => { if (e.ctrlKey && e.key === 'l') { addr.focus(); e.preventDefault(); } });

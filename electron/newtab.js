// The page an empty tab shows: a search field, pinned sites and recent pages, in the window's palette.
// One data: URL, no scripts. A private tab explains what private means instead.
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const DEFAULT = { bg: '#f4f6f9', panel: '#ffffff', raised: '#eceff4', line: '#d6dce4', text: '#16202b', dim: '#566577', faint: '#5f6c7b', accent: '#1760d6' };
const hue = s => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) % 360; return h; };
const hostOf = u => { try { return new URL(u).hostname.replace(/^www\./, ''); } catch { return ''; } };
const greeting = (d = new Date()) => { const h = d.getHours(); return h < 5 ? 'Still up' : h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'; };

function html({ theme, pins = [], recent = [], profile = '', engine = 'DuckDuckGo', search = 'https://duckduckgo.com/?q=', priv = false, now = new Date() }) {
  const t = { ...DEFAULT, ...(theme || {}) };
  let action = 'https://duckduckgo.com/', param = 'q';
  try { const u = new URL(search); action = u.origin + u.pathname; param = [...u.searchParams.keys()][0] || 'q'; } catch { /* keep default */ }
  const tile = (name, extra = '') => `<span class="ic" aria-hidden="true" style="--h:${hue(name + extra)}">${esc(String(name).trim().charAt(0).toUpperCase() || '?')}</span>`;
  const safe = pins.filter(p => Array.isArray(p) && /^https?:\/\//.test(p[1]));
  const cards = safe.map(([name, url]) => `<a class="card" href="${esc(url)}">${tile(name, hostOf(url))}<span class="n">${esc(name)}</span></a>`).join('');
  const rows = recent.filter(r => /^https?:\/\//.test(r.url)).map(r => `<a class="row" href="${esc(r.url)}">${tile(r.title || hostOf(r.url), hostOf(r.url))}<span class="n">${esc(r.title || hostOf(r.url))}</span><span class="h">${esc(hostOf(r.url))}</span></a>`).join('');
  const body = priv
    ? `<section class="priv" aria-labelledby="pt"><h1 id="pt">Private browsing</h1><p>Pages you visit here are not saved: no history, no bookmarks, no cookies once xerm closes.</p><p>Your sites and your network still see what you do, unless the VPN is on for private tabs.</p></section>`
    : `${cards ? `<section aria-labelledby="ph"><h2 id="ph">Pinned</h2><nav class="grid" aria-label="Pinned sites">${cards}</nav></section>` : ''}${rows ? `<section aria-labelledby="rh"><h2 id="rh">Recent</h2><nav class="list" aria-label="Recent pages">${rows}</nav></section>` : ''}${!cards && !rows ? '<p class="empty">Pages you visit and the sites you pin will appear here.</p>' : ''}`;
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>New Tab</title><meta name="color-scheme" content="${t.scheme || 'light dark'}">
<style>:root{--bg:${t.bg};--panel:${t.panel};--raised:${t.raised};--line:${t.line};--text:${t.text};--dim:${t.dim};--faint:${t.faint};--accent:${t.accent}}
*{box-sizing:border-box}body{margin:0;min-height:100vh;background:var(--bg);color:var(--text);font:13px/1.4 Inter,Cantarell,system-ui,sans-serif;display:flex;flex-direction:column;align-items:center;padding:11vh 24px 48px}
.top{width:min(680px,100%);margin-bottom:18px}.top b{display:block;font-size:22px;font-weight:600;letter-spacing:-.01em}.top span{color:var(--faint)}
form{width:min(680px,100%);position:relative}input{width:100%;height:48px;border-radius:24px;border:1px solid var(--line);background:var(--panel);color:var(--text);padding:0 120px 0 22px;font:inherit;font-size:15px}
input::placeholder{color:var(--faint)}.eng{position:absolute;right:14px;top:14px;height:20px;padding:0 10px;border-radius:10px;background:var(--raised);color:var(--dim);font-size:12px;line-height:20px;pointer-events:none}
input:focus-visible,a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
section{width:min(680px,100%);margin-top:34px}h2{font-size:12px;font-weight:600;letter-spacing:.03em;text-transform:uppercase;color:var(--faint);margin:0 0 10px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
a.card,a.row{display:flex;align-items:center;gap:12px;color:var(--text);text-decoration:none;background:var(--panel);border:1px solid var(--line)}
a.card{height:52px;padding:0 12px;border-radius:12px}a.row{height:44px;padding:0 12px;border-radius:10px;margin-bottom:6px}a.card:hover,a.row:hover{background:var(--raised)}
.ic{width:28px;height:28px;border-radius:8px;display:grid;place-items:center;flex:none;font-weight:600;color:#fff;background:hsl(var(--h) 42% 36%)}
.n{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;min-width:0}.h{color:var(--faint);font-size:12px;flex:none;max-width:40%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.priv{margin-top:48px;padding:22px 24px;border-radius:14px;background:var(--panel);border:1px solid var(--line)}.priv h1{font-size:17px;margin:0 0 8px}.priv p{margin:0 0 8px;color:var(--dim)}
.empty{margin-top:34px;color:var(--faint)}@media (prefers-reduced-motion:reduce){*{transition:none!important}}</style></head><body>
<div class="top"><b>${priv ? 'Private' : esc(greeting(now))}</b>${profile && !priv ? `<span>${esc(profile)}</span>` : ''}</div>
<form action="${esc(action)}" method="get" role="search"><input name="${esc(param)}" type="search" autofocus autocomplete="off" aria-label="Search with ${esc(engine)}" placeholder="Search or enter an address"><span class="eng" aria-hidden="true">${esc(engine)}</span></form>
${body}</body></html>`;
}
const url = opts => 'data:text/html;charset=utf-8,' + encodeURIComponent(html(opts));
module.exports = { html, url, greeting };

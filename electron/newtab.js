// The page an empty tab shows: a search field and the pinned sites, in the window's palette. One data: URL, no files, no scripts.
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const DEFAULT = { bg: '#f4f6f9', panel: '#ffffff', raised: '#eceff4', line: '#d6dce4', text: '#16202b', dim: '#566577', faint: '#5f6c7b', accent: '#1760d6' };

function html({ theme, pins = [], profile = '', search = 'https://duckduckgo.com/?q=' }) {
  const t = { ...DEFAULT, ...(theme || {}) };
  const safe = pins.filter(p => Array.isArray(p) && /^https?:\/\//.test(p[1]));
  const cards = safe.map(([name, url]) => `<a class="card" href="${esc(url)}"><span class="ic" aria-hidden="true">${esc(String(name).charAt(0).toUpperCase())}</span><span>${esc(name)}</span></a>`).join('');
  let host = 'duckduckgo.com'; try { host = new URL(search).hostname.replace(/^www\./, ''); } catch { /* keep default */ }
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>New Tab</title><meta name="color-scheme" content="${t.scheme || 'light dark'}">
<style>:root{--bg:${t.bg};--panel:${t.panel};--raised:${t.raised};--line:${t.line};--text:${t.text};--dim:${t.dim};--faint:${t.faint};--accent:${t.accent}}
*{box-sizing:border-box}body{margin:0;min-height:100vh;background:var(--bg);color:var(--text);font:13px/1.4 Inter,Cantarell,system-ui,sans-serif;display:flex;flex-direction:column;align-items:center;padding:12vh 24px 40px}
form{width:min(640px,100%)}input{width:100%;height:44px;border-radius:22px;border:1px solid var(--line);background:var(--panel);color:var(--text);padding:0 20px;font:inherit;font-size:15px}
input::placeholder{color:var(--faint)}input:focus-visible,a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
h1{font-size:12px;font-weight:600;letter-spacing:.03em;text-transform:uppercase;color:var(--faint);margin:44px 0 12px;width:min(640px,100%)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:10px;width:min(640px,100%)}
.card{display:flex;align-items:center;gap:10px;height:48px;padding:0 12px;border-radius:12px;background:var(--panel);border:1px solid var(--line);color:var(--text);text-decoration:none}
.card:hover{background:var(--raised)}.ic{width:28px;height:28px;border-radius:8px;display:grid;place-items:center;background:var(--raised);color:var(--accent);font-weight:600}
.who{margin-top:14px;color:var(--faint)}</style></head><body>
<form action="${esc(search.split('?')[0])}" method="get" role="search"><input name="q" type="search" autofocus autocomplete="off" aria-label="Search ${esc(host)}" placeholder="Search ${esc(host)} or enter an address"></form>
${profile ? `<div class="who">${esc(profile)}</div>` : ''}${cards ? `<h1>Pinned</h1><nav class="grid" aria-label="Pinned sites">${cards}</nav>` : ''}</body></html>`;
}
const url = opts => 'data:text/html;charset=utf-8,' + encodeURIComponent(html(opts));
module.exports = { html, url };

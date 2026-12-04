// Bookmarks live in the profile's folder as [title, url, folder] rows: the same file the xerm window and the WebKit browser use.
const fs = require('fs');
const path = require('path');
const { root } = require('./profiles');

const file = pid => path.join(root(), pid, 'bookmarks.json');
const cached = new Map();
function list(pid) { // re-read only when the file changed (this runs on every state update)
  let m = 0; try { m = fs.statSync(file(pid)).mtimeMs; } catch { return []; }
  const c = cached.get(pid); if (c && c.m === m) return c.rows;
  let rows = []; try { const r = JSON.parse(fs.readFileSync(file(pid), 'utf8')); rows = Array.isArray(r) ? r.filter(b => Array.isArray(b) && /^https?:/.test(b[1])) : []; } catch { /* unreadable */ }
  cached.set(pid, { m, rows }); return rows;
}
function save(pid, rows) { fs.mkdirSync(path.dirname(file(pid)), { recursive: true, mode: 0o700 }); const t = file(pid) + '.tmp'; fs.writeFileSync(t, JSON.stringify(rows)); fs.renameSync(t, file(pid)); }
const has = (pid, url) => list(pid).some(b => b[1] === url);
/** Adds the page, or removes it when it is already there. Returns true when it is now bookmarked. */
function toggle(pid, title, url) {
  const rows = list(pid);
  if (rows.some(b => b[1] === url)) { save(pid, rows.filter(b => b[1] !== url)); return false; }
  if (!/^https?:/.test(url)) return false;
  save(pid, [[title || url, url, ''], ...rows]); return true;
}
function search(pid, text, limit = 200) {
  const q = String(text || '').toLowerCase().trim();
  return list(pid).filter(b => !q || String(b[0]).toLowerCase().includes(q) || String(b[1]).toLowerCase().includes(q)).slice(0, limit).map(b => ({ title: String(b[0]), url: b[1], folder: b[2] || '' }));
}
module.exports = { list, toggle, has, search };

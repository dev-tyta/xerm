// Browsing history in the profile's history.db: the table the xerm window and the WebKit browser use (url, title, visits, last).
const { DatabaseSync } = require('node:sqlite');
const fs = require('fs');
const path = require('path');
const { root, PRIVATE } = require('./profiles');

const dbs = new Map();
function db(pid) {
  if (dbs.has(pid)) return dbs.get(pid);
  fs.mkdirSync(path.join(root(), pid), { recursive: true, mode: 0o700 });
  const d = new DatabaseSync(path.join(root(), pid, 'history.db'));
  d.exec('create table if not exists h (url text primary key, title text, visits int, last int); create index if not exists h_last on h(last desc)');
  dbs.set(pid, d); return d;
}
const web = u => /^https?:\/\//.test(u || '');
function visit(pid, url, title) {
  if (pid === PRIVATE || !web(url)) return;
  db(pid).prepare("insert into h values (?,?,1,?) on conflict(url) do update set visits=visits+1, last=excluded.last, title=case when excluded.title != '' then excluded.title else title end").run(url, title || '', Math.floor(Date.now() / 1000));
}
function setTitle(pid, url, title) { if (pid !== PRIVATE && web(url) && title) db(pid).prepare('update h set title=? where url=?').run(title, url); }
const words = text => String(text || '').toLowerCase().split(/\s+/).filter(Boolean).slice(0, 4);
function where(ws) { return { sql: ws.map(() => '(lower(url) like ? or lower(title) like ?)').join(' and ') || '1', args: ws.flatMap(w => [`%${w}%`, `%${w}%`]) }; }
function recent(pid, text = '', limit = 200) {
  if (pid === PRIVATE) return [];
  const { sql, args } = where(words(text));
  return db(pid).prepare(`select title, url, last, visits from h where ${sql} order by last desc limit ?`).all(...args, limit).map(r => ({ title: r.title || r.url, url: r.url, last: r.last, visits: r.visits }));
}
function suggest(pid, text, limit = 6) {
  const ws = words(text); if (!ws.length || pid === PRIVATE) return [];
  const { sql, args } = where(ws);
  return db(pid).prepare(`select title, url from h where ${sql} order by visits desc, last desc limit ?`).all(...args, limit).map(r => ({ title: r.title || r.url, url: r.url }));
}
function remove(pid, url) { db(pid).prepare('delete from h where url=?').run(url); }
/** since: unix seconds; everything newer is removed. 0 clears all. */
function clear(pid, since = 0) { db(pid).prepare('delete from h where last >= ?').run(since); }
function close() { for (const d of dbs.values()) { try { d.close(); } catch { /* already closed */ } } dbs.clear(); }
module.exports = { visit, setTitle, recent, suggest, remove, clear, close };

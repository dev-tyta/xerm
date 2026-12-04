// xerm's browser profiles (the same list the window and the WebKit browser use) and how each maps to an Electron session.
const fs = require('fs');
const os = require('os');
const path = require('path');

const PRIVATE = 'private';
const root = () => path.join(process.env.XERM_DATA || path.join(os.homedir(), '.local', 'share', 'xerm'), 'browser');

let listCache = null, listStamp = '';
function list() { // re-read only when profiles.json changed (this runs on every state update)
  let stamp = 'none'; try { stamp = String(fs.statSync(path.join(root(), 'profiles.json')).mtimeMs); } catch { /* not there yet */ }
  if (!listCache || stamp !== listStamp) { listCache = read(); listStamp = stamp; }
  return listCache;
}
function read() {
  try {
    const m = JSON.parse(fs.readFileSync(path.join(root(), 'profiles.json'), 'utf8'));
    if (Array.isArray(m) && m.length) return m.filter(p => p && p.id).map(p => ({ id: String(p.id), name: String(p.name || p.id), email: String(p.email || ''), chrome: p.chrome || '' }));
  } catch { /* none yet */ }
  return [{ id: 'default', name: 'Default', email: '', chrome: '' }];
}
// A private tab uses a session with no "persist:" prefix: it lives in memory and is gone when xerm closes.
const partition = id => (id === PRIVATE ? 'xerm-private' : 'persist:xerm-' + id);
const avatars = new Map();
function avatar(id) { if (!avatars.has(id)) { const f = path.join(root(), id, 'avatar.png'); avatars.set(id, fs.existsSync(f) ? 'file://' + f : ''); } return avatars.get(id); }
const stagedFile = id => path.join(root(), id, 'staged-cookies.json');

/** Chrome logins waiting for this profile (written by the xerm import), as Electron cookie details. Wipes the file after reading: they are secrets. */
function takeStaged(id) {
  const f = stagedFile(id);
  let raw;
  try { raw = JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return []; }
  try { fs.writeFileSync(f, Buffer.alloc(fs.statSync(f).size)); fs.unlinkSync(f); } catch { /* best effort */ }
  return raw.filter(c => c && c.name && c.host).map(c => {
    const host = String(c.host), dom = host.replace(/^\./, '');
    const d = { url: `http${c.secure ? 's' : ''}://${dom}${c.path || '/'}`, name: c.name, value: c.value, path: c.path || '/', secure: !!c.secure, httpOnly: !!c.httponly };
    if (host.startsWith('.')) d.domain = host;
    if (c.expires) d.expirationDate = Number(c.expires);
    return d;
  });
}
module.exports = { list, partition, avatar, takeStaged, stagedFile, PRIVATE, root };

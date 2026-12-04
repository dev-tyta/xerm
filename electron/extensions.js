// Chrome extensions: installed from the Chrome Web Store by id (or address) or from an unpacked folder, kept in the browser's
// folder and loaded into every profile. Electron runs content scripts and background workers; it has no toolbar popups.
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');
const { root } = require('./profiles');

const dir = () => path.join(root(), 'extensions');
const idOf = s => { const m = String(s || '').match(/[a-p]{32}/); return m ? m[0] : null; };
const crxUrl = (id, chromeVersion) => `https://clients2.google.com/service/update2/crx?response=redirect&prodversion=${encodeURIComponent(chromeVersion)}&acceptformat=crx2,crx3&x=${encodeURIComponent(`id=${id}&uc`)}`;

/** Where the zip starts inside a CRX file (CRX2 and CRX3 headers). */
function zipStart(buf) {
  if (buf.length < 16 || buf.toString('latin1', 0, 4) !== 'Cr24') throw new Error('not a Chrome extension package');
  const v = buf.readUInt32LE(4);
  if (v === 3) return 12 + buf.readUInt32LE(8);
  if (v === 2) return 16 + buf.readUInt32LE(8) + buf.readUInt32LE(12);
  throw new Error('unsupported package version ' + v);
}
function unzip(zip, to) {
  return new Promise((resolve, reject) => {
    const py = spawn('python3', ['-I', '-c', 'import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])', zip, to], { stdio: 'ignore' });
    py.on('error', reject); py.on('exit', c => (c === 0 ? resolve() : reject(new Error('could not unpack the extension'))));
  });
}
function manifestOf(d) { try { return JSON.parse(fs.readFileSync(path.join(d, 'manifest.json'), 'utf8')); } catch { return null; } }
function list() {
  try { return fs.readdirSync(dir()).map(id => ({ id, path: path.join(dir(), id), manifest: manifestOf(path.join(dir(), id)) })).filter(e => e.manifest).map(e => ({ id: e.id, path: e.path, name: String(e.manifest.name || e.id).startsWith('__MSG_') ? e.id : e.manifest.name, version: e.manifest.version || '', mv: e.manifest.manifest_version })); } catch { return []; }
}
/** Downloads and unpacks a Web Store extension. `fetchBuf(url)` returns a Buffer (Electron's net.fetch in the app). Returns the folder. */
async function installFromStore(input, fetchBuf, chromeVersion) {
  const id = idOf(input); if (!id) throw new Error('that is not a Chrome Web Store address or extension id');
  const buf = await fetchBuf(crxUrl(id, chromeVersion));
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'xext-')), zip = path.join(tmp, 'e.zip');
  fs.writeFileSync(zip, buf.subarray(zipStart(buf)));
  const to = path.join(dir(), id); fs.rmSync(to, { recursive: true, force: true }); fs.mkdirSync(to, { recursive: true });
  await unzip(zip, to); fs.rmSync(tmp, { recursive: true, force: true });
  if (!manifestOf(to)) { fs.rmSync(to, { recursive: true, force: true }); throw new Error('the package had no manifest'); }
  return to;
}
function installFromFolder(src) {
  const m = manifestOf(src); if (!m) throw new Error('that folder has no manifest.json');
  const id = path.basename(src).replace(/[^a-z0-9_-]/gi, '') || 'local';
  const to = path.join(dir(), id); fs.rmSync(to, { recursive: true, force: true }); fs.cpSync(src, to, { recursive: true });
  return to;
}
const remove = id => fs.rmSync(path.join(dir(), String(id).replace(/[^a-z0-9_-]/gi, '')), { recursive: true, force: true });
// ---- extensions already installed in Chrome (their folders are plain unpacked extensions) ----
const chromeDir = () => process.env.XERM_CHROME_DIR || path.join(os.homedir(), '.config', 'google-chrome');
function localized(dirPath, m, key) {
  const v = String(m[key] || ''); const mm = /^__MSG_(.+)__$/.exec(v); if (!mm) return v;
  for (const loc of [m.default_locale, 'en', 'en_US', 'en_GB'].filter(Boolean)) {
    try { const msgs = JSON.parse(fs.readFileSync(path.join(dirPath, '_locales', loc, 'messages.json'), 'utf8')); const k = Object.keys(msgs).find(x => x.toLowerCase() === mm[1].toLowerCase()); if (k && msgs[k].message) return msgs[k].message; } catch { /* try the next locale */ }
  }
  return '';
}
/** Extensions in Chrome's profiles: [{id, name, version, profile, path}], newest version of each, no duplicates. */
function chromeList(dirOverride) {
  const base = dirOverride || chromeDir(), seen = new Map();
  let profs = []; try { profs = fs.readdirSync(base).filter(n => n === 'Default' || /^Profile \d+$/.test(n)); } catch { return []; }
  for (const prof of profs) {
    const ext = path.join(base, prof, 'Extensions'); let ids = []; try { ids = fs.readdirSync(ext).filter(i => /^[a-p]{32}$/.test(i)); } catch { continue; }
    for (const id of ids) {
      let vers = []; try { vers = fs.readdirSync(path.join(ext, id)).sort(); } catch { continue; }
      const v = vers[vers.length - 1]; if (!v) continue;
      const dir = path.join(ext, id, v), m = manifestOf(dir); if (!m || seen.has(id)) continue;
      seen.set(id, { id, name: localized(dir, m, 'name') || id, version: m.version || '', profile: prof, path: dir, mv: m.manifest_version });
    }
  }
  return [...seen.values()].sort((a, b) => a.name.localeCompare(b.name));
}
function installFromChrome(id, dirOverride) {
  const e = chromeList(dirOverride).find(x => x.id === id); if (!e) throw new Error('that extension is not in Chrome any more');
  const to = path.join(dir(), id); fs.rmSync(to, { recursive: true, force: true }); fs.cpSync(e.path, to, { recursive: true }); return to;
}
/** What the toolbar needs: icon file, popup page, options page. */
function describe(e) {
  const m = manifestOf(e.path) || {}, act = m.action || m.browser_action || {};
  const icons = Object.assign({}, m.icons, typeof act.default_icon === 'object' ? act.default_icon : (act.default_icon ? { 16: act.default_icon } : {}));
  const best = Object.keys(icons).map(Number).sort((a, b) => Math.abs(a - 32) - Math.abs(b - 32))[0];
  const icon = best ? path.join(e.path, icons[best]) : '';
  return { ...e, icon: icon && fs.existsSync(icon) ? 'file://' + icon : '', popup: act.default_popup || '', options: m.options_page || (m.options_ui && m.options_ui.page) || '' };
}
module.exports = { chromeList, installFromChrome, describe, idOf, crxUrl, zipStart, list, installFromStore, installFromFolder, remove, dir };

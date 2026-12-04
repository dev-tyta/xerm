const test = require('node:test'); const assert = require('node:assert');
const fs = require('fs'); const os = require('os'); const path = require('path');
process.env.XERM_DATA = fs.mkdtempSync(path.join(os.tmpdir(), 'xm-'));
const H = require('../history'), T = require('../tabsstore'), A = require('../adblock'), V = require('../vpn'), X = require('../extensions');

test('history: visit, count, search, suggest, remove, clear; private keeps nothing', () => {
  H.visit('p', 'https://a.test/x', 'Alpha page'); H.visit('p', 'https://a.test/x', ''); H.visit('p', 'https://b.test/', 'Beta');
  H.visit('private', 'https://c.test/', 'No'); H.visit('p', 'chrome://x', 'no');
  assert.deepStrictEqual(H.recent('p', 'alpha').map(r => [r.url, r.visits]), [['https://a.test/x', 2]]);
  assert.strictEqual(H.recent('p').length, 2); assert.strictEqual(H.recent('private').length, 0);
  assert.strictEqual(H.suggest('p', 'bet')[0].url, 'https://b.test/');
  H.remove('p', 'https://b.test/'); assert.strictEqual(H.recent('p').length, 1);
  H.clear('p'); assert.strictEqual(H.recent('p').length, 0); H.close();
});
test('tabs and groups round trip; only web addresses are kept', () => {
  T.saveTabs('p', [{ title: 'A', url: 'https://a.test/', group: 'Work', pinned: true }, { title: 'N', url: 'data:text/html,x' }]);
  assert.deepStrictEqual(T.loadTabs('p'), [{ title: 'A', url: 'https://a.test/', group: 'Work', pinned: true }]);
  T.saveGroups('p', { Work: { color: '#5aa9ff', collapsed: true }, Bad: { color: 'red' } });
  assert.deepStrictEqual(T.loadGroups('p'), { Work: { color: '#5aa9ff', collapsed: true }, Bad: { color: '#5aa9ff', collapsed: false } });
});
test('ads: third-party tracker hosts only', () => {
  assert.strictEqual(A.blocked('https://www.google-analytics.com/a.js', 'https://shop.test/'), true);
  assert.strictEqual(A.blocked('https://www.google-analytics.com/a.js', 'https://google-analytics.com/'), false); // its own site
  assert.strictEqual(A.blocked('https://cdn.test/a.js', 'https://shop.test/'), false);
});
test('vpn: dead proxy when it should be on but is not', () => {
  assert.strictEqual(V.proxyFor({ state: 'on', port: 19050 }, true), 'socks5://127.0.0.1:19050');
  assert.strictEqual(V.proxyFor({ state: 'connecting' }, true), V.DEAD); assert.strictEqual(V.proxyFor({ state: 'on', port: 1 }, false), null);
});
test('extensions: ids, crx header offsets, folder install', () => {
  assert.strictEqual(X.idOf('https://chromewebstore.google.com/detail/ublock/cjpalhdlnbpafiamejdnhcphjbkeiagm?hl=en'), 'cjpalhdlnbpafiamejdnhcphjbkeiagm');
  assert.strictEqual(X.idOf('nope'), null);
  const b3 = Buffer.alloc(40); b3.write('Cr24', 0, 'latin1'); b3.writeUInt32LE(3, 4); b3.writeUInt32LE(10, 8); assert.strictEqual(X.zipStart(b3), 22);
  const b2 = Buffer.alloc(40); b2.write('Cr24', 0, 'latin1'); b2.writeUInt32LE(2, 4); b2.writeUInt32LE(5, 8); b2.writeUInt32LE(7, 12); assert.strictEqual(X.zipStart(b2), 28);
  assert.throws(() => X.zipStart(Buffer.from('nonsense nonsense')), /not a Chrome extension/);
  const src = fs.mkdtempSync(path.join(os.tmpdir(), 'xe-')); fs.writeFileSync(path.join(src, 'manifest.json'), JSON.stringify({ name: 'Mine', version: '1.0', manifest_version: 3 }));
  X.installFromFolder(src); assert.ok(X.list().some(e => e.name === 'Mine'));
});

test('extensions: list what Chrome has installed, resolve names, copy one in', () => {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'xc-')), id = 'a'.repeat(32), v = path.join(base, 'Default', 'Extensions', id, '1.2_0');
  fs.mkdirSync(path.join(v, '_locales', 'en'), { recursive: true });
  fs.writeFileSync(path.join(v, 'manifest.json'), JSON.stringify({ name: '__MSG_appName__', version: '1.2', manifest_version: 3, default_locale: 'en', action: { default_popup: 'p.html', default_icon: { 16: 'i.png' } } }));
  fs.writeFileSync(path.join(v, '_locales', 'en', 'messages.json'), JSON.stringify({ appName: { message: 'Dark Thing' } })); fs.writeFileSync(path.join(v, 'i.png'), 'x');
  const l = X.chromeList(base); assert.deepStrictEqual(l.map(e => [e.id, e.name, e.version]), [[id, 'Dark Thing', '1.2']]);
  const to = X.installFromChrome(id, base); assert.ok(fs.existsSync(path.join(to, 'manifest.json')));
  const d = X.describe({ id, path: to }); assert.strictEqual(d.popup, 'p.html'); assert.match(d.icon, /i\.png$/);
  assert.throws(() => X.installFromChrome('b'.repeat(32), base), /not in Chrome/);
});

const test = require('node:test'); const assert = require('node:assert');
const fs = require('fs'); const os = require('os'); const path = require('path');
process.env.XERM_DATA = fs.mkdtempSync(path.join(os.tmpdir(), 'xp-'));
const P = require('../profiles');
test('default profile when none saved; saved list read; partitions', () => {
  assert.deepStrictEqual(P.list().map(p => p.id), ['default']);
  fs.mkdirSync(path.join(P.root()), { recursive: true });
  fs.writeFileSync(path.join(P.root(), 'profiles.json'), JSON.stringify([{ id: 'work', name: 'Work', email: 'a@b.c' }, { id: 'me', name: 'Me' }]));
  assert.deepStrictEqual(P.list().map(p => p.name), ['Work', 'Me']);
  assert.strictEqual(P.partition('work'), 'persist:xerm-work');
  assert.strictEqual(P.partition(P.PRIVATE), 'xerm-private'); // not persisted
});
test('staged Chrome cookies become Electron cookies and the file is gone', () => {
  fs.mkdirSync(path.join(P.root(), 'work'), { recursive: true });
  fs.writeFileSync(P.stagedFile('work'), JSON.stringify([{ name: 'sid', value: 'x', host: '.example.com', path: '/', expires: 1900000000, secure: 1, httponly: 1 }, { name: 'bad' }]));
  const c = P.takeStaged('work');
  assert.strictEqual(c.length, 1);
  assert.deepStrictEqual([c[0].url, c[0].domain, c[0].secure, c[0].httpOnly, c[0].expirationDate], ['https://example.com/', '.example.com', true, true, 1900000000]);
  assert.strictEqual(fs.existsSync(P.stagedFile('work')), false);
  assert.deepStrictEqual(P.takeStaged('work'), []);
});

const test = require('node:test'); const assert = require('node:assert');
const fs = require('fs'); const os = require('os'); const path = require('path');
process.env.XERM_DATA = fs.mkdtempSync(path.join(os.tmpdir(), 'xbm-'));
const B = require('../bookmarks');
test('toggle, search, and unsafe addresses', () => {
  assert.strictEqual(B.toggle('p', 'Example', 'https://example.com/'), true);
  assert.strictEqual(B.has('p', 'https://example.com/'), true);
  assert.strictEqual(B.toggle('p', 'x', 'javascript:alert(1)'), false);
  B.toggle('p', 'Rice recipe', 'https://food.test/rice');
  assert.deepStrictEqual(B.search('p', 'rice').map(b => b.title), ['Rice recipe']);
  assert.strictEqual(B.toggle('p', 'Example', 'https://example.com/'), false); // second toggle removes
  assert.strictEqual(B.list('p').length, 1);
});

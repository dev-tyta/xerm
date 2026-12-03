const test = require('node:test'); const assert = require('node:assert'); const { normalize } = require('../urlbar');
test('addresses and searches', () => {
  assert.strictEqual(normalize('example.com'), 'https://example.com');
  assert.strictEqual(normalize('localhost:5173/app'), 'http://localhost:5173/app');
  assert.strictEqual(normalize('https://a.b/c'), 'https://a.b/c');
  assert.strictEqual(normalize('how to cook rice'), 'https://duckduckgo.com/?q=how%20to%20cook%20rice');
  assert.strictEqual(normalize('  '), '');
});

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs'); const os = require('os'); const path = require('path');
process.env.XERM_DATA = fs.mkdtempSync(path.join(os.tmpdir(), 'xb-'));
const { Bridge, preApproved } = require('../bridge');

const browser = { current: () => ({ url: () => 'https://a/', title: () => 'A', eval: async () => '1', consoleLog: [] }), tabs: () => [] };

test('a refused agent gets an error and nothing runs; allow-list persists', async () => {
  let asked = 0;
  const b = new Bridge(browser, async () => { asked++; return 'never'; }, { call: async () => ({}) });
  const r = await b.handle({ id: '1', agent: 'bad', action: 'eval', args: { script: '1' } });
  assert.match(r.error, /did not allow bad/);
  await b.handle({ id: '2', agent: 'bad', action: 'eval', args: { script: '1' } });
  assert.strictEqual(asked, 1); // the "never" is remembered, not asked again
  const b2 = new Bridge(browser, async () => 'always', { call: async () => ({}) });
  assert.strictEqual((await b2.handle({ id: '3', agent: 'good', action: 'eval', args: { script: '1' } })).result, '1');
  const b3 = new Bridge(browser, async () => { throw new Error('should not ask'); }, { call: async () => ({}) });
  assert.strictEqual((await b3.handle({ id: '4', agent: 'good', action: 'eval', args: { script: '1' } })).result, '1');
});
test('an action error comes back as an error, not a crash', async () => {
  const b = new Bridge({ current: () => null, tabs: () => [] }, async () => 'once', { call: async () => ({}) });
  const r = await b.handle({ id: '5', agent: 'x', action: 'snapshot' });
  assert.match(r.error, /open one first/);
});

test('test-mode pre-approval needs XERM_TEST_MODE=1 as well as the allow list', async () => {
  assert.strictEqual(preApproved('a', { XERM_BROWSER_ALLOW: '*' }), false); // a stray variable alone does nothing
  assert.strictEqual(preApproved('a', { XERM_TEST_MODE: '1' }), false);
  assert.strictEqual(preApproved('a', { XERM_TEST_MODE: '1', XERM_BROWSER_ALLOW: '*' }), true);
  assert.strictEqual(preApproved('a', { XERM_TEST_MODE: '1', XERM_BROWSER_ALLOW: 'x, a' }), true);
  assert.strictEqual(preApproved('b', { XERM_TEST_MODE: '1', XERM_BROWSER_ALLOW: 'x, a' }), false);
  assert.strictEqual(preApproved('a', { XERM_TEST_MODE: '0', XERM_BROWSER_ALLOW: '*' }), false);
});
test('a pre-approved agent never sees the permission card', async () => {
  process.env.XERM_TEST_MODE = '1'; process.env.XERM_BROWSER_ALLOW = 'robot';
  try {
    const b = new Bridge(browser, async () => { throw new Error('should not ask'); }, { call: async () => ({}) });
    assert.strictEqual((await b.handle({ id: '9', agent: 'robot', action: 'eval', args: { script: '1' } })).result, '1');
  } finally { delete process.env.XERM_TEST_MODE; delete process.env.XERM_BROWSER_ALLOW; }
});

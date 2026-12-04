const test = require('node:test'); const assert = require('node:assert');
const R = require('../review'); const { run, describe } = require('../actions');

test('viewport presets and sizes', () => {
  assert.deepStrictEqual(R.viewportArg({ preset: 'phone' }), [390, 844]);
  assert.strictEqual(R.viewportArg({ preset: 'fit' }), null);
  assert.deepStrictEqual(R.viewportArg({ width: 500, height: 700 }), [500, 700]);
  assert.throws(() => R.viewportArg({ width: 50, height: 700 }), /between 200 and 4000/);
});
test('network lines put failures and slow requests first', () => {
  const l = R.networkLines([{ url: 'https://a/ok.js', status: 200, ms: 20, bytes: 0, failed: false }, { url: 'https://a/bad', status: 500, ms: 10, bytes: 2048, failed: false }, { url: 'https://a/gone', status: 0, ms: 5, bytes: 0, failed: true }]);
  assert.match(l[0], /^(FAILED|500)/); assert.match(l[2], /^200/); assert.match(l[1] + l[0], /\(2 KB\)/);
  assert.strictEqual(R.networkLines([{ url: 'u', status: 200, ms: 1, bytes: 0, failed: false }], true).length, 0);
});
test('audit rendering groups by kind', () => {
  assert.match(R.renderAudit([]), /no issues found/);
  const out = R.renderAudit([{ type: 'image', detail: 'no alt', at: 'img.x' }, { type: 'image', detail: 'broken' }, { type: 'name', detail: 'no name' }]);
  assert.match(out, /^3 issues/); assert.match(out, /image \(2\)/); assert.match(out, /- no alt {2}\[img\.x\]/);
  assert.match(R.renderAudit({ error: 'x' }), /audit not possible: x/);
});
test('agent actions: audit, network, viewport, responsive restore the view', async () => {
  const calls = []; let net = [{ url: 'https://s/x', status: 404, ms: 3, bytes: 0, failed: false }];
  const tab = { id: 1, url: () => 'https://s/', title: () => 'S', consoleLog: [], network: () => net, async viewport(s) { calls.push(s); },
    async eval(js) { return js.includes('innerWidth') ? JSON.stringify({ w: 390, h: 844 }) : '[{"type":"overflow","detail":"wide","at":"div"},{"type":"contrast","detail":"low"}]'; } };
  const b = { current: () => tab, tabs: () => [tab] };
  assert.match(await run(b, 'audit'), /overflow \(1\)/);
  assert.match(await run(b, 'network', { problems_only: true }), /^404/);
  assert.match(await run(b, 'viewport', { preset: 'phone' }), /390x844: the page sees 390x844/);
  calls.length = 0; const r = await run(b, 'responsive');
  assert.match(r, /phone 390x844: 1 problems/); assert.match(r, /laptop 1280x800/); assert.strictEqual(calls[calls.length - 1], null); // restored
  net = []; assert.match(await run(b, 'network'), /no requests/);
});
test('steps are described in words', () => {
  assert.strictEqual(describe('open', { url: 'https://a.test/' }), 'Open https://a.test/');
  assert.match(describe('type', { ref: 3, text: 'hello', submit: true }), /Type .hello. into control 3 and press Enter/);
  assert.strictEqual(describe('snapshot'), 'Read the page');
});

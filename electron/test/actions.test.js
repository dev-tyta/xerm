const test = require('node:test');
const assert = require('node:assert');
const { run } = require('../actions');

function fakeTab(url = 'https://a.test/', title = 'A') {
  const t = { id: Math.random(), _u: url, _t: title, consoleLog: ['error: boom'], clicks: [], typed: [], keys: [],
    url() { return this._u; }, title() { return this._t; },
    async eval(js) {
      if (js.includes('__xermRefs = []')) return JSON.stringify({ controls: ['[1] button "Go"'], text: 'Hello page' });
      if (js.includes('scrollIntoView')) return JSON.stringify({ x: 10, y: 20 });
      if (js.includes('.focus()')) return '{}';
      if (js.includes('innerText.includes')) return true;
      return '42';
    },
    async click(x, y) { this.clicks.push([x, y]); }, async type(s) { this.typed.push(s); }, key(k) { this.keys.push(k); },
    async scrollBy() {}, async screenshot() { return { png: 'QUJD', width: 2, height: 2 }; }, back() {}, forward() {}, reload() {} };
  return t;
}
function fakeBrowser() {
  const list = [fakeTab()]; let cur = 0;
  return { list, tabs: () => list, current: () => (list[cur] ? Object.assign(Object.create(list[cur]), { id: list[cur].id }) : undefined),
    async open(url, nt) { const t = fakeTab(url, 'New'); if (nt) { list.push(t); cur = list.length - 1; } else list[cur] = t; return t; },
    switchTo(i) { if (!list[i]) throw new Error('no tab with that index'); cur = i; }, close(i = cur) { list.splice(i, 1); cur = Math.max(0, cur - 1); } };
}

test('snapshot lists controls and text; click and type use a ref from it', async () => {
  const b = fakeBrowser();
  const s = await run(b, 'snapshot', {});
  assert.match(s, /\[1\] button "Go"/); assert.match(s, /Hello page/);
  await run(b, 'click', { ref: 1 }); assert.deepStrictEqual(b.current().clicks, [[10, 20]]);
  await run(b, 'type', { ref: 1, text: 'hi', submit: true }); assert.deepStrictEqual(b.current().typed, ['hi']); assert.deepStrictEqual(b.current().keys, ['Enter']);
});
test('open, tabs, switch, console, screenshot, eval', async () => {
  const b = fakeBrowser();
  await run(b, 'open', { url: 'https://b.test/' });
  const tabs = await run(b, 'tabs'); assert.strictEqual(tabs.length, 2); assert.strictEqual(tabs[1].current, true);
  await run(b, 'switch', { index: 0 }); assert.strictEqual(b.current().url(), 'https://a.test/');
  assert.match(await run(b, 'console'), /boom/); assert.match(await run(b, 'console'), /no errors/);
  assert.strictEqual((await run(b, 'screenshot')).png, 'QUJD');
  assert.strictEqual(await run(b, 'eval', { script: '6*7' }), '42');
});
test('no page and unknown actions are clear errors', async () => {
  await assert.rejects(run({ current: () => null, tabs: () => [] }, 'snapshot'), /open one first/);
  await assert.rejects(run(fakeBrowser(), 'telepathy'), /not available/);
});

const test = require('node:test'); const assert = require('node:assert'); const nt = require('../newtab');
test('private tab explains itself; recent pages and the engine show', () => {
  assert.match(nt.html({ priv: true, pins: [['A', 'https://a.test/']] }), /Private browsing/); assert.doesNotMatch(nt.html({ priv: true, pins: [['A', 'https://a.test/']] }), /Pinned/);
  const h = nt.html({ recent: [{ title: 'Rice', url: 'https://food.test/rice' }, { title: 'x', url: 'javascript:1' }], engine: 'Yahoo', search: 'https://search.yahoo.com/search?p=' });
  assert.match(h, /Rice/); assert.doesNotMatch(h, /javascript:/); assert.match(h, /name="p"/); assert.match(h, /Yahoo/);
  assert.strictEqual(nt.greeting(new Date(2026, 0, 1, 9)), 'Good morning');
});
test('pins render, unsafe ones and markup are dropped', () => {
  const h = nt.html({ pins: [['Git<b>Hub', 'https://github.com/'], ['Bad', 'javascript:alert(1)']], profile: 'Work' });
  assert.match(h, /href="https:\/\/github.com\/"/); assert.doesNotMatch(h, /javascript:/); assert.match(h, /Git&lt;b&gt;Hub/); assert.match(h, /Work/);
  assert.match(nt.url({}), /^data:text\/html/);
});

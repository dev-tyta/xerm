const test = require('node:test'); const assert = require('node:assert'); const nt = require('../newtab');
test('pins render, unsafe ones and markup are dropped', () => {
  const h = nt.html({ pins: [['Git<b>Hub', 'https://github.com/'], ['Bad', 'javascript:alert(1)']], profile: 'Work' });
  assert.match(h, /href="https:\/\/github.com\/"/); assert.doesNotMatch(h, /javascript:/); assert.match(h, /Git&lt;b&gt;Hub/); assert.match(h, /Work/);
  assert.match(nt.url({}), /^data:text\/html/);
});

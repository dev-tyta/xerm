// What an agent can do in the browser, written against a small "tab" interface so it can be tested without Electron:
//   tab = { url(), title(), eval(js) -> Promise, key(name), click(x,y), type(text), scrollBy(dy), screenshot() -> Promise<{png,width,height}>,
//           back(), forward(), reload(), load(url) -> Promise, consoleLog: [] }
// `browser` = { tabs(), current(), open(url,newTab) -> Promise<tab>, switchTo(i), close(i) }

const SNAPSHOT_JS = `(() => {
  const out = [], sel = 'a[href],button,input,select,textarea,[role=button],[role=link],[onclick],summary';
  const vis = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  window.__xermRefs = [];
  for (const e of document.querySelectorAll(sel)) {
    if (!vis(e) || window.__xermRefs.length >= LIMIT) continue;
    window.__xermRefs.push(e);
    const label = (e.getAttribute('aria-label') || e.innerText || e.value || e.placeholder || e.title || e.alt || '').trim().replace(/\\s+/g, ' ').slice(0, 80);
    out.push('[' + (window.__xermRefs.length) + '] ' + e.tagName.toLowerCase() + (e.type ? '(' + e.type + ')' : '') + ' "' + label + '"' + (e.href ? ' -> ' + e.href.slice(0, 80) : ''));
  }
  return JSON.stringify({ controls: out, text: (document.body ? document.body.innerText : '').replace(/\\n{3,}/g, '\\n\\n').slice(0, TEXT) });
})()`;

const review = require('./review');

function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

async function run(browser, action, a = {}) {
  const need = () => { const t = browser.current(); if (!t) throw new Error('no page is open in the browser: open one first'); return t; };
  switch (action) {
    case 'open': {
      const t = await browser.open(a.url, a.new_tab !== false);
      return { url: t.url(), title: t.title() };
    }
    case 'tabs':
      return browser.tabs().map((t, i) => ({ index: i, title: t.title(), url: t.url(), current: browser.current() ? t.id === browser.current().id : false, loaded: true }));
    case 'switch':
      browser.switchTo(Number(a.index)); return { url: need().url(), title: need().title() };
    case 'close':
      browser.close(a.index == null ? undefined : Number(a.index)); return { ok: true };
    case 'back': need().back(); await sleep(400); return { url: need().url(), title: need().title() };
    case 'forward': need().forward(); await sleep(400); return { url: need().url(), title: need().title() };
    case 'reload': need().reload(); await sleep(400); return { url: need().url(), title: need().title() };
    case 'snapshot': {
      const t = need();
      const js = SNAPSHOT_JS.replace('LIMIT', String(a.limit || 60)).replace('TEXT', String(a.text || 3000));
      const r = JSON.parse(await t.eval(js));
      return `${t.title()}\n${t.url()}\n\n${r.controls.join('\n')}\n\n${r.text}`;
    }
    case 'click': {
      const t = need();
      const r = JSON.parse(await t.eval(`(() => { const e = (window.__xermRefs||[])[${Number(a.ref) - 1}]; if (!e) return JSON.stringify({err:'no control ${a.ref}: take a new snapshot'});
        e.scrollIntoView({block:'center'}); const b = e.getBoundingClientRect(); return JSON.stringify({x: Math.round(b.x + b.width/2), y: Math.round(b.y + b.height/2)}); })()`));
      if (r.err) throw new Error(r.err);
      await t.click(r.x, r.y); await sleep(300);
      return { ok: true, url: t.url(), title: t.title() };
    }
    case 'type': {
      const t = need();
      const r = JSON.parse(await t.eval(`(() => { const e = (window.__xermRefs||[])[${Number(a.ref) - 1}]; if (!e) return JSON.stringify({err:'no control ${a.ref}: take a new snapshot'}); e.focus(); if (e.select) e.select(); return '{}'; })()`));
      if (r.err) throw new Error(r.err);
      await t.type(String(a.text || ''));
      if (a.submit) t.key('Enter');
      await sleep(300);
      return { ok: true };
    }
    case 'press': need().key(String(a.key)); await sleep(150); return { ok: true };
    case 'scroll': await need().scrollBy(Number(a.dy) || 0); await sleep(150); return { ok: true };
    case 'wait': {
      const t = need();
      if (a.text) {
        const end = Date.now() + 30000;
        while (Date.now() < end) {
          if (await t.eval(`document.body && document.body.innerText.includes(${JSON.stringify(String(a.text))})`)) return { found: true };
          await sleep(300);
        }
        return { found: false };
      }
      await sleep(Math.min(Number(a.seconds) || 1, 30) * 1000); return { ok: true };
    }
    case 'screenshot': return await need().screenshot();
    case 'eval': return String(await need().eval(String(a.script)));
    case 'console': { const t = need(); const l = t.consoleLog.splice(0); return l.length ? l.join('\n') : 'no errors or warnings'; }
    case 'audit': return review.renderAudit(JSON.parse(await need().eval(review.AUDIT_JS)));
    case 'network': { const l = review.networkLines(need().network(), !!a.problems_only, Number(a.slow_ms) || 800); return l.length ? l.slice(0, 120).join('\n') : 'no requests recorded for this page yet'; }
    case 'viewport': {
      const t = need(), size = review.viewportArg(a);
      await t.viewport(size); await sleep(600);
      const r = JSON.parse(await t.eval('JSON.stringify({w: innerWidth, h: innerHeight})'));
      return `viewport ${size ? `${size[0]}x${size[1]}` : 'fit'}: the page sees ${r.w}x${r.h}`;
    }
    case 'responsive': {
      const t = need(), lines = [];
      try {
        for (const [name, [w, h]] of Object.entries(review.VIEWPORTS)) { await t.viewport([w, h]); await sleep(700); lines.push(review.responsiveLine(name, w, h, JSON.parse(await t.eval(review.AUDIT_JS)))); }
      } finally { await t.viewport(null); }
      return lines.join('\n');
    }
    default:
      throw new Error(`"${action}" is not available in the Chromium browser yet`);
  }
}

const clip = (s, n = 60) => { s = String(s == null ? '' : s).replace(/\s+/g, ' '); return s.length > n ? s.slice(0, n - 1) + '\u2026' : s; };
/** One line for the agent steps list: what the agent asked the browser to do. */
function describe(action, a = {}) {
  switch (action) {
    case 'open': return `Open ${clip(a.url)}`;
    case 'click': return `Click control ${a.ref}`;
    case 'type': return `Type \u201c${clip(a.text, 30)}\u201d into control ${a.ref}${a.submit ? ' and press Enter' : ''}`;
    case 'press': return `Press ${a.key}`;
    case 'scroll': return `Scroll ${Number(a.dy) < 0 ? 'up' : 'down'}`;
    case 'wait': return a.text ? `Wait for \u201c${clip(a.text, 30)}\u201d` : `Wait ${Number(a.seconds) || 1} s`;
    case 'eval': return `Run a script: ${clip(a.script, 40)}`;
    case 'viewport': return `Show at ${a.preset || `${a.width}x${a.height}`}`;
    case 'switch': return `Switch to tab ${a.index}`;
    case 'close': return a.index == null ? 'Close this tab' : `Close tab ${a.index}`;
    case 'snapshot': return 'Read the page';
    case 'screenshot': return 'Take a screenshot';
    default: return action.charAt(0).toUpperCase() + action.slice(1);
  }
}
module.exports = { run, describe, SNAPSHOT_JS };

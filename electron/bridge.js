// Pulls agent requests from the daemon (browser.next), asks the user once per agent, runs them in the browser, and replies.
const daemon = require('./daemon');
const settings = require('./settings');
const { run } = require('./actions');

class Bridge {
  constructor(browser, ask, opts = {}) {
    this.browser = browser; this.ask = ask; this.call = opts.call || daemon.call; this.allowed = new Map(); this.stopped = false; this.log = [];
    this.onBusy = opts.onBusy || (() => {}); this.isPaused = opts.isPaused || (() => false);
  }
  async permitted(agent) {
    const saved = settings.agentChoice(agent);
    if (saved === 'never') return false;
    if (saved === 'always') return true;
    if (!this.allowed.has(agent)) {
      const answer = await this.ask(agent); // 'once' | 'always' | 'never' | 'no'
      if (answer === 'always' || answer === 'never') settings.remember(agent, answer);
      this.allowed.set(agent, answer === 'once' || answer === 'always');
    }
    return this.allowed.get(agent);
  }
  async handle(req) {
    const agent = req.agent || 'an agent';
    if (!(await this.permitted(agent))) return { error: `the user did not allow ${agent} to use the xerm browser` };
    if (this.isPaused()) return { error: `the user paused ${agent} in the xerm browser` };
    const entry = { t: Date.now(), agent, action: req.action };
    this.log.push(entry); this.log.splice(0, Math.max(0, this.log.length - 200));
    this.onBusy(agent, true);
    try { return { result: await run(this.browser, req.action, req.args || {}) }; }
    catch (e) { return { error: String(e.message || e) }; }
    finally { this.onBusy(agent, false); }
  }
  async loop() {
    while (!this.stopped) {
      let req;
      try { req = await this.call('browser.next', null, 35000) || {}; }
      catch { await new Promise(r => setTimeout(r, 3000)); continue; }
      if (!req.id) continue;
      this.handle(req).then(r => this.call('browser.reply', { id: req.id, result: r.result, error: r.error || '' }, 10000).catch(() => {}));
    }
  }
}
module.exports = { Bridge };

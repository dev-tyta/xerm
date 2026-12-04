// The agent allow-list lives in the same file the GTK window used (~/.local/share/xerm/browser/settings.json), so choices carry over.
const fs = require('fs');
const os = require('os');
const path = require('path');

function file() {
  const data = process.env.XERM_DATA || path.join(os.homedir(), '.local', 'share', 'xerm');
  return path.join(data, 'browser', 'settings.json');
}
let cache = null, cacheAt = 0;
/** Read at most once a second: it is called for every network request. */
function load() { const now = Date.now(); if (cache && now - cacheAt < 1000) return cache; try { cache = JSON.parse(fs.readFileSync(file(), 'utf8')); } catch { cache = {}; } cacheAt = now; return cache; }
function save(s) {
  fs.mkdirSync(path.dirname(file()), { recursive: true, mode: 0o700 });
  const tmp = file() + '.tmp';
  fs.writeFileSync(tmp, JSON.stringify(s)); fs.renameSync(tmp, file()); cache = s; cacheAt = Date.now();
}
/** 'always' | 'never' | null for an agent. */
function agentChoice(agent) {
  const s = load();
  if ((s.agents_never || []).includes(agent)) return 'never';
  if ((s.agents_always || []).includes(agent)) return 'always';
  return null;
}
function remember(agent, choice) {
  const s = load(); const key = choice === 'always' ? 'agents_always' : 'agents_never';
  s[key] = [...new Set([...(s[key] || []), agent])].sort(); save(s);
}
/** Changes some keys and keeps the rest (the file is shared with the xerm window). */
function merge(patch) { save({ ...load(), ...patch }); }
module.exports = { agentChoice, remember, file, load, save, merge };

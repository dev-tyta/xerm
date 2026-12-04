// Open tabs and tab groups, remembered per profile in the files the xerm window already uses (tabs.json, groups.json),
// plus pinned.json for pinned addresses.
const fs = require('fs');
const path = require('path');
const { root } = require('./profiles');

const GROUP_COLORS = ['#5aa9ff', '#6fcf97', '#f0b54a', '#ff7a70', '#b48cff', '#4fd1c5', '#f58fb0'];
const f = (pid, n) => path.join(root(), pid, n);
function read(file, fallback) { try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch { return fallback; } }
function write(file, data) { fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 }); const t = file + '.tmp'; fs.writeFileSync(t, JSON.stringify(data)); fs.renameSync(t, file); }
const web = u => /^https?:\/\//.test(u || '');

function loadTabs(pid) {
  const pins = new Set(read(f(pid, 'pinned.json'), []));
  const rows = read(f(pid, 'tabs.json'), []);
  return (Array.isArray(rows) ? rows : []).filter(r => Array.isArray(r) && web(r[1])).map(r => ({ title: String(r[0] || ''), url: r[1], group: r[2] || '', pinned: pins.has(r[1]) }));
}
function saveTabs(pid, tabs) {
  const keep = tabs.filter(t => web(t.url));
  write(f(pid, 'tabs.json'), keep.map(t => [t.title || '', t.url, t.group || '']));
  write(f(pid, 'pinned.json'), keep.filter(t => t.pinned).map(t => t.url));
}
function loadGroups(pid) {
  const raw = read(f(pid, 'groups.json'), {}), out = {};
  for (const [k, v] of Object.entries(raw)) if (v && typeof v === 'object') out[String(k).slice(0, 30)] = { color: GROUP_COLORS.includes(v.color) ? v.color : GROUP_COLORS[0], collapsed: !!v.collapsed };
  return out;
}
const saveGroups = (pid, g) => write(f(pid, 'groups.json'), g);
module.exports = { loadTabs, saveTabs, loadGroups, saveGroups, GROUP_COLORS };

// What agents need to review a front end (viewport, responsive, network, audit), as plain functions so they can be tested.
const AUDIT_JS = require('./audit');

const VIEWPORTS = { phone: [390, 844], tablet: [820, 1180], laptop: [1280, 800] };

/** [width, height] from an agent's arguments, or null for the full window. */
function viewportArg(a = {}) {
  const preset = String(a.preset || '').toLowerCase();
  if (['fit', 'full', 'reset'].includes(preset)) return null;
  if (VIEWPORTS[preset]) return VIEWPORTS[preset];
  const w = Math.trunc(Number(a.width) || 0), h = Math.trunc(Number(a.height) || 0);
  if (!(w >= 200 && w <= 4000 && h >= 200 && h <= 4000)) throw new Error('width and height must be between 200 and 4000, or use preset: phone, tablet, laptop, fit');
  return [w, h];
}

/** A request log as text: failures and slow requests first. entries: {url, status, ms, bytes, failed}. */
function networkLines(entries, onlyProblems = false, slowMs = 800) {
  const problem = e => e.failed || (e.status || 0) >= 400 || e.ms >= slowMs;
  return [...entries].sort((a, b) => (problem(b) - problem(a)) || (b.ms - a.ms))
    .filter(e => !onlyProblems || problem(e))
    .map(e => `${(e.failed ? 'FAILED' : String(e.status || '...')).padEnd(6)}  ${String(e.ms).padStart(4)} ms  ${String(e.url).slice(0, 140)}${e.bytes >= 1024 ? `  (${Math.floor(e.bytes / 1024)} KB)` : ''}`);
}

function renderAudit(issues) {
  if (!Array.isArray(issues)) return `audit not possible: ${(issues && issues.error) || 'unknown'}`;
  if (!issues.length) return 'no issues found by the quick audit (layout overflow, images, control names, labels, contrast, tap size, document basics)';
  const groups = {};
  for (const i of issues) (groups[i.type || 'other'] = groups[i.type || 'other'] || []).push(i);
  const lines = [`${issues.length} issues`];
  for (const [kind, items] of Object.entries(groups)) { lines.push('', `${kind} (${items.length})`); for (const i of items) lines.push(`- ${i.detail || ''}${i.at ? `  [${i.at}]` : ''}`); }
  return lines.join('\n');
}

/** The short text for one responsive size: only layout problems matter at a size. */
function responsiveLine(name, w, h, issues) {
  const keep = (Array.isArray(issues) ? issues : []).filter(i => ['overflow', 'tap-target', 'image'].includes(i.type));
  return [`${name} ${w}x${h}: ${keep.length ? keep.length + ' problems' : 'no layout problems'}`, ...keep.slice(0, 8).map(i => `  - ${i.detail}${i.at ? `  [${i.at}]` : ''}`)].join('\n');
}
module.exports = { AUDIT_JS, VIEWPORTS, viewportArg, networkLines, renderAudit, responsiveLine };

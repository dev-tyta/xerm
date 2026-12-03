// Turns what is typed in the address bar into an address: a URL, a host, localhost:port, or a search.
function normalize(text, search = 'https://duckduckgo.com/?q=') {
  const t = String(text || '').trim();
  if (!t) return '';
  if (/^(https?|file|xerm|about):/i.test(t)) return t;
  if (/^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?([/?#].*)?$/i.test(t)) return 'http://' + t;
  if (/^[^\s/]+\.[a-z]{2,}([:/?#].*)?$/i.test(t) && !/\s/.test(t)) return 'https://' + t;
  return search + encodeURIComponent(t);
}
module.exports = { normalize };

// The same third-party tracker and ad hosts the WebKit browser blocks (browser_extras.BLOCKED_HOSTS).
const HOSTS = ['doubleclick.net', 'googlesyndication.com', 'googleadservices.com', 'google-analytics.com', 'googletagmanager.com', 'googletagservices.com', 'adservice.google.com', 'pagead2.googlesyndication.com',
  'facebook.net', 'connect.facebook.net', 'ads-twitter.com', 'analytics.twitter.com', 'adnxs.com', 'adsrvr.org', 'criteo.com', 'criteo.net', 'taboola.com', 'outbrain.com', 'scorecardresearch.com', 'quantserve.com',
  'hotjar.com', 'mixpanel.com', 'segment.io', 'amplitude.com', 'fullstory.com', 'mouseflow.com', 'clarity.ms', 'bat.bing.com', 'ads.linkedin.com', 'px.ads.linkedin.com', 'snap.licdn.com', 'pubmatic.com',
  'rubiconproject.com', 'openx.net', 'moatads.com', 'adform.net', 'amazon-adsystem.com', 'media.net', 'yieldmo.com', 'casalemedia.com', '2mdn.net'];
const registrable = h => h.split('.').slice(-2).join('.');
function blocked(requestUrl, pageUrl) {
  let h, p;
  try { h = new URL(requestUrl).hostname; p = new URL(pageUrl).hostname; } catch { return false; }
  if (!HOSTS.some(x => h === x || h.endsWith('.' + x))) return false;
  return registrable(h) !== registrable(p); // only third-party requests, so a site's own pages keep working
}
module.exports = { blocked, HOSTS };

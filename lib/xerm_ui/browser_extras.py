"""Smaller browser features without GTK: the ad and tracker block list, reading view, saved-login capture and the task text."""
import json
import re

# Hosts that only serve ads, trackers or analytics. Kept short and conservative so ordinary sites (and sign-in, payment, video
# call and design tools) keep working.
BLOCKED_HOSTS = (
    "doubleclick.net", "googlesyndication.com", "googleadservices.com", "google-analytics.com", "googletagmanager.com", "googletagservices.com",
    "adservice.google.com", "pagead2.googlesyndication.com", "facebook.net", "connect.facebook.net", "ads-twitter.com", "analytics.twitter.com",
    "adnxs.com", "adsrvr.org", "criteo.com", "criteo.net", "taboola.com", "outbrain.com", "scorecardresearch.com", "quantserve.com",
    "hotjar.com", "mixpanel.com", "segment.io", "amplitude.com", "fullstory.com", "mouseflow.com", "clarity.ms", "bat.bing.com",
    "ads.linkedin.com", "px.ads.linkedin.com", "snap.licdn.com", "pubmatic.com", "rubiconproject.com", "openx.net", "moatads.com",
    "adform.net", "amazon-adsystem.com", "media.net", "yieldmo.com", "casalemedia.com", "2mdn.net",
)
HIDE_SELECTORS = ".adsbygoogle, ins.adsbygoogle, [id^='google_ads_iframe'], [id^='div-gpt-ad'], .ad-banner, .ad-slot, .advert, .advertisement, [aria-label='Advertisement']"


def filter_rules():
    """WebKit content-blocker rules (JSON): block requests to the hosts above, hide common ad containers."""
    rules = [{"trigger": {"url-filter": r"^https?://([^/]+\.)?%s[:/]" % re.escape(h), "load-type": ["third-party"]}, "action": {"type": "block"}} for h in BLOCKED_HOSTS]
    rules.append({"trigger": {"url-filter": ".*"}, "action": {"type": "css-display-none", "selector": HIDE_SELECTORS}})
    return json.dumps(rules)


# Pulls the article out of a page: the <article> or the block with the most paragraph text, with its headings, images and links.
READER_JS = r"""(() => {
  const score = (el) => Array.from(el.querySelectorAll('p')).reduce((n, p) => n + (p.innerText || '').trim().length, 0);
  let best = document.querySelector('article') || document.querySelector('main') || null, top = best ? score(best) : 0;
  if (!best || top < 400) { best = null; top = 0;
    for (const el of document.querySelectorAll('div, section')) { const s = score(el); if (s > top && el.querySelectorAll('div, section').length < 40) { best = el; top = s; } } }
  if (!best || top < 200) return JSON.stringify({error: 'no article found on this page'});
  const clone = best.cloneNode(true);
  clone.querySelectorAll('script, style, nav, aside, footer, form, iframe, noscript, button, [role=navigation], [aria-hidden=true], .ad, .ads, .advert, .share, .social, .comments').forEach((e) => e.remove());
  clone.querySelectorAll('*').forEach((e) => { for (const a of Array.from(e.attributes)) { if (!['href', 'src', 'alt', 'colspan', 'rowspan'].includes(a.name)) e.removeAttribute(a.name); } });
  clone.querySelectorAll('a[href]').forEach((a) => { try { a.href = new URL(a.getAttribute('href'), location.href).href; } catch (e) {} });
  clone.querySelectorAll('img[src]').forEach((i) => { try { i.src = new URL(i.getAttribute('src'), location.href).href; } catch (e) {} });
  const h1 = document.querySelector('h1');
  return JSON.stringify({title: (h1 && h1.innerText.trim()) || document.title, site: location.hostname, url: location.href, html: clone.innerHTML.slice(0, 400000),
                         minutes: Math.max(1, Math.round(top / 1100))});
})()"""


def reader_page(art, theme_vars, scheme):
    """The reading view as an HTML page in xerm's theme."""
    import html
    e = html.escape
    css = (
        theme_vars + "body{margin:0;background:var(--bg);color:var(--text);font:18px/1.7 Georgia,'Noto Serif',serif}"
        "main{max-width:68ch;margin:0 auto;padding:56px 24px 96px}.meta{font:13px system-ui;color:var(--dim);margin:0 0 28px}"
        "h1{font:700 34px/1.2 system-ui,sans-serif;margin:0 0 8px;text-wrap:balance}h2,h3{font-family:system-ui,sans-serif;line-height:1.3;margin:1.8em 0 .5em}"
        "a{color:var(--accent)}img{max-width:100%;height:auto;border-radius:10px}pre,code{font:14px ui-monospace,monospace;background:var(--panel);border-radius:6px}"
        "pre{padding:14px;overflow:auto}blockquote{margin:1.2em 0;padding-left:18px;border-left:3px solid var(--line);color:var(--dim)}::selection{background:var(--accent);color:var(--on-accent)}")
    return ('<!doctype html><html><head><meta charset="utf-8"><title>%s</title><meta name="color-scheme" content="%s"><style>%s</style></head><body><main>'
            '<h1>%s</h1><p class="meta">%s &middot; about %d min read &middot; <a href="%s">original page</a></p>%s</main></body></html>'
            % (e(art["title"]), scheme, css, e(art["title"]), e(art["site"]), art["minutes"], e(art["url"], True), art["html"]))


# Notices a sign-in form being submitted so the browser can offer to save it.
SUBMIT_WATCH_JS = r"""(() => { if (window.__xermSubmit) return; window.__xermSubmit = 1;
  document.addEventListener('submit', (e) => { const f = e.target; if (!(f instanceof HTMLFormElement)) return;
    const pw = f.querySelector('input[type=password]'); if (!pw || !pw.value) return;
    const inputs = Array.from(f.querySelectorAll('input')); const before = inputs.slice(0, inputs.indexOf(pw));
    const user = before.reverse().find((i) => ['text', 'email', 'tel', ''].includes(i.type) && i.value);
    if (!user) return;
    try { window.webkit.messageHandlers.xerm.postMessage(JSON.stringify({a: 'saveLogin', h: location.href, user: user.value, pw: pw.value})); } catch (x) {} }, true); })();"""


def task_prompt(instruction, title, url, selection, page_text):
    """The text of a task made from a web page."""
    parts = [instruction.strip() or "Look at this page and tell me what matters.", "", "Page: %s (%s)" % (title or url, url)]
    if selection.strip():
        parts += ["", "Selected text:", selection.strip()[:3000]]
    if page_text.strip():
        parts += ["", "Start of the page:", page_text.strip()[:4000]]
    parts += ["", "Read the live page with the browser_open and browser_snapshot tools if you need more."]
    return "\n".join(parts)

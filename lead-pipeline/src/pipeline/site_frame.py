"""M41: show company websites inside the dashboard even when they refuse framing.

Many sites send X-Frame-Options or CSP frame-ancestors, so a plain iframe stays blank. `site_mode`
fetches the homepage once (cached) and tells the page whether to frame the site directly or to use
`proxy_html`, a static copy rendered by headless Chromium: scripts, inline handlers and meta CSP removed,
a <base> tag so styles and images load from the site; links within the site are routed back through the
proxy (browsing stays inside the dashboard), links to other sites open in a new tab. The page shows the copy in a sandboxed iframe
without scripts, so nothing from the site runs in the dashboard's origin.

Only domains present in company_records are fetched, private and loopback addresses are refused
(no open proxy, no SSRF).
"""

from __future__ import annotations

import ipaddress
import logging
import re
import socket
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
import html as _html
import queue
from html.parser import HTMLParser
from concurrent.futures import Future
from urllib.parse import quote, urljoin, urlparse

import httpx

from src.pipeline.ingest import normalize_domain

logger = logging.getLogger(__name__)

FETCH_TIMEOUT_SEC = 12.0
MAX_BYTES = 3_000_000
CACHE_TTL_SEC = 1800
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0 Safari/537.36"
)


@dataclass
class SiteFetch:
    mode: str  # 'direct' | 'proxy' | 'error'
    url: str  # final URL after redirects ('' on error)
    reason: str  # why proxy / error ('' for direct)
    html: str = ""
    fetched_at: float = 0.0
    ttl: int = 0  # 0 = CACHE_TTL_SEC
    pages: tuple[tuple[str, str], ...] = ()  # (label, url) of the site's own pages, see page_links


_cache: dict[str, SiteFetch] = {}
_lock = threading.Lock()
_page_cache: dict[str, SiteFetch] = {}
RENDER_TIMEOUT_MS = 12_000

# cookie / consent layers: removed from the rendered DOM, since the static copy cannot dismiss them
_CONSENT_CLICK_JS = """
() => {
  const re = /^(alle (cookies )?(akzeptieren|zulassen|annehmen)|ich akzeptiere( alle)?|akzeptieren|zustimmen|alle zustimmen|einverstanden|accept( all)?( cookies)?|allow all|agree|ok)$/i;
  const btns = [...document.querySelectorAll('button, a, [role=button], input[type=button], input[type=submit]')];
  const hit = btns.find(b => re.test((b.innerText || b.value || '').trim()));
  if (hit) { hit.click(); return true; }
  return false;
}
"""

# whatever consent / modal layer is still there: drop fixed layers that cover much of the screen
_CONSENT_JS = """
() => {
  const re = /cookie|consent|gdpr|dsgvo|datenschutz|cmp|borlabs|usercentrics|cookiebot|klaro|erecht24|onetrust|privacy|modal-backdrop/i;
  const vw = window.innerWidth, vh = window.innerHeight;
  document.querySelectorAll('body *').forEach(el => {
    const st = getComputedStyle(el);
    if (st.position !== 'fixed' && st.position !== 'sticky') return;
    const r = el.getBoundingClientRect();
    const big = r.width * r.height > 0.3 * vw * vh;
    const tag = (el.id || '') + ' ' + (typeof el.className === 'string' ? el.className : '');
    if (big || re.test(tag)) el.remove();
  });
  document.documentElement.style.overflow = 'auto';
  document.body.style.overflow = 'auto';
  document.body.classList.remove('modal-open');
}
"""


class _Renderer:
    """Two worker threads, each owning one headless Chromium (the sync Playwright API is bound to its
    thread). Keeping the browsers alive saves the ~1 s launch per page."""

    WORKERS = 2

    def __init__(self) -> None:
        self._q: "queue.PriorityQueue[tuple[int, int, str, Future]]" = queue.PriorityQueue()
        self._seq = 0
        self._started = False
        self._start_lock = threading.Lock()
        self.available = True

    def _ensure_started(self) -> None:
        with self._start_lock:
            if self._started:
                return
            self._started = True
            for i in range(self.WORKERS):
                threading.Thread(target=self._work, name=f"site-render-{i}", daemon=True).start()

    def _work(self) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.available = False
            self._drain()
            return
        try:
            pw = sync_playwright().start()
            browser = pw.chromium.launch(headless=True)
        except Exception as exc:  # noqa: BLE001 - no browser installed (e.g. Fly): raw copies only
            logger.info("site renderer unavailable: %s", exc)
            self.available = False
            self._drain()
            return
        while True:
            _, _, url, fut = self._q.get()
            try:
                fut.set_result(self._render(browser, url))
            except Exception as exc:  # noqa: BLE001 - one bad page never kills the worker
                logger.info("render %s failed: %s", url, exc)
                fut.set_result("")

    def _drain(self) -> None:
        while True:
            _, _, _, fut = self._q.get()
            fut.set_result("")

    @staticmethod
    def _render(browser: object, url: str) -> str:
        ctx = browser.new_context(user_agent=USER_AGENT, locale="de-DE", viewport={"width": 1280, "height": 900})  # type: ignore[attr-defined]
        try:
            page = ctx.new_page()

            def guard(route: object) -> None:  # every request the page makes: public hosts only (no SSRF)
                req_url = route.request.url  # type: ignore[attr-defined]
                if req_url.startswith(("data:", "blob:", "about:")) or (
                    _port_ok(req_url) and _host_ok(urlparse(req_url).hostname or "")
                ):
                    route.continue_()  # type: ignore[attr-defined]
                else:
                    route.abort()  # type: ignore[attr-defined]

            page.route("**/*", guard)
            page.goto(url, wait_until="domcontentloaded", timeout=RENDER_TIMEOUT_MS)
            try:
                page.wait_for_load_state("networkidle", timeout=3_000)
            except Exception:  # noqa: BLE001 - busy pages never go idle; the DOM so far is enough
                pass
            try:
                if page.evaluate(_CONSENT_CLICK_JS):
                    page.wait_for_timeout(700)
            except Exception:  # noqa: BLE001 - the click may navigate; keep what is there
                pass
            page.evaluate(_CONSENT_JS)
            return page.url + "\n" + page.content()[:MAX_BYTES]
        finally:
            ctx.close()

    def render(self, url: str, timeout: float = 30.0, priority: int = 0) -> tuple[str, str]:
        """(final url, DOM) or ('', '') when no browser is available or the page failed.

        priority 0 = the firm on screen, 1 = background warm-up (served after every priority-0 job)."""
        if not self.available:
            return "", ""
        self._ensure_started()
        fut: Future = Future()
        with _lock:
            self._seq += 1
            seq = self._seq
        self._q.put((priority, seq, url, fut))
        try:
            out = fut.result(timeout=timeout)
        except Exception:  # noqa: BLE001 - timeout: fall back to the raw copy
            return "", ""
        if not out:
            return "", ""
        final, _, dom = out.partition("\n")
        # the page navigated somewhere internal; page.route never sees redirect hops, so check here
        if not _port_ok(final) or not _host_ok(urlparse(final).hostname or ""):
            return "", ""
        return final, dom


_renderer = _Renderer()


def render_dom(url: str, priority: int = 0, domain: str = "") -> str:
    """DOM after scripts ran (headless Chromium via Playwright), consent layers removed; '' when no
    browser is available (e.g. on Fly) or the page fails, the caller then uses the raw HTML.
    With domain: '' when the page navigated off the firm's site."""
    final, dom = _renderer.render(url, priority=priority)
    if domain and dom and not same_firm(final, domain):
        return ""
    return dom


def _blocks_framing(headers: httpx.Headers) -> Optional[str]:
    xfo = headers.get("x-frame-options", "").strip().lower()
    if xfo:
        return f"x-frame-options {xfo}"
    for csp in headers.get_list("content-security-policy"):
        m = re.search(r"frame-ancestors([^;]*)", csp, re.I)
        if m and "*" not in m.group(1).split():
            return "csp frame-ancestors"
    return None


def _is_public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global or ip.is_multicast:  # private, loopback, link-local, CGNAT 100.64/10, reserved
            return False
    return True


_host_ok_cache: dict[str, bool] = {}

# Web ports only. The hostname check resolves DNS once, httpx and Chromium resolve again, so a
# rebinding domain could still land on 127.0.0.1; with the port pinned to 80/443 that lands on
# nothing (the suite modules listen on 8080-8085). Roman 10.12.2026, ALLEX-only logins.
_WEB_PORTS = (80, 443)


def _port_ok(url: str) -> bool:
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and (parsed.port is None or parsed.port in _WEB_PORTS)
    except ValueError:  # malformed port
        return False


def _host_ok(host: str) -> bool:
    """Cached public-host check for redirect hops and the headless browser's requests."""
    host = (host or "").lower()
    if not host:
        return False
    with _lock:
        if host in _host_ok_cache:
            return _host_ok_cache[host]
    ok = _is_public_host(host)
    with _lock:
        _host_ok_cache[host] = ok
    return ok


class _BlockedHost(httpx.HTTPError):
    pass


def _check_request(request: httpx.Request) -> None:
    """httpx hook: runs for the first request and every redirect hop."""
    if not _port_ok(str(request.url)):
        raise _BlockedHost(f"non-web port {request.url.port}")
    if not _host_ok(request.url.host):
        raise _BlockedHost(f"non-public host {request.url.host}")


def known_domain(db_path: Path, domain: str) -> Optional[str]:
    """The normalized domain if company_records holds it (www / scheme ignored), else None."""
    d = normalize_domain(domain)
    if not d:
        return None
    uri = f"file:{db_path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        row = conn.execute(
            "SELECT 1 FROM company_records WHERE lower(domain) IN (?, ?) LIMIT 1",
            (d, "www." + d),
        ).fetchone()
    finally:
        conn.close()
    return d if row else None


def fetch_site(domain: str, refresh: bool = False, priority: int = 0) -> SiteFetch:
    """Fetch the homepage of a (known) domain once; cached for CACHE_TTL_SEC."""
    now = time.time()
    with _lock:
        hit = _cache.get(domain)
        if hit and not refresh and now - hit.fetched_at < (hit.ttl or CACHE_TTL_SEC):
            return hit
    res = _fetch(domain, priority)
    res.fetched_at = now
    with _lock:
        _cache[domain] = res
    return res


def _fetch(domain: str, priority: int = 0) -> SiteFetch:
    if not _is_public_host(domain) and not _is_public_host("www." + domain):
        return SiteFetch("error", "", "host not resolvable or not public")
    last_err = ""
    for start in (f"https://{domain}/", f"https://www.{domain}/", f"http://{domain}/"):
        for verify in (True, False):
            try:
                with httpx.Client(
                    follow_redirects=True,
                    timeout=FETCH_TIMEOUT_SEC,
                    verify=verify,
                    event_hooks={"request": [_check_request, _firm_hook(domain)]},
                    headers={
                        "User-Agent": USER_AGENT,
                        "Accept-Language": "de,en;q=0.8",
                    },
                ) as client:
                    resp = client.get(start)
                final = str(resp.url)
                host = urlparse(final).hostname or ""
                if not _port_ok(final) or not _host_ok(host):
                    return SiteFetch("error", "", "redirect to a non-public host")
                if not same_firm(final, domain):
                    return SiteFetch("error", "", "redirect to another site")
                if resp.status_code >= 400:
                    last_err = f"http {resp.status_code}"
                    break
                ctype = resp.headers.get("content-type", "")
                if "html" not in ctype.lower():
                    return SiteFetch("error", final, f"not html ({ctype[:40]})")
                html = resp.text[:MAX_BYTES]
                reason = _blocks_framing(resp.headers)
                if not reason and not verify:
                    reason = "certificate invalid"
                if not reason and final.startswith("http://"):
                    reason = "http only (mixed content on https)"
                if reason:
                    rendered = render_dom(final, priority, domain)
                    # no render (busy / no browser): raw copy, kept only briefly so a later visit renders
                    return SiteFetch(
                        "proxy", final, reason, html=rendered or html, ttl=0 if rendered else 60,
                        pages=page_links(rendered or html, final, domain),
                    )
                # the home HTML is kept: the pane shows every site as a copy through the proxy (11.12)
                return SiteFetch("direct", final, "", html=html, pages=page_links(html, final, domain))
            except _OffSite:
                return SiteFetch("error", "", "redirect to another site")
            except httpx.HTTPError as exc:
                last_err = type(exc).__name__
                err = repr(exc).upper()
                if verify and ("SSL" in err or "CERTIFICATE" in err):
                    continue  # retry this URL without certificate check
                break
    return SiteFetch("error", "", last_err or "unreachable")


def _ambiguous_url(url: str) -> bool:
    """Browsers read a backslash as a slash and drop user info, Python does not: in
    'https://evil.com\\@firm.de/' Python sees the host firm.de, a browser opens evil.com. Such URLs are refused."""
    if "\\" in url or any(ord(ch) < 32 for ch in url):
        return True
    try:
        return "@" in urlparse(url).netloc
    except ValueError:
        return True


def same_site(url: str, domain: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host == domain or host.endswith("." + domain)


# second-level labels under which the registrable name sits one label deeper (co.uk, com.au, or.at)
_SLD = {"co", "com", "org", "net", "ac", "gov", "or", "ne", "gv", "edu"}


def _registrable(host: str) -> str:
    labels = [x for x in (host or "").lower().strip(".").split(".") if x]
    if len(labels) >= 3 and labels[-2] in _SLD and len(labels[-1]) == 2:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def same_firm(url: str, domain: str) -> bool:
    """A redirect target the proxy may follow: the firm's own registrable domain (www and subdomains
    included). Anything else is an open redirect through the ALLEX origin (review 11.12.2026)."""
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    base = _registrable(domain)
    return bool(host and base) and (host == base or host.endswith("." + base))


class _OffSite(httpx.HTTPError):
    pass


def _firm_hook(domain: str):  # noqa: ANN202 - httpx request hook
    def hook(request: httpx.Request) -> None:
        if not same_firm(str(request.url), domain):
            raise _OffSite(f"redirect to another site {request.url.host}")

    return hook


# pages Roman opens first when judging a firm: who owns and runs it, how to reach it, what it does
_PAGE_FIRST = (
    re.compile(r"impressum|imprint|legal notice", re.I),
    re.compile(r"kontakt|contact|ansprechpartner", re.I),
    re.compile(r"über uns|ueber.uns|uber.uns|about|unternehmen|firma|wir über|team|geschichte|historie", re.I),
    re.compile(r"leistung|service|produkt|sortiment|portfolio|angebot", re.I),
)
_ASSET_RE = re.compile(
    r"\.(?:pdf|jpe?g|png|gif|svg|webp|zip|docx?|xlsx?|pptx?|mp4|mp3|ics|vcf)$", re.I
)
# shop and account plumbing: never what Roman is looking for
_PAGE_SKIP = re.compile(
    r"passwort|password|registrier|\bregister\b|anmelden|login|log-in|logout|abmelden|mein.konto|my.account|"
    r"warenkorb|\bcart\b|checkout|\bkasse\b|wunschzettel|wunschliste|wishlist|merkzettel|\bcompare\b",
    re.I,
)
MAX_PAGES = 60


class _LinkParser(HTMLParser):
    """<a href> with its visible text (title / aria-label / img alt when the link has no text)."""

    _SKIP = {"script", "style", "noscript", "template", "svg"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: Optional[str] = None
        self._text: list[str] = []
        self._alt = ""
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag in self._SKIP:
            self._skip += 1
        elif tag == "a":
            self._close()
            self._href = a.get("href", "")
            self._text = []
            self._alt = a.get("title") or a.get("aria-label") or ""
        elif tag == "img" and self._href is not None and not self._alt:
            self._alt = a.get("alt", "")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag == "a":
            self._close()

    def handle_data(self, data: str) -> None:
        if self._href is not None and not self._skip:
            self._text.append(data)

    def _close(self) -> None:
        if self._href is not None:
            label = " ".join("".join(self._text).split()) or " ".join(self._alt.split())
            self.links.append((self._href, label))
        self._href = None

    def close(self) -> None:
        super().close()
        self._close()


def page_links(html: str, base_url: str, domain: str) -> tuple[tuple[str, str], ...]:
    """The site's own pages linked from this page, as (label, url): home first, then Impressum, contact,
    about / team, services, then the rest in page order; one entry per URL and per label, files skipped.

    For the page picker in the site view: menus of the static copy need scripts and do not open there."""
    if not html or not base_url:
        return ()
    parser = _LinkParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # noqa: BLE001 - broken markup: whatever was parsed so far
        pass
    home = urljoin(base_url, "/")
    seen_url = {home.rstrip("/").lower()}
    seen_label = {"startseite", "home"}
    found: list[tuple[str, str]] = []
    for href, label in parser.links:
        href = (href or "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
            continue
        if _ambiguous_url(href):
            continue
        url = urljoin(base_url, href).split("#", 1)[0]
        if (
            _ambiguous_url(url)
            or not _port_ok(url)
            or not same_site(url, domain)
            or _ASSET_RE.search(urlparse(url).path)
        ):
            continue
        label = label[:60].strip()
        key_url, key_label = url.rstrip("/").lower(), label.lower()
        if len(label) < 2 or key_url in seen_url or key_label in seen_label:
            continue
        if _PAGE_SKIP.search(f"{label} {urlparse(url).path}"):
            continue
        seen_url.add(key_url)
        seen_label.add(key_label)
        found.append((label, url))

    def rank(item: tuple[int, tuple[str, str]]) -> tuple[int, int]:
        i, (label, url) = item
        text = f"{label} {urlparse(url).path}"
        first = next((k for k, rx in enumerate(_PAGE_FIRST) if rx.search(text)), len(_PAGE_FIRST))
        return first, i

    ordered = [p for _, p in sorted(enumerate(found), key=rank)]
    return (("Startseite", home),) + tuple(ordered[: MAX_PAGES - 1])


def fetch_page(domain: str, url: str, render: bool = True) -> SiteFetch:
    """A page inside a proxied site (link clicked in the copy), cached per URL. render=False: the plain
    HTML (sites that allow framing need no browser render, and it keeps the pane fast)."""
    if not url.startswith(("http://", "https://")) or _ambiguous_url(url) or not same_site(url, domain):
        return SiteFetch("error", "", "not a page of this site")
    if not _port_ok(url):
        return SiteFetch("error", "", "not a web port")
    host = urlparse(url).hostname or ""
    if not _is_public_host(host):
        return SiteFetch("error", "", "host not public")
    now = time.time()
    with _lock:
        hit = _page_cache.get(url)
        if hit and now - hit.fetched_at < CACHE_TTL_SEC:
            return hit
    final, dom = _renderer.render(url) if render else ("", "")
    if not dom:
        try:
            with httpx.Client(follow_redirects=True, timeout=FETCH_TIMEOUT_SEC, verify=False,
                              event_hooks={'request': [_check_request, _firm_hook(domain)]},
                              headers={"User-Agent": USER_AGENT, "Accept-Language": "de,en;q=0.8"}) as client:
                resp = client.get(url)
            final, dom = str(resp.url), resp.text[:MAX_BYTES]
            if resp.status_code >= 400:
                return SiteFetch("error", final, f"http {resp.status_code}")
        except _OffSite:
            return SiteFetch("error", "", "redirect to another site")
        except httpx.HTTPError as exc:
            return SiteFetch("error", "", type(exc).__name__)
    if not _port_ok(final) or not _is_public_host(urlparse(final).hostname or ""):
        return SiteFetch("error", "", "redirect to a non-public host")
    if not same_firm(final, domain):
        return SiteFetch("error", "", "redirect to another site")
    res = SiteFetch("proxy", final or url, "page", html=dom, fetched_at=now)
    with _lock:
        _page_cache[url] = res
    return res


_FORM_ACTION_RE = re.compile(r"""<form\b([^>]*?)\saction\s*=\s*(["'])(.*?)\2""", re.I | re.S)
_A_HREF_RE = re.compile(r"""<a\b([^>]*?)\shref\s*=\s*(["'])(.*?)\2""", re.I | re.S)


def _rewrite_links(html: str, base_url: str, domain: str, proxy_prefix: str) -> str:
    """Links within the site -> back through the proxy (same frame); other sites -> new tab."""

    def sub(m: re.Match) -> str:
        attrs, href = m.group(1), _html.unescape(m.group(3)).strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
            return m.group(0)
        absolute = urljoin(base_url, href)
        if same_site(absolute, domain) and proxy_prefix and not _ambiguous_url(absolute):
            target = f"{proxy_prefix}?domain={quote(domain)}&url={quote(absolute, safe='')}"
            return f'<a target="_self"{attrs} href="{_html.escape(target)}"'
        return f'<a target="_blank" rel="noopener"{attrs} href="{_html.escape(absolute)}"'

    html = _A_HREF_RE.sub(sub, html)

    # forms (search, contact) post to the site itself: open in a new tab, never through the proxy
    def form(m: re.Match) -> str:
        action = _html.unescape(m.group(3)).strip()
        return f'<form target="_blank"{m.group(1)} action="{_html.escape(urljoin(base_url, action))}"'

    return _FORM_ACTION_RE.sub(form, html)


_SCRIPT_RE = re.compile(r"<script\b[^>]*>.*?</script\s*>", re.I | re.S)
_NOSCRIPT_RE = re.compile(r"</?noscript\b[^>]*>", re.I)
_ON_ATTR_RE = re.compile(
    r"""\s on[a-z]+ \s*=\s* (?: "[^"]*" | '[^']*' | [^\s>]+ )""", re.I | re.X
)
_META_CSP_RE = re.compile(
    r"<meta\b[^>]*http-equiv\s*=\s*[\"']?(?:content-security-policy|x-frame-options|refresh)[^>]*>",
    re.I,
)
_BASE_RE = re.compile(r"<base\b[^>]*>", re.I)
_HEAD_RE = re.compile(r"<head\b[^>]*>", re.I)


def proxy_html(fetch: SiteFetch, domain: str = "", proxy_prefix: str = "") -> str:
    """Static, script-free copy of the fetched page with a <base> pointing at the site.

    proxy_prefix = absolute URL of /api/site-proxy (with BASE_PATH); with it, links within the site
    stay inside the frame. Without it (tests), links keep pointing at the site."""
    html = fetch.html
    html = _SCRIPT_RE.sub("", html)
    html = _NOSCRIPT_RE.sub("", html)  # noscript content (often images) becomes visible
    html = _ON_ATTR_RE.sub("", html)
    html = _META_CSP_RE.sub("", html)
    html = _BASE_RE.sub("", html)
    # lazy images: a data-src after the placeholder src is ignored by browsers; put it first
    html = re.sub(
        r"<img\b([^>]*?)\sdata-(?:lazy-)?src\s*=\s*([\"'][^\"']+[\"'])",
        r"<img src=\2\1",
        html,
        flags=re.I,
    )
    if domain:
        html = _rewrite_links(html, fetch.url, domain, proxy_prefix)
    # text stays markable also on sites that forbid it by style (Roman 14.12: copy the name from the Impressum)
    base = (
        f'<base href="{_html.escape(fetch.url)}">'
        "<style>*{-webkit-user-select:text!important;user-select:text!important}</style>"
    )
    if _HEAD_RE.search(html):
        html = _HEAD_RE.sub(lambda m: m.group(0) + base, html, count=1)
    else:
        html = base + html
    return html  # no banner: Roman 11.12, no helper sentences

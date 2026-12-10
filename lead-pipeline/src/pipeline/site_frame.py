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


def render_dom(url: str, priority: int = 0) -> str:
    """DOM after scripts ran (headless Chromium via Playwright), consent layers removed; '' when no
    browser is available (e.g. on Fly) or the page fails, the caller then uses the raw HTML."""
    return _renderer.render(url, priority=priority)[1]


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
                    event_hooks={"request": [_check_request]},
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
                    rendered = render_dom(final, priority)
                    # no render (busy / no browser): raw copy, kept only briefly so a later visit renders
                    return SiteFetch("proxy", final, reason, html=rendered or html, ttl=0 if rendered else 60)
                return SiteFetch("direct", final, "")
            except httpx.HTTPError as exc:
                last_err = type(exc).__name__
                err = repr(exc).upper()
                if verify and ("SSL" in err or "CERTIFICATE" in err):
                    continue  # retry this URL without certificate check
                break
    return SiteFetch("error", "", last_err or "unreachable")


def same_site(url: str, domain: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host == domain or host.endswith("." + domain)


def fetch_page(domain: str, url: str) -> SiteFetch:
    """A page inside a proxied site (link clicked in the static copy): rendered, cached per URL."""
    if not url.startswith(("http://", "https://")) or not same_site(url, domain):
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
    final, dom = _renderer.render(url)
    if not dom:
        try:
            with httpx.Client(follow_redirects=True, timeout=FETCH_TIMEOUT_SEC, verify=False,
                              event_hooks={'request': [_check_request]},
                              headers={"User-Agent": USER_AGENT, "Accept-Language": "de,en;q=0.8"}) as client:
                resp = client.get(url)
            final, dom = str(resp.url), resp.text[:MAX_BYTES]
            if resp.status_code >= 400:
                return SiteFetch("error", final, f"http {resp.status_code}")
        except httpx.HTTPError as exc:
            return SiteFetch("error", "", type(exc).__name__)
    if not _port_ok(final) or not _is_public_host(urlparse(final).hostname or ""):
        return SiteFetch("error", "", "redirect to a non-public host")
    res = SiteFetch("proxy", final or url, "page", html=dom, fetched_at=now)
    with _lock:
        _page_cache[url] = res
    return res


_A_HREF_RE = re.compile(r"""<a\b([^>]*?)\shref\s*=\s*(["'])(.*?)\2""", re.I | re.S)


def _rewrite_links(html: str, base_url: str, domain: str, proxy_prefix: str) -> str:
    """Links within the site -> back through the proxy (same frame); other sites -> new tab."""

    def sub(m: re.Match) -> str:
        attrs, href = m.group(1), _html.unescape(m.group(3)).strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
            return m.group(0)
        absolute = urljoin(base_url, href)
        if same_site(absolute, domain) and proxy_prefix:
            target = f"{proxy_prefix}?domain={quote(domain)}&url={quote(absolute, safe='')}"
            return f'<a target="_self"{attrs} href="{_html.escape(target)}"'
        return f'<a target="_blank" rel="noopener"{attrs} href="{_html.escape(absolute)}"'

    return _A_HREF_RE.sub(sub, html)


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
    base = f'<base href="{_html.escape(fetch.url)}">'
    banner = (
        '<div style="position:fixed;bottom:0;left:0;right:0;z-index:2147483647;padding:4px 10px;'
        'font:12px Arial,sans-serif;background:rgba(0,0,0,.72);color:white">'
        "Static copy (the site blocks embedding): no scripts; links inside the site open here, other sites in a new tab</div>"
    )
    if _HEAD_RE.search(html):
        html = _HEAD_RE.sub(lambda m: m.group(0) + base, html, count=1)
    else:
        html = base + html
    return html + banner

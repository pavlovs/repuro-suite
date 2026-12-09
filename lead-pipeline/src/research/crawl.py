"""M40 T2: deep website crawler -> research.db `pages` and `crawl_runs`.

Per domain (sequential, 0.5-1 s between requests): robots.txt, homepage, sitemap(s), homepage
links; rank same-site URLs into keyword buckets (path and anchor text, DE and EN); fetch the top
N. Domains run in parallel (ThreadPoolExecutor); all DB writes happen on the main thread.
Never touches pipeline.db except a read-only selection query.
"""

from __future__ import annotations

import hashlib
import logging
import random
import re
import ssl
import statistics
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import unquote, urljoin, urlparse, urlunparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from src.config import settings
from src.research import db as rdb

logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(
    logging.WARNING
)  # one INFO line per request otherwise

# ---------------------------------------------------------------------------
# URL buckets
# ---------------------------------------------------------------------------

# Keywords are matched after normalize_for_match (lowercase, umlauts -> ae/oe/ue/ss, separators
# -> '-'). Hyphenated keywords match as substrings; keywords of 5+ chars match a token prefix;
# shorter ones match a whole token only (stk, mtk, iso, oem, vde ...).
BUCKET_KEYWORDS: dict[str, tuple[str, ...]] = {
    "impressum": ("impressum", "imprint", "legal-notice", "mentions-legales"),
    "datenschutz": ("datenschutz", "privacy", "data-protection", "dsgvo"),
    "jobs": (
        "karriere",
        "jobs",
        "job",
        "stellen",
        "stellenangebote",
        "career",
        "careers",
    ),
    "news": ("news", "aktuelles", "aktuell", "presse", "press", "blog", "neuigkeiten"),
    "references": (
        "referenzen",
        "referenz",
        "kunden",
        "projekte",
        "references",
        "customers",
        "projects",
        "case-studies",
    ),
    "partners": (
        "partner",
        "hersteller",
        "marken",
        "brands",
        "lieferanten",
        "manufacturers",
    ),
    "certifications": (
        "zertifikat",
        "zertifikate",
        "zertifizierung",
        "zertifizierungen",
        "qualitaet",
        "iso",
        "quality",
        "qualitaetsmanagement",
        "certificates",
        "certification",
    ),
    "manufacturing": (
        "oem",
        "odm",
        "auftragsfertigung",
        "lohnfertigung",
        "contract-manufacturing",
        "fertigung",
        "produktion",
        "manufacturing",
        "ems",
        "cdmo",
        "cmo",
        "production",
    ),
    "services": (
        "leistungen",
        "dienstleistungen",
        "services",
        "leistungsspektrum",
        "loesungen",
        "solutions",
    ),
    "device_service": (
        "service",
        "wartung",
        "instandhaltung",
        "reparatur",
        "stk",
        "mtk",
        "sicherheitstechnische",
        "messtechnische",
        "pruefung",
        "pruefungen",
        "dguv",
        "vde",
        "maintenance",
        "repair",
        "kundendienst",
    ),
    "products": (
        "produkte",
        "products",
        "sortiment",
        "produktuebersicht",
        "portfolio",
        "katalog",
    ),
    "locations": (
        "standorte",
        "standort",
        "niederlassungen",
        "niederlassung",
        "locations",
        "filialen",
    ),
    "industries": ("branchen", "maerkte", "industries", "markets", "zielgruppen"),
    "about": (
        "unternehmen",
        "ueber-uns",
        "uber-uns",
        "ueberuns",
        "about",
        "about-us",
        "geschichte",
        "historie",
        "team",
        "philosophie",
        "firmenprofil",
        "profil",
        "company",
        "wir-ueber-uns",
        "wer-wir-sind",
        "history",
    ),
}
# Classification order: legal pages first, then the narrow buckets before the broad ones.
CLASSIFY_ORDER: tuple[str, ...] = (
    "impressum",
    "datenschutz",
    "jobs",
    "news",
    "references",
    "partners",
    "certifications",
    "manufacturing",
    "services",
    "device_service",
    "products",
    "locations",
    "industries",
    "about",
)
# Crawl priority (round robin) and per-bucket caps. home and impressum always take one slot each.
CRAWL_ORDER: tuple[str, ...] = (
    "about",
    "products",
    "services",
    "device_service",
    "manufacturing",
    "references",
    "partners",
    "certifications",
    "locations",
    "industries",
    "jobs",
    "news",
    "other",
)
BUCKET_CAPS: dict[str, int] = {
    "about": 2,
    "products": 3,
    "services": 2,
    "device_service": 3,
    "manufacturing": 3,
    "references": 2,
    "partners": 2,
    "certifications": 1,
    "locations": 1,
    "industries": 1,
    "jobs": 1,
    "news": 2,
    "other": 1,
}

SKIP_KEYWORDS: tuple[str, ...] = (
    "agb",
    "cookie",
    "cookies",
    "login",
    "anmelden",
    "anmeldung",
    "logout",
    "register",
    "registrieren",
    "account",
    "konto",
    "mein-konto",
    "warenkorb",
    "cart",
    "checkout",
    "kasse",
    "search",
    "suche",
    "wishlist",
    "merkzettel",
    "terms",
    "nutzungsbedingungen",
    "widerruf",
    "versand",
    "zahlung",
    "wp-login",
    "wp-admin",
    "wp-json",
    "wp-content",
    "feed",
    "tag",
    "author",
)
BINARY_EXT_RE = re.compile(
    r"\.(pdf|jpe?g|png|gif|svg|webp|bmp|ico|tiff?|zip|rar|7z|gz|tgz|docx?|xlsx?|pptx?|odt|mp[34]|mov|avi|"
    r"wmv|css|js|json|xml|txt|eps|dwg|dxf|stp|step|exe|dmg|msi|apk|woff2?|ttf)$",
    re.IGNORECASE,
)
_FOREIGN_LANG = {
    "fr",
    "it",
    "es",
    "nl",
    "pl",
    "cs",
    "cz",
    "ru",
    "zh",
    "cn",
    "ja",
    "jp",
    "tr",
    "pt",
    "sv",
    "da",
    "hu",
    "ro",
    "sk",
    "sl",
    "hr",
    "ar",
    "ko",
    "fi",
    "no",
    "el",
    "bg",
    "uk",
    "lt",
    "lv",
    "et",
}
_LANG_SEG_RE = re.compile(r"^([a-z]{2})(?:[-_][a-z]{2})?$")
_TWO_LEVEL_SUFFIXES = {
    "co.uk",
    "org.uk",
    "ac.uk",
    "gov.uk",
    "co.at",
    "or.at",
    "ac.at",
    "gv.at",
    "com.au",
    "net.au",
    "co.jp",
    "co.nz",
    "com.br",
    "com.cn",
    "com.tr",
    "com.pl",
    "co.za",
}


def normalize_for_match(s: str) -> str:
    """Lowercase, URL-decode, umlauts to ASCII digraphs, separators to '-'."""
    s = unquote(s).lower()
    for a, b in (
        ("ä", "ae"),
        ("ö", "oe"),
        ("ü", "ue"),
        ("ß", "ss"),
        ("é", "e"),
        ("è", "e"),
    ):
        s = s.replace(a, b)
    s = re.sub(r"[\s_]+", "-", s)
    return s


def _tokens(s: str) -> list[str]:
    return [t for t in re.split(r"[/\-.&,+|:]+", s) if t]


def _kw_hit(kw: str, s: str, toks: list[str]) -> bool:
    if "-" in kw:
        return kw in s
    if len(kw) >= 5:
        return any(t.startswith(kw) for t in toks)
    return kw in toks


def _match_bucket(s: str, order: tuple[str, ...] = CLASSIFY_ORDER) -> Optional[str]:
    toks = _tokens(s)
    for bucket in order:
        if any(_kw_hit(kw, s, toks) for kw in BUCKET_KEYWORDS[bucket]):
            return bucket
    return None


def registrable_domain(host: str) -> str:
    """'shop.www.foo.co.at' -> 'foo.co.at'; 'www.foo.de' -> 'foo.de'. Small built-in suffix list."""
    host = (host or "").lower().strip(".")
    parts = host.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in _TWO_LEVEL_SUFFIXES:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def same_brand(host_a: str, host_b: str) -> bool:
    """Same second-level label on another TLD (meierhofer.de vs meierhofer.com)."""
    a = registrable_domain(host_a).split(".")[0]
    b = registrable_domain(host_b).split(".")[0]
    return bool(a) and a == b


def skip_reason(url: str) -> Optional[str]:
    """Why a same-site URL is never crawled (None = crawlable)."""
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        return "scheme"
    path = p.path or "/"
    if BINARY_EXT_RE.search(path):
        return "binary"
    segs = [x for x in path.lower().split("/") if x]
    if segs:
        m = _LANG_SEG_RE.match(segs[0])
        if m and m.group(1) in _FOREIGN_LANG:
            return "foreign_language"
    if is_trashed(path):
        return "skip_keyword"
    s = normalize_for_match(path)
    toks = _tokens(s)
    if any((kw in s) if "-" in kw else (kw in toks) for kw in SKIP_KEYWORDS):
        return "skip_keyword"  # whole tokens only: 'kasse' must not match 'kassel'

    return None


# Section buckets: a path segment anywhere in the URL decides (/job/quality-manager is a job ad).
_SECTION_BUCKETS: tuple[str, ...] = ("impressum", "datenschutz", "jobs", "news")


def classify_url(url: str, anchor: str = "") -> str:
    """Bucket for a URL: section segments (jobs, news, legal) anywhere in the path, then the last
    path segment, then the anchor text, then the full path."""
    path = urlparse(url).path or "/"
    segs = [x for x in path.split("/") if x]
    if not segs:
        return "home"
    for seg in segs[:-1]:
        b = _match_bucket(normalize_for_match(seg), _SECTION_BUCKETS)
        if b:
            return b
    last = re.sub(r"\.(html?|php|aspx?|jsp)$", "", segs[-1], flags=re.IGNORECASE)
    for candidate in (last, anchor, path):
        if not candidate:
            continue
        b = _match_bucket(normalize_for_match(candidate))
        if b:
            return b
    return "other"


_DROP_TAGS = [
    "script",
    "style",
    "noscript",
    "iframe",
    "svg",
    "template",
    "button",
    "select",
]
_CHROME_TAGS = ["nav", "footer", "header", "aside"]


def html_to_text(html: str) -> str:
    """Visible page text: title and meta description first, then <main> when it holds the content,
    else the body without nav / header / footer / aside. A chrome element that wraps most of the
    page (broken markup, e.g. wild.at nests <main> inside <header>) is kept."""
    if not html:
        return ""
    soup = BeautifulSoup(re.sub(r"<br\s*/?>", " ", html, flags=re.IGNORECASE), "lxml")
    head: list[str] = []
    if soup.title and soup.title.string:
        head.append(soup.title.string.strip())
    md = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    if md and md.get("content"):
        head.append(str(md["content"]).strip())
    for t in soup.find_all(_DROP_TAGS):
        t.decompose()
    root = soup.body or soup
    main = soup.find("main") or soup.find(attrs={"role": "main"})
    if main is not None and len(main.get_text(" ", strip=True)) >= 200:
        root = main
    else:
        total = len(root.get_text(" ", strip=True)) or 1
        for t in list(root.find_all(_CHROME_TAGS)):
            if getattr(t, "decomposed", False):
                continue
            if (
                t.find("main") is not None
                or len(t.get_text(" ", strip=True)) > 0.5 * total
            ):
                continue
            t.decompose()
    body = " ".join(root.get_text(" ").split())
    lead = " | ".join(h for h in head if h)
    return f"{lead}\n{body}" if lead and body else (lead or body)


def is_trashed(url: str) -> bool:
    return "__trashed" in url


def canonical_url(url: str) -> str:
    """Drop fragment and query, keep scheme/host/path; strip trailing slash except root."""
    p = urlparse(url)
    path = p.path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    return urlunparse((p.scheme.lower(), (p.hostname or "").lower(), path, "", "", ""))


@dataclass
class Candidate:
    url: str
    anchor: str
    source: str  # "home" (homepage link) or "sitemap"
    bucket: str = ""

    @property
    def depth(self) -> int:
        return len([x for x in urlparse(self.url).path.split("/") if x])


def rank_candidates(
    candidates: list[Candidate], max_pages: int, caps: Optional[dict[str, int]] = None
) -> tuple[list[Candidate], Optional[Candidate], Optional[Candidate]]:
    """Pick the crawl list: (content pages, impressum, datenschutz).

    `max_pages` includes the homepage and the impressum slot. Content pages are taken round robin
    over CRAWL_ORDER, each bucket capped, homepage links before sitemap URLs, shallow before deep.
    """
    caps = caps or BUCKET_CAPS
    by_bucket: dict[str, list[Candidate]] = {}
    seen: set[str] = set()
    for c in candidates:
        if c.url in seen:
            continue
        seen.add(c.url)
        c.bucket = c.bucket or classify_url(c.url, c.anchor)
        by_bucket.setdefault(c.bucket, []).append(c)
    for lst in by_bucket.values():
        lst.sort(
            key=lambda c: (0 if c.source == "home" else 1, c.depth, len(c.url), c.url)
        )
    impressum = (by_bucket.get("impressum") or [None])[0]
    datenschutz = (by_bucket.get("datenschutz") or [None])[0]
    # 'other' only from homepage links: a sitemap can list thousands of product detail pages
    by_bucket["other"] = [c for c in by_bucket.get("other", []) if c.source == "home"]
    slots = max(0, max_pages - 1 - (1 if impressum else 0))
    picked: list[Candidate] = []
    taken = {b: 0 for b in CRAWL_ORDER}
    progress = True
    while len(picked) < slots and progress:
        progress = False
        for b in CRAWL_ORDER:
            if len(picked) >= slots:
                break
            lst = by_bucket.get(b, [])
            if taken[b] < min(caps.get(b, 1), len(lst)):
                picked.append(lst[taken[b]])
                taken[b] += 1
                progress = True
    return picked, impressum, datenschutz


# ---------------------------------------------------------------------------
# Discovery parsing (pure functions, tested on fixtures)
# ---------------------------------------------------------------------------


def extract_links(html: str, base_url: str) -> list[tuple[str, str]]:
    """All <a href> links of a page as (absolute canonical URL, anchor text). Nav and footer included."""
    soup = BeautifulSoup(html, "lxml")
    out: list[tuple[str, str]] = []
    for a in soup.find_all("a", href=True):
        href = str(a.get("href", "")).strip()
        if not href or href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        absolute = urljoin(base_url, href)
        anchor = " ".join(a.get_text(" ", strip=True).split())[:80]
        if not anchor:
            anchor = str(a.get("title", "") or a.get("aria-label", ""))[:80]
        out.append((canonical_url(absolute), anchor))
    return out


def parse_sitemap(xml_text: str) -> tuple[list[str], list[str]]:
    """Return (page URLs, child sitemap URLs) from a urlset or sitemapindex document."""
    pages: list[str] = []
    children: list[str] = []
    try:
        root = ET.fromstring(xml_text.strip().encode("utf-8"))
    except ET.ParseError:
        # tolerate broken XML: regex over <loc>
        locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml_text, re.IGNORECASE)
        if re.search(r"<sitemapindex", xml_text, re.IGNORECASE):
            return [], locs
        return locs, []
    tag = root.tag.rsplit("}", 1)[-1].lower()
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1].lower() == "loc" and el.text:
            (children if tag == "sitemapindex" else pages).append(el.text.strip())
    return pages, children


def parse_robots(text: str) -> RobotFileParser:
    rp = RobotFileParser()
    rp.parse(text.splitlines())
    return rp


def _allow_all() -> RobotFileParser:
    return parse_robots("User-agent: *\nDisallow:\n")


def _disallow_all() -> RobotFileParser:
    return parse_robots("User-agent: *\nDisallow: /\n")


ROBOTS_AGENT = "RepuroResearchBot"


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

MOJIBAKE_ASCII_RATIO_MIN = 0.40
MAX_REQUEST_SECONDS = 30.0  # review: total wall time per request (slow-drip servers)


class RequestTooSlow(Exception):
    """A response took longer than MAX_REQUEST_SECONDS in total."""


MAX_BODY_BYTES = 5 * 1024 * 1024  # review 9: never hold more than ~5 MB of one response


def _ascii_ratio_best(s: str, window: int = 1500, scan_chars: int = 12000) -> float:
    """Highest ASCII-letter ratio over windows (port of ../classifier/scrape.py guard)."""
    if not s:
        return 0.0
    best = 0.0
    for start in range(0, min(len(s), scan_chars), window):
        win = s[start : start + window]
        if not win:
            break
        r = sum(1 for c in win if ("a" <= c <= "z") or ("A" <= c <= "Z")) / len(win)
        best = max(best, r)
    return best


def decode_body(raw: bytes, content_type: str = "") -> Optional[str]:
    """Decode HTML bytes: header charset, meta charset, utf-8, cp1252, latin-1; best ASCII-letter ratio.

    None = every variant looks like mojibake (ported from ../classifier/scrape.py _decode_response).
    """
    if not raw:
        return ""
    # strict UTF-8 first: if non-ASCII bytes decode as UTF-8 the page is UTF-8, whatever the header says
    cands: list[str] = ["utf-8"]
    m = re.search(r"charset=([\w\-]+)", content_type or "", re.IGNORECASE)
    if m:
        cands.append(m.group(1).lower())
    mm = re.search(rb"<meta[^>]+charset=[\"']?([\w\-]+)", raw[:4096], re.IGNORECASE)
    if mm:
        cands.append(mm.group(1).decode("ascii", "ignore").lower())
    for c in ("utf-8", "cp1252", "iso-8859-15", "iso-8859-1"):
        if c not in cands:
            cands.append(c)
    best_text: Optional[str] = None
    best_ratio = -1.0
    for enc in cands:
        try:
            txt = raw.decode(enc, errors="strict")
        except (LookupError, UnicodeDecodeError):
            try:
                txt = raw.decode(enc, errors="replace")
            except LookupError:
                continue
            # a lossy decode only wins if nothing strict works
            ratio = _ascii_ratio_best(txt) - 0.05
        else:
            ratio = _ascii_ratio_best(txt)
            if ratio >= MOJIBAKE_ASCII_RATIO_MIN:
                return txt  # first strict, clean decoding in priority order
        if ratio > best_ratio:
            best_ratio, best_text = ratio, txt
    if best_text is None or best_ratio < MOJIBAKE_ASCII_RATIO_MIN:
        return None
    return best_text


@dataclass
class FetchResult:
    url: str  # final URL after redirects
    status: Optional[int]
    content_type: str = ""
    text: Optional[str] = None  # decoded body (None when not fetched / not decodable)
    raw: bytes = b""  # body bytes (2xx/3xx only); robots.txt is decoded from these
    error: str = (
        ""  # dns, connect, timeout, ssl, http_<code>, not_html, mojibake, request
    )


FetchFn = Callable[[str], FetchResult]

_DNS_HINTS = (
    "getaddrinfo",
    "Name or service not known",
    "nodename nor servname",
    "NXDOMAIN",
    "11001",
)

_ssl_ctx = ssl.create_default_context()
if hasattr(ssl, "VERIFY_X509_PARTIAL_CHAIN"):
    _ssl_ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN


class HttpFetcher:
    """httpx fetcher with the generic research UA; one instance per domain worker."""

    def __init__(self, timeout: float = settings.RESEARCH_TIMEOUT_SEC) -> None:
        headers = {
            "User-Agent": settings.RESEARCH_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.5",
            "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate",  # no br: no brotli decoder guaranteed (classifier T004)
        }
        self._client = httpx.Client(
            headers=headers, timeout=timeout, follow_redirects=True, verify=_ssl_ctx
        )
        self._noverify = httpx.Client(
            headers=headers, timeout=timeout, follow_redirects=True, verify=False
        )  # noqa: S501

    def close(self) -> None:
        self._client.close()
        self._noverify.close()

    @staticmethod
    def _get(client: httpx.Client, url: str) -> tuple[str, int, str, bytes]:
        """GET with the body capped at MAX_BODY_BYTES (streamed, decompressed)."""
        t0 = time.monotonic()
        with client.stream("GET", url) as r:
            buf = bytearray()
            if r.status_code < 400:
                for chunk in r.iter_bytes():
                    if time.monotonic() - t0 > MAX_REQUEST_SECONDS:
                        raise RequestTooSlow(url)
                    buf += chunk
                    if len(buf) >= MAX_BODY_BYTES:
                        logger.info("%s: body capped at %d bytes", url, MAX_BODY_BYTES)
                        break
            return (
                str(r.url),
                r.status_code,
                r.headers.get("content-type", ""),
                bytes(buf[:MAX_BODY_BYTES]),
            )

    def __call__(self, url: str) -> FetchResult:
        try:
            try:
                final, status, ctype, body = self._get(self._client, url)
            except httpx.ConnectError as e:
                if "SSL" in str(e) or "certificate" in str(e).lower():
                    final, status, ctype, body = self._get(self._noverify, url)
                else:
                    raise
        except httpx.ConnectError as e:
            err = "dns" if any(h in str(e) for h in _DNS_HINTS) else "connect"
            return FetchResult(url, None, error=err)
        except (httpx.TimeoutException, RequestTooSlow):
            return FetchResult(url, None, error="timeout")
        except (
            httpx.RequestError,
            httpx.InvalidURL,
            httpx.DecodingError,
            ValueError,
        ) as e:
            logger.debug("request error %s: %s", url, e)
            return FetchResult(url, None, error="request")
        if status >= 400:
            return FetchResult(final, status, ctype, error=f"http_{status}")
        text = decode_body(body, ctype)
        if text is None:
            return FetchResult(final, status, ctype, error="mojibake", raw=body)
        return FetchResult(final, status, ctype, text=text, raw=body)


# ---------------------------------------------------------------------------
# Crawl one domain
# ---------------------------------------------------------------------------


@dataclass
class PageRow:
    url: str
    page_kind: str
    http_status: Optional[int]
    text: Optional[str]

    @property
    def text_chars(self) -> int:
        return len(self.text or "")

    @property
    def content_hash(self) -> Optional[str]:
        return (
            hashlib.sha1(self.text.encode("utf-8")).hexdigest() if self.text else None
        )


@dataclass
class CrawlResult:
    domain: str
    started_at: str
    finished_at: str = ""
    final_domain: str = ""
    status: str = "failed"
    error: str = ""
    pages_found: int = 0
    pages: list[PageRow] = field(default_factory=list)

    @property
    def pages_saved(self) -> int:
        return sum(1 for p in self.pages if p.text)

    @property
    def chars_saved(self) -> int:
        return sum(p.text_chars for p in self.pages)


@dataclass
class CrawlSummary:
    """What crawl_cmd keeps per domain after the pages are saved (no page text)."""

    domain: str
    status: str
    error: str
    pages_saved: int
    chars_saved: int


@dataclass
class CrawlConfig:
    max_pages: int = settings.RESEARCH_MAX_PAGES
    page_max_chars: int = settings.RESEARCH_PAGE_MAX_CHARS
    domain_max_chars: int = settings.RESEARCH_DOMAIN_MAX_CHARS
    impressum_max_chars: int = (
        5_000  # reserved inside domain_max_chars, never squeezed out
    )
    delay_min: float = settings.RESEARCH_DELAY_MIN_SEC
    delay_max: float = settings.RESEARCH_DELAY_MAX_SEC
    max_sitemaps: int = 4
    max_sitemap_urls: int = 3000
    domain_deadline_sec: float = 300.0


def _is_html(res: FetchResult) -> bool:
    ct = (res.content_type or "").lower()
    if ct and "html" not in ct:
        return False
    return bool(res.text) and "<" in (res.text or "")[:2000]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def crawl_domain(
    domain: str,
    fetch: FetchFn,
    cfg: Optional[CrawlConfig] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> CrawlResult:
    """Crawl one domain politely. Network only through `fetch`; no DB access."""
    cfg = cfg or CrawlConfig()
    res = CrawlResult(domain=domain, started_at=_now())
    t0 = time.monotonic()
    n_requests = 0
    crawl_delay = 0.0

    def get(url: str) -> FetchResult:
        nonlocal n_requests
        if n_requests:
            sleep(max(random.uniform(cfg.delay_min, cfg.delay_max), crawl_delay))
        n_requests += 1
        return fetch(url)

    def robots_for(origin: str) -> tuple[RobotFileParser, str]:
        """(parser, network error of the robots request or '').

        2xx/3xx: parse the body decoded leniently (no mojibake guard, review 5); an HTML soft-404
        allows all. 401/403: disallow all. Other 4xx: allow all. 5xx: disallow all (RFC 9309).
        """
        r = get(f"{origin}/robots.txt")
        if r.status and r.status < 400:
            body = r.raw.decode("utf-8", errors="replace") if r.raw else (r.text or "")
            if "<html" in body[:500].lower():
                return _allow_all(), ""
            return parse_robots(body), ""
        if r.status in (401, 403):
            logger.info("%s: robots.txt %s -> disallow all", origin, r.status)
            return _disallow_all(), ""
        if r.status and r.status >= 500:
            logger.info(
                "%s: robots.txt %s -> disallow all (RFC 9309)", origin, r.status
            )
            return _disallow_all(), ""
        return _allow_all(), r.error  # other 4xx / missing: allow all

    # 1) homepage: https, https://www., http, http://www.
    home: Optional[FetchResult] = None
    robots: Optional[RobotFileParser] = None
    robots_origin = ""
    errors: list[str] = []
    for origin in (
        f"https://{domain}",
        f"https://www.{domain}",
        f"http://{domain}",
        f"http://www.{domain}",
    ):
        rp, net_err = robots_for(origin)
        if net_err in ("dns", "connect"):
            errors.append(net_err)  # host unreachable: no point asking for the homepage
            continue
        if not rp.can_fetch(ROBOTS_AGENT, origin + "/"):
            errors.append(
                "robots_disallowed"
            )  # this origin forbids us; try the next variant
            continue
        r = get(origin + "/")
        if r.error:
            errors.append(r.error)
            continue
        if not _is_html(r):
            errors.append("not_html")
            continue
        home, robots, robots_origin = r, rp, origin
        break
    if home is None:
        res.error = errors[-1] if errors else "unreachable"
        # prefer the most informative reason
        for pref in ("robots_disallowed", "mojibake", "not_html"):
            if pref in errors:
                res.error = pref
        if all(e == "dns" for e in errors):
            res.error = "dns"
        res.finished_at = _now()
        return res

    final = urlparse(home.url)
    final_host = (final.hostname or domain).lower()
    final_origin = f"{final.scheme}://{final.netloc}"
    res.final_domain = rdb.normalize_domain(final_host)
    redirect_note = ""
    if registrable_domain(final_host) != registrable_domain(domain):
        # review 4: never store another company's site under this lead. Same second-level label on
        # another TLD (foo.de -> foo.com) is the same brand: crawl it, flag redirect_tld.
        if same_brand(final_host, domain):
            redirect_note = "redirect_tld"
        else:
            res.error = "redirect_offsite"
            res.finished_at = _now()
            logger.info("%s: homepage redirects off-site to %s", domain, final_host)
            return res
    if final_origin.lower() != robots_origin.lower():
        # redirected to another origin: that origin's robots.txt governs
        robots, _ = robots_for(final_origin)
        if not robots.can_fetch(ROBOTS_AGENT, home.url):
            res.error = "robots_disallowed"
            res.finished_at = _now()
            return res
    cd = robots.crawl_delay(ROBOTS_AGENT) if robots else None
    if cd:
        crawl_delay = min(float(cd), 10.0)
    allowed_sites = {registrable_domain(final_host), registrable_domain(domain)}

    def same_site(url: str) -> bool:
        return registrable_domain(urlparse(url).hostname or "") in allowed_sites

    # 2) candidates from homepage links
    cands: list[Candidate] = []
    for url, anchor in extract_links(home.text or "", home.url):
        if same_site(url) and not skip_reason(url) and url != canonical_url(home.url):
            cands.append(Candidate(url, anchor, "home"))

    # 3) sitemaps (robots Sitemap: lines, else /sitemap.xml and /sitemap_index.xml)
    sm_queue: list[str] = list(robots.site_maps() or []) if robots else []
    if not sm_queue:
        sm_queue = [f"{final_origin}/sitemap.xml", f"{final_origin}/sitemap_index.xml"]
    sm_seen: set[str] = set()
    sm_urls: list[str] = []
    while (
        sm_queue
        and len(sm_seen) < cfg.max_sitemaps
        and len(sm_urls) < cfg.max_sitemap_urls
    ):
        sm = sm_queue.pop(0)
        if sm in sm_seen or sm.lower().endswith(".gz") or not same_site(sm):
            continue
        sm_seen.add(sm)
        if robots and not robots.can_fetch(ROBOTS_AGENT, sm):
            continue
        r = get(sm)
        if r.error or not r.text or "<" not in r.text[:200]:
            continue
        pages, children = parse_sitemap(r.text)
        # page sitemaps before product / image / post sitemaps
        children.sort(
            key=lambda u: (
                0
                if re.search(r"page|seite", u, re.I)
                else 1
                if not re.search(r"product|produkt|image|video|post", u, re.I)
                else 2
            )
        )
        sm_queue[0:0] = children
        sm_urls.extend(pages)
    for u in sm_urls[: cfg.max_sitemap_urls]:
        cu = canonical_url(u)
        if same_site(cu) and not skip_reason(cu) and cu != canonical_url(home.url):
            cands.append(Candidate(cu, "", "sitemap"))
    res.pages_found = len({c.url for c in cands}) + 1

    # 4) rank and fetch
    picked, impressum, datenschutz = rank_candidates(cands, cfg.max_pages)
    hashes: set[str] = set()
    total = 0
    content_total = 0  # chars of non-impressum pages (the reserve is not counted twice)

    # content pages share domain_max_chars minus the impressum reserve; the impressum gets its
    # reserve whatever the content pages used (review 1)
    reserve = min(cfg.impressum_max_chars, cfg.page_max_chars) if impressum else 0
    content_cap = max(0, cfg.domain_max_chars - reserve)

    def add_page(url: str, kind: str, status: Optional[int], html: str) -> None:
        nonlocal total, content_total
        text = html_to_text(html)[: cfg.page_max_chars]
        if kind == "impressum":
            text = text[:reserve]
        else:
            text = text[: max(0, content_cap - content_total)]
        if not text.strip():
            return
        row = PageRow(url, kind, status, text)
        h = row.content_hash
        if h in hashes:
            return  # soft 404 / duplicate language page
        hashes.add(h or "")
        res.pages.append(row)
        total += row.text_chars
        if kind != "impressum":
            content_total += row.text_chars

    add_page(canonical_url(home.url), "home", home.status, home.text or "")
    fetched: set[str] = {canonical_url(home.url)}
    # impressum right after the homepage, so the domain deadline cannot cut it (cereda case)
    queue = [(impressum.url, "impressum")] if impressum else []
    queue += [(c.url, c.bucket) for c in picked]
    for url, kind in queue:
        if kind != "impressum" and time.monotonic() - t0 > cfg.domain_deadline_sec:
            logger.info("%s: domain deadline reached, %d pages", domain, len(res.pages))
            break
        if content_total >= content_cap and kind != "impressum":
            continue
        if url in fetched or (robots and not robots.can_fetch(ROBOTS_AGENT, url)):
            continue
        fetched.add(url)
        r = get(url)
        if r.error or not _is_html(r):
            continue
        cu = canonical_url(r.url)
        if not same_site(cu) or (cu in fetched and cu != url):
            continue
        if cu != url and robots and not robots.can_fetch(ROBOTS_AGENT, cu):
            continue  # review 6: an in-site redirect must not lead into a disallowed path
        fetched.add(cu)
        add_page(cu, kind, r.status, r.text or "")
    if datenschutz:
        # kind only, never the text (legal boilerplate)
        res.pages.append(PageRow(datenschutz.url, "datenschutz", None, None))

    res.status = "ok" if res.pages_saved else "failed"
    res.error = redirect_note if res.pages_saved else "empty"
    res.finished_at = _now()
    return res


# ---------------------------------------------------------------------------
# Command
# ---------------------------------------------------------------------------


def recently_crawled(conn, days: int) -> set[str]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(
        timespec="seconds"
    )
    rows = conn.execute(
        "SELECT DISTINCT domain FROM crawl_runs WHERE status = 'ok' AND started_at >= ?",
        (cutoff,),
    ).fetchall()
    return {r[0] for r in rows}


def save_crawl(conn, res: CrawlResult) -> None:
    """Replace the domain's pages (only when the new crawl saved text) and log the run."""
    if res.status == "ok" or res.error == "redirect_offsite":
        # ok: replaced below; redirect_offsite: the domain now points at another company,
        # so pages stored by an earlier crawl must go
        conn.execute("DELETE FROM pages WHERE domain = ?", (res.domain,))
    if res.status == "ok":
        conn.executemany(
            "INSERT OR REPLACE INTO pages (domain, url, page_kind, http_status, fetched_at, text, text_chars, content_hash)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    res.domain,
                    p.url,
                    p.page_kind,
                    p.http_status,
                    res.finished_at,
                    p.text,
                    p.text_chars,
                    p.content_hash,
                )
                for p in res.pages
            ],
        )
    conn.execute(
        "INSERT INTO crawl_runs (domain, started_at, finished_at, pages_found, pages_saved, chars_saved, status, error, final_domain)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            res.domain,
            res.started_at,
            res.finished_at,
            res.pages_found,
            res.pages_saved,
            res.chars_saved,
            res.status,
            res.error or None,
            res.final_domain or None,
        ),
    )


def resolve_selection(
    domains: Optional[list[str]], domains_file: Optional[Path], pipeline_db: Path
) -> tuple[list[str], int, str]:
    """(domains, skipped wlw/unusable count, source label)."""
    if domains or domains_file:
        out: dict[str, None] = {}
        for d in domains or []:
            for part in d.split(","):
                nd = rdb.normalize_domain(part)
                if nd:
                    out.setdefault(nd, None)
        if domains_file:
            for nd in rdb.read_domains_file(domains_file):
                out.setdefault(nd, None)
        good = [d for d in out if rdb.is_real_website(d)]
        return good, len(out) - len(good), "ad hoc"
    good, skipped = rdb.select_pipeline_domains(pipeline_db)
    return good, skipped, "pipeline.db company_records"


def crawl_cmd(
    domains: Optional[list[str]] = None,
    domains_file: Optional[Path] = None,
    limit: int = 0,
    workers: int = settings.RESEARCH_WORKERS,
    refresh: bool = False,
    dry_run: bool = False,
    research_db: Path = settings.RESEARCH_DB_PATH,
    pipeline_db: Path = settings.PIPELINE_DB_PATH,
    fetcher_factory: Callable[[], FetchFn] = HttpFetcher,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, object]:
    """Select, crawl in parallel, write research.db. Returns run stats."""
    selected, skipped_wlw, source = resolve_selection(
        domains, domains_file, pipeline_db
    )
    logger.info(
        "crawl selection (%s): %d domains, %d *.wlw / unusable skipped",
        source,
        len(selected),
        skipped_wlw,
    )
    done: set[str] = set()
    if not refresh and (
        research_db.exists() or not dry_run
    ):  # dry run never creates the DB
        with rdb.research_conn(research_db) as conn:
            done = recently_crawled(conn, settings.RESEARCH_RECRAWL_DAYS)
    todo = [d for d in selected if d not in done]
    resumed = len(selected) - len(todo)
    if limit:
        todo = todo[:limit]
    stats: dict[str, object] = {
        "selected": len(selected),
        "skipped_wlw": skipped_wlw,
        "resumed_skip": resumed,
        "to_crawl": len(todo),
    }
    logger.info(
        "crawl: %d to crawl, %d skipped (ok crawl in the last %d days)",
        len(todo),
        resumed,
        settings.RESEARCH_RECRAWL_DAYS,
    )
    if dry_run:
        logger.info(
            "DRY RUN: no network, no writes. First domains: %s", ", ".join(todo[:10])
        )
        return stats

    def work(d: str) -> CrawlResult:
        f = fetcher_factory()
        try:
            return crawl_domain(d, f, sleep=sleep)
        except Exception as e:  # never lose the run to one domain; logged and recorded
            logger.exception("%s: crawl crashed", d)
            return CrawlResult(
                domain=d,
                started_at=_now(),
                finished_at=_now(),
                error=f"crash: {e}"[:200],
            )
        finally:
            close = getattr(f, "close", None)
            if callable(close):
                close()

    results: list[CrawlSummary] = []
    t0 = time.monotonic()
    ex = ThreadPoolExecutor(max_workers=max(1, workers))
    try:
        futs = {ex.submit(work, d): d for d in todo}
        for fut in as_completed(futs):
            r = fut.result()
            try:
                with rdb.research_conn(research_db) as conn:
                    save_crawl(conn, r)
            except Exception:
                # review: never leave the pool running queued domains after a DB failure
                logger.exception(
                    "%s: saving the crawl failed, stopping the run", r.domain
                )
                for f in futs:
                    f.cancel()
                raise
            results.append(
                CrawlSummary(r.domain, r.status, r.error, r.pages_saved, r.chars_saved)
            )
            r.pages.clear()  # review: page text lives in research.db, not in memory
            logger.info(
                "%-28s %-6s pages=%2d chars=%6d %s",
                r.domain,
                r.status,
                results[-1].pages_saved,
                results[-1].chars_saved,
                r.error or "",
            )
    finally:
        ex.shutdown(wait=True, cancel_futures=True)
    ok = [r for r in results if r.status == "ok"]
    fail_reasons: dict[str, int] = {}
    for r in results:
        if r.status != "ok":
            key = (r.error or "unknown").split(":")[0]
            fail_reasons[key] = fail_reasons.get(key, 0) + 1
    stats.update(
        crawled_ok=len(ok),
        failed=len(results) - len(ok),
        failed_by_reason=fail_reasons,
        pages_saved=sum(r.pages_saved for r in results),
        chars_saved=sum(r.chars_saved for r in results),
        median_pages=statistics.median([r.pages_saved for r in ok]) if ok else 0,
        median_chars=statistics.median([r.chars_saved for r in ok]) if ok else 0,
        seconds=round(time.monotonic() - t0, 1),
    )
    logger.info("crawl done: %s", stats)
    return stats

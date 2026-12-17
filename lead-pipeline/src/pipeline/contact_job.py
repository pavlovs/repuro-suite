"""Owner / managing director direct contact research (Roman 11.12.2026: "info@ is not good enough";
14.12.2026: "Checking the website should be just the beginning"; rebuilt 15.12.2026).

Target: the owner when the owner is a natural person (not group, not PE), else the managing director
(``gf_name``). A firm without either in ALLEX is researched under the people its imprint names.
Other managing directors and owners (ALLEX, imprint) are researched alongside, for a second route.
The UI button stamps ``contact_research_at``; ``run`` turns those requests into jobs and works the
queue:

1. Whole site (free): sitemaps (sitemap.xml, sitemap_index.xml, page-sitemap.xml, wp-sitemap.xml,
   the robots.txt Sitemap lines, nested sitemaps), the home page's same-site links, priority pages
   first (imprint, contact, team, about, management, careers and jobs, press and news, downloads,
   partners) and the links on them, PDFs (price lists, brochures, certificates; text by ``pypdf``).
   At most ``MAX_FETCH`` fetches per firm, a polite pause between them. Mail links are decoded:
   ``mailto:``, HTML entities, Cloudflare ``data-cfemail``, "(at)" / "[at]" / "(dot)" spellings.
   A personal address at the firm's domain that carries the target's name wins ("found on a page",
   URL recorded); another managing director's address is the second route.
2. Address format: other personal addresses next to a name show the firm's format (first.last,
   f.last, ...); that pattern is tried first.
3. Mail server: MX by DNS over HTTPS, then an SMTP RCPT check per candidate without sending
   (a random address first: a server that accepts it is catch-all, and the candidate is only a
   guess). Runs only where port 25 is open: Fly is open (checked 15.12.2026: IONOS, Microsoft 365
   and Google greet it); Roman's PC is not (IONOS: "IP address is block listed"). A host that cannot
   reach two mail servers stops trying for the rest of the run ("not possible from this host").
   An untested or unverifiable address is never stored as found: it stays in the route detail as
   "Guess, not tested" or "Guess, not verifiable (catch-all)".
4. Phone: a valid number (``phonenumbers``) after the target's full name with a phone cue (Tel, Fon,
   Telefon, Mobil, Durchwahl, ``tel:`` link), with no other person named in between, not the
   switchboard (the imprint number, a number on many pages, a trunk ending in -0; another extension
   on the same trunk IS a direct dial), not a fax, not a date or an id (USt-ID, Steuernummer, HRB,
   EORI, IK, SRN, IBAN), not a foreign sister firm's number; two numbers run together are split.
   Else the imprint switchboard. A mobile on the imprint or contact page that no other person is
   named beside is the firm mobile; an assistant or office named with a number is kept with it.
5. Public profiles: exact-phrase web search (provider interface, OFF without a key: see
   ``search_provider_from_env``) for LinkedIn, XING and other public pages that carry both the
   person's name and the firm. Stored as "LinkedIn profile, from search snippet, not opened".
6. Best route, one honest label per firm (``contact_route``): Own line and email / Own email /
   Own line / Firm mobile / Second MD's email / Profile only / Switchboard only / No route found;
   the detail (``contact_route_detail``, JSON) carries the profile URLs, the second person, the
   assistant and any guess with its label.

Nothing direct found: the job ends ``needs_deeper`` with the deeper-search brief.

Writes fill-only (a value a person entered wins) to owner_email, owner_phone, contact_name,
contact_role, contact_source, contact_confidence, contact_url, contact_checked_at; contact_route and
contact_route_detail are the job's own and are replaced on each run; activity_log actor
``contact-research``. No paid service without a key Roman set. Rate-limited: pauses between requests.

CLI::

    python -m src.pipeline.contact_job --db PATH --queue DOMAIN --by roman
    python -m src.pipeline.contact_job --db PATH --run [--limit 5] [--no-smtp] [--dry-run]
    python -m src.pipeline.contact_job --db PATH --dry-run --domains a.de b.de [--workers 4] [--out F]
"""

from __future__ import annotations

import argparse
import html as htmllib
import io
import json
import logging
import os
import random
import re
import smtplib
import sqlite3
import string
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional, Protocol
from urllib.parse import quote, unquote, urljoin, urlparse

import httpx
import phonenumbers

from src.pipeline import db as pipeline_db
from src.pipeline.enrich import _is_natural_person_name
from src.pipeline.register_job import ensure_job_schema

logger = logging.getLogger(__name__)

ACTOR = "contact-research"
HELO_HOST = "repuro.de"
MAIL_FROM = "check@repuro.de"
MAX_FETCH = 45  # pages and PDFs per firm; with robots, home variants and MAX_SITEMAPS at most 58 fetches
HTML_MAX_BYTES = 3_000_000
MAX_SITEMAPS = 8
MAX_PDF = 8
PDF_MAX_BYTES = 8_000_000
PDF_MAX_PAGES = 25
PDF_MARK = "\x00PDF\x00"
SITEMAP_PATHS = (
    "/sitemap.xml",
    "/sitemap_index.xml",
    "/page-sitemap.xml",
    "/wp-sitemap.xml",
)
# pages read first: who works there and how to reach them
TOP_WORDS = re.compile(
    r"impressum|imprint|kontakt|contact|team|ansprech|ueber-?uns|über-?uns|uber-?uns|about|wir-?sind|"
    r"unternehmen|management|geschaeftsf|geschäftsf|fuehrung|führung|leitung|mitarbeit|personen|people",
    re.I,
)
# read next: where staff are named in passing (jobs, press, downloads, partners, history)
NEXT_WORDS = re.compile(
    r"karriere|career|job|stellen|presse|press|news|aktuell|blog|download|partner|historie|history|"
    r"chronik|standort|niederlassung|service|referenz|messe|termine",
    re.I,
)
ASSET_RE = re.compile(
    r"\.(jpe?g|png|gif|svg|webp|ico|css|js|woff2?|ttf|eot|mp4|mp3|webm|zip|rar|7z|xml|json|docx?|xlsx?|pptx?|exe|dmg)(\?|$)",
    re.I,
)
SKIP_PATH = re.compile(
    r"(?i)/(wp-json|wp-admin|wp-login|feed|cart|warenkorb|checkout|login|account|tag|author)(/|$)|\?(add-to-cart|s=)"
)
GENERIC = frozenset(
    "info kontakt contact office mail post service support verwaltung buchhaltung empfang zentrale "
    "bewerbung jobs karriere career presse marketing datenschutz webmaster admin sales vertrieb "
    "bestellung bestellungen anfrage technik einkauf rechnung rechnungen hotline team order shop "
    "noreply no-reply newsletter praxis labor kundendienst kundenservice dispo disposition".split()
)
TITLES = re.compile(
    r"\b(dr|prof|dipl|ing|med|rer|nat|herr|frau|mr|mrs|ms|mba|msc|bsc|ma|ba)\b\.?", re.I
)
# owners that are no person to write to (community of heirs, partnerships, foundations, firms)
NOT_A_PERSON = re.compile(
    r"(?i)\b(erbengemeinschaft|gbr|stiftung|verein|gmbh|mbh|ag|kg|ug|holding|beteiligung\w*)\b"
)
EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
IMAGE_MAIL = re.compile(r"\.(png|jpe?g|gif|svg|webp)$", re.I)
# a phone number candidate: country code or a leading 0, then digits and separators (validated later)
PHONE_RE = re.compile(
    r"(?<![\w.,/+\-])(?:\+[ \t]?\d{2,3}|00[ \t]?\d{2,3}|0)[ \t\-/().–]*\d[\d \t\-/().–]{4,24}\d(?!\d)"
)
NAME_RE = re.compile(
    r"([A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?)\s+([A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?)"
)
PATTERN_KEYS = (
    "first.last",
    "f.last",
    "firstlast",
    "last",
    "first",
    "flast",
    "last.first",
    "first-last",
)
# words in front of a number that make it an id, not a phone number (folded text, see _fold)
ID_CUE = re.compile(
    r"(?:\bust\b|\bust-?id|\buid\b|steuer|\bst\.?\s?-?nr|\bhrb\b|\bhra\b|\beori\b|\bik\b|\bsrn\b|\biban\b|"
    r"\bbic\b|\bblz\b|konto|register|zoll|\bvat\b|\btax\b|kunden-?nr|art\.?-?nr|artikel-?nr|bestell-?nr|"
    r"postfach|amtsgericht|w-?idnr|\bgln\b|\bean\b|\bpzn\b|\bduns\b|\bplz\b)"
    r"[^0-9]{0,18}$"
)
FAX_CUE = re.compile(r"(?:fax|telefax|\bf\s?[:.])[^0-9]{0,8}$")
PHONE_CUE = re.compile(
    r"(?:tel|telefon|fon|phone|mobil|handy|durchwahl|direkt|direct|ruf|\bt\s?[:.]|\bm\s?[:.]|☎|📞|✆)[^0-9]{0,14}$"
)
DATE_SHAPE = re.compile(r"\d{1,2}\.\s?\d{1,2}\.\s?(?:19|20)?\d{2}")
TAXNO_SHAPE = re.compile(r"\d{2,3}\s?/\s?\d{3,4}\s?/\s?\d{4,5}")
ASSIST_CUE = re.compile(
    r"assisten|sekretariat|office[- ]?manag|vorzimmer|assistant|backoffice"
)
# common given names (folded): a given name from this list followed by a surname is another person
FIRST_NAMES = frozenset(
    """adam adrian alexander alexandra alfred ali alina alois andre andrea andreas angela angelika anja anke anna
    anne annette antje anton armin arne arnold astrid axel barbara bastian beate benedikt benjamin bernd bernhard
    bettina birgit bjoern boris brigitte bruno carina carmen carola carolin caroline carsten cedric charlotte
    christa christian christiane christina christine christoph christopher claudia claus cornelia daniel daniela
    david denise dennis detlef diana dieter dietmar dirk dominik doris dorothea edith elena elisabeth elke ellen emil
    emma eric erik erika erich erwin eva fabian felix florian frank franz franziska friedrich fritz gabriele
    georg gerald gerd gerhard gernot gisela giovanni gregor guenter guenther gudrun guido gustav hannes hans
    harald hartmut heidi heike heiko heinrich heinz helena helga helmut henning henri herbert hermann holger horst
    hubert hugo ilona ina ines ingo ingrid iris irene isabel jakob jan jana janina jannis jasmin jens jessica joachim
    jochen johann johanna johannes jonas jonathan josef julia julian juliane jutta juergen kai karin karl karsten
    katharina kathrin katja katrin kerstin kevin kirsten klaus konrad kristin kristina lars laura lea lena leon
    leonhard lisa lothar lucas ludwig luis lukas lutz maik manfred manuel manuela marc marcel marco marcus maren
    margit maria marian marie marina mario marion marko markus marlene martha martin martina mathias matthias
    maximilian melanie michael michaela michel miriam monika moritz nadine natalie natascha nicklas niklas
    nicole nils nina norbert olaf oliver pascal patrick paul paula peter petra petro philipp rainer ralf ralph
    regina reinhard reinhold rene renate richard rita robert roland rolf ronald rosemarie ruediger rudolf
    sabine sabrina sandra sara sarah sascha sebastian sezer siegfried silke silvia simon simone sonja sophie stefan
    stefanie steffen stephan stephanie susanne sven svenja tanja thomas thorsten tim timo tobias tom torsten udo
    ulf ulrich ulrike ursula uta ute uwe valentin vanessa verena viktor volker walter werner wilhelm willi wolfgang
    yvonne""".split()
)

Fetch = Callable[[str], Optional[str]]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


# -- target and patterns --------------------------------------------------------------------------


def _display(name: str) -> str:
    """'MR FRANK MIERSCH' -> 'Frank Miersch' (register exports sometimes carry an English salutation)."""
    name = re.sub(r"(?i)^(mr|mrs|ms)\.?\s+", "", name.strip())
    return name.title() if name.isupper() else name


def _split_names(s: str) -> list[str]:
    """'Anna Berg, Tom Kurz und Eva Roth' -> three names."""
    return [x.strip() for x in re.split(r",|;|/|&|\bund\b|\band\b", s) if x.strip()]


def target(row: sqlite3.Row | dict) -> Optional[tuple[str, str]]:
    """(name, role): the owner when a natural person owns the firm, else the managing director."""
    owner = (row["gesellschafter_name"] or "").strip()
    if (
        owner
        and not row["is_subsidiary"]
        and not row["is_pe_backed"]
        and _is_natural_person_name(owner)
        and not NOT_A_PERSON.search(owner)
    ):
        return _display(owner), "Owner"
    gf = (row["gf_name"] or "").strip()
    if gf:
        return _display(gf.split(",")[0].strip()), "Managing director"
    return None


def translit(s: str) -> str:
    s = s.lower()
    for a, b in (
        ("ä", "ae"),
        ("ö", "oe"),
        ("ü", "ue"),
        ("ß", "ss"),
        ("é", "e"),
        ("è", "e"),
        ("á", "a"),
    ):
        s = s.replace(a, b)
    return re.sub(r"[^a-z\-]", "", s)


def _fold(s: str) -> str:
    """Lower case, umlauts and accents spelled out, everything else kept (page text and names alike)."""
    s = s.lower()
    for a, b in (
        ("ä", "ae"),
        ("ö", "oe"),
        ("ü", "ue"),
        ("ß", "ss"),
        ("é", "e"),
        ("è", "e"),
        ("á", "a"),
        ("à", "a"),
        ("ó", "o"),
        ("ç", "c"),
        ("ñ", "n"),
        ("​", ""),
        ("\xa0", " "),
    ):
        s = s.replace(a, b)
    return re.sub(r"\b(tel|fon|fax|mobil|handy)\.(?=[+0(])", r"\1. ", s)


def name_words(name: str) -> Optional[tuple[str, str]]:
    """(first, last) as written; titles and bracketed degrees dropped; 'von'/'van' kept with the last name."""
    words = [
        w
        for w in TITLES.sub(" ", re.sub(r"\([^)]*\)", " ", name))
        .replace(",", " ")
        .split()
        if len(w) > 1 and "." not in w
    ]
    if len(words) < 2:
        return None
    last = words[-1]
    if len(words) >= 3 and words[-2].lower() in ("von", "van", "de", "zu"):
        last = words[-2] + " " + words[-1]
    return words[0], last


def name_parts(name: str) -> Optional[tuple[str, str]]:
    """(first, last) transliterated, for mail addresses."""
    w = name_words(name)
    if not w:
        return None
    f, l = translit(w[0]), translit(w[1].replace(" ", ""))
    return (f, l) if f and l else None


def pattern_locals(first: str, last: str) -> dict[str, str]:
    return {
        "first.last": f"{first}.{last}",
        "f.last": f"{first[0]}.{last}",
        "firstlast": f"{first}{last}",
        "last": last,
        "first": first,
        "flast": f"{first[0]}{last}",
        "last.first": f"{last}.{first}",
        "first-last": f"{first}-{last}",
    }


def candidates(
    first: str, last: str, domain: str, learned: Optional[str] = None
) -> list[str]:
    loc = pattern_locals(first, last)
    order = list(PATTERN_KEYS)
    if learned in loc:
        order.remove(learned)
        order.insert(0, learned)
    return [f"{loc[k]}@{domain}" for k in order]


@dataclass
class Person:
    name: str
    role: str
    first: str
    last: str

    @property
    def key(self) -> tuple[str, str]:
        return self.first, self.last


def person(name: str, role: str) -> Optional[Person]:
    p = name_parts(name)
    return Person(_display(name), role, p[0], p[1]) if p else None


# -- site scan ------------------------------------------------------------------------------------


def _pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return "\n".join(
            (pg.extract_text() or "") for pg in reader.pages[:PDF_MAX_PAGES]
        )
    except Exception:  # noqa: BLE001 - a broken PDF is a page without text, not a failed firm
        logger.debug("pdf unreadable", exc_info=True)
        return ""


def _http_fetch(url: str) -> Optional[str]:
    """Page HTML, sitemap XML, or PDF text (prefixed with PDF_MARK); None when not reachable or too
    large (read as a stream, stopped at PDF_MAX_BYTES / HTML_MAX_BYTES)."""
    try:
        with httpx.stream(
            "GET",
            url,
            timeout=10,
            follow_redirects=True,
            verify=False,
            headers={"User-Agent": "Mozilla/5.0 (compatible; RepuroResearch/1.0)"},
        ) as r:
            if r.status_code != 200:
                return None
            ctype = r.headers.get("content-type", "html").lower()
            maybe_pdf = "pdf" in ctype or urlparse(url).path.lower().endswith(".pdf")
            if not maybe_pdf and not any(t in ctype for t in ("html", "xml", "text")):
                return None
            limit = PDF_MAX_BYTES if maybe_pdf else HTML_MAX_BYTES
            buf = bytearray()
            for chunk in r.iter_bytes():
                buf += chunk
                if len(buf) > limit:
                    return None
            data = bytes(buf)
            if data[:5] == b"%PDF-":  # by content: a ".pdf" link often serves an HTML page
                return PDF_MARK + _pdf_text(data)
            return data.decode(r.encoding or "utf-8", errors="replace")
    except httpx.HTTPError:
        return None


def _cf_decode(hexstr: str) -> str:
    """Cloudflare email protection: first byte is the key, the rest XOR it (as the page's script does)."""
    try:
        b = bytes.fromhex(hexstr)
        return "".join(chr(x ^ b[0]) for x in b[1:])
    except (ValueError, IndexError):
        return ""


def _anchor(m: re.Match) -> str:
    """A mailto: or tel: link becomes its address / a 'Tel.' cue plus the number, once."""
    kind, href, inner = (
        m.group(1).lower(),
        unquote(htmllib.unescape(m.group(2))),
        m.group(3),
    )
    inner_txt = re.sub(r"(?s)<[^>]+>", " ", inner)
    if kind == "mailto":
        addr = href.split("?")[0].strip()
        return (
            f" {inner_txt} "
            if "@" in htmllib.unescape(inner_txt)
            else f" {addr} {inner_txt} "
        )
    digits = len(re.sub(r"\D", "", inner_txt))
    return f" Tel. {inner_txt} " if digits >= 6 else f" Tel. {href} {inner_txt} "


def _text(html: str) -> str:
    """Visible text with mail links decoded (mailto, tel, entities, Cloudflare, "(at)" spellings)."""
    if html.startswith(PDF_MARK):
        return html[len(PDF_MARK) :]
    html = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?is)<!--.*?-->", " ", html)
    html = re.sub(
        r'(?is)<([a-z]+)[^>]*data-cfemail=["\']([0-9a-f]+)["\'][^>]*>.*?</\1>',
        lambda m: f" {_cf_decode(m.group(2))} ",
        html,
    )
    html = re.sub(
        r"(?i)/cdn-cgi/l/email-protection#([0-9a-f]+)",
        lambda m: "mailto:" + _cf_decode(m.group(1)),
        html,
    )
    html = re.sub(
        r'(?is)<a\b[^>]*href=["\']\s*(mailto|tel):([^"\']+)["\'][^>]*>(.*?)</a>',
        _anchor,
        html,
    )
    html = re.sub(
        r"(?i)<br\s*/?>|</(p|div|li|tr|td|th|h\d|section|article|address|dd|dt)>",
        "\n",
        html,
    )
    html = re.sub(r"(?s)<[^>]+>", " ", html)
    text = htmllib.unescape(html).replace("\xa0", " ").replace("​", "")
    text = re.sub(r"(?i)\s*[\(\[\{]\s*(?:at|@|aet|ät)\s*[\)\]\}]\s*", "@", text)
    text = re.sub(r"(?i)\s*[\(\[\{]\s*(?:dot|punkt)\s*[\)\]\}]\s*", ".", text)
    # "max.muster at firma dot de" spelled out in words
    text = re.sub(
        r"(?i)\b([a-z0-9._\-]+)\s+(?:at|ät)\s+([a-z0-9\-]+)\s+(?:dot|punkt)\s+([a-z]{2,6})\b",
        r"\1@\2.\3",
        text,
    )
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text)


def _site(domain: str) -> str:
    d = domain.lower().strip()
    return d[4:] if d.startswith("www.") else d


def _same_site(url: str, domain: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    d = _site(domain)
    return host == d or host.endswith("." + d)


def _clean_url(url: str) -> str:
    url = url.split("#")[0]
    url = re.sub(r"[?&](utm_[a-z]+|fbclid|gclid)=[^&]*", "", url)
    return url.rstrip("/") or url


def _rank(url: str) -> int:
    path = unquote(urlparse(url).path.lower())
    if path.endswith(".pdf"):
        return 1
    if TOP_WORDS.search(path):
        return 0
    if NEXT_WORDS.search(path):
        return 1
    return 2


def _links(html: str, page_url: str) -> list[str]:
    out = []
    base = page_url + (
        "/"
        if urlparse(page_url).path in ("", "/") and not page_url.endswith("/")
        else ""
    )
    for h in re.findall(r'href=["\']([^"\'#]+)', html):
        h = htmllib.unescape(h.strip())
        if h.lower().startswith(
            ("mailto:", "tel:", "javascript:", "data:", "#", "whatsapp:", "callto:")
        ):
            continue
        out.append(urljoin(base, h))
    return out


def _sitemap_urls(base: str, domain: str, fetch: Fetch, pause: float) -> list[str]:
    """Page URLs from the site's sitemaps (robots.txt Sitemap lines and the usual paths, nested ones too)."""
    todo = [base + p for p in SITEMAP_PATHS]
    robots = fetch(base + "/robots.txt")
    time.sleep(pause)
    if robots and "<html" not in robots[:500].lower():
        todo = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", robots) + todo
    seen: set[str] = set()
    urls: list[str] = []
    fetched = 0
    while todo and fetched < MAX_SITEMAPS:
        sm = todo.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        body = fetch(sm)
        fetched += 1
        time.sleep(pause)
        if not body or "<loc" not in body:
            continue
        for loc in re.findall(
            r"<loc>\s*(?:<!\[CDATA\[)?\s*(.*?)\s*(?:\]\]>)?\s*</loc>", body, re.S
        ):
            loc = htmllib.unescape(loc)
            if not _same_site(loc, domain):
                continue
            tail = loc.lower().split("?")[0]
            if (
                tail.endswith((".xml", ".xml.gz"))
                or "sitemap" in tail.rsplit("/", 1)[-1]
            ):
                todo.append(loc)
            else:
                urls.append(loc)
    return urls


def scan_site(
    domain: str,
    fetch: Optional[Fetch] = None,
    pause: float = 0.5,
    max_fetch: int = MAX_FETCH,
) -> dict[str, str]:
    """{url: visible text} for the whole site within the budget: priority pages first, then PDFs and
    the rest, from the sitemaps and the links of the home page and the priority pages."""
    fetch = fetch or _http_fetch
    domain = _site(domain)
    base, home = f"https://{domain}", None
    for alt in (
        f"https://{domain}",
        f"https://www.{domain}",
        f"http://{domain}",
        f"http://www.{domain}",
    ):
        home = fetch(alt)
        time.sleep(pause)
        if home:  # first reachable variant of the site is the base
            base = alt
            break
    pages: dict[str, str] = {}
    if not home:
        return pages
    pages[base] = _text(home)
    found = [
        _clean_url(u)
        for u in _links(home, base) + _sitemap_urls(base, domain, fetch, pause)
    ]
    todo: dict[str, int] = {}

    def add(url: str) -> None:
        if (
            url not in todo
            and url not in pages
            and url != _clean_url(base)
            and _same_site(url, domain)
            and not ASSET_RE.search(url)
            and not SKIP_PATH.search(url)
        ):
            todo[url] = _rank(url)

    for u in found:
        add(u)
    fetches, pdfs = 0, 0
    while todo and fetches < max_fetch:
        # priority pages first, then short paths (the sitemap's deep product pages come last)
        url = min(todo, key=lambda u: (todo[u], urlparse(u).path.count("/"), len(u)))
        rank = todo.pop(url)
        is_pdf = urlparse(url).path.lower().endswith(".pdf")
        if is_pdf and pdfs >= MAX_PDF:
            continue
        body = fetch(url)
        fetches += 1
        pdfs += is_pdf
        time.sleep(pause)
        if not body:
            continue
        pages[url] = _text(body)
        if rank < 2 and not body.startswith(PDF_MARK):
            for link in _links(body, url):
                link = _clean_url(link)
                if _rank(link) < 2:
                    add(link)
    return pages


def site_emails(pages: dict[str, str], domain: str) -> dict[str, str]:
    """{address: url} for addresses at the firm's domain (or a subdomain of it), or at a domain of the
    same name the firm's own site prints (mk-erlen.de shows christian@erlen.de)."""
    d = _site(domain)
    core = d.split(".")[0]
    out: dict[str, str] = {}
    for url, text in pages.items():
        for e in EMAIL_RE.findall(text):
            e = e.lower().strip(".")
            host = e.split("@")[1]
            hcore = host.split(".")[-2] if host.count(".") >= 1 else host
            # the firm's own name behind a short prefix (mk-erlen.de -> erlen.de), not any shared word
            cp, hp = core.split("-"), hcore.split("-")
            related = len(hcore) >= 4 and (
                (hcore == cp[-1] and len("".join(cp[:-1])) <= 3) or (core == hp[-1] and len("".join(hp[:-1])) <= 3)
            )
            if (host == d or host.endswith("." + d) or related) and not IMAGE_MAIL.search(e):
                out.setdefault(e, url)
    return out


def direct_on_site(
    emails: dict[str, str], first: str, last: str
) -> Optional[tuple[str, str]]:
    lasts = {last, *last.split("-")} if "-" in last else {last}
    for e, url in emails.items():
        local = e.split("@")[0]
        for la in lasts:
            if (
                len(la) >= 3
                and la in local
                and (first in local or local.startswith(first[0]))
            ):
                return e, url
    for e, url in emails.items():  # last name alone, e.g. mueller@
        if e.split("@")[0] in lasts:
            return e, url
    return None


def learn_format(pages: dict[str, str], emails: dict[str, str]) -> Optional[str]:
    """The firm's address format, from personal addresses next to a name on its pages."""
    keys: Counter[str] = Counter()
    for e, url in emails.items():
        local = e.split("@")[0]
        if local in GENERIC:
            continue
        text = pages.get(url, "")
        for m in re.finditer(re.escape(e.split("@")[0]), text.lower()):
            window = text[max(0, m.start() - 200) : m.end() + 200]
            for f, l in NAME_RE.findall(window):
                loc = pattern_locals(translit(f), translit(l))
                for k, v in loc.items():
                    if v == local:
                        keys[k] += 1
    return keys.most_common(1)[0][0] if keys else None


# -- people named on the site ---------------------------------------------------------------------


def _is_contact_page(url: str) -> bool:
    return (
        bool(re.search(r"(?i)impressum|imprint|kontakt|contact", url))
        or url.rstrip("/").count("/") == 2
    )


def imprint_people(pages: dict[str, str]) -> list[tuple[str, str]]:
    """(name, role) for every managing director and owner the imprint names, in page order. Only the
    imprint (contact pages when the site has none); further names only when listed right after the
    first ('X, Y und Z'), each a plain two or three word name."""
    from src.pipeline.imprint import _MD_RE, _OWNER_RE, _clean_person

    imp = [u for u in pages if re.search(r"(?i)impressum|imprint|legal-notice", u)]
    urls = imp or [u for u in pages if _is_contact_page(u)]
    plain = re.compile(r"^(?:(?:dr|prof)\.?\s+)*[A-ZÄÖÜ][\wäöüß\-]+(?:\s+[A-ZÄÖÜ][\wäöüß\-.]+){1,2}$")
    out: list[tuple[str, str]] = []
    for url in urls:
        text = pages[url]
        for rx, role in ((_OWNER_RE, "Owner"), (_MD_RE, "Managing director")):
            for m in rx.finditer(text):
                start = m.start(m.lastindex or 0)
                line = re.split(r"[\n(]", text[start : start + 160])[0]
                for k, part in enumerate(_split_names(line)):
                    n = _clean_person(part)
                    if not n or NOT_A_PERSON.search(n) or not _is_natural_person_name(n):
                        break
                    if k and (n != part.strip() or not plain.match(n)):
                        break  # the list of names ended; what follows is other text
                    out.append((n, role))
    return out


def _trim_name(n: str) -> str:
    """'Dipl.-Ing. (FH) Ralf Gerstmann' keeps its name; 'Josef Helm (seit 1. Jänner 2023 ...)' loses the tail."""
    n = re.sub(r"\([^)]{1,6}\)", " ", n)  # (FH), (TU), (BA)
    return re.sub(r"\s+", " ", re.sub(r"\s*\(.*$", "", n)).strip()


def people(
    row: sqlite3.Row | dict, pages: dict[str, str]
) -> tuple[Optional[Person], list[Person]]:
    """The target and the other managing directors / owners (ALLEX first, then the imprint)."""
    names: list[tuple[str, str]] = []
    t = target(row)
    if t:
        names.append(t)
    for n in _split_names(row["gf_name"] or ""):
        names.append((n, "Managing director"))
    owner = (row["gesellschafter_name"] or "").strip()
    if owner and _is_natural_person_name(owner) and not NOT_A_PERSON.search(owner):
        names.append((owner, "Owner"))
    imp = imprint_people(pages)
    if not t and imp:
        names.insert(0, (imp[0][0], imp[0][1] + " (from the imprint)"))
    names += imp
    seen: set[tuple[str, str]] = set()
    out: list[Person] = []
    for n, role in names:
        p = person(_trim_name(n), role)
        if p and p.key not in seen:
            seen.add(p.key)
            out.append(p)
    if not out or not (t or imp):
        return None, out
    return out[0], out[1:]


def _name_rx(p: Person) -> re.Pattern:
    """The person's full name in folded page text: 'First [Middle] Last', 'F. Last', 'Last, First',
    'Herr/Frau [Dr.] Last'. The surname alone never counts (it is often the firm's name too)."""
    first_alt = re.escape(p.first)
    if "-" in p.first:  # 'Lutz-Ruediger' also as 'Lutz'
        first_alt = f"{re.escape(p.first)}|{re.escape(p.first.split('-')[0])}"
    last = re.escape(p.last).replace(r"\-", r"[\s\-]")
    mid = r"(?:\s+(?:[a-z]\.|[a-z][a-z\-]+\.?)){0,2}?"
    return re.compile(
        rf"\b(?:(?:{first_alt}){mid}|{re.escape(p.first[0])}\.(?:\s*[a-z]\.)?)\s*{last}\b"
        rf"|\b{last},\s*(?:{first_alt})\b"
        rf"|\b(?:herrn?|frau)\s+(?:(?:dr|prof|dipl\.?-?[a-z]*)\.?\s+){{0,3}}{last}\b"
    )


_OTHER_NAME = re.compile(
    r"\b("
    + "|".join(sorted(FIRST_NAMES, key=len, reverse=True))
    + r")\s+(?!gmbh\b)[a-z][a-z\-]{2,}"
)


def _person_cut(window: str, p: Person, others: list[Person]) -> int:
    """Where the window stops: the next other person named in it."""
    cut = len(window)
    own = {p.first, p.first.split("-")[0]}
    for m in _OTHER_NAME.finditer(window):
        if m.group(1) not in own:
            cut = min(cut, m.start())
            break
    for o in others:
        m = _name_rx(o).search(window)
        if m:
            cut = min(cut, m.start())
    for m in re.finditer(r"\b(?:herrn?|frau)\s+(?:dr\.?\s*)?[a-z]", window):
        if not _name_rx(p).match(window, m.start()):
            cut = min(cut, m.start())
            break
    own_rx = _name_rx(p)
    pos = 0
    for line in window.split("\n"):
        if pos and _NAME_LINE.match(line.strip()) and not own_rx.search(line) and not _ROLE_WORDS.search(line):
            cut = min(cut, pos)
            break
        pos += len(line) + 1
    return cut


# a line holding only a name: two or three words (titles allowed), nothing else
_NAME_LINE = re.compile(r"^(?:(?:dr|prof|dipl\.?-?[a-z]*)\.?\s+){0,2}[a-z][a-z\-]{1,20}(?:\s+[a-z][a-z\-]{1,24}){1,2}$")
_ROLE_WORDS = re.compile(
    r"geschaeft|leit|vertrieb|verkauf|service|technik|kontakt|team|gmbh|innendienst|aussendienst|buchhaltung|"
    r"assist|sekretariat|marketing|einkauf|projekt|beratung|support|kunden|produkt|unsere|ihr |ihre |und |fuer |"
    r"region|bereich|account|gebiet|niederlassung|standort|filiale|abteilung|"
    r"inhaber|gesellschaft|vorstand|gruender|prokur|manager|director|officer|head|sales|abteilung|zentrale|"
    r"anfahrt|adresse|impressum|datenschutz|telefon|mail|fax|mobil|oeffnungs|montag|freitag|uhr\b|news|aktuell|"
    r"karriere|jobs|download|presse|startseite|home|menue|suche|login|warenkorb|shop|wartung|reparatur|"
    r"medizin|medical|labor|praxis|klinik|ultraschall|endoskop|hilfsmittel|pflege|chemie|liegen|"
    r"mehr|weiter|lesen|zum |zur |der |die |das "
)


# -- phone numbers --------------------------------------------------------------------------------


def _norm_phone(p: str) -> str:
    p = re.sub(r"\(0\)", "", p)  # "+49 (0)30 ..." -> "+49 30 ..."
    p = re.sub(r"[^\d+]", "", p)
    return (
        "+49" + p[1:]
        if p.startswith("0") and not p.startswith("00")
        else p.replace("0049", "+49", 1)
    )


def _region(domain: str) -> str:
    tld = _site(domain).rsplit(".", 1)[-1]
    return {"at": "AT", "ch": "CH", "li": "LI"}.get(tld, "DE")


@dataclass
class Phone:
    e164: str
    raw: str
    mobile: bool
    split: bool = False  # two numbers ran together; this is the first
    rest: Optional[str] = None  # the second of two numbers run together
    part: Optional[str] = None  # 'left' / 'right' when split


def parse_phone(raw: str, region: str = "DE") -> Optional[Phone]:
    """A valid phone number of the firm's country, or None (dates, ids, foreign numbers). Two numbers
    run together ('0174 3311802 0351 20990812') give the first one."""
    s = raw.strip().replace("–", "-").replace("(0)", " ")
    if DATE_SHAPE.fullmatch(s.strip(" .")) or TAXNO_SHAPE.fullmatch(s.strip()):
        return None

    def ok(x: str) -> Optional[phonenumbers.PhoneNumber]:
        try:
            n = phonenumbers.parse(x, region)
        except phonenumbers.NumberParseException:
            return None
        return n if phonenumbers.is_valid_number(n) else None

    n = ok(s)
    split, left_raw, rest = False, s, None
    if n is not None and len(phonenumbers.national_significant_number(n)) > 13:
        n = None  # longer than any German line with extension: two numbers or an alternative ("/ 430547")
    if re.search(r"\s/\s*-\s*\d{1,4}$", s):
        n = None  # "9477-91 / -92": a second extension, the first one is the number
    if n is None and re.search(r"\s/\s*-?\s*\d+$", s):
        left = re.sub(r"\s/\s*-?\s*\d+$", "", s)
        if ok(left):
            n, split, left_raw = ok(left), True, left
    if n is None:
        # split at a gap where a new number starts (0... or +..), both halves valid
        for m in re.finditer(r"\s+(?=(?:\+|0)\d)", s):
            left, right = s[: m.start()], s[m.end() :]
            if ok(left) and ok(right):
                n, split, left_raw, rest = ok(left), True, left, right
                break
    if n is None or phonenumbers.region_code_for_number(n) != region:
        return None
    mobile = phonenumbers.number_type(n) == phonenumbers.PhoneNumberType.MOBILE
    return Phone(
        phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.E164),
        left_raw.strip() if split else raw.strip(),
        mobile,
        split,
        rest,
        "left" if rest else None,
    )


def _numbers(
    text: str, region: str, start: int = 0, end: Optional[int] = None
) -> list[tuple[int, Phone, bool, bool]]:
    """(position, number, has a phone cue, is a fax) for every valid number in text[start:end]."""
    out = []
    prev = start
    for m in PHONE_RE.finditer(text, start, end if end is not None else len(text)):
        before = text[max(prev, m.start() - 40) : m.start()]
        prev = m.end()
        idm, cuem = ID_CUE.search(before), PHONE_CUE.search(before)
        if idm and not (cuem and cuem.start() > idm.start()):
            continue  # an id (USt, Steuer, HRB, EORI ...), unless a phone cue comes after the id word
        ph = parse_phone(m.group(0), region)
        if not ph:
            continue
        cue, fax = bool(PHONE_CUE.search(before)), bool(FAX_CUE.search(before))
        out.append((m.start(), ph, cue, fax))
        if ph.rest:  # the second of two numbers run together, under the same cue
            ph2 = parse_phone(ph.rest, region)
            if ph2:
                ph2.part = "right"
                out.append((m.start() + len(ph.raw), ph2, cue, fax))
    return out


def switchboards(
    pages: dict[str, str], region: str
) -> tuple[Optional[tuple[str, str]], set[str]]:
    """(main number with its URL, every number that is the firm's and not a person's): the imprint /
    contact number with a phone cue, and numbers printed on several pages (header, footer)."""
    main: Optional[tuple[str, str]] = None
    on_pages: Counter[str] = Counter()
    order = sorted(
        pages,
        key=lambda u: (
            0
            if re.search(r"(?i)impressum|imprint", u)
            else 1
            if _is_contact_page(u)
            else 2
        ),
    )
    for url in order:
        nums = _numbers(_fold(pages[url]), region)
        for e in {ph.e164 for _, ph, _, _ in nums}:
            on_pages[e] += 1
        if main is None and _is_contact_page(url):
            for _, ph, cue, fax in nums:
                if cue and not fax:
                    main = (ph.e164, url)
                    break
    n_pages = sum(1 for t in pages.values() if t)
    boards = {e for e, n in on_pages.items() if n >= 3 and n >= 0.3 * max(n_pages, 1)}
    if main:
        boards.add(main[0])
    return main, boards


def _trunk_zero(raw: str) -> bool:
    """'0221 12345-0' / '... – 0' / '... 0' is the switchboard of the trunk."""
    return bool(re.search(r"[\-–/.]\s*0$|\s0$", raw.strip()))


_ADDRESS = re.compile(
    r"(?:^|\n|,)\s*(?:[a-z]{1,2}-)?\d{4,5}\s+[a-z][a-z\-]{2,}"  # postcode and town on their own line
    r"|\b\d{1,4}[a-z]?[\s|,]+(?:[a-z]{1,2}-)?\d{5}\s+[a-z][a-z\-]{2,}"  # house number, postcode, town
    r"|\b[a-z\-]*(?:strasse|str\.|weg|platz|allee|ring|gasse|damm|ufer|chaussee|feld)\s+\d+[a-z]?"
    r"(?=[^\n]{0,40}\n?[^\n]{0,10}\b\d{4,5}\s+[a-z])"  # a street, when a postcode follows
    r"|\bpostfach\b"
)


def _address_cut(window: str) -> int:
    """Where the window stops: an address line (street or postcode). Numbers below it are the firm's."""
    m = _ADDRESS.search(window)
    return m.start() if m else len(window)


def find_phone(
    pages: dict[str, str],
    first: Optional[str],
    last: Optional[str],
    others: Optional[list[Person]] = None,
    region: str = "DE",
) -> Optional[tuple[str, str, str]]:
    """(number, url, 'direct'|'switchboard'): a valid number after the target's full name with a phone
    cue and no other person in between, not the switchboard; else the main number."""
    main, boards = switchboards(pages, region)
    if first and last:
        p = Person(f"{first} {last}", "", first, last)
        rx = _name_rx(p)
        for url, text in pages.items():
            t = _fold(text)
            for m in rx.finditer(t):
                end = min(len(t), m.end() + 180)
                win = t[m.end() : end]
                cut = m.end() + min(_person_cut(win, p, others or []), _address_cut(win))
                nums = _numbers(t, region, m.end(), cut)
                for k, (pos, ph, cue, fax) in enumerate(nums):
                    # a mobile right after the name needs no cue: a date or an id is never a mobile
                    near_mobile = ph.mobile and pos - m.end() < 60
                    if fax or not (cue or near_mobile):
                        continue
                    sitewide = ph.e164 in boards and not (near_mobile and (main is None or ph.e164 != main[0]))
                    if sitewide or _trunk_zero(ph.raw):  # a one-person firm prints its owner's mobile everywhere
                        trunk = ph.e164[:-1] if ph.e164.endswith("0") else None
                        here = nums[k][0]
                        if ph.part == "left" or (
                            trunk
                            and any(
                                x[1].e164.startswith(trunk) and x[1].e164 != ph.e164 and x[0] - here < 60
                                and "\n" not in t[here : x[0]]
                                for x in nums[k + 1 :]
                            )
                        ):
                            continue  # "-0 0171 ..." run on, or "Zentrale -0, Durchwahl -11": read on
                        break  # the firm's number: what follows is the firm's block, not the person's
                    return ph.e164, url, "direct"
    return (main[0], main[1], "switchboard") if main else None


def firm_mobile(
    pages: dict[str, str], persons: list[Person], region: str = "DE"
) -> Optional[tuple[str, str]]:
    """A mobile on the imprint / contact / home page that no other person is named beside."""
    rxs = [_name_rx(p) for p in persons]
    for url, text in pages.items():
        if not (_is_contact_page(url) or re.search(r"(?i)datenschutz|privacy", url)):
            continue  # the firm's contact block: imprint, contact, home, privacy notice
        t = _fold(text)
        for pos, ph, cue, fax in _numbers(t, region):
            if not ph.mobile or fax or not cue:
                continue
            before = t[max(0, pos - 140) : pos]
            if _OTHER_NAME.search(before) and not any(rx.search(before) for rx in rxs):
                continue  # someone else's mobile
            return ph.e164, url
    return None


def assistant(pages: dict[str, str], region: str = "DE") -> Optional[dict]:
    """An assistant / office named with a number ('Stephanie Eerkens, Assistenz, -445')."""
    for url, text in pages.items():
        t = _fold(text)
        for m in ASSIST_CUE.finditer(t):
            lo, hi = max(0, m.start() - 120), min(len(t), m.end() + 160)
            names = list(_OTHER_NAME.finditer(t, lo, hi))
            if not names:
                continue
            n = min(names, key=lambda x: abs(x.start() - m.start()))
            for _, ph, cue, fax in _numbers(t, region, n.end(), hi):
                if cue and not fax:
                    role = t[m.start() : m.start() + 40].split("\n")[0].strip(" ,:;|")
                    return {
                        "name": n.group(0).title(),
                        "role": role,
                        "phone": ph.e164,
                        "url": url,
                    }
    return None


# -- public profiles (exact-phrase web search) ----------------------------------------------------


@dataclass
class Hit:
    title: str
    url: str
    snippet: str


class SearchProvider(Protocol):
    name: str

    def search(self, query: str) -> list[Hit]: ...


class BraveSearch:
    """Brave Search API (documented: "" exact phrase and site:). $5 per 1,000 queries; the free
    monthly credit (~1,000 queries) needs a card. Key: BRAVE_SEARCH_API_KEY. Not tested live (no key)."""

    name = "brave"
    url = "https://api.search.brave.com/res/v1/web/search"

    def __init__(self, key: str) -> None:
        self.key = key

    def search(self, query: str) -> list[Hit]:
        r = httpx.get(
            self.url,
            params={"q": query, "country": "DE", "search_lang": "de", "count": 10},
            headers={"X-Subscription-Token": self.key, "Accept": "application/json"},
            timeout=15,
        )
        r.raise_for_status()
        res = (r.json().get("web") or {}).get("results") or []
        return [
            Hit(x.get("title", ""), x.get("url", ""), x.get("description", ""))
            for x in res
        ]


class SerperSearch:
    """Serper.dev (Google results; exact phrases pass through, not documented). 2,500 free queries,
    no card. Key: SERPER_API_KEY. Not tested live (no key)."""

    name = "serper"
    url = "https://google.serper.dev/search"

    def __init__(self, key: str) -> None:
        self.key = key

    def search(self, query: str) -> list[Hit]:
        r = httpx.post(
            self.url,
            json={"q": query, "gl": "de", "hl": "de", "num": 10},
            headers={"X-API-KEY": self.key, "Content-Type": "application/json"},
            timeout=15,
        )
        r.raise_for_status()
        res = r.json().get("organic") or []
        return [
            Hit(x.get("title", ""), x.get("link", ""), x.get("snippet", ""))
            for x in res
        ]


def search_provider_from_env() -> Optional[SearchProvider]:
    """OFF (None) unless a key is set in .env: BRAVE_SEARCH_API_KEY or SERPER_API_KEY
    (CONTACT_SEARCH_PROVIDER=brave|serper picks one when both are set). A paid key is Roman's call."""
    pick = (os.environ.get("CONTACT_SEARCH_PROVIDER") or "").lower()
    brave, serper = (
        os.environ.get("BRAVE_SEARCH_API_KEY"),
        os.environ.get("SERPER_API_KEY"),
    )
    if brave and pick in ("", "brave"):
        return BraveSearch(brave)
    if serper and pick in ("", "serper"):
        return SerperSearch(serper)
    return None


# -- Lusha (Roman 17.12: "integrate the free version or low cost version of LUSHA incl. its Claude MCP/API tool") --
# Paid data, so it runs last: only for a firm whose own site and the mail server check left no own mail or no own
# line, and only within the month's credit budget. Docs (read 17.12.2026): POST https://api.lusha.com/v3/contacts/
# search-and-enrich, header api_key; one search credit per result plus 1 per revealed email and 5 per revealed phone;
# Free plan 40 credits a month, Starter 400, Pro 600. Key: LUSHA_API_KEY (a Fly secret only Roman sets); budget:
# LUSHA_MONTHLY_CREDITS (default 40, the Free plan).
LUSHA_URL = "https://api.lusha.com/v3/contacts/search-and-enrich"
LUSHA_WORST = {"emails": 2, "phones": 10}  # reserved per call: up to 2 mails and 2 phones revealed, plus 1 for the search
LUSHA_REASK_DAYS = 90  # a firm Lusha was asked about is not asked again within this time


def ensure_lusha_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS lusha_calls (id INTEGER PRIMARY KEY, at TEXT, domain TEXT, credits INTEGER,"
        " found TEXT)"
    )


class LushaClient:
    """One call per firm: the target's first and last name with the firm's domain and name. Spends only within
    the month's budget, counted in table lusha_calls (credits as Lusha bills them)."""

    def __init__(self, key: str, conn: Optional[sqlite3.Connection], monthly: int, post: Optional[Callable] = None) -> None:
        self.key, self.conn, self.monthly = key, conn, monthly
        self.post = post or httpx.post
        self.stopped = ""  # set after 402 / 429: no more calls in this run

    def spent(self) -> int:
        if self.conn is None:
            return 0
        ensure_lusha_schema(self.conn)
        month = _now()[:7]
        r = self.conn.execute("SELECT COALESCE(SUM(credits), 0) FROM lusha_calls WHERE substr(at, 1, 7) = ?", (month,)).fetchone()
        return int(r[0] or 0)

    def asked(self, domain: str) -> str:
        """The day Lusha was last asked about this firm within LUSHA_REASK_DAYS, else ''."""
        if self.conn is None:
            return ""
        ensure_lusha_schema(self.conn)
        r = self.conn.execute(
            "SELECT MAX(at) FROM lusha_calls WHERE domain = ? AND at >= datetime('now', ?)",
            (domain, f"-{LUSHA_REASK_DAYS} days"),
        ).fetchone()
        return (r[0] or "")[:10] if r else ""

    def lookup(self, first: str, last: str, domain: str, firm: str, reveal: list[str]) -> dict:
        """{"emails": [...], "phones": [...], "credits": n, "note": str}; note says why nothing came back. The
        call is booked at its worst case before it goes out and corrected to the billed credits after, so no
        failure after Lusha charged can leave the budget short."""
        none = {"emails": [], "phones": [], "credits": 0}
        if self.conn is None:
            return {**none, "note": "no database for the credit budget"}
        if self.stopped:
            return {**none, "note": self.stopped}
        worst = 1 + sum(LUSHA_WORST[x] for x in reveal)
        if self.spent() + worst > self.monthly:
            return {**none, "note": f"budget of {self.monthly} credits this month used"}
        cur = self.conn.execute(
            "INSERT INTO lusha_calls (at, domain, credits, found) VALUES (?, ?, ?, 'pending')", (_now(), domain, worst)
        )
        self.conn.commit()
        row_id = cur.lastrowid
        contact = {"clientReferenceId": domain, "firstName": first, "lastName": last, "companyDomain": domain}
        if firm:
            contact["companyName"] = firm
        r = self.post(LUSHA_URL, json={"contacts": [contact], "reveal": reveal},
                      headers={"api_key": self.key, "Content-Type": "application/json"}, timeout=30)
        refused = {451: "blocked by Lusha under GDPR", 402: "Lusha refused: no credits left", 429: "Lusha refused: rate limit"}
        if r.status_code in refused:
            self.conn.execute("DELETE FROM lusha_calls WHERE id = ?", (row_id,))
            self.conn.commit()
            if r.status_code in (402, 429):
                self.stopped = refused[r.status_code]
            return {**none, "note": refused[r.status_code]}
        r.raise_for_status()
        data = r.json() or {}
        billed = (data.get("billing") or {}).get("creditsCharged") if isinstance(data, dict) else None
        known = isinstance(billed, int) and not isinstance(billed, bool) and billed >= 0
        credits = billed if known else worst  # unknown: keep the worst case booked
        if not known:
            logger.warning("Lusha response for %s carries no credit count; %s booked", domain, worst)
        results = data.get("results") if isinstance(data, dict) else None
        res = results[0] if isinstance(results, list) and results and isinstance(results[0], dict) else {}
        err = res.get("error") if isinstance(res.get("error"), dict) else {}
        out = {"emails": [e for e in res.get("emails") or [] if isinstance(e, dict)],
               "phones": [p for p in res.get("phones") or [] if isinstance(p, dict)],
               "credits": credits, "note": err.get("code") or ""}
        self.conn.execute(
            "UPDATE lusha_calls SET credits = ?, found = ? WHERE id = ?",
            (credits, json.dumps({"emails": len(out["emails"]), "phones": len(out["phones"]), "note": out["note"]}), row_id),
        )
        self.conn.commit()
        return out


def lusha_from_env(conn: Optional[sqlite3.Connection]) -> Optional[LushaClient]:
    """OFF (None) unless LUSHA_API_KEY is set."""
    key = os.environ.get("LUSHA_API_KEY")
    if not key:
        return None
    try:
        monthly = int(os.environ.get("LUSHA_MONTHLY_CREDITS") or 40)
    except ValueError:
        monthly = 40
    return LushaClient(key, conn, monthly)


def apply_lusha(res: dict, found: dict, domain: str = "") -> None:
    """Lusha's own mail and own line fill only what the site left open; a mail at another domain (a parent, an
    old employer) and a number marked do-not-call are skipped."""
    def at_firm(m: str) -> bool:
        host = m.rsplit("@", 1)[-1].lower()
        return not domain or host == domain or host.endswith("." + domain)

    if res.get("email_confidence") not in ("found on a page", "pattern confirmed by the mail server"):
        work = [e for e in found["emails"] if e.get("email") and e.get("type") in ("work", "unknown") and at_firm(str(e["email"]))]
        if work:
            res.update(email=work[0]["email"], email_source="Lusha", email_url=None,
                       email_confidence="found in Lusha" + (f" ({work[0]['confidence']})" if work[0].get("confidence") else ""))
            res.pop("guess", None)
    if res.get("phone_kind") != "direct":
        own = [p for p in found["phones"] if p.get("number") and p.get("type") in ("direct", "mobile") and not p.get("doNotCall")]
        if own:
            res.update(phone=own[0]["number"], phone_source=f"Lusha ({own[0]['type']})", phone_url=None, phone_kind="direct")


LEGAL_WORDS = re.compile(
    r"(?i)\b(gmbh|mbh|ug|ag|kg|co|ohg|e\.?\s?k|gbr|inh|haftungsbeschränkt|ltd|limited|gesellschaft|"
    r"medizintechnik|medizin|medical|technik|systeme?|service|vertrieb|elektronik|und|für|fuer|der|die|das)\b\.?"
)


def firm_tokens(firm: str, domain: str) -> set[str]:
    """Distinctive words of the firm's name (legal form and trade words dropped) and the domain core."""
    core = _fold(LEGAL_WORDS.sub(" ", firm or ""))
    toks = set(re.findall(r"[a-z0-9]{3,}", core))
    toks.add(_site(domain).split(".")[0])
    return toks


def _profile_label(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if host.endswith("linkedin.com") and "/in/" in url:
        return "LinkedIn profile, from search snippet, not opened"
    if host.endswith("xing.com") and "/profile" in url:
        return "XING profile, from search snippet, not opened"
    return "Public page naming the person, from search snippet, not opened"


def _shape(local: str) -> Optional[str]:
    """The address format from the shape of a personal local part alone ('m.weber' -> 'f.last')."""
    if local in GENERIC or any(w in local for w in ("info", "service", "kontakt", "vertrieb", "sales")):
        return None
    if re.fullmatch(r"[a-z]\.[a-z][a-z\-]{2,}", local):
        return "f.last"
    if re.fullmatch(r"[a-z]{2,}\.[a-z][a-z\-]{2,}", local):
        return "first.last"
    if re.fullmatch(r"[a-z]{2,}-[a-z]{3,}", local):
        return "first-last"
    return None


def format_from_search(domain: str, provider: SearchProvider, pause: float = 1.0) -> Optional[str]:
    """The firm's address format from other people's addresses at the domain in web search results
    (a name beside the address decides it; else the address's shape). One query."""
    d = _site(domain)
    try:
        hits = provider.search(f'"@{d}"')
    except (httpx.HTTPError, ValueError) as e:
        logger.warning("format search failed (%s): %s", provider.name, e)
        return None
    time.sleep(pause)
    keys: Counter[str] = Counter()
    for h in hits:
        blob = f"{h.title} {h.snippet}"
        for e in EMAIL_RE.findall(blob):
            e = e.lower()
            if e.split("@")[1] != d:
                continue
            local = e.split("@")[0]
            named = None
            for f, l in NAME_RE.findall(blob):
                for k, v in pattern_locals(translit(f), translit(l)).items():
                    if v == local:
                        named = k
            k = named or _shape(local)
            if k:
                keys[k] += 1
    return keys.most_common(1)[0][0] if keys else None


def find_profiles(
    p: Person, firm: str, domain: str, provider: SearchProvider, pause: float = 1.0
) -> list[dict]:
    """Public profiles whose title or snippet carries both the person's full name and the firm."""
    words = [
        w
        for w in TITLES.sub(" ", re.sub(r"\([^)]*\)", " ", p.name)).split()
        if "." not in w
    ]
    full = f"{words[0]} {words[-1]}" if len(words) >= 2 else p.name
    core = _site(domain).split(".")[0]
    toks = firm_tokens(firm, domain)
    word = (sorted(toks - {core}, key=len, reverse=True) or [core])[0]
    queries = [
        f'"{full}" {word} site:linkedin.com/in',
        f'"{full}" {word} site:xing.com/profile',
        f'"{full}" "{word}"',
    ]
    rx = _name_rx(p)
    out: list[dict] = []
    seen: set[str] = set()
    for q in queries:
        try:
            hits = provider.search(q)
        except (httpx.HTTPError, ValueError) as e:
            logger.warning("profile search failed (%s): %s", provider.name, e)
            break
        time.sleep(pause)
        for h in hits:
            blob = _fold(f"{h.title} {h.snippet}")
            if h.url in seen or _same_site(h.url, domain):
                continue
            if rx.search(blob) and any(
                tok in blob.replace(" ", "") or tok in _fold(h.url) for tok in toks
            ):
                seen.add(h.url)
                out.append(
                    {
                        "label": _profile_label(h.url),
                        "url": h.url,
                        "snippet": h.snippet[:300],
                        "query": q,
                    }
                )
    return out


# -- mail server ----------------------------------------------------------------------------------


def mx_hosts(domain: str) -> list[str]:
    try:
        r = httpx.get(
            "https://cloudflare-dns.com/dns-query",
            params={"name": domain, "type": "MX"},
            headers={"accept": "application/dns-json"},
            timeout=10,
        )
        ans = r.json().get("Answer") or []
    except (httpx.HTTPError, ValueError):
        return []
    mx = []
    for a in ans:
        if a.get("type") == 15:
            pref, host = a["data"].split()
            mx.append((int(pref), host.rstrip(".")))
    return [h for _, h in sorted(mx)]


@dataclass
class SmtpVerdict:
    state: str  # accepted / catch-all / none accepted / blocked / no mx / not possible from this host
    address: Optional[str] = None
    codes: dict = field(default_factory=dict)


def _policy_block(code: int, msg: bytes) -> bool:
    """A 5xx that rejects the connecting host (blocklist, policy), not an unknown mailbox.
    Microsoft 365 answers 550 5.7.x / 'blocked' to residential IPs for every address; its
    'Recipient address rejected: Access denied' (5.4.1, directory-based edge blocking) is an unknown
    mailbox, not a block."""
    m = msg.decode(errors="replace").lower()
    if (
        " 5.4.1" in f" {m}"
        or m.startswith("5.4.1")
        or "recipient address rejected" in m
        or "recipientnotfound" in m
    ):
        return False
    return code >= 500 and (
        " 5.7." in f" {m}"
        or m.startswith("5.7.")
        or any(
            w in m
            for w in (
                "blocked",
                "spamhaus",
                "blacklist",
                "blocklist",
                "policy",
                "access denied",
                "not permitted",
                "relay",
                "reputation",
            )
        )
    )


# mail providers this host could not connect to (port 25 closed, IP block-listed); two of them, with no
# successful connection in the run, stop the mail server check for the rest of the run
_HOST_FAILS: set[str] = set()
_HOST_OK: list[bool] = [False]


def _host_blocked() -> bool:
    return len(_HOST_FAILS) >= 2 and not _HOST_OK[0]


def reset_host_state() -> None:
    _HOST_FAILS.clear()
    _HOST_OK[0] = False


def smtp_check(
    domain: str, cands: list[str], mx: list[str], timeout: int = 12
) -> SmtpVerdict:
    if not mx:
        return SmtpVerdict("no mx")
    if _host_blocked():
        return SmtpVerdict(
            "not possible from this host",
            codes={"reason": "port 25 refused by earlier mail servers"},
        )
    probe = "".join(random.choices(string.ascii_lowercase, k=14)) + "@" + domain
    provider = mx[0].split(".", 1)[-1]
    s = smtplib.SMTP(timeout=timeout, local_hostname=HELO_HOST)
    try:
        code, msg = s.connect(mx[0], 25)  # a refusal here is about this host, not the address
    except (ConnectionRefusedError, TimeoutError) as e:  # port 25 closed on the way out
        s.close()
        _HOST_FAILS.add(provider)
        return SmtpVerdict("blocked", codes={"error": str(e)[:120]})
    except (smtplib.SMTPException, OSError) as e:
        s.close()
        return SmtpVerdict("blocked", codes={"error": str(e)[:120]})
    if code != 220:  # 554 greeting: this host's IP is refused (IONOS: "IP address is block listed")
        s.close()
        _HOST_FAILS.add(provider)
        return SmtpVerdict("blocked", codes={"greeting": code, "error": msg.decode(errors="replace")[:120]})
    _HOST_OK[0] = True
    try:
        with s:
            s.ehlo_or_helo_if_needed()
            code, _ = s.mail(MAIL_FROM)
            if code >= 400:
                return SmtpVerdict("blocked", codes={"MAIL": code})
            code, msg = s.rcpt(probe)
            codes = {"<random>": code}
            if code in (250, 251):
                return SmtpVerdict("catch-all", codes=codes)
            if _policy_block(
                code, msg
            ):  # the server refuses this sender, not the address
                return SmtpVerdict(
                    "blocked",
                    codes={**codes, "reason": msg.decode(errors="replace")[:120]},
                )
            for c in cands:
                time.sleep(1.0)
                code, msg = s.rcpt(c)
                codes[c] = code
                if code in (250, 251):
                    return SmtpVerdict("accepted", c, codes)
                if _policy_block(code, msg):
                    return SmtpVerdict("blocked", codes=codes)
                if code in (
                    421,
                    450,
                    451,
                    452,
                ):  # greylisting / rate limit: stop, not verifiable
                    return SmtpVerdict("blocked", codes=codes)
            return SmtpVerdict("none accepted", codes=codes)
    except (smtplib.SMTPException, OSError) as e:  # a slow or broken server mid-dialog: this firm only
        return SmtpVerdict("blocked", codes={"error": str(e)[:120]})


# -- best route -----------------------------------------------------------------------------------

ROUTES = (
    "Own line and email",
    "Own email",
    "Own line",
    "Firm mobile",
    "Second MD's email",
    "Profile only",
    "Switchboard only",
    "No route found",
)


def own_mail(res: dict) -> bool:
    c = res.get("email_confidence") or ""
    return c in ("found on a page", "pattern confirmed by the mail server") or c.startswith("found in Lusha")


def route_label(res: dict) -> str:
    """One honest label: what Roman can actually use to reach the person, best first."""
    own_mail_ = own_mail(res)
    own_line = res.get("phone_kind") == "direct"
    if own_line and own_mail_:
        return "Own line and email"
    if own_mail_:
        return "Own email"
    if own_line:
        return "Own line"
    if res.get("firm_mobile"):
        return "Firm mobile"
    if res.get("second_email"):
        return "Second MD's email"
    if res.get("profiles"):
        return "Profile only"
    if res.get("phone"):
        return "Switchboard only"
    return "No route found"


def route_detail(res: dict) -> dict:
    keys = (
        "name",
        "role",
        "email",
        "email_url",
        "phone",
        "phone_kind",
        "phone_url",
        "firm_mobile",
        "second_email",
        "profiles",
        "assistant",
        "guess",
    )
    return {k: res[k] for k in keys if res.get(k)}


# -- deeper search brief --------------------------------------------------------------------------


def deeper_brief(
    name: str, role: str, firm: str, domain: str, town: str, tried: list[str]
) -> str:
    return (
        f"Find the direct mail and phone of {name} ({role}) of {firm} ({domain}, {town}). info@ is not enough.\n"
        f"Already tried: {'; '.join(tried)}.\n"
        "In this order, stop at the first direct address or number found on a page, record its URL:\n"
        f"1. Address format: any personal address at {domain} on older versions of the site "
        "(Wayback Machine); apply it.\n"
        f'2. Web search by hand (Bing honours quotes): "{name}" with "{firm}" or {domain}; "@{domain}"; '
        f"with {town}; trade fair exhibitor lists (MEDICA, FIME), association member lists (FBMT, ZVEI, "
        "BVMed, chambers), speaker pages.\n"
        "3. Register and company data: Handelsregister filings (Gesellschafterliste, accounts signatory, "
        "Anmeldung), Bundesanzeiger, North Data, older imprints.\n"
        "4. Public LinkedIn and XING pages only, no login.\n"
        f"5. Phone: Das Örtliche and Das Telefonbuch for {name} in {town} (by hand in a browser), the "
        "switchboard plus the direct-dial pattern of other staff numbers on the site, register filings.\n"
        "Answer: mail, phone, each with source URL and one of: found on a page / pattern confirmed by the "
        "mail server / Guess, not tested; plus the list of what was tried. No paid lookup service."
    )


# -- queue and run --------------------------------------------------------------------------------


def wrong_website(row: sqlite3.Row | dict) -> bool:
    """The firm's domain belongs to someone else (red flag "Wrong website", e.g. maerz.de is the fashion
    firm MAERZ Muenchen KG, not März Internetwork Services AG): nothing on that site is the firm's contact."""
    try:
        flags = row["red_flags"] or ""
    except (KeyError, IndexError):
        return False
    return "wrong website" in str(flags).lower()


def queue(conn: sqlite3.Connection, domain: str, requested_by: str) -> Optional[int]:
    """Queue one firm; returns the job id, the open job's id if one exists, or None (no target)."""
    ensure_job_schema(conn)
    row = conn.execute(
        "SELECT * FROM company_records WHERE domain = ?", (domain,)
    ).fetchone()
    if row is None or wrong_website(row):
        return None
    t = target(row)
    if t is None:
        return None
    open_job = conn.execute(
        "SELECT id FROM enrich_jobs WHERE kind = 'contact' AND domain = ? AND status IN ('queued', 'running')",
        (domain,),
    ).fetchone()
    if open_job:
        return int(open_job[0])
    return int(
        conn.execute(
            "INSERT INTO enrich_jobs (kind, domain, status, requested_by, requested_at, target_name, target_role)"
            " VALUES ('contact', ?, 'queued', ?, ?, ?, ?)",
            (domain, requested_by, _now(), t[0], t[1]),
        ).lastrowid
    )


def queue_requests(conn: sqlite3.Connection) -> list[int]:
    """Jobs for the panel's "Find a direct contact" requests (contact_research_at set after the last
    check). Before 15.12.2026 nothing turned those requests into jobs."""
    try:
        rows = conn.execute(
            "SELECT domain, contact_research_by FROM company_records WHERE contact_research_at IS NOT NULL"
            " AND (contact_checked_at IS NULL OR contact_checked_at < contact_research_at)"
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    ids = []
    for r in rows:
        j = queue(conn, r[0], r[1] or "panel")
        if j:
            ids.append(j)
    return ids


def job_state(conn: sqlite3.Connection, domain: str) -> Optional[dict]:
    """For the UI row "Agent is researching <name>, started by <who>": the latest contact job."""
    ensure_job_schema(conn)
    r = conn.execute(
        "SELECT * FROM enrich_jobs WHERE kind = 'contact' AND domain = ? ORDER BY id DESC LIMIT 1",
        (domain,),
    ).fetchone()
    return dict(r) if r else None


def research(
    row: sqlite3.Row | dict,
    smtp: bool = True,
    fetch: Optional[Fetch] = None,
    mx_lookup: Optional[Callable[[str], list[str]]] = None,
    smtp_fn: Optional[Callable[..., SmtpVerdict]] = None,
    search: Optional[SearchProvider] = None,
    pause: float = 0.5,
    lusha: Optional["LushaClient"] = None,
) -> dict:
    """One firm: returns {name, role, email, email_source, email_confidence, email_url, phone,
    phone_source, phone_url, phone_kind, firm_mobile, second_email, assistant, profiles, guess,
    route, tried, status, deeper_brief}."""
    domain = _site(row["domain"])
    region = _region(domain)
    res: dict = {"tried": [], "status": "needs_deeper"}
    if wrong_website(row):  # never read someone else's site as the firm's contact
        res.update(status="wrong website", route="No route found")
        res["tried"].append("not researched: the domain belongs to another firm (red flag Wrong website)")
        return res
    pages = scan_site(domain, fetch, pause=pause)
    pdfs = sum(1 for u in pages if urlparse(u).path.lower().endswith(".pdf"))
    res["tried"].append(f"site: {len(pages)} pages ({pdfs} PDF)")
    res["pages"] = len(pages)
    tgt, others = people(row, pages)
    if tgt is None:
        res["status"] = "no target"
        res["tried"].append("no owner or managing director in ALLEX or on the imprint")
        ph = find_phone(pages, None, None, region=region)
        if ph:
            res.update(
                phone=ph[0],
                phone_url=ph[1],
                phone_kind=ph[2],
                phone_source="imprint" if "impressum" in ph[1].lower() else "site",
            )
        res["route"] = route_label(res)
        return res
    res.update(name=tgt.name, role=tgt.role)
    emails = site_emails(pages, domain)
    res["site_addresses"] = len(emails)
    hit = direct_on_site(emails, tgt.first, tgt.last)
    if hit:
        res.update(
            email=hit[0],
            email_source="imprint" if "impressum" in hit[1].lower() else "site",
            email_confidence="found on a page",
            email_url=hit[1],
        )
    for o in others:
        h2 = direct_on_site(emails, o.first, o.last)
        if h2 and h2[0] != res.get("email"):
            res["second_email"] = {
                "name": o.name,
                "role": o.role,
                "email": h2[0],
                "url": h2[1],
            }
            break
    learned = learn_format(pages, emails)
    if "email" not in res and not learned and search is not None:
        learned = format_from_search(domain, search)
        res["tried"].append(f"address format from a web search for @{domain}: {learned or 'none found'}")
    res["learned_format"] = learned
    if learned:
        res["tried"].append(f"format at the domain: {learned}")
    if "email" not in res:
        cands = candidates(tgt.first, tgt.last, domain, learned)
        res["candidates"] = cands
        if smtp:
            mx = (mx_lookup or mx_hosts)(domain)
            res["mx"] = mx[:2]
            v = (smtp_fn or smtp_check)(domain, cands, mx)
            res["smtp"] = {"state": v.state, "codes": v.codes}
            res["tried"].append(f"mail server check: {v.state}")
            if v.state == "accepted":
                res.update(
                    email=v.address,
                    email_source="pattern verified",
                    email_confidence="pattern confirmed by the mail server",
                    email_url=None,
                )
            elif v.state == "catch-all":
                res["guess"] = {
                    "email": cands[0],
                    "label": "Guess, not verifiable (catch-all)",
                }
        else:
            res["tried"].append("mail server check: skipped")
        untested = not smtp or res.get("smtp", {}).get("state") in (
            "blocked",
            "no mx",
            "not possible from this host",
        )
        if "email" not in res and "guess" not in res and learned and untested:
            res["guess"] = {"email": cands[0], "label": "Guess, not tested"}
    ph = find_phone(pages, tgt.first, tgt.last, others, region)
    if ph:
        res.update(
            phone=ph[0],
            phone_source="imprint" if "impressum" in ph[1].lower() else "site",
            phone_url=ph[1],
            phone_kind=ph[2],
        )
        res["tried"].append(f"phone: {ph[2]}")
    if res.get("phone_kind") != "direct":
        fm = firm_mobile(pages, [tgt], region)
        if fm and fm[0] != res.get("phone"):
            res["firm_mobile"] = {"phone": fm[0], "url": fm[1]}
    a = assistant(pages, region)
    if a:
        res["assistant"] = a
    if search is not None:
        res["profiles"] = find_profiles(tgt, row["full_name"] or "", domain, search)
        res["tried"].append(
            f"profile search ({search.name}): {len(res['profiles'])} found"
        )
    else:
        res["tried"].append("profile search: off (no search key)")
    def _col(k: str) -> str:
        try:
            return str(row[k] or "").strip()
        except (KeyError, IndexError):
            return ""

    has_mail = any(m and m.split("@")[0].lower() not in GENERIC for m in (_col("owner_email"), _col("gf_email")))
    has_line = _col("owner_phone_kind") == "direct"  # a mail or line already in ALLEX is not bought again
    need = [k for k, miss in (("emails", not own_mail(res) and not has_mail), ("phones", res.get("phone_kind") != "direct" and not has_line)) if miss]
    asked = lusha.asked(domain) if lusha is not None and need else ""
    if asked:
        res["tried"].append(f"Lusha: already asked on {asked}")
    elif lusha is not None and need:
        try:
            first, last = name_words(tgt.name) or (tgt.first, tgt.last)  # Lusha matches names as written
            found = lusha.lookup(first, last, domain, row["full_name"] or "", need)
            apply_lusha(res, found, domain)
            got = [w for w, ok in (("mail", res.get("email_source") == "Lusha"), ("line", str(res.get("phone_source", "")).startswith("Lusha"))) if ok]
            res["tried"].append(f"Lusha ({', '.join(need)}): {' and '.join(got) or 'nothing'}, {found['credits']} credits" + (f", {found['note']}" if found["note"] else ""))
        except Exception as e:  # noqa: BLE001 - a Lusha failure must not lose the site's findings
            res["tried"].append(f"Lusha: failed ({type(e).__name__})")
    elif need:
        res["tried"].append("Lusha: off (no key)")
    res["route"] = route_label(res)
    direct_mail = own_mail(res)
    res["status"] = (
        "done" if direct_mail and res.get("phone_kind") == "direct" else "needs_deeper"
    )
    if res["status"] == "needs_deeper":
        town = row["city"] or row["plz_ort"] or ""
        res["deeper_brief"] = deeper_brief(
            tgt.name, tgt.role, row["full_name"], domain, town, res["tried"]
        )
    return res


def write_contact(conn: sqlite3.Connection, domain: str, res: dict) -> list[str]:
    """Fill-only: a mail or phone a person entered is never overwritten. The route is the job's own."""
    cur = conn.execute(
        "SELECT * FROM company_records WHERE domain = ?", (domain,)
    ).fetchone()
    if cur is None or res.get("status") in ("no target", "wrong website") or wrong_website(cur):
        return []
    srcs = []
    if res.get("email"):
        srcs.append(f"mail: {res['email_source']}")
    if res.get("phone"):
        srcs.append(f"phone: {res['phone_source']} ({res.get('phone_kind')})")
    new = {
        "owner_email": res.get("email"),
        "owner_phone": res.get("phone"),
        "owner_phone_kind": (
            ("direct" if res.get("phone_kind") == "direct" else "switchboard")
            if res.get("phone")
            else None
        ),
        "contact_name": res.get("name"),
        "contact_role": res.get("role"),
        "contact_source": "; ".join(srcs) or None,
        "contact_confidence": res.get("email_confidence"),
        "contact_url": res.get("email_url") or res.get("phone_url"),
    }
    if cur["owner_phone"] not in (None, "") and cur["owner_phone"] != res.get("phone"):
        new["owner_phone_kind"] = (
            None  # a number a person entered keeps no kind of the job's other number
        )
    changed = []
    # a direct line replaces the firm's main line (register, imprint), never a number a person entered
    last = conn.execute(
        "SELECT actor FROM activity_log WHERE domain = ? AND field IN ('owner_phone', 'owner_phone_kind')"
        " ORDER BY id DESC LIMIT 1",
        (domain,),
    ).fetchone()
    better = (
        res.get("phone")
        and res.get("phone_kind") == "direct"
        and cur["owner_phone_kind"] == "switchboard"
        and not (last and last[0] == "register-rematch")  # the 14.12 rematch values stay (check by hand)
    )
    if better:
        new["owner_phone_kind"] = "direct"
        for col in ("contact_source", "contact_url"):  # the label follows the number that replaced the old one
            if new.get(col) and col in cur.keys() and cur[col] not in (None, "") and cur[col] != new[col]:
                conn.execute(f"UPDATE company_records SET {col} = ? WHERE domain = ?", (new[col], domain))
                pipeline_db.log_activity(conn, domain, ACTOR, col, cur[col], str(new[col]))
    for col, val in new.items():
        if val in (None, "") or (
            cur[col] not in (None, "")
            and not (better and col in ("owner_phone", "owner_phone_kind"))
        ):
            continue
        conn.execute(
            f"UPDATE company_records SET {col} = ? WHERE domain = ?", (val, domain)
        )
        pipeline_db.log_activity(conn, domain, ACTOR, col, cur[col], str(val))
        changed.append(col)
    route = res.get("route") or route_label(res)
    detail = json.dumps(route_detail(res), ensure_ascii=False)
    for col, val in (("contact_route", route), ("contact_route_detail", detail)):
        if col in cur.keys() and cur[col] != val:
            conn.execute(
                f"UPDATE company_records SET {col} = ? WHERE domain = ?", (val, domain)
            )
            pipeline_db.log_activity(conn, domain, ACTOR, col, cur[col], val)
            changed.append(col)
    conn.execute(
        "UPDATE company_records SET contact_checked_at = ? WHERE domain = ?",
        (_now(), domain),
    )
    return changed


def run(
    db_path: Path, limit: Optional[int] = None, smtp: bool = True, dry_run: bool = False
) -> list[dict]:
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    out = []
    search = None if dry_run else search_provider_from_env()  # a dry run spends no paid queries
    lusha = None if dry_run else lusha_from_env(conn)
    reset_host_state()
    try:
        if not dry_run:
            pipeline_db.ensure_schema(db_path)
            ensure_job_schema(conn)
            queue_requests(conn)
            conn.commit()
        try:
            jobs = conn.execute(
                "SELECT * FROM enrich_jobs WHERE kind = 'contact' AND status = 'queued' ORDER BY id"
            ).fetchall()
        except sqlite3.OperationalError:
            jobs = []
        for job in jobs[: limit or None]:
            row = conn.execute(
                "SELECT * FROM company_records WHERE domain = ?", (job["domain"],)
            ).fetchone()
            if row is None:
                continue
            if not dry_run:
                conn.execute(
                    "UPDATE enrich_jobs SET status = 'running', started_at = ? WHERE id = ?",
                    (_now(), job["id"]),
                )
                conn.commit()
            try:
                res = research(row, smtp=smtp and not dry_run, search=search, lusha=lusha)
            except Exception as e:  # noqa: BLE001 - one firm must not stop the queue
                logger.exception("contact research failed for %s", job["domain"])
                res = {"status": "failed", "error": str(e)[:300], "tried": []}
            out.append({"domain": job["domain"], **res})
            if not dry_run:
                if res["status"] != "failed":
                    write_contact(conn, job["domain"], res)
                conn.execute(  # a failed or empty search ends the request too: not queued again every round
                    "UPDATE company_records SET contact_checked_at = ? WHERE domain = ?",
                    (_now(), job["domain"]),
                )
                conn.execute(
                    "UPDATE enrich_jobs SET status = ?, finished_at = ?, result = ? WHERE id = ?",
                    (
                        res["status"],
                        _now(),
                        json.dumps(res, ensure_ascii=False),
                        job["id"],
                    ),
                )
                conn.commit()
            time.sleep(2)
        return out
    finally:
        conn.close()


def ro_uri(db_path: Path) -> str:
    """SQLite read-only URI for a path (quoted: '#' or '?' in a folder name break a plain one)."""
    return f"file:{quote(Path(db_path).as_posix(), safe='/:')}?mode=ro"


def _cached_fetch(cache_dir: Path) -> Fetch:
    import hashlib

    cache_dir.mkdir(parents=True, exist_ok=True)
    none = "\x00NONE\x00"

    def fetch(url: str) -> Optional[str]:
        f = cache_dir / (hashlib.sha1(url.encode("utf-8")).hexdigest() + ".txt")
        if f.exists():
            body = f.read_text(encoding="utf-8")
            return None if body == none else body
        body = _http_fetch(url)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(none if body is None else body, encoding="utf-8", errors="replace")
        os.replace(tmp, f)  # a crash mid-write leaves no half page in the cache
        return body

    return fetch


# -- runner on Fly ---------------------------------------------------------------------------------

LOCK_STALE_S = 2 * 3600
SMTP_PER_HOUR = 30  # mail server checks per hour from the Fly IP: slow enough to stay off block lists


def _take_lock(path: Path) -> bool:
    """One runner at a time: a lock file with the pid; a lock older than LOCK_STALE_S is taken over."""
    try:
        if path.exists() and time.time() - path.stat().st_mtime > LOCK_STALE_S:
            path.unlink()
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    return True


def queue_stage(conn: sqlite3.Connection, stage: str, by: str) -> list[int]:
    """Jobs for every firm of a funnel stage ('enrich' = Enriched and later) that has a person and no
    best route yet. Wrong websites and firms without a target are left out by queue()."""
    rows = conn.execute(
        "SELECT domain FROM company_records WHERE review_decision = ?"
        " AND (contact_route IS NULL OR contact_route = '') ORDER BY domain",
        (stage,),
    ).fetchall()
    return [j for j in (queue(conn, r[0], by) for r in rows) if j]


def serve(db_path: Path, interval: int = 600, cap: int = 10, rounds: Optional[int] = None) -> None:
    """The Fly runner (supervisord program contact-job): every `interval` seconds, panel requests become
    jobs and at most `cap` queued firms are researched; mail server checks stay under SMTP_PER_HOUR."""
    lock = Path(db_path).with_name("contact_job.lock")
    done = 0
    window: list[float] = []
    while rounds is None or done < rounds:
        done += 1
        if _take_lock(lock):
            try:
                now = time.time()
                window[:] = [t for t in window if now - t < 3600]
                smtp_left = max(0, SMTP_PER_HOUR - len(window))
                out = run(db_path, limit=min(cap, smtp_left) or cap, smtp=smtp_left > 0)
                window.extend([time.time()] * min(len(out), smtp_left))
                for r in out:
                    logger.warning("contact job %s: %s, %s", r.get("domain"), r.get("status"), r.get("route"))
            except Exception:  # noqa: BLE001 - the runner keeps going; the next round retries
                logger.exception("contact runner round failed")
            finally:
                lock.unlink(missing_ok=True)
        if rounds is None or done < rounds:
            time.sleep(interval)


def dry_run_domains(
    db_path: Path,
    domains: list[str],
    smtp: bool = False,
    workers: int = 4,
    search: Optional[SearchProvider] = None,
    cache_dir: Optional[Path] = None,
) -> list[dict]:
    """Research the given firms read-only: no job, no write, the DB opened read-only. With cache_dir,
    every fetched page is kept there and a second run reads it from disk (same pages, no refetch)."""
    fetch = _cached_fetch(cache_dir) if cache_dir else None
    conn = sqlite3.connect(ro_uri(db_path), uri=True)
    conn.row_factory = sqlite3.Row
    rows = []
    for d in domains:
        r = conn.execute(
            "SELECT * FROM company_records WHERE domain = ? OR domain = ?",
            (d, "www." + d),
        ).fetchone()
        rows.append((d, dict(r) if r else None))
    conn.close()

    def one(item: tuple[str, Optional[dict]]) -> dict:
        d, r = item
        if r is None:
            return {"domain": d, "status": "not in the DB"}
        try:
            return {"domain": d, **research(r, smtp=smtp, search=search, fetch=fetch, pause=0.5 if not cache_dir else 0.2)}
        except Exception as e:  # noqa: BLE001 - one firm must not stop the run
            logger.exception("contact research failed for %s", d)
            return {"domain": d, "status": "failed", "error": str(e)[:300]}

    with ThreadPoolExecutor(max(1, workers)) as ex:
        return list(ex.map(one, rows))


def main(argv: Optional[list[str]] = None) -> None:
    ap = argparse.ArgumentParser(
        description="Owner / managing director direct contact research"
    )
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--queue", nargs="*", default=None, help="domains to queue")
    ap.add_argument("--by", default="cli")
    ap.add_argument("--queue-stage", default=None, help="queue every firm of this review stage (e.g. enrich) without a route")
    ap.add_argument("--serve", action="store_true", help="the Fly runner: loop, lock, capped rounds")
    ap.add_argument("--interval", type=int, default=600, help="with --serve: seconds between rounds")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--no-smtp", action="store_true", help="skip the mail server check")
    ap.add_argument(
        "--dry-run", action="store_true", help="no writes, no mail server check"
    )
    ap.add_argument(
        "--domains",
        nargs="*",
        default=None,
        help="with --dry-run: research these firms read-only",
    )
    ap.add_argument(
        "--workers",
        type=int,
        default=4,
        help="with --domains: firms in parallel (each firm sequential)",
    )
    ap.add_argument(
        "--smtp-in-dry-run",
        action="store_true",
        help="with --domains: run the mail server check too",
    )
    ap.add_argument(
        "--search-in-dry-run",
        action="store_true",
        help="with --domains: run the profile search too (spends queries when a key is set)",
    )
    ap.add_argument("--cache", type=Path, default=None, help="with --domains: keep fetched pages here, reuse them")
    ap.add_argument("--out", type=Path, default=None, help="write the JSON result here")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    result: Optional[list[dict]] = None
    if a.domains:
        if not a.dry_run:
            ap.error("--domains runs read-only: add --dry-run")
        result = dry_run_domains(
            a.db,
            a.domains,
            smtp=a.smtp_in_dry_run,
            workers=a.workers,
            search=search_provider_from_env() if a.search_in_dry_run else None,
            cache_dir=a.cache,
        )
    elif a.serve:
        logging.getLogger().setLevel(logging.WARNING)
        serve(a.db, interval=a.interval, cap=a.limit or 10)
    else:
        if a.queue_stage:
            conn = sqlite3.connect(a.db, timeout=10)
            conn.row_factory = sqlite3.Row
            ids = queue_stage(conn, a.queue_stage, a.by)
            conn.commit()
            conn.close()
            print(f"queued {len(ids)} firms of stage {a.queue_stage}")
        if a.queue:
            conn = sqlite3.connect(a.db, timeout=10)
            conn.row_factory = sqlite3.Row
            for d in a.queue:
                print(d, queue(conn, d, a.by))
            conn.commit()
            conn.close()
        if a.run:
            result = run(a.db, a.limit, smtp=not a.no_smtp, dry_run=a.dry_run)
    if result is not None:
        txt = json.dumps(result, ensure_ascii=False, indent=1)
        if a.out:
            a.out.write_text(txt, encoding="utf-8")
        else:
            print(txt)


if __name__ == "__main__":
    main()

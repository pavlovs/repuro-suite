"""Owner / managing director direct contact research (Roman 11.12.2026: "info@ is not good enough").

Target: the owner when the owner is a natural person (not group, not PE), else the managing director
(``gf_name``). No target, no job. The UI button queues a job (``queue``); ``run`` works the queue:

1. Site scan (free): home, imprint, contact, team, about, press pages and links to them. A direct
   address at the domain that carries the target's name wins ("found on a page", URL recorded).
2. Address format: other personal addresses on those pages show the firm's format
   (first.last, f.last, ...); that pattern is tried first.
3. Mail server: MX by DNS over HTTPS, then an SMTP RCPT check per candidate without sending
   (a random address first: a server that accepts it is catch-all, so the candidates are only
   "pattern, not verifiable"). Stops at the first accepted address. Only from a host whose port 25
   is not blocked (Fly: yes; Roman's PC: IONOS refuses residential IPs).
4. Phone: a number next to the target's name on the firm's pages (direct dial), else the imprint
   switchboard.
5. Nothing direct found: the job ends ``needs_deeper`` with the deeper-search brief (register filings,
   web search, trade fair and association lists, public profiles, phone books) for an agent run.

Writes fill-only (a value a person entered wins) to owner_email, owner_phone, contact_name,
contact_role, contact_source, contact_confidence, contact_url, contact_checked_at; activity_log actor
``contact-research``. No paid service. Rate-limited: one firm at a time, pauses between requests.

CLI::

    python -m src.pipeline.contact_job --db PATH --queue DOMAIN --by roman
    python -m src.pipeline.contact_job --db PATH --run [--limit 5] [--no-smtp] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import logging
import random
import re
import smtplib
import socket
import sqlite3
import string
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urljoin, urlparse

import httpx

from src.pipeline import db as pipeline_db
from src.pipeline.enrich import _is_natural_person_name
from src.pipeline.register_job import ensure_job_schema

logger = logging.getLogger(__name__)

ACTOR = "contact-research"
HELO_HOST = "repuro.de"
MAIL_FROM = "check@repuro.de"
PAGE_PATHS = (
    "",
    "/impressum",
    "/kontakt",
    "/team",
    "/ueber-uns",
    "/unternehmen",
    "/about",
    "/presse",
)
LINK_WORDS = (
    "impressum",
    "kontakt",
    "team",
    "ansprechpartner",
    "ueber-uns",
    "über-uns",
    "unternehmen",
    "about",
    "presse",
    "management",
    "geschaeftsfuehrung",
)
GENERIC = frozenset(
    "info kontakt contact office mail post service support verwaltung buchhaltung empfang zentrale "
    "bewerbung jobs karriere career presse marketing datenschutz webmaster admin sales vertrieb "
    "bestellung bestellungen anfrage technik einkauf rechnung rechnungen hotline team order shop "
    "noreply no-reply newsletter praxis labor".split()
)
TITLES = re.compile(
    r"\b(dr|prof|dipl|ing|med|rer|nat|herr|frau|mr|mrs|ms|mba|msc|bsc|ma|ba)\b\.?", re.I
)
# owners that are no person to write to (community of heirs, partnerships, foundations, firms)
NOT_A_PERSON = re.compile(
    r"(?i)\b(erbengemeinschaft|gbr|stiftung|verein|gmbh|mbh|ag|kg|ug|holding|beteiligung\w*)\b"
)
EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
PHONE_RE = re.compile(r"(?:\+49|0049|\b0)[\s\-/().]*\d[\d\s\-/().]{5,18}\d")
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

Fetch = Callable[[str], Optional[str]]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


# -- target and patterns --------------------------------------------------------------------------


def _display(name: str) -> str:
    """'MR FRANK MIERSCH' -> 'Frank Miersch' (register exports sometimes carry an English salutation)."""
    name = re.sub(r"(?i)^(mr|mrs|ms)\.?\s+", "", name.strip())
    return name.title() if name.isupper() else name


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


def name_parts(name: str) -> Optional[tuple[str, str]]:
    """(first, last) transliterated; titles dropped; 'von'/'van' kept with the last name."""
    words = [
        w
        for w in TITLES.sub(" ", name).replace(",", " ").split()
        if len(w) > 1 and "." not in w
    ]
    if len(words) < 2:
        return None
    last = words[-1]
    if len(words) >= 3 and words[-2].lower() in ("von", "van", "de", "zu"):
        last = words[-2] + words[-1]
    f, l = translit(words[0]), translit(last)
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


# -- site scan ------------------------------------------------------------------------------------


def _http_fetch(url: str) -> Optional[str]:
    try:
        r = httpx.get(
            url,
            timeout=10,
            follow_redirects=True,
            verify=False,
            headers={"User-Agent": "Mozilla/5.0 (compatible; RepuroResearch/1.0)"},
        )
        if r.status_code == 200 and "html" in r.headers.get("content-type", "html"):
            return r.text
    except httpx.HTTPError:
        return None
    return None


def _text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d)>", "\n", html)
    html = re.sub(r"(?s)<[^>]+>", " ", html)
    for a, b in (
        ("&amp;", "&"),
        ("&nbsp;", " "),
        ("&#64;", "@"),
        ("&#x40;", "@"),
        ("&auml;", "ä"),
        ("&ouml;", "ö"),
        ("&uuml;", "ü"),
        ("&szlig;", "ß"),
        ("&Auml;", "Ä"),
        ("&Ouml;", "Ö"),
        ("&Uuml;", "Ü"),
    ):
        html = html.replace(a, b)
    html = re.sub(r"\s*(\(at\)|\[at\]| at )\s*", "@", html)
    html = re.sub(r"\s*(\(dot\)|\[dot\]| punkt )\s*", ".", html)
    return re.sub(r"[ \t]+", " ", html)


def scan_site(
    domain: str, fetch: Fetch = _http_fetch, pause: float = 0.5
) -> dict[str, str]:
    """{url: visible text} for the home page, the standard pages and linked contact/team pages."""
    base = f"https://{domain}"
    for alt in (
        base,
        f"https://www.{domain}",
        f"http://{domain}",
        f"http://www.{domain}",
    ):
        if fetch(alt):  # first reachable variant of the site is the base
            base = alt
            break
        time.sleep(pause)
    pages: dict[str, str] = {}
    queue = [base + p for p in PAGE_PATHS]
    seen: set[str] = set()
    while queue and len(pages) < 12:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        html = fetch(url)
        time.sleep(pause)
        if not html:
            continue
        pages[url] = _text(html)
        if url == base:
            for href in re.findall(r'href=["\']([^"\'#]+)', html):
                full = urljoin(base + "/", href)
                if urlparse(full).netloc.replace("www.", "") == domain.replace(
                    "www.", ""
                ) and any(w in full.lower() for w in LINK_WORDS):
                    queue.append(full.split("?")[0])
    return pages


def site_emails(pages: dict[str, str], domain: str) -> dict[str, str]:
    """{address: url} for addresses at the firm's domain (or a subdomain of it)."""
    d = domain.lower().replace("www.", "")
    out: dict[str, str] = {}
    for url, text in pages.items():
        for e in EMAIL_RE.findall(text):
            e = e.lower().strip(".")
            if e.split("@")[1].endswith(d):
                out.setdefault(e, url)
    return out


def direct_on_site(
    emails: dict[str, str], first: str, last: str
) -> Optional[tuple[str, str]]:
    for e, url in emails.items():
        local = e.split("@")[0]
        if last in local and (first in local or local.startswith(first[0])):
            return e, url
    for e, url in emails.items():  # last name alone, e.g. mueller@
        if e.split("@")[0] == last:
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


def _norm_phone(p: str) -> str:
    p = re.sub(r"\(0\)", "", p)  # "+49 (0)30 ..." -> "+49 30 ..."
    p = re.sub(r"[^\d+]", "", p)
    return (
        "+49" + p[1:]
        if p.startswith("0") and not p.startswith("00")
        else p.replace("0049", "+49", 1)
    )


def translit_keep(s: str) -> str:
    """Umlauts transliterated, case kept (so a transliterated last name matches the page text)."""
    for a, b in (
        ("ä", "ae"),
        ("ö", "oe"),
        ("ü", "ue"),
        ("ß", "ss"),
        ("Ä", "Ae"),
        ("Ö", "Oe"),
        ("Ü", "Ue"),
    ):
        s = s.replace(a, b)
    return s


def find_phone(
    pages: dict[str, str], last: Optional[str]
) -> Optional[tuple[str, str, str]]:
    """(number, url, 'direct'|'switchboard'): a number just after the target's name that is not the
    firm's main number (imprints list the owner right above the switchboard), else the main number."""
    main: Optional[tuple[str, str]] = None
    for url, text in pages.items():
        if (
            "impressum" in url.lower()
            or "kontakt" in url.lower()
            or url.rstrip("/").count("/") == 2
        ):
            m = re.search(
                r"(?i)\b(tel(?:efon)?|fon|phone)\b[.:\s]*(" + PHONE_RE.pattern + ")",
                text,
            )
            if m:
                main = (_norm_phone(m.group(2)), url)
                break
    if last:
        for url, text in pages.items():
            t = translit_keep(text)
            for m in re.finditer(re.escape(last), t, re.I):
                win = t[m.end() : m.end() + 200]
                for ph in PHONE_RE.finditer(win):
                    if "fax" in win[max(0, ph.start() - 10) : ph.start()].lower():
                        continue
                    if main is None or _norm_phone(ph.group(0)) != main[0]:
                        return _norm_phone(ph.group(0)), url, "direct"
                    break
    return (main[0], main[1], "switchboard") if main else None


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
    state: str  # accepted / catch-all / none accepted / blocked / no mx
    address: Optional[str] = None
    codes: dict = field(default_factory=dict)


def _policy_block(code: int, msg: bytes) -> bool:
    """A 5xx that rejects the connecting host (blocklist, policy), not an unknown mailbox.
    Microsoft 365 answers 550 5.7.x / 'blocked' to residential IPs for every address."""
    m = msg.decode(errors="replace").lower()
    return code >= 500 and (
        " 5.7." in f" {m}" or m.startswith("5.7.") or any(
            w in m for w in ("blocked", "spamhaus", "blacklist", "blocklist", "policy", "access denied",
                             "not permitted", "relay", "reputation")
        )
    )


def smtp_check(
    domain: str, cands: list[str], mx: list[str], timeout: int = 12
) -> SmtpVerdict:
    if not mx:
        return SmtpVerdict("no mx")
    probe = "".join(random.choices(string.ascii_lowercase, k=14)) + "@" + domain
    try:
        with smtplib.SMTP(mx[0], 25, timeout=timeout, local_hostname=HELO_HOST) as s:
            s.ehlo_or_helo_if_needed()
            code, _ = s.mail(MAIL_FROM)
            if code >= 400:
                return SmtpVerdict("blocked", codes={"MAIL": code})
            code, msg = s.rcpt(probe)
            codes = {"<random>": code}
            if code in (250, 251):
                return SmtpVerdict("catch-all", codes=codes)
            if _policy_block(code, msg):  # the server refuses this sender, not the address
                return SmtpVerdict("blocked", codes={**codes, "reason": msg.decode(errors="replace")[:120]})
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
    except (smtplib.SMTPException, OSError) as e:
        return SmtpVerdict("blocked", codes={"error": str(e)[:120]})


# -- deeper search brief --------------------------------------------------------------------------


def deeper_brief(
    name: str, role: str, firm: str, domain: str, town: str, tried: list[str]
) -> str:
    return (
        f"Find the direct mail and phone of {name} ({role}) of {firm} ({domain}, {town}). info@ is not enough.\n"
        f"Already tried: {'; '.join(tried)}.\n"
        "In this order, stop at the first direct address or number found on a page, record its URL:\n"
        f"1. Address format: any personal address at {domain} (staff pages, PDFs such as price lists, "
        "certificates, brochures, job ads, press releases, older versions on the Wayback Machine); apply it.\n"
        f'2. Web search: "{name}" with "{firm}" or {domain}; "@{domain}"; with {town}; trade fair exhibitor '
        "lists (MEDICA, FIME), association member lists (FBMT, ZVEI, BVMed, chambers), speaker pages.\n"
        "3. Register and company data: Handelsregister filings (Gesellschafterliste, accounts signatory, "
        "Anmeldung), Bundesanzeiger, North Data, older imprints.\n"
        "4. Public LinkedIn and XING pages only, no login.\n"
        f"5. Phone: Das Örtliche and Das Telefonbuch for {name} in {town} (by hand in a browser), the "
        "switchboard plus the direct-dial pattern of other staff numbers on the site, register filings.\n"
        "Answer: mail, phone, each with source URL and one of: found on a page / pattern confirmed by the "
        "mail server / pattern not verifiable; plus the list of what was tried. No paid lookup service."
    )


# -- queue and run --------------------------------------------------------------------------------


def queue(conn: sqlite3.Connection, domain: str, requested_by: str) -> Optional[int]:
    """Queue one firm; returns the job id, the open job's id if one exists, or None (no target)."""
    ensure_job_schema(conn)
    row = conn.execute(
        "SELECT * FROM company_records WHERE domain = ?", (domain,)
    ).fetchone()
    if row is None:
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


def job_state(conn: sqlite3.Connection, domain: str) -> Optional[dict]:
    """For the UI row "Agent is researching <name>, started by <who>": the latest contact job."""
    ensure_job_schema(conn)
    r = conn.execute(
        "SELECT * FROM enrich_jobs WHERE kind = 'contact' AND domain = ? ORDER BY id DESC LIMIT 1",
        (domain,),
    ).fetchone()
    return dict(r) if r else None


def research(
    row: sqlite3.Row,
    smtp: bool = True,
    fetch: Fetch = _http_fetch,
    mx_lookup: Callable[[str], list[str]] = mx_hosts,
    smtp_fn: Callable[..., SmtpVerdict] = smtp_check,
) -> dict:
    """One firm: returns {name, role, email, email_source, email_confidence, email_url, phone,
    phone_source, phone_url, tried, status, deeper_brief}."""
    domain = row["domain"].lower().replace("www.", "")
    t = target(row)
    res: dict = {"tried": [], "status": "needs_deeper"}
    if t is None:
        res["status"] = "no target"
        return res
    name, role = t
    res.update(name=name, role=role)
    parts = name_parts(name)
    pages = scan_site(domain, fetch)
    res["tried"].append(f"site: {len(pages)} pages")
    emails = site_emails(pages, domain)
    if parts:
        first, last = parts
        hit = direct_on_site(emails, first, last)
        if hit:
            src = "imprint" if "impressum" in hit[1].lower() else "site"
            res.update(
                email=hit[0],
                email_source=src,
                email_confidence="found on a page",
                email_url=hit[1],
            )
        learned = learn_format(pages, emails)
        res["learned_format"] = learned
        if learned:
            res["tried"].append(f"format at the domain: {learned}")
        if "email" not in res:
            cands = candidates(first, last, domain, learned)
            mx = mx_lookup(domain)
            res["mx"] = mx[:2]
            if smtp:
                v = smtp_fn(domain, cands, mx)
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
                    res.update(
                        email=cands[0],
                        email_source="pattern unverified",
                        email_confidence="pattern, not verifiable (catch-all)",
                        email_url=None,
                    )
            else:
                res["tried"].append("mail server check: skipped")
            res["candidates"] = cands
        ph = find_phone(pages, last)
    else:
        res["tried"].append("name not splittable into first and last")
        ph = find_phone(pages, None)
    if ph:
        res.update(
            phone=ph[0],
            phone_source="imprint" if "impressum" in ph[1].lower() else "site",
            phone_url=ph[1],
            phone_kind=ph[2],
        )
        res["tried"].append(f"phone: {ph[2]}")
    direct_mail = res.get("email_confidence") in (
        "found on a page",
        "pattern confirmed by the mail server",
    )
    direct_phone = res.get("phone_kind") == "direct"
    res["status"] = "done" if direct_mail and direct_phone else "needs_deeper"
    if res["status"] == "needs_deeper":
        town = row["city"] or row["plz_ort"] or ""
        res["deeper_brief"] = deeper_brief(
            name, role, row["full_name"], domain, town, res["tried"]
        )
    return res


def write_contact(conn: sqlite3.Connection, domain: str, res: dict) -> list[str]:
    """Fill-only: a mail or phone a person entered is never overwritten."""
    cur = conn.execute(
        "SELECT * FROM company_records WHERE domain = ?", (domain,)
    ).fetchone()
    if cur is None or res.get("status") == "no target":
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
        new["owner_phone_kind"] = None  # a number a person entered keeps no kind of the job's other number
    changed = []
    # a direct line replaces the firm's main line (register, imprint), never a number a person entered
    better = res.get("phone") and res.get("phone_kind") == "direct" and cur["owner_phone_kind"] == "switchboard"
    if better:
        new["owner_phone_kind"] = "direct"
    for col, val in new.items():
        if val in (None, "") or (cur[col] not in (None, "") and not (better and col in ("owner_phone", "owner_phone_kind"))):
            continue
        conn.execute(
            f"UPDATE company_records SET {col} = ? WHERE domain = ?", (val, domain)
        )
        pipeline_db.log_activity(conn, domain, ACTOR, col, cur[col], str(val))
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
    try:
        if not dry_run:
            pipeline_db.ensure_schema(db_path)
        ensure_job_schema(conn) if not dry_run else None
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
                res = research(row, smtp=smtp and not dry_run)
            except Exception as e:  # noqa: BLE001 - one firm must not stop the queue
                logger.exception("contact research failed for %s", job["domain"])
                res = {"status": "failed", "error": str(e)[:300], "tried": []}
            out.append({"domain": job["domain"], **res})
            if not dry_run:
                if res["status"] != "failed":
                    write_contact(conn, job["domain"], res)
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


def main(argv: Optional[list[str]] = None) -> None:
    ap = argparse.ArgumentParser(
        description="Owner / managing director direct contact research"
    )
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--queue", nargs="*", default=None, help="domains to queue")
    ap.add_argument("--by", default="cli")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--no-smtp", action="store_true", help="skip the mail server check")
    ap.add_argument(
        "--dry-run", action="store_true", help="no writes, no mail server check"
    )
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    if a.queue:
        conn = sqlite3.connect(a.db, timeout=10)
        conn.row_factory = sqlite3.Row
        for d in a.queue:
            print(d, queue(conn, d, a.by))
        conn.commit()
        conn.close()
    if a.run:
        print(
            json.dumps(
                run(a.db, a.limit, smtp=not a.no_smtp, dry_run=a.dry_run),
                ensure_ascii=False,
                indent=1,
            )
        )


if __name__ == "__main__":
    main()

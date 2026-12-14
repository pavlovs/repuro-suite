"""The firm's own imprint: legal name, address, register number, managing director, phone, mail (free).

Why (Roman 14.12.2026): web discovery stored a piece of the page title as the firm name
("Apple Systemhaus ... - bundesweit" -> "bundesweit"), the list showed it and the paid register pull
searched for it. A German site must name the legal entity in its imprint, so the name, the address and the
register number come from there before a credit is spent.

* ``fetch``: home page, then the linked imprint page (or the usual paths). Public pages only; results go to a
  cache file so a second run costs no request.
* ``parse``: pure, text in, facts out. A name is returned only with a legal form (or a named sole owner) and
  only when the imprint's own address block or the firm's domain backs it: the web agency, the insurer and the
  photo credits in the same page also carry a legal form.
* ``backfill``: fills what is empty, corrects ``full_name`` only where it is a web domain or a page title, and
  logs every change to ``activity_log`` (actor ``imprint``). A name a person typed is never touched.

CLI::

    python -m src.pipeline.imprint --db PATH                  # dry run: counts and examples
    python -m src.pipeline.imprint --db PATH --write
"""

from __future__ import annotations

import argparse
import html as _html
import json
import logging
import re
import sqlite3
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Iterable, Optional
from urllib.parse import urljoin, urlparse

import httpx

from src.pipeline import db as pipeline_db

logger = logging.getLogger(__name__)

ACTOR = "imprint"
DEFAULT_CACHE = Path(__file__).resolve().parents[2] / "data" / "imprint_cache.db"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0 Safari/537.36"
)
WORKERS = 16
CACHE_DAYS = 60

# -- names --------------------------------------------------------------------------------------

_FORM = (
    r"(?:(?:gemeinnützige\s+)?(?:g|G)?(?:GmbH|GMBH|Gmbh|gmbh|GesmbH|Ges\.\s?m\.\s?b\.\s?H\.?|G\.m\.b\.H\.)"
    r"(?:\s*&\s*Co\.?\s*(?:KGaA|KG|OHG|oHG))?"
    r"|(?:SE|AG|UG)\s*&\s*Co\.?\s*(?:KGaA|KG)"
    r"|UG\s*\(?\s*haftungsbeschr(?:ä|ae)nkt\s*\)?(?:\s*&\s*Co\.?\s*KG)?"
    r"|(?:[\w.-]*gesellschaft|Gesellschaft)\s+(?:mbH|m\.\s?b\.\s?H\.?|mit beschr(?:ä|ae)nkter Haftung)(?:\s*&\s*Co\.?\s*KG)?"
    r"|mbH(?:\s*&\s*Co\.?\s*KG)?"
    r"|Aktiengesellschaft|KGaA|PartGmbB|Sàrl|Sarl|GbR|OHG|oHG|KG|AG|UG|SE"
    r"|e\.\s?K(?:fm|fr)?\.?|e\.\s?V\.|eG|B\.\s?V\.|Ltd\.?|Limited|S\.\s?r\.\s?l\.|Inc\.)"
)
LEGAL_FORM_RE = re.compile(rf"(?<![\w.]){_FORM}(?![\w])")
_LEGAL_ANY_RE = re.compile(
    r"(?i)(?<![\w.])(g?gmbh|ges\.?\s?m\.?\s?b\.?\s?h\.?|m\.\s?b\.\s?h\.?|mbh|ag|kg|kgaa|ug|ohg|gbr|se|eg|partgmbb|b\.?\s?v\.?|ltd\.?|inc\.?"
    r"|s\.?\s?r\.?\s?l\.?|sarl|limited|aktiengesellschaft|e\.\s?k(?:fm|fr)?\.?|e\.\s?u\.?|e\.\s?v\.?)(?![\w])"
)


def has_legal_form(name: Optional[str]) -> bool:
    return bool(_LEGAL_ANY_RE.search(name or ""))


def _translit(s: str) -> str:
    s = s.lower()
    for a, b in (
        ("ä", "ae"),
        ("ö", "oe"),
        ("ü", "ue"),
        ("ß", "ss"),
        ("é", "e"),
        ("è", "e"),
    ):
        s = s.replace(a, b)
    return s


_NOISE = frozenset(
    "gmbh mbh und the der die das fuer fur von co kg ag ug haftungsbeschraenkt gesellschaft inhaber inh "
    "deutschland germany service services medizintechnik medizin medical medizinische technik med systeme system "
    "praxis klinik home startseite willkommen".split()
)


def _tokens(s: str) -> list[str]:
    return [
        t
        for t in re.split(r"[^a-z0-9]+", _translit(s or ""))
        if len(t) >= 3 and t not in _NOISE
    ]


def _domain_core(domain: str) -> str:
    d = re.sub(r"^www\.", "", (domain or "").lower())
    return re.sub(r"[^a-z0-9]", "", d.rsplit(".", 1)[0])


def backs_domain(name: str, domain: str) -> bool:
    """The name and the web domain share a distinctive word, the run-together name or its initials."""
    core = _domain_core(domain)
    if not core:
        return False
    plain = _LEGAL_ANY_RE.sub(" ", name or "")
    if any(t in core for t in _tokens(plain)):
        return True
    words = [w for w in re.split(r"[^a-z0-9]+", _translit(plain)) if w]
    joined = "".join(words)
    if len(joined) >= 4 and (joined in core or (len(core) >= 4 and core in joined)):
        return True
    initials = "".join(w[0] for w in words)
    return len(initials) >= 3 and core.startswith(initials)


def is_stand_in(name: Optional[str], domain: str) -> bool:
    """True when the stored name is no firm name: empty, the web domain, or a piece of a page title.

    A trade name that belongs to the domain ("Löwe Medizintechnik", loewe-med.de) is a name, not a stand-in."""
    n = (name or "").strip()
    d = re.sub(r"^www\.", "", (domain or "").lower())
    if not n or re.sub(r"^www\.", "", n.lower()) == d:
        return True
    if has_legal_form(n):
        # "Gerätewagen - dengg Medizintechnik GmbH": the legal name sits behind a page-title part
        m = re.split(r"\s[-–—|:]\s|\|", n)
        return len(m) > 1 and not backs_domain(m[0], domain) and not has_legal_form(m[0])
    if re.search(r"\s[-–—|]\s|[|]|:\s|®|!|\?|,\s", n) or re.search(
        r"(?i)^(home|startseite|willkommen|impressum|kontakt)\b", n
    ):
        return True
    return not backs_domain(n, domain)


_OWNER_WORD_RE = re.compile(r"(?i)\b(inh\.?|inhaber(?:in)?|fa\.)(?![a-z])")
_GENERIC_RE = re.compile(
    r"(?i)^(?:bundesweit|startseite|home|links|kontakt|impressum|jetzt|angebote?|anfragen|ihre?n?|unsere?n?|partner|deutscher?|deutschlandweit|und|für|fuer|"
    r"von|bei|in|im|der|die|das|mit|nach|aus|den|dem|ohne|it|edv|mtk|stk|dguv|v3|din|nrw|medical|medizin\w*|medizinische\w*|equipment|panel|pc|"
    r"\w*(?:geräte?n?|wartung|reparatur|service|vertrieb|prüfung\w*|technik|technische|bereiche|lösungen|praxis|praxen|klinik(?:en)?|ärzte|arzt|arztpraxen|"
    r"wagen|möbel|gesundheitswesen|gesundheitseinrichtungen|systemhaus|beratung|hardware|software|produkte|leistungen|anlagen|einrichtung(?:en)?))$"
)


def is_page_title(name: Optional[str], domain: str) -> bool:
    """Certain case of a stand-in: a piece of a page title ("bundesweit", "Wartung & Reparatur - MedConcept").
    A name with a legal form or an owner in it is never one, also when the domain does not back it."""
    n = (name or "").strip()
    if not n or has_legal_form(n) or _OWNER_WORD_RE.search(n) or n.lower() == domain.lower():
        return False
    words = [w for w in re.split(r"[^\wäöüÄÖÜß]+", n) if w]
    if words and all(_GENERIC_RE.match(w) or w.isdigit() for w in words):
        return not backs_domain(n, domain)
    return bool(re.search(r"\s[-–—|•]\s|[|]|:\s|\?|!", n))


def title_name(title: str, domain: str) -> Optional[str]:
    """The part of a page title that is the firm ("Wartung & Reparatur - MedConcept" -> "MedConcept"), or None."""
    parts = [x.strip(" ,.!®") for x in re.split(r"\s[-–—|•:]\s|\||:\s|,\s", title or "")]
    good = [x for x in parts if 3 <= len(x) <= 45 and len(x.split()) <= 5 and backs_domain(x, domain)
            and not re.match(r"(?i)(home|startseite|willkommen|impressum|kontakt|ihr|bei|von)\b", x)
            and re.sub(r"^www\.", "", x.lower()) != re.sub(r"^www\.", "", domain.lower())]
    return min(good, key=len) if good else None


# -- text ---------------------------------------------------------------------------------------


def _cut(t: str, start: str, end: str) -> str:
    """Remove every ``start ... end`` block in one pass; an unclosed block runs to the end of the page."""
    low, out, at = t.lower(), [], 0
    while (a := low.find(start, at)) >= 0:
        out.append(t[at:a])
        b = low.find(end, a + len(start))
        if b < 0:
            return "".join(out)
        at = b + len(end)
        if end.startswith("</"):  # "</script >"
            gt = low.find(">", at)
            at = gt + 1 if gt >= 0 else len(t)
    out.append(t[at:])
    return " ".join(out)


_BLOCK_TAG_RE = re.compile(
    r"(?i)<br\s*/?>|</?(?:p|div|li|ul|ol|tr|td|th|table|h[1-6]|section|article|address|header|footer|dd|dt|dl|nav)\b[^<>]*>"
)


def page_text(html: str) -> str:
    """Visible text, one line per block element, entities and (at) spellings resolved."""
    t = _cut(html or "", "<!--", "-->")
    for tag in ("script", "style", "noscript", "template", "svg", "select"):
        t = _cut(t, f"<{tag}", f"</{tag}")
    t = " ".join(t.split())  # a line break in the source is no line break on screen
    t = _html.unescape(re.sub(r"<[^<>]+>", "", _BLOCK_TAG_RE.sub("\n", t)))
    t = t.replace("\u200b", "").replace("\u00ad", "")
    lines = [" ".join(x.split()) for x in t.split("\n")]
    t = "\n".join(x for x in lines if x)
    t = re.sub(r" ?(?:\(at\)|\[at\]|\{at\}) ?", "@", t, flags=re.I)
    return re.sub(r" ?(?:\(dot\)|\[dot\]|\(punkt\)) ?", ".", t, flags=re.I)


_HEAD_RE = re.compile(
    r"(?i)angaben\s+(?:gem(?:ä|ae)(?:ß|ss)|nach|laut|zum)|^\s*impressum\b|^\s*imprint\b|diensteanbieter|^anbieter\b|§\s*5\s*(?:abs\. ?\d\s*)?(?:tmg|ddg)|"
    r"herausgeber|verantwortlich\s+f(?:ü|ue)r\s+(?:den|die)\s+inhalt|betreiber(?:in)?\s+(?:der|dieser)|medieninhaber|offenlegung"
)
# a legal entity on these lines (or right under such a heading) is somebody else
_OTHER_RE = re.compile(
    r"(?i)webdesign|web-design|konzept(?:ion)?\b|umsetzung|realisier|realisation|hosting|hoster|provider|agentur|gestaltung|programmier|design\s*(?:&|und|:|by)|"
    r"bildnachweis|bildquelle|fotos?\b|fotograf|photo|bilder\b|grafik|versicher|haftpflicht|fotolia|shutterstock|istock|adobe|pixabay|google|facebook|"
    r"meta platforms|youtube|linkedin|instagram|erecht24|e-recht|anwalt|kanzlei|datenschutzbeauftragt|cookie|matomo|paypal|klarna|dekra|t(?:ü|ue)v|"
    r"aufsichtsbeh|zertifizier|bank\b|sparkasse|iban|bic\b|powered|technische betreuung|internetagentur|werbeagentur|ionos|strato|jimdo|united-?domains|1&1|sedo|media\s+gmbh"
)
_PLZ_RE = re.compile(
    r"(?<![\d/+-])(?:(?:D|DE|A|AT|CH)\s?[-–]\s?)?(\d{5}|\d{4})\s+([A-ZÄÖÜ][^\d\n,;|]{1,40})"
)
_STREET_RE = re.compile(
    r"([A-ZÄÖÜ][\wäöüßÄÖÜéè.'’ -]{1,45}?(?:str\.?|straße|strasse|weg|platz|allee|ring|gasse|damm|ufer|chaussee|pfad|steig|hof|park|graben|markt|"
    r"feld|berg|tal|wiese|wiesen|winkel|zeile|kamp|stieg|anger|garten|mühle|brücke|tor|höhe|gürtel|promenade|center|zentrum)\s*"
    r"\d{1,4}\s?[a-zA-Z]?(?:\s?[-–/+]\s?\d{1,4}\s?[a-zA-Z]?)?)(?![\d])",
    re.I,
)
_STREET_ANY_RE = re.compile(
    r"^((?:(?:An|Am|Auf|Im|In|Zum|Zur|Zu|Alte[rns]?|Neue[rns]?|Unter|Ober|Hinter|Vor)\b[^\d\n,]{0,40}|[A-ZÄÖÜ][^\d\n,:@]{2,40})\s\d{1,4}\s?[a-zA-Z]?(?:\s?[-–/]\s?\d{1,4}\s?[a-zA-Z]?)?)$"
)
_REG_RE = re.compile(
    r"(?<![A-Za-z])(HR\s?-?\s?[AB]|HRA|HRB)\s*(?:[-–:.]|Nr\.?|Nummer|Nr|No\.?)*\s*[:.]?\s*([\d][\d .]{0,8}\d)\b",
    re.I,
)
_PERSON = r"((?:(?:Prof\.|Dr\.|Dipl\.-?\s?[A-Za-z]+\.?(?:\s?\([A-Z]+\))?|med\.|rer\.|nat\.|Ing\.|MBA|Herr|Frau) *)*[A-ZÄÖÜ][a-zäöüßéè]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?(?: +(?:[A-ZÄÖÜ]\.|von|van|de|zu|der|[A-ZÄÖÜ][a-zäöüßéè]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?)){1,3})"
_MD_RE = re.compile(
    r"(?:Geschäftsführende[rn]?\s+Gesellschafter(?:in)?|Geschäftsführe?r?(?:in|innen|ung)?|Geschaeftsfuehrer(?:in)?|Vertretungsberechtigte[rn]?(?:\s+(?:Geschäftsführer(?:in)?|Person(?:en)?|Gesellschafter(?:in)?))?|"
    r"Vertreten\s+durch(?:\s+(?:den|die|das|ihren?|seinen?))?(?:\s+(?:Geschäftsführer(?:in)?|Geschäftsführung|Vorstand))?|Vorstand(?:svorsitzende[rn]?)?|Managing\s+Directors?|CEO)"
    r"[\s:.,\-–(]*(?:sind|ist|die|der|Herrn?|Frau)?[\s:]*" + _PERSON
)
_OWNER_RE = re.compile(
    r"(?:Inhaber(?:in)?|Inh\.|Einzelunternehmer(?:in)?|Geschäftsinhaber(?:in)?)[\s:.,\-–]*"
    + _PERSON
)
_NAME_STOP = frozenset(
    "handelsregister registergericht telefon telefax tel fax kontakt umsatzsteuer steuernummer ust ustid usteridnr email mail internet web amtsgericht "
    "registernummer eintragung anschrift adresse sitz straße strasse verantwortlich verantwortlicher inhaltlich redaktion impressum gesellschaft "
    "persönlich mobil deutschland germany gericht register firmensitz hausanschrift postanschrift datenschutz angaben haftung bankverbindung "
    "verwaltungs verwaltung gmb gmbh holding beteiligungs district court local eintrag eingetragen geschäftsführer geschäftsführerin vertreten aufsichtsrat vorsitzender gesellschafter prokurist prokura dipl haftende haftender".split()
)
_PHONE_RE = re.compile(
    r"(?i)(?:tel(?:efon)?|fon|phone|ruf)\b[.:\s]*((?:\+|00|0)[\d\s\-/().]{6,22}\d)"
)
_MAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")


def _clean_person(name: str) -> Optional[str]:
    words: list[str] = []
    for w in re.sub(r"\s+", " ", name).strip(" ,.;:").split(" "):
        if _translit(w.strip(".,:")) in {_translit(x) for x in _NAME_STOP}:
            break
        words.append(w)
    words = [w for w in words if w.lower() not in ("herr", "frau", "herrn")]
    while words and (
        len(words[-1]) == 1
        or re.search(r"(?i)(?:str\.?|straße|strasse|weg|platz|allee)$", words[-1])
    ):
        words.pop()  # the next line ran into the name
    core = [
        w for w in words if not w.endswith(".") and not re.match(r"(?i)dipl|mba", w)
    ]
    return " ".join(words) if len(core) >= 2 else None


def _town_words(s: Optional[str]) -> list[str]:
    t = re.sub(r"^\s*(?:[A-Za-z]{1,2}\s?-\s?)?\d{4,5}\s*", "", s or "")
    t = _translit(re.sub(r"(?i)[,(/ ]+(?:deutschland|germany|österreich|austria|schweiz)\)?\s*$", "", t))
    t = t.replace("ae", "a").replace("oe", "o").replace("ue", "u")  # "Saarbrucken" on an English page
    return [w for w in re.split(r"[^a-z]+", t) if w]


_TOWN_SUFFIX = {"am", "an", "a", "im", "in", "i", "bei", "b", "d", "v", "vor", "ob", "unter", "auf", "der", "ot"}


def same_town(a: Optional[str], b: Optional[str]) -> bool:
    """Same town, also when one side carries its river or district ("Freiburg", "Freiburg im Breisgau",
    "Kürten-Herweg"). "Bad Homburg" is not "Bad Kreuznach", "Frankfurt am Main" not "Frankfurt (Oder)"."""
    x, y = sorted((_town_words(a), _town_words(b)), key=len)
    if not x or x != y[: len(x)]:
        return False
    if len(x) == len(y):
        return True
    longer = a if _town_words(a) == y else b
    joined = re.sub(r"^\s*\D{0,4}\d{4,5}\s*", "", longer or "")
    return y[len(x)] in _TOWN_SUFFIX or bool(re.match(r"[^\s,/(-]+(?:\s[^\s,/(-]+){%d}\s?[-/(,]" % (len(x) - 1), joined))


def _zip_of(s: Optional[str]) -> str:
    m = re.search(r"(?<!\d)(\d{5}|\d{4})(?!\d)", s or "")
    return m.group(1) if m else ""


def address_updates(row: sqlite3.Row, street: Optional[str], plz_ort: Optional[str], city: Optional[str]) -> dict:
    """Which of one source's address fields fit the record: street and town are written together, or the missing
    one next to the same place. Never a street from one town next to another town."""
    have = {k: str(row[k] or "").strip() for k in ("street", "plz_ort", "city")}
    up: dict = {}
    same_place = bool(have["plz_ort"]) and (
        _zip_of(have["plz_ort"]) == _zip_of(plz_ort) if _zip_of(have["plz_ort"]) and _zip_of(plz_ort) else same_town(have["plz_ort"], plz_ort or city)
    )
    if not have["street"] and not have["plz_ort"]:
        if plz_ort:
            up["plz_ort"] = plz_ort
            if street:
                up["street"] = street
    elif not have["street"] and street and same_place:
        up["street"] = street
    elif have["street"] and not have["plz_ort"] and plz_ort and street and _norm_street(have["street"]) == _norm_street(street):
        up["plz_ort"] = plz_ort
    place = up.get("plz_ort") or have["plz_ort"]
    if city and not have["city"] and (same_town(place, city) if place else not have["street"]):
        up["city"] = city
    return up


def _norm_street(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"str(?:asse|\.)", "str", _translit(s)))


_NAME_PREFIX_RE = re.compile(
    r"(?i)^(?:.*?(?:§\s*5\s*(?:abs\.?\s*\d\s*)?(?:tmg|ddg)|angaben[^:]{0,60}|diensteanbieter|anbieter|betreiber(?:in)?|herausgeber|firma|firmenname|name|medieninhaber|"
    r"impressum|imprint|copyright|©(?:\s*\d{4})?|verantwortlich[^:]{0,60}|unternehmen|inhaltlich[^:]{0,60}|hersteller|company|vertreten durch|"
    r"website der|seite der|homepage der|seiten der|angebot der|die|der))\s*[:\-–]*\s+"
)


def _clean_name(line: str) -> Optional[str]:
    """The entity on a line: everything up to the legal form, without labels in front."""
    last = None
    for m in LEGAL_FORM_RE.finditer(line):
        last = m
        break  # the first legal form closes the first entity ("X GmbH & Co. KG" is one match)
    if not last:
        return None
    head = line[: last.end()]
    if ":" in head:
        head = (
            head.rsplit(":", 1)[1]
            if LEGAL_FORM_RE.search(head.rsplit(":", 1)[1])
            else head
        )
    head = re.sub(
        r"^\s*(?:©|\(c\)|copyright)\s*(?:by\s+)?(?:\d{4}(?:\s*[-–]\s*\d{4})?)?\s*(?:by\s+)?",
        "",
        head,
        flags=re.I,
    )
    prev = None
    while prev != head and (m := _NAME_PREFIX_RE.match(head)):
        rest = head[m.end() :]
        if len(LEGAL_FORM_RE.sub("", rest).strip(" -–,&.")) < 2:
            break
        prev, head = head, rest
    head = (
        re.split(r"\s[|•·]\s|\s[–-]\s(?=[A-ZÄÖÜ0-9])", head)[-1]
        if re.search(r"\s[|•·]\s", head)
        else head
    )
    head = re.sub(r"(?i)^(?:(?:©\s*)?(?:19|20)\d\d(?:\s*[-–]\s*(?:19|20)?\d\d)?\s+(?:by\s+)?|c/o\s+|\d\.\s+|das\s+(?:informations|internet|online)?-?angebot\s+(?:von|der)\s+|by\s+|(?:die|der|das)\s+)", "", head)
    head = re.sub(r"\s+", " ", head).strip(" ,;:–-|•·\"'„“”")
    if "@" in head or re.search(r"(?i)https?:|www\.", head):
        return None
    body = LEGAL_FORM_RE.sub("", head).strip(" -–,&.()")
    if not (2 <= len(body) and len(head) <= 90) or len(head.split()) > 12:
        return None
    if re.search(
        r"(?i)\b(ist|sind|wird|werden|haben|hat|übernimmt|uebernimmt|unsere[rsnm]?|diese[rsnm]?|wir|bei|oder|durch|gegen|für die|nicht|sowie|alle|mit der)\b",
        head,
    ):
        return None  # running text
    return head


def _plz_at(line: str, four: bool = True) -> Optional[tuple[str, str]]:
    m = _PLZ_RE.search(line)
    if not m:
        return None
    if len(m.group(1)) == 4 and (not four or re.match(r"(?:19|20)\d\d$", m.group(1)) and "©" in line):
        return None
    if LEGAL_FORM_RE.search(m.group(2)) or re.search(r"(?i)reserved|rechte|vorbehalten|copyright", line):
        return None
    town = re.split(
        r"[\s/,(-]+(?:Tel|Fon\b|Fax|E-?Mail|Deutschland|Germany|GERMANY|Österreich|Austria|Schweiz|Vertret|Geschäftsf|"
        r"Handelsreg|Registerg|Amtsg|Ust|USt|Steuer|Internet|Web\b|Mobil|Phone|HRB|HRA|Inh\b|Inhaber)|\s\S+@",
        m.group(2),
    )[0]
    town = re.sub(r"\s*[(/–·•-]\s*$", "", town).strip(" .,;:-–|(·•")
    if len(town) < 2 or re.match(
        r"(?i)(uhr|eur|euro|jahre|artikel|mitarbeiter|stück|kunden|bis|tel|fax|deutschland)\b",
        town,
    ):
        return None
    return m.group(1), town


def _street_at(line: str) -> Optional[str]:
    m = _STREET_RE.search(line)
    if m:
        s = m.group(1)
    else:
        m2 = _STREET_ANY_RE.match(line.strip(" ,"))
        if not m2 or re.search(
            r"(?i)tel|fax|hr[ab]|ust|steuer|stand|seite|§|uhr|postfach|gmbh", line
        ):
            return None
        s = m2.group(1)
    s = re.sub(r"^bH\s+", "", re.sub(r"\s+", " ", s)).strip(" ,")
    # drop a firm or person name that runs into the street on the same line
    if LEGAL_FORM_RE.search(s):
        s = s[LEGAL_FORM_RE.search(s).end() :].strip(" ,.-")  # type: ignore[union-attr]
    return s or None


def parse(text: str, domain: str, known_name: str = "") -> dict:
    """Facts of the firm that runs the site. Keys only when found: name, street, plz, town, hr,
    managing_director, owner, phone, mail. ``why`` says what backs the name."""
    lines = [ln[:600] for ln in text.split("\n")]  # no imprint fact sits in a longer line, and the patterns stay fast
    text = "\n".join(lines)
    out: dict = {}
    four = bool(re.search(r"\.(at|ch|li|lu|be|nl|dk)$", domain.lower())) or bool(re.search(r"(?i)österreich|austria|schweiz|switzerland", text))
    heads = [i for i, ln in enumerate(lines) if _HEAD_RE.search(ln)]

    def after_head(i: int) -> bool:
        return any(0 <= i - h <= 6 for h in heads)

    best: tuple[float, int, str, list[str]] = (0.0, -1, "", [])
    for i, ln in enumerate(lines):
        if len(ln) > 400 or not LEGAL_FORM_RE.search(ln):
            continue
        name = _clean_name(ln)
        if not name:
            continue
        other = _OTHER_RE.search(ln) or any(
            _OTHER_RE.search(x) and len(x) < 90 for x in lines[max(0, i - 2) : i]
        )
        why: list[str] = []
        score = 0.0
        if backs_domain(name, domain):
            score += 4
            why.append("domain")
        if (
            known_name
            and not is_stand_in(known_name, domain)
            and set(_tokens(name)) & set(_tokens(known_name))
        ):
            score += 2
            why.append("known name")
        if after_head(i):
            score += 2
            why.append("under the imprint heading")
        if any(_plz_at(x, four) for x in lines[i : i + 5]):
            score += 2
            why.append("address below")
        if re.search(r"(?i)\b(ionos|strato|jimdo|united-?domains|sedo)\b", name) and "domain" not in why:
            continue  # a parked page shows the host's imprint
        if re.search(r"(?i)verwaltung|beteiligung|komplement", name):
            score -= 3  # the general partner stands next to its GmbH & Co. KG
        if other and "domain" not in why:
            score -= 6
        score -= min(i, 400) / 1000  # the first mention wins a tie
        if score > best[0]:
            best = (score, i, name, why)
    at = -1
    if best[0] >= 3.5:
        at = best[1]
        out["name"], out["why"] = best[2], ", ".join(best[3])
    if at < 0:  # a sole trader: the trade name under the heading, backed by the domain, an address below it
        for i, ln in enumerate(lines):
            if after_head(i) and not _HEAD_RE.search(ln) and 4 <= len(ln) <= 60 and not re.search(r"[@:|]|www\.|\.(?:de|com|at|ch)\b|\d{4}", ln):
                if backs_domain(ln, domain) and any(_plz_at(x, four) for x in lines[i + 1: i + 5]) and not re.search(r"[.!?]$", ln):
                    at = i
                    out["name"], out["why"] = ln.strip(" ,"), "trade name under the imprint heading, address below"
                    break
    owner = next(
        (p for m in _OWNER_RE.finditer(text) if (p := _clean_person(m.group(1)))), None
    )
    if owner:
        out["owner"] = owner
    md = next(
        (p for m in _MD_RE.finditer(text) if (p := _clean_person(m.group(1)))), None
    )
    if md:
        out["managing_director"] = md
    if out.get("why", "").startswith("trade name") and out["name"] in (owner, md):
        del out["name"], out["why"]
    # the address: the first postcode under the name, else under the imprint heading, else the first one that
    # is not somebody else's
    start = at if at >= 0 else (heads[0] if heads else 0)
    order = list(range(start, min(len(lines), start + 14))) + [
        i for h in heads for i in range(h, min(len(lines), h + 12))
    ]
    if at < 0:
        order += list(range(len(lines)))
    for i in order:
        hit = _plz_at(lines[i], four)
        if not hit or (
            _OTHER_RE.search(" ".join(lines[max(0, i - 3) : i + 1])) and at < 0
        ):
            continue
        out["plz"], out["town"] = hit
        for j in (i, i - 1, i - 2):
            if j >= 0 and (
                s := _street_at(_PLZ_RE.split(lines[j])[0] if j == i else lines[j])
            ):
                out["street"] = s
                break
        break
    regs = [
        (
            m.group(1).upper().replace(" ", "").replace("-", ""),
            re.sub(r"\D", "", m.group(2)),
        )
        for m in _REG_RE.finditer(text)
    ]
    regs = [(a, n) for a, n in regs if 1 <= len(n) <= 7]
    if regs:
        # a GmbH & Co. KG names two numbers: its own is the HRA, the HRB is the general partner's
        own = next(
            (
                x
                for x in regs
                if x[0]
                == (
                    "HRA"
                    if re.search(r"KG|e\.\s?K|OHG", out.get("name", ""))
                    else "HRB"
                )
            ),
            regs[0],
        )
        out["hr"] = f"{own[0]} {own[1]}"
        out["hr_all"] = [f"{a} {n}" for a, n in dict.fromkeys(regs)]
    mp = _PHONE_RE.search("\n".join(lines[max(0, start) :])) or _PHONE_RE.search(text)
    if mp:
        out["phone"] = re.sub(r"\s+", " ", mp.group(1)).strip()
    core = ".".join(domain.lower().replace("www.", "").split(".")[-2:])
    mails = [x.lower().strip(".") for x in _MAIL_RE.findall(text)]
    mail = next((x for x in mails if x.split("@")[1].endswith(core)), None)
    if mail:
        out["mail"] = mail
    return out


# -- fetch --------------------------------------------------------------------------------------

_IMPRINT_LINK_RE = re.compile(
    r"impressum|imprint|legal[-_ ]?notice|anbieterkennzeichnung", re.I
)
_IMPRINT_BODY_RE = re.compile(
    r"impressum|imprint|§\s*5|handelsregister|gesch.ftsf|firmenbuch", re.I
)
_PATHS = (
    "/impressum",
    "/impressum/",
    "/impressum.html",
    "/impressum.php",
    "/imprint",
    "/de/impressum",
    "/kontakt/impressum",
    "/impressum.htm",
)


def _get(client: httpx.Client, url: str) -> tuple[Optional[str], str]:
    try:
        r = client.get(url)
        if r.status_code == 200 and "html" in r.headers.get("content-type", "html"):
            return str(r.url), r.text[:1_500_000]
        return None, f"http {r.status_code}"
    except (httpx.HTTPError, ValueError, UnicodeError) as e:
        return None, type(e).__name__


def _links(html: str) -> list[tuple[str, str]]:
    """(href, visible text) of every link, read by the HTML parser."""
    from src.pipeline.site_frame import _LinkParser

    parser = _LinkParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # noqa: BLE001 - broken markup: what was read so far
        pass
    return [(h or "", t or "") for h, t in parser.links]


def fetch(domain: str) -> dict:
    """{home_url, home, url, html, err}: the home page and the imprint page (html None when none was found)."""
    out: dict = {"home_url": None, "home": None, "url": None, "html": None, "err": None}
    with httpx.Client(
        timeout=12,
        follow_redirects=True,
        verify=False,
        headers={"User-Agent": USER_AGENT, "Accept-Language": "de,en;q=0.7"},
    ) as c:
        err = ""
        for base in (
            f"https://{domain}/",
            f"https://www.{domain}/",
            f"http://{domain}/",
        ):
            u, t = _get(c, base)
            if u:
                out["home_url"], out["home"] = u, t
                break
            err = t
        if not out["home"]:
            out["err"] = err or "unreachable"
            return out
        cands: list[str] = []
        for href, label in _links(out["home"]):
            if _IMPRINT_LINK_RE.search(href) or _IMPRINT_LINK_RE.search(label):
                try:
                    full = urljoin(out["home_url"], href.strip()).split("#")[0]
                except ValueError:
                    continue
                if full.startswith("http") and full not in cands:
                    cands.append(full)
        root = "{0.scheme}://{0.netloc}".format(urlparse(out["home_url"]))
        cands += [root + p for p in _PATHS if root + p not in cands]
        for u in cands[:8]:
            iu, it = _get(c, u)
            if iu and _IMPRINT_BODY_RE.search(it):
                out["url"], out["html"] = iu, it
                break
    return out


def open_cache(path: Optional[Path] = None) -> sqlite3.Connection:
    p = Path(path or DEFAULT_CACHE)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=20)
    con.execute("PRAGMA journal_mode=DELETE")
    con.execute(
        "CREATE TABLE IF NOT EXISTS page (domain TEXT PRIMARY KEY, home_url TEXT, home TEXT, url TEXT, html TEXT, err TEXT, ts REAL)"
    )
    return con


def fetch_many(
    domains: Iterable[str], cache: sqlite3.Connection, workers: int = WORKERS
) -> Counter:
    """Fill the cache for the domains it does not hold yet (or holds only an error for)."""
    fresh = time.time() - CACHE_DAYS * 86400
    have = {
        d
        for (d,) in cache.execute(
            "SELECT domain FROM page WHERE err IS NULL AND ts > ?", (fresh,)
        )
    }
    todo = [d for d in dict.fromkeys(domains) if d not in have]
    stat: Counter = Counter(cached=len(have), fetched=0)
    with ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(fetch, d): d for d in todo}
        for n, f in enumerate(as_completed(futs), 1):
            d = futs[f]
            try:
                r = f.result()
            except Exception as e:  # noqa: BLE001 - one broken site must not stop the run
                r = {
                    "home_url": None,
                    "home": None,
                    "url": None,
                    "html": None,
                    "err": type(e).__name__,
                }
            cache.execute(
                "INSERT OR REPLACE INTO page VALUES (?,?,?,?,?,?,?)",
                (
                    d,
                    r["home_url"],
                    r["home"],
                    r["url"],
                    r["html"],
                    r["err"],
                    time.time(),
                ),
            )
            stat["fetched"] += 1
            stat[
                "imprint found"
                if r["html"]
                else "no imprint"
                if r["home"]
                else "site not reachable"
            ] += 1
            if n % 50 == 0:
                cache.commit()
                logger.info("imprint pages: %d of %d", n, len(todo))
    cache.commit()
    return stat


def facts(
    cache: sqlite3.Connection, domain: str, known_name: str = ""
) -> Optional[dict]:
    """Parsed imprint of a cached domain, with its ``url``; None when the site or the imprint was not reachable."""
    row = cache.execute(
        "SELECT url, html, home_url, home FROM page WHERE domain = ?", (domain,)
    ).fetchone()
    if not row or not (row[1] or row[3]):
        return None
    out = parse(page_text(row[1]), domain, known_name) if row[1] else {}
    out["url"] = row[0]
    if (
        "name" not in out and row[3]
    ):  # one-page sites carry the imprint in the footer of the home page
        home = parse(page_text(row[3]), domain, known_name)
        if "name" in home and "domain" in home.get("why", ""):
            for k, v in home.items():
                out.setdefault(k, v)
            out["url"] = out["url"] or row[2]
    return out


# -- backfill -----------------------------------------------------------------------------------

_FILL = (
    ("hrb_number", "hr"),
    ("gf_name", "managing_director"),
    ("gf_email", "mail"),
)


def _typed(row: sqlite3.Row, col: str) -> bool:
    try:
        edits = json.loads(row["field_edits"] or "{}")
    except (ValueError, IndexError, KeyError):
        return False
    return isinstance(edits, dict) and bool(edits.get(col))


def hand_edited(row: sqlite3.Row, conn: sqlite3.Connection, col: str) -> bool:
    """A person set this value: marked in field_edits, or the last change in the log is a person's. A change that was
    undone does not count: the undo is logged as a person's change too."""
    if _typed(row, col):
        return True
    log = [tuple(x) for x in conn.execute(
        "SELECT actor, COALESCE(old_value, ''), COALESCE(new_value, '') FROM activity_log WHERE domain = ? AND field = ? ORDER BY id DESC LIMIT 20", (row["domain"], col)
    )]
    people = ("roman", "chris", "flo", "team")
    while len(log) > 1 and log[0][0] in people and log[1][0] in people and log[0][1:] == (log[1][2], log[1][1]):
        log = log[2:]
    return bool(log) and log[0][0] in people


def place_known(row: sqlite3.Row, conn: sqlite3.Connection) -> bool:
    """The town on record was typed by a person or read from the firm's Impressum."""
    last = conn.execute("SELECT actor FROM activity_log WHERE domain = ? AND field = 'plz_ort' ORDER BY id DESC LIMIT 1", (row["domain"],)).fetchone()
    return bool(last and last[0] == ACTOR) or hand_edited(row, conn, "plz_ort")


def search_names(row: sqlite3.Row) -> list[str]:
    """The names worth a register query: imprint first, then the stored one; never a page title or a web domain."""
    out: list[str] = []
    for n in (row["impressum_name"], row["full_name"]):
        n = str(n or "").strip()
        if not n or n.lower() in [x.lower() for x in out]:
            continue
        if n == str(row["full_name"] or "").strip() and is_stand_in(n, row["domain"]) and not _OWNER_WORD_RE.search(n) and not _typed(row, "full_name"):
            continue  # a name a person typed is a name
        out.append(n)
    return out


def retry_due(row: sqlite3.Row) -> bool:
    """A "not found" that searched another name than the one known now (page title then, imprint name today)."""
    if row["register_status"] != "not found":
        return False
    try:
        reg = json.loads(row["register_json"] or "{}")
    except ValueError:
        reg = {}
    queries = reg.get("queries") if isinstance(reg, dict) else None
    tried = {str(q).lower() for q in queries} if isinstance(queries, list) else set()
    return any(n.lower() not in tried for n in search_names(row))


_TRADE_WORD_RE = re.compile(r"(?i)sanit|elektro|praxis|apotheke|m(?:ö|oe)bel|medizin|medical|reha|dental|labor|technik|haus|handel|service|optik|akustik|orthop|ger(?:ä|ae)te|geb(?:r|rü|rue)|firma|team|studio|zentrum|druck|metall|stahl|pflege|bedarf|shop|gruppe")


def _trader(name: str, trade: str, domain: str) -> Optional[str]:
    """The sole trader the Impressum names instead of a firm: "Carsten Jonas" for Jonas Medizintechnik. First and last
    name only, the last name carried by the firm and the first name not (else it is a piece of the trade name)."""
    m = re.fullmatch(r"([A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?) ([A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?)", name.strip())
    firm = _translit(f"{trade} {domain}")
    if m and _TRADE_WORD_RE.search(name):
        return None  # "Sanitätshaus Schmidt"
    return name.strip() if m and _translit(m.group(2)) in firm and _translit(m.group(1)) not in firm else None


def _legal_name_of(trade: str, legal: str, domain: str) -> bool:
    """The imprint's company is the one behind this trade name ("OMTEC" -> "OMTEC Vertriebs GmbH"): the name on the
    panel is the company's. Another name ("Medsolve", run by Mendelson GmbH) waits for the register to confirm it."""
    if has_legal_form(trade) or not has_legal_form(legal):
        return False
    from src.pipeline.register_job import _COMMON_WORDS, _words

    return bool((_words(trade) & _words(legal)) - _COMMON_WORDS) or backs_domain(legal, domain)


def changes_for(row: sqlite3.Row, f: dict, conn: sqlite3.Connection) -> dict:
    """What the imprint changes on one record (pure read): {column: new value}."""
    up: dict = {}
    if f.get("name") and not (row["impressum_name"] or "").strip():
        up["impressum_name"] = f["name"]
    if f.get("url") and not str(row["impressum_url"] or "").strip():
        up["impressum_url"] = f["url"]
    if (
        f.get("name")
        and f["name"] != row["full_name"]
        and (is_stand_in(row["full_name"], row["domain"]) or _legal_name_of(row["full_name"], f["name"], row["domain"]))
        and not hand_edited(row, conn, "full_name")
    ):
        up["full_name"] = f["name"]
    if "full_name" not in up and is_stand_in(row["full_name"], row["domain"]) and not hand_edited(row, conn, "full_name"):
        # no imprint name: the firm's part of the title, else the web domain, never the title itself
        if is_page_title(row["full_name"], row["domain"]):
            up["full_name"] = title_name(row["full_name"], row["domain"]) or re.sub(r"^www\.", "", row["domain"])
    incorporated = re.search(
        r"(?i)gmbh|mbh|\b(?:ag|kg|ug|se|ohg|gbr|eg|ltd)\b",
        f"{f.get('name') or ''} {row['full_name'] or ''}",
    )
    owner = f.get("owner") or _trader(f.get("name") or "", row["full_name"] or "", row["domain"])
    if owner and not incorporated and not (row["gesellschafter_name"] or "").strip():
        # "Inhaber: ..." of a sole trader is the owner; behind a company it may be anybody
        up["gesellschafter_name"] = owner
        if not (row["gesellschafter_note"] or "").strip():
            up["gesellschafter_note"] = "sole owner named in the imprint"
    for col, key in _FILL:
        if (
            f.get(key)
            and not str(row[col] or "").strip()
            and not hand_edited(row, conn, col)
        ):
            up[col] = f[key]
    plz_ort = f"{f['plz']} {f['town']}" if f.get("plz") and f.get("town") else None
    up.update({
        k: v for k, v in address_updates(row, f.get("street"), plz_ort, f.get("town")).items() if not hand_edited(row, conn, k)
    })
    if f.get("phone") and not (row["gf_phone"] or row["owner_phone"]):
        from src.pipeline.dashboard import site_phone

        if not site_phone(row["scraped_text"]):  # no number on the panel yet: the imprint's, marked as the main line
            up["owner_phone"], up["owner_phone_kind"] = f["phone"], "switchboard"
    return up


def backfill(
    db_path: Path,
    cache: sqlite3.Connection,
    domains: Optional[set[str]] = None,
    write: bool = False,
) -> dict:
    """Apply the cached imprints to the review-set firms. Dry run unless ``write``."""
    if write:
        pipeline_db.ensure_schema(db_path)  # impressum_url came with this job
    conn = sqlite3.connect(db_path, timeout=20)
    conn.row_factory = sqlite3.Row
    if not any(r[1] == "impressum_url" for r in conn.execute("PRAGMA table_info(company_records)")):
        conn.close()
        raise SystemExit("column impressum_url is missing: open the database once with this version (or use --write)")
    stat: Counter = Counter()
    examples: list[tuple] = []
    patch: dict[str, dict] = {}
    try:
        rows = conn.execute(
            "SELECT * FROM company_records WHERE COALESCE(review_set, '') != '' ORDER BY domain"
        ).fetchall()
        for row in rows:
            if domains is not None and row["domain"] not in domains:
                continue
            f = facts(cache, row["domain"], row["full_name"] or "")
            if f is None:
                stat["no page"] += 1
                f = {}  # the title or domain in the name column is still cleaned
            up = changes_for(row, f, conn)
            stat["firms read"] += 1
            for col in up:
                stat[col] += 1
            if "full_name" in up:
                examples.append(
                    (row["domain"], row["full_name"], up["full_name"], f.get("why"))
                )
            if not up:
                continue
            patch[row["domain"]] = up
            if write:
                for col, val in up.items():
                    conn.execute(
                        f"UPDATE company_records SET {col} = ? WHERE domain = ?",
                        (val, row["domain"]),
                    )
                    pipeline_db.log_activity(
                        conn, row["domain"], ACTOR, col, row[col], str(val)
                    )
        if write:
            conn.commit()
    finally:
        conn.close()
    return {"stat": dict(stat), "examples": examples, "patch": patch}


def main(argv: Optional[list[str]] = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--cache", type=Path, default=None)
    ap.add_argument(
        "--write", action="store_true", help="write to the database (default: dry run)"
    )
    ap.add_argument("--no-fetch", action="store_true", help="use cached pages only")
    ap.add_argument(
        "--patch", type=Path, default=None, help="also save the changes as JSON"
    )
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    cache = open_cache(a.cache)
    conn = sqlite3.connect(a.db)
    conn.row_factory = sqlite3.Row
    need = [
        r["domain"]
        for r in conn.execute(
            "SELECT domain, full_name, review_decision FROM company_records WHERE COALESCE(review_set, '') != ''"
        )
        if r["review_decision"] == "enrich"
        or is_stand_in(r["full_name"], r["domain"])
        or not has_legal_form(r["full_name"])
    ]
    conn.close()
    if not a.no_fetch:
        print("pages:", dict(fetch_many(need, cache)))
    res = backfill(a.db, cache, set(need), write=a.write)
    print(
        ("written: " if a.write else "dry run: ")
        + json.dumps(res["stat"], ensure_ascii=False)
    )
    for e in res["examples"][:20]:
        print("  ", e)
    if a.patch:
        a.patch.write_text(
            json.dumps(res["patch"], ensure_ascii=False, indent=1), encoding="utf-8"
        )


if __name__ == "__main__":
    main()

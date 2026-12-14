"""Automatic register pull for Enrich firms (Roman 11.12.2026, Phase 2 Enriched stage).

Picks up every firm with ``review_decision='enrich'`` and ``enriched_at`` empty, skips firms already
approached in Phase 1 and the exclusion list, and pulls register data through the one OpenRegister
client (cache first, credit cap, dry run by default):

1. company id: free match against ``openregister_screen``, else ``resolve`` (1 credit per query,
   cached): the legal name from the imprint first, then the stored name, then the register number. A page
   title or a web domain is never searched. A hit counts on the same register number, or the same
   name with the same town or postcode (``match_company``); a lone exact name counts too.
2. owners (10): enrich._parse_owners; behind a corporate owner that is not on the blocklist one level is
   looked up (``_ubo``, 10) by the register id the owner list itself carries.
3. company record (10) unless the owner is a group or PE: address, managing director, staff, revenue,
   phone. It carries the same figures as the financials endpoint, so that one is the fallback only.

What the register gave is always written (Roman 14.12.2026): a matched firm keeps its address, number and
legal form also when the owners call brings nothing ("no owner listed"); "not found" means that the right
name was searched and nothing matched, and ``register_json.queries`` says what was searched. A firm whose
name was corrected since is due again (``retry_due``).

Writes are fill-only (a value a person entered wins), logged to ``activity_log`` as ``openregister``,
in one short transaction per firm. ``enrich_jobs`` holds one row per run. ``fill_from_cache`` writes what
earlier runs paid for and never stored, without a call.

CLI::

    python -m src.pipeline.register_job --db PATH                 # dry run (default)
    python -m src.pipeline.register_job --db PATH --paid --cap 500
    python -m src.pipeline.register_job --db PATH --from-cache   # free: only what is paid for already
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from src.pipeline import db as pipeline_db
from src.pipeline import enrich, imprint
from src.pipeline.imprint import retry_due, search_names
from src.pipeline.openregister_client import (
    COST,
    CapReached,
    DryRunMiss,
    OpenRegisterClient,
    OutOfCredits,
)

logger = logging.getLogger(__name__)

ACTOR = "openregister"
ROOT = Path(__file__).resolve().parents[2]
EMAILED_LIST = ROOT / "data" / "input" / "261208_emailed_domains_BA9_BA10.json"
EXCLUDE_FILE = ROOT / "profiles" / "register_job_exclude.json"

WAITING_SQL = "review_decision = 'enrich' AND (enriched_at IS NULL OR enriched_at = '')"
# Phase 1 approached: letter sent (BA1-BA8), test letters, outreach stamped. BA9/BA10 mails come
# from the emailed-domains list (Flo's mails with Roman in cc).
APPROACHED_SQL = (
    "(COALESCE(already_approached, 0) = 1 OR COALESCE(briefaktion, '') = 'testbatch'"
    " OR COALESCE(pipeline_stage, '') = 'approached' OR COALESCE(outreach_sent_at, '') != '')"
)

_CREATE_JOBS = """
CREATE TABLE IF NOT EXISTS enrich_jobs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    kind          TEXT NOT NULL,             -- 'register' (one row per run) / 'contact' (one per firm)
    domain        TEXT,                      -- contact jobs only
    status        TEXT NOT NULL,             -- queued, running, done, failed, needs_deeper, dry_run
    requested_by  TEXT,
    requested_at  TEXT NOT NULL,
    started_at    TEXT,
    finished_at   TEXT,
    n_total       INTEGER,
    n_done        INTEGER DEFAULT 0,
    credits       INTEGER DEFAULT 0,
    target_name   TEXT,
    target_role   TEXT,
    result        TEXT,                      -- JSON
    note          TEXT
)
"""

# Credits of the steps a dry run could not see: (low, expected, high). resolve = 1 per query, up to five;
# owners = 10, plus about 11 for the person behind a holding (about a quarter of the firms, 11.12.2026 run);
# company = 10; financials only when the company record brings nothing.
EST_STEP = {
    "resolve": (1, 2, 5),
    "owners": (10, 13, 23),
    "company": (0, 9, 10),
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def ensure_job_schema(conn: sqlite3.Connection) -> None:
    conn.execute(_CREATE_JOBS)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_enrich_jobs_kind ON enrich_jobs (kind, status)"
    )


def _load_emailed() -> set[str]:
    try:
        return {d.lower() for d in json.loads(EMAILED_LIST.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        logger.warning("emailed-domains list not readable: %s", EMAILED_LIST)
        return set()


def _load_exclude() -> dict[str, str]:
    try:
        return json.loads(EXCLUDE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def waiting(
    conn: sqlite3.Connection, domains: Optional[set[str]] = None
) -> list[sqlite3.Row]:
    """Enrich firms that still need register data (approached and excluded firms left out);
    ``domains`` narrows the set further (a run scoped by Roman)."""
    emailed, exclude = _load_emailed(), _load_exclude()
    rows = conn.execute(
        "SELECT * FROM company_records WHERE review_decision = 'enrich'"
        f" AND (({WAITING_SQL}) OR register_status = 'not found') AND NOT {APPROACHED_SQL} ORDER BY domain"
    ).fetchall()
    return [
        r
        for r in rows
        if (r["register_status"] != "not found" or retry_due(r))
        and r["domain"].lower() not in emailed
        and r["domain"].lower() not in exclude
        and (domains is None or r["domain"].lower() in domains)
    ]


def status(conn: sqlite3.Connection) -> dict:
    """For the UI: firms waiting, and the running or last register run."""
    ensure_job_schema(conn)
    last = conn.execute(
        "SELECT * FROM enrich_jobs WHERE kind = 'register' AND status != 'dry_run' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return {"waiting": len(waiting(conn)), "last_run": dict(last) if last else None}


# -- helpers ------------------------------------------------------------------------------------


def _digits(s: Optional[str]) -> str:
    return re.sub(r"\D", "", s or "")


def _umlaut(s: Optional[str]) -> str:
    s = (s or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return s


_LONG_FORMS = (
    (re.compile(r"gesellschaft mit beschraenkter haftung|gesellschaft mbh|ges\.?\s?m\.?\s?b\.?\s?h\.?|m\.\s?b\.\s?h\.?"), " gmbh "),
    (re.compile(r"handelsg(?:es)?\.|handelsgmbh"), "handelsgesellschaft "),
    (re.compile(r"aktiengesellschaft"), " ag "),
)
_FORM_WORDS = r"\b(gmbh|co|kg|kgaa|ag|ug|mbh|haftungsbeschraenkt|ohg|og|e\.?\s?k\.?|gbr|se|eg|ltd|limited)\b"


def _plain(s: Optional[str]) -> str:
    s = _umlaut(s)
    for rx, to in _LONG_FORMS:
        s = rx.sub(to, s)
    return s


def _norm(s: Optional[str]) -> str:
    """Name without legal form, case and punctuation, umlauts written out."""
    return re.sub(r"[^a-z0-9]", "", re.sub(_FORM_WORDS, " ", _plain(s)))


def _zip(row: sqlite3.Row) -> str:
    m = re.search(
        r"\b(\d{5})\b",
        " ".join(str(row[k] or "") for k in ("plz_ort", "street", "impressum_address")),
    )
    return m.group(1) if m else ""


def _hrb(row: sqlite3.Row) -> Optional[str]:
    """"HRB 123" / "HRA 123" of the row or its website text; an Austrian FN number or junk is no German number."""
    raw = str(row["hrb_number"] or "")
    m = re.search(r"(?i)\b(HR\s?[AB])\D{0,4}(\d{1,7})", raw) or re.match(r"\s*()(\d{2,7})\s*(?:\||$)", raw)
    if m:
        return f"{(m.group(1) or 'HRB').upper().replace(' ', '')} {m.group(2)}"
    if raw.strip():
        return None
    t = enrich._extract_hrb_from_text(row["scraped_text"] or "")
    return f"HRB {t}" if t else None


def _col(row: sqlite3.Row, key: str) -> str:
    try:
        return str(row[key] or "").strip()
    except (IndexError, KeyError):
        return ""


def _behind_brand(name: str) -> list[str]:
    """The companies a brand line names: "med|CREW – JaBa GmbH" is registered as JaBa GmbH."""
    parts = re.split(r"\s+[–—|-]\s+", name or "")
    return [x for x in parts if len(parts) > 1 and imprint.has_legal_form(x) and _words(x) - _COMMON_WORDS]


def _names(row: sqlite3.Row) -> list[str]:
    """The firm's names, and the company behind a brand."""
    names = search_names(row)
    return list(dict.fromkeys(names + [x for n in names for x in _behind_brand(n)]))


def _queries(row: sqlite3.Row) -> list[str]:
    """Register queries in order, at most five: names, names without the legal form, the register number."""
    names = _names(row)
    out = list(names)
    for n in names:
        core = enrich._strip_legal_form(n)
        if len(core) >= 4 and core.lower() not in [x.lower() for x in out]:
            out.append(core)
    hr = _hrb(row)
    if names and hr and hr not in out:
        out.append(hr)  # a number alone says nothing: every court has its HRB 123
    return out[:5]


_PARTNER_RE = re.compile(r"(?i)verwaltung|beteiligung|komplement(?:ä|ae)r|gesch(?:ä|ae)ftsf(?:ü|ue)hrung")


_HOLDING_RE = re.compile(r"(?i)\bholding\b")


def _words(name: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", re.sub(_FORM_WORDS, " ", _plain(name))) if len(w) >= 3 and w not in ("und", "fuer")}


def _hr(text: Optional[str]) -> tuple[str, str]:
    m = re.match(r"\s*(HR[AB])\D*(\d+)", (text or "").upper().replace(" ", ""))
    return (m.group(1), m.group(2).lstrip("0")) if m else ("", "")


_KG_RE = re.compile(r"(?i)\b(?:kg|kgaa|ohg)\b|kommanditgesellschaft")
# words half the sector carries in its name: sharing one of them is no evidence
_COMMON_WORDS = {
    "medizintechnik", "medizin", "medizinische", "medical", "medizinischer", "medizingeraete", "technik", "systeme", "system", "systemhaus", "service", "services",
    "vertrieb", "vertriebs", "handels", "handelsgesellschaft", "praxis", "praxisbedarf", "klinik", "deutschland", "germany", "holding", "group", "gruppe", "solutions",
    "med", "health", "care", "healthcare", "electronic", "elektronik", "labor", "geraete", "software", "consulting", "innovative", "computer", "datentechnik",
}


def match_company(
    results: list[dict], names: list[str], hrs: list[str], zip_: str, town: str
) -> Optional[dict]:
    """The register entry that is this firm, or None: a wrong owner is worse than none.

    Evidence is the register number the firm names in its imprint, the name and the place:
    * same number (type and digits) plus the same place, the exact name or a distinctive shared word;
    * exact name at the same place;
    * a longer or shorter form of the name only at the same postcode, and only when no number contradicts it;
    * the exact name alone when the place is unknown or in the same region and the imprint names no other number,
      or when no second firm would carry it ("Delta Systemtechnik Horn GmbH", moved its seat), and it is the only hit ("SMP GmbH" sits in Dresden and
      in Tübingen).
    A KG is never matched to a GmbH of the same name (its general partner), nor the other way round."""
    numbers = {_hr(h) for h in hrs if _hr(h)[1]}
    norm_names = {_norm(n) for n in names if _norm(n)}
    full_names = {re.sub(r"[^a-z0-9]", "", _plain(n)) for n in names}
    all_words = [_words(n) for n in names if _words(n)]
    partner_ok = any(_PARTNER_RE.search(n) for n in names)
    holding_ok = any(_HOLDING_RE.search(n) for n in names)  # else the holding at the same address is its owner, not the firm
    formed = [n for n in names if imprint.has_legal_form(n)]
    want_kg = any(_KG_RE.search(n) for n in formed)
    best: tuple[int, Optional[dict]] = (0, None)
    weak = 0
    for r in results:
        rn = r.get("name") or ""
        if _PARTNER_RE.search(rn) and not partner_ok:
            continue  # the general partner of a GmbH & Co. KG shares name and address
        no = (str(r.get("register_type") or "").upper(), str(r.get("register_number") or "").split("-")[0].lstrip("0"))
        same_no = any(d == no[1] and (not no[0] or t == no[0]) for t, d in numbers)
        # the imprint names another number; a digit lost in typing is none (HRB 2274 on the page, 22743 in the register)
        other_no = not same_no and any(d and no[1] and t == no[0] and not no[1].startswith(d) for t, d in numbers)
        form = str(r.get("legal_form") or "").lower()
        sole = form in ("ek", "e.k.", "e.k") or bool(re.search(r"(?i)\be\.\s?k", rn))  # a registered sole trader is in section A too
        is_kg = not sole and (no[0] == "HRA" or form in ("kg", "ohg") or bool(_KG_RE.search(rn)))
        if formed and (want_kg and not is_kg or is_kg and not want_kg and not same_no):
            continue
        addr = r.get("address") if isinstance(r.get("address"), dict) else {}
        r_zip, r_town = str((addr or {}).get("postal_code") or ""), str((addr or {}).get("city") or "")
        same_zip = bool(zip_ and r_zip == zip_)
        far = bool(zip_ and r_zip and zip_[:2] != r_zip[:2])
        # a city has postcodes of several regions (München 80 and 81); two towns of one name lie further apart
        same_place = same_zip or (imprint.same_town(town, r_town) and not (far and zip_[0] != r_zip[0]))
        region = same_place or not (zip_ or town) or not (r_zip or r_town) or bool(zip_ and r_zip and not far)
        exact = bool(_norm(rn)) and _norm(rn) in norm_names
        same_form = re.sub(r"[^a-z0-9]", "", _plain(rn)) in full_names
        rw = _words(rn)
        contained = any(w <= rw or rw <= w for w in all_words) if rw else False
        distinctive = any((w & rw) - _COMMON_WORDS for w in all_words)
        unique = same_form and len(rw) >= 3 and len(rw - _COMMON_WORDS) >= 2
        if same_no and (same_place or exact or (distinctive and not far)):
            score = 100
        elif exact and same_place:
            score = 90
        elif contained and distinctive and same_zip and not other_no and (holding_ok or not _HOLDING_RE.search(rn)):
            score = 70
        elif exact and (unique if other_no or not region else True):
            score = 50
            weak += 1
        else:
            continue
        score += (5 if r.get("active") else 0) + (2 if same_form else 0)
        if score > best[0]:
            best = (score, r)
    if best[1] is not None and best[0] < 60 and weak > 1:
        return None  # the same name at several places and nothing to tell them apart
    return best[1]


class NoAnswer(Exception):
    """The register did not answer (timeout, 5xx): nothing is known, nothing is written, the firm stays due."""


def holder_names(name: str) -> list[str]:
    """The names to search for a corporate owner: shareholder lists add a renaming or the seat to the name
    ("X Verwaltungs GmbH (künftig: X Holding GmbH)", "Y GmbH mit Sitz in Köln")."""
    n = re.sub(r"(?i)\s*\(\s*haftungsbeschr(?:ä|ae)nkt\s*\)", " (haftungsbeschränkt)", name or "").strip()
    m = re.search(r"\((?!haftungsbeschränkt)([^)]*)\)?", n, re.I)
    base = re.sub(r"\s*\((?!haftungsbeschränkt)[^)]*\)?", "", n, flags=re.I)
    base = re.sub(r"(?i),?\s+(?:mit\s+(?:dem\s+)?sitz\s+in|sitz:?|mit\s+satzungssitz|eingetragen\s+im)\b.*$", "", base).strip(" ,")
    out = [base] if base else []
    if m:
        other = re.match(r"(?i)\s*(?:künftig|kuenftig|zukünftig|nunmehr|jetzt|neu|vormals|früher|ehemals|vorher|bisher)[^\w]*(?:firmierend\s+(?:als|unter)\s*)?:?\s*(.+)", m.group(1))
        if other and imprint.has_legal_form(other.group(1)):
            out.append(other.group(1).strip(" ,"))
    return out or [name]


def foreign(row: sqlite3.Row) -> bool:
    """An Austrian or Swiss firm: the German register cannot hold it, so no credit is spent on the search. The
    postcode on record decides first (four digits, or five), then a German register number, then the domain."""
    place = _col(row, "plz_ort")
    if re.match(r"\s*(?:[A-Z]{1,2}\s?-\s?)?\d{4}(?!\d)", place):
        return True
    if re.search(r"(?<!\d)\d{5}(?!\d)", place) or _hrb(row):
        return False
    return row["domain"].lower().endswith((".at", ".ch"))


def resolve(row: sqlite3.Row, client: OpenRegisterClient, reg: dict) -> Optional[dict]:
    """The firm's register entry (autocomplete result) or None; ``reg["queries"]`` records what was searched.

    Answers paid for already are read first, all of them, before a query is bought. A company the audit took
    back (``wrong_match``) is not offered again."""
    names = _names(row)
    reg["queries"] = []
    if not names:
        return None
    try:
        wrong = (json.loads(row["register_json"] or "{}") or {}).get("wrong_match")
    except (ValueError, AttributeError):
        wrong = None
    if wrong:
        reg["wrong_match"] = wrong
    hrs = [h for h in (_hrb(row),) if h]
    place = _col(row, "plz_ort") or _col(row, "city")

    def hit(data: dict) -> Optional[dict]:
        found = [r for r in data.get("results") or [] if r.get("company_id") != wrong]
        return match_company(found, names, hrs, _zip(row), place)

    queries = _queries(row)
    for q in queries:
        known = client.peek(f"ac:{q}")
        if known is not None and (r := hit(known)):
            reg["queries"].append(q)
            return r
    for q in queries:
        data = client.autocomplete(q)
        if data is None:
            raise NoAnswer(f"autocomplete {q}")
        reg["queries"].append(q)
        if r := hit(data):
            return r
    return None


def _owner_id(client: OpenRegisterClient, owner: dict) -> Optional[str]:
    """The register id of a corporate owner: its own id, else the exact name in the owner's town. None for a foreign
    company, for heirs, and when no entry carries the name."""
    if str(owner.get("id") or "").startswith("DE-"):
        return owner["id"]
    lp = owner.get("legal_person") or {}
    name = owner.get("name") or lp.get("name") or ""
    if (lp.get("country") or "DE") != "DE" or not imprint.has_legal_form(name):
        return None
    for holder in holder_names(name):
        data = client.autocomplete(holder)
        if data is None:
            raise NoAnswer(f"autocomplete {holder}")
        same = [r for r in data.get("results") or [] if _norm(r.get("name")) == _norm(holder)]
        hit = match_company(same, [holder], [], "", lp.get("city") or "")
        if hit:
            owner["id"] = hit["company_id"]  # the owner list shows who is behind it
            return owner["id"]
    return None


def _ubo(client: OpenRegisterClient, owner: dict, blocklist: list[dict]) -> Optional[dict]:
    """The person behind a corporate main owner, one level up, or None.

    The owner list names the owner's own register id: that company is asked, not one with a similar name
    (until 14.12.2026 the first company whose name held the same words was taken). Without an id the name is
    searched, and only an exact name in the owner's town counts. Heirs and foreign companies are not searched."""
    name = owner.get("name") or (owner.get("legal_person") or {}).get("name") or ""
    cid = _owner_id(client, owner)
    if not cid:
        return None
    data = client.owners(cid)
    if data is None:
        raise NoAnswer(f"owners {cid}")
    owners = _real_owners(shareholders(data), cid)
    persons = sorted(
        (o for o in owners if o.get("type") == "natural_person" and o.get("name")), key=lambda o: o.get("percentage_share") or 0, reverse=True
    )
    total = sum(o.get("percentage_share") or 0 for o in persons)
    if not persons or (total < 50 and any(o.get("percentage_share") for o in owners)):
        return None  # companies hold the majority of the holding: the person is further up
    if max((o.get("percentage_share") or 0 for o in owners if o.get("type") != "natural_person"), default=0) > (persons[0].get("percentage_share") or 0):
        return None  # a company holds more than any one person
    parsed = enrich._parse_owners(persons, blocklist)
    parsed["review_reason"] = f"owns through {name}"
    parsed["parent_owners"] = enrich._parse_owners(owners, blocklist)["all_gesellschafter"]
    return parsed


def register_fields(entry: Optional[dict]) -> dict:
    """Address, number and legal form of a register entry (autocomplete result or company record)."""
    if not entry:
        return {}
    a = entry.get("address") if isinstance(entry.get("address"), dict) else {}
    out: dict = {}
    if a and a.get("street"):
        out["street"] = a["street"]
    if a and a.get("postal_code") and a.get("city"):
        out["plz_ort"] = f"{a['postal_code']} {a['city']}"
    if a and a.get("city"):
        out["city"] = a["city"]
    if entry.get("legal_form"):
        out["rechtsform"] = entry["legal_form"]
    return out


def register_entry(entry: Optional[dict]) -> dict:
    """What the panel shows of the entry: name, number, court, active."""
    e = entry or {}
    r = e.get("register") if isinstance(e.get("register"), dict) else {}
    out = {
        "name": e.get("name") if isinstance(e.get("name"), str) else ((e.get("name") or {}).get("name") if isinstance(e.get("name"), dict) else None),
        "court": e.get("register_court") or (r or {}).get("register_court"),
        "number": e.get("register_number") or (r or {}).get("register_number"),
        "type": e.get("register_type") or (r or {}).get("register_type"),
        "active": e.get("active"),
    }
    return {k: v for k, v in out.items() if v not in (None, "")}


def screen_match(conn: sqlite3.Connection, row: sqlite3.Row) -> Optional[str]:
    """Free company id from the 2026-09 screen: HRB digits equal the id's number, plus zip or name."""
    hrb = _digits(_hrb(row))
    if not hrb:
        return None
    hr_type = (re.match(r"\s*(HR[AB])", (_hrb(row) or "").upper()) or [None, ""])[1]
    try:
        cands = conn.execute(
            "SELECT company_id, name, zip FROM openregister_screen WHERE company_id LIKE ?",
            (f"%-{hrb}",),
        ).fetchall()
    except sqlite3.OperationalError:
        return None
    cands = [c for c in cands if c["company_id"].rsplit("-", 1)[-1] == hrb]
    z, names = _zip(row), search_names(row)
    norm = {_norm(n) for n in names if _norm(n)}
    words = [_words(n) for n in names]
    for c in cands:
        if hr_type and hr_type not in c["company_id"]:
            continue  # HRB 123 of the general partner is not HRA 123
        if _norm(c["name"]) in norm or (z and c["zip"] == z and any(w & _words(c["name"]) for w in words)):
            return c["company_id"]
    return None


def _age(birth: Optional[str | int]) -> Optional[int]:
    """Age in years from a date of birth (YYYY-MM-DD) or a birth year; None if unknown."""
    if birth in (None, ""):
        return None
    s = str(birth)
    try:
        y = int(s[:4])
    except ValueError:
        return None
    if not 1900 < y <= date.today().year:
        return None
    today = date.today()
    age = today.year - y
    if len(s) >= 10:
        try:
            if (today.month, today.day) < (int(s[5:7]), int(s[8:10])):
                age -= 1
        except ValueError:
            pass
    return age


def _managing_directors(company: Optional[dict]) -> list[dict]:
    """Directors in office today (an end date in the future is still in office)."""
    out = []
    today = date.today().isoformat()
    for r in (company or {}).get("representation") or []:
        if r.get("type") != "natural_person" or (r.get("end_date") and str(r["end_date"]) <= today):
            continue
        role = (r.get("role") or "").upper()
        if "DIRECTOR" in role or "MANAG" in role or "GESCHAEFTSF" in role:
            out.append({
                "name": r.get("name"), "role": role, "since": r.get("start_date"),
                "age": _age((r.get("natural_person") or {}).get("date_of_birth")),
            })
    return out


def shareholders(answer: Optional[dict]) -> list[dict]:
    """The owner list with a share for everyone, the largest first, the general partner last.

    A KG comes without percentages, with the capital of each limited partner and the general partner at 0 and in
    front (winkgen.de: the partner with 100 of 350,100 euros was taken for the owner, simeonmedical.com: the general
    partner). The share is the capital then; the only owner of a sole trader has everything."""
    raw = [dict(o) for o in (answer or {}).get("owners") or [] if isinstance(o, dict)]
    if raw and all(o.get("percentage_share") is None for o in raw):
        total = sum(o.get("nominal_share") or 0 for o in raw)
        own = [o for o in raw if o.get("relation_type") != "general_partner"]
        for o in raw:
            if total > 0 and o in own:
                o["percentage_share"] = round(100 * (o.get("nominal_share") or 0) / total, 2)
            elif len(raw) == 1 and o.get("type") == "natural_person":
                o["percentage_share"] = 100
    return sorted(raw, key=lambda o: (o.get("relation_type") == "general_partner", -(o.get("percentage_share") or 0), o.get("type") != "natural_person"))


def _real_owners(owners: list[dict], cid: Optional[str] = None) -> list[dict]:
    """Without the general partner, who holds no capital, and without the company itself: EndoSave GmbH holds half
    of its own shares. Everybody is kept when nobody else is left."""
    return [
        o for o in owners
        if not (cid and o.get("id") == cid) and (o.get("relation_type") != "general_partner" or (o.get("percentage_share") or 0) > 0)
    ] or owners


def _owner_list(owners: Optional[list[dict]]) -> list[dict]:
    """Every shareholder with share and age, largest first (the columns keep the age of the largest only)."""
    out = [
        {
            "name": o.get("name") or " ".join(
                x for x in ((o.get("natural_person") or {}).get("first_name"), (o.get("natural_person") or {}).get("last_name")) if x
            ),
            "type": "person" if o.get("type") == "natural_person" else "company" if o.get("type") == "legal_person" else o.get("type") or "unknown",
            "pct": o.get("percentage_share"),
            "age": _age((o.get("natural_person") or {}).get("date_of_birth")),
            **({"id": o["id"]} if o.get("id") else {}),
            **({"role": "general partner"} if o.get("relation_type") == "general_partner" else {}),
        }
        for o in owners or []
    ]
    return sorted(out, key=lambda o: ("role" in o, -(o["pct"] or 0)))


def _behind(client: OpenRegisterClient, owners: list[dict], depth: int = 2) -> None:
    """Hang the shareholders of a corporate owner under it, by its register id, from answers paid for already."""
    for o in owners:
        got = client.peek(f"owners:{o['id']}") if o["type"] == "company" and o.get("id") else None
        if got and got.get("owners"):
            o["owners"] = _owner_list(shareholders(got))
            if depth > 1:
                _behind(client, o["owners"], depth - 1)


def _eur(cents: Optional[float]) -> Optional[float]:
    """OpenRegister money fields are euro cents (tools/openregister_screen_2026_09: cents -> M EUR)."""
    return None if cents is None else round(cents / 100, 2)


def _financials(fin: Optional[dict]) -> list[dict]:
    rows = []
    for i in (fin or {}).get("indicators") or []:
        rows.append(
            {
                "fy": i.get("date"),
                "revenue_eur": _eur(i.get("revenue")),
                "ebitda_eur": _eur(i.get("ebitda")),
                "employees": i.get("employees"),
                "equity_eur": _eur(i.get("equity")),
                "balance_sheet_total_eur": _eur(i.get("balance_sheet_total")),
            }
        )
    return sorted(rows, key=lambda r: r["fy"] or "", reverse=True)


def _estimates(comp: Optional[dict]) -> dict:
    """The register's own estimates (revenue, EBITDA, staff) with range, confidence and year; money in EUR."""
    out: dict = {}
    for key, name in (("revenue", "revenue"), ("ebitda", "ebitda"), ("employees", "staff")):
        e = ((comp or {}).get("estimates") or {}).get(key)
        if not isinstance(e, dict) or e.get("value") is None:
            continue
        money = key != "employees"
        out[name] = {k: (_eur(e.get(k)) if money else e.get(k)) for k in ("value", "min", "max")}
        out[name].update(confidence=e.get("confidence"), fy=str(e.get("date") or "")[:4] or None)
    return out


def owner_class(parsed: dict) -> tuple[str, str]:
    """Family / Holding / Group / PE / None, with a short reason."""
    if not parsed or not parsed.get("gesellschafter_name"):
        return "None", "no owner listed in the register"
    if parsed.get("is_pe_backed"):
        return "PE", "PE-owned"
    if parsed.get("is_subsidiary"):
        return "Group", f"Owned by {parsed['gesellschafter_name']}"
    # enrich._parse_owners / _resolve_ubo set both flags False only for a person-owned firm
    if parsed.get("is_subsidiary") is False and parsed.get("is_pe_backed") is False:
        via = (
            parsed.get("review_reason")
            if parsed.get("source") == "openregister_ubo"
            else None
        )
        return "Family", "a person owns the majority" + (f" ({via})" if via else "")
    return "Holding", "corporate owner, person behind it unknown"


def figure_fields(fin: list[dict]) -> dict:
    """Newest revenue (with its year) and staff of the filed accounts."""
    out: dict = {}
    rev = next((f for f in fin if f["revenue_eur"] is not None), None)
    emp = next((f for f in fin if f["employees"] is not None), None)
    if rev:
        out["revenue_tsd_eur"] = round(rev["revenue_eur"] / 1000, 1)
        out["revenue_fy"] = rev["fy"]
    if emp:
        out["ma_count"] = int(emp["employees"])
    return out


def company_fields(comp: dict, reg: dict) -> dict:
    """Managing director, address, legal form and phone of the company record; the list goes to ``reg``."""
    out = register_fields(comp)
    mds = _managing_directors(comp)
    reg["managing_directors"] = mds
    reg["legal_form"] = comp.get("legal_form")
    reg["founded"] = comp.get("incorporated_at")
    if est := _estimates(comp):
        reg["estimates"] = est
    reg["entry"] = {**(reg.get("entry") or {}), **register_entry(comp)}
    if mds:
        out["gf_name"] = mds[0]["name"]
    phone = (comp.get("contact") or {}).get("phone")
    if phone:
        out["owner_phone"] = phone  # the firm's main line, marked as such on write
    return out


# -- per firm -------------------------------------------------------------------------------------


@dataclass
class FirmResult:
    domain: str
    status: str  # found / no owner listed / not found / dry-run miss / failed
    fields: dict = field(default_factory=dict)
    register: dict = field(default_factory=dict)
    miss_at: Optional[str] = None  # dry run: first step not in the cache
    est: tuple[int, int, int] = (0, 0, 0)


def process_firm(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    client: OpenRegisterClient,
    blocklist: list[dict],
    financials: bool = True,
) -> FirmResult:
    domain = row["domain"]
    reg: dict = {"sources": {}, "fetched_at": _now()}
    steps_left = ["resolve", "owners", "company"]
    try:
        entry: Optional[dict] = None
        if foreign(row):
            reg.update(owner_class="None", owner_reason="not a German firm", company_id=None, foreign=True, queries=search_names(row))
            return FirmResult(domain, "not found", fields={}, register=reg)
        cid = screen_match(conn, row)
        if cid:
            reg["sources"]["company_id"] = "openregister_screen (free)"
            entry = client.known_company(cid)
        else:
            entry = resolve(row, client, reg)
            cid = (entry or {}).get("company_id")
            if cid:
                reg["sources"]["company_id"] = "autocomplete"
        if not cid:
            reg.update(owner_class="None", owner_reason="not found in the register", company_id=None)
            return FirmResult(domain, "not found", fields={}, register=reg)
        reg["company_id"] = cid
        reg["entry"] = register_entry(entry)
        steps_left = ["owners", "company"]
        # no owner list (a stock corporation, some partnerships) is an answer about the owner, not about the
        # firm: the match, its address and its number stay
        answer = client.owners(cid)
        if answer is None:
            raise NoAnswer(f"owners {cid}")
        owners = shareholders(answer)
        steps_left = ["company"]
        parsed = enrich._parse_owners(_real_owners(owners, cid), blocklist)
        parsed["company_id"] = cid
        parsed["source"] = "openregister"
        if parsed.get("needs_review") and parsed.get("gesellschafter_name"):
            ubo = _ubo(client, _real_owners(owners, cid)[0], blocklist)
            if ubo and ubo.get("gesellschafter_name"):
                ubo.update(
                    gesellschafter_share_pct=parsed.get("gesellschafter_share_pct"),
                    source="openregister_ubo",
                    all_gesellschafter=parsed.get("all_gesellschafter"),
                    company_id=cid,
                )
                parsed = ubo

        oc, why = owner_class(parsed)
        reg.update(company_id=cid, owner_class=oc, owner_reason=why)
        reg["owners"] = _owner_list(owners)
        _behind(client, reg["owners"])
        person_owner = oc == "Family" and enrich._is_natural_person_name(
            parsed.get("gesellschafter_name")
        )

        fields: dict = {
            "gesellschafter_name": parsed.get("gesellschafter_name"),
            "gesellschafter_share_pct": parsed.get("gesellschafter_share_pct"),
            # enrich.py stores the birth year here; the UI reads an age (dashboard_v2 "J.")
            "gesellschafter_age": _age(parsed.get("gesellschafter_age"))
            if person_owner
            else None,
            "all_gesellschafter": parsed.get("all_gesellschafter"),
            "parent_owners": parsed.get("parent_owners"),
            "is_subsidiary": None
            if parsed.get("is_subsidiary") is None
            else int(bool(parsed["is_subsidiary"])),
            "is_pe_backed": None
            if parsed.get("is_pe_backed") is None
            else int(bool(parsed["is_pe_backed"])),
            "gesellschafter_note": (parsed.get("review_reason") or None)
            if parsed.get("source") == "openregister_ubo"
            else None,
        }
        if cid:
            m = re.match(r"DE-(HR[AB]|GnR|PR|VR)-[^-]+-(\d+)", cid)
            if m:
                fields["hrb_number"] = f"{m.group(1)} {m.group(2)}"

        fields.update(register_fields(entry))
        fin: list[dict] = []
        steps_left = ["company"]
        # group and PE-owned firms are out anyway: no 10 credits for their company record
        if cid and oc in ("Family", "Holding", "None") and not financials:
            reg["financials_pending"] = True  # owners-first run: the company record in a later pass
        elif cid and oc in ("Family", "Holding", "None"):
            fin_cached = client.peek(f"fin:{cid}")
            if oc == "Family" and fin_cached is not None and client.peek(f"company:{cid}") is None:
                fin = _financials(fin_cached)  # owner known, figures paid for already: nothing to buy
            else:
                comp = client.company(cid)
                if comp is None:
                    raise NoAnswer(f"company {cid}")
                fields.update(company_fields(comp, reg))
                fin = _financials(comp)
            reg["financials"] = fin
            fields.update(figure_fields(fin))
        steps_left = []
        st = "found" if parsed.get("gesellschafter_name") else "no owner listed"
        return FirmResult(
            domain,
            st,
            fields={k: v for k, v in fields.items() if v not in (None, "")},
            register=reg,
        )
    except NoAnswer as e:
        return FirmResult(domain, "failed", register={"error": str(e)})  # never written: the firm stays due
    except DryRunMiss as miss:
        lo, ex, hi = 0, 0, 0
        for step in steps_left:  # (low, expected, high) credits of the steps the dry run could not see
            add = EST_STEP[step]
            lo, ex, hi = lo + add[0], ex + add[1], hi + add[2]
        lo = max(lo, COST.get(miss.endpoint, 0))
        return FirmResult(
            domain,
            "dry-run miss",
            miss_at=miss.endpoint,
            est=(lo, ex, hi),
            register=reg,
        )


# -- write ----------------------------------------------------------------------------------------

_FILL_COLS = (
    "gesellschafter_name",
    "gesellschafter_share_pct",
    "gesellschafter_age",
    "all_gesellschafter",
    "parent_owners",
    "is_subsidiary",
    "is_pe_backed",
    "gesellschafter_note",
    "hrb_number",
    "rechtsform",
    "gf_name",
    "street",
    "plz_ort",
    "city",
    "revenue_tsd_eur",
    "revenue_fy",
    "ma_count",
    "owner_phone",
)


_OWNER_COLS = ("gesellschafter_share_pct", "gesellschafter_age", "all_gesellschafter", "parent_owners", "is_subsidiary", "is_pe_backed", "gesellschafter_note")


def _company_name(conn: sqlite3.Connection, cur: sqlite3.Row, entry: Optional[dict]) -> bool:
    """The panel carries the company's name: the registered one replaces a trade name ("Medsolve" is Mendelson
    GmbH), a name in capitals, and another company's name when the Impressum names the registered one too
    ("Distler Medizintechnik GmbH" is a brand of KESSEL medintim GmbH). A typed name stays."""
    name, reg_name = _col(cur, "full_name"), str((entry or {}).get("name") or "").strip()
    if not reg_name or name == reg_name or imprint.hand_edited(cur, conn, "full_name"):
        return False
    imp = _col(cur, "impressum_name")
    both = _norm(reg_name) != _norm(name) and _norm(reg_name) in {_norm(x) for x in (imp, *_behind_brand(imp))}
    if both or imprint.is_stand_in(name, cur["domain"]) or not imprint.has_legal_form(name) or (name.isupper() and _norm(name) == _norm(reg_name)):
        conn.execute("UPDATE company_records SET full_name = ? WHERE domain = ?", (reg_name, cur["domain"]))
        pipeline_db.log_activity(conn, cur["domain"], ACTOR, "full_name", name or None, reg_name)
        return True
    return False


def _fill(conn: sqlite3.Connection, cur: sqlite3.Row, fields: dict) -> list[str]:
    """Write the empty columns only and log them. Facts of one thing stay together: street and town from one
    source, share and age only next to the owner they belong to, a year only next to its revenue. A phone only
    where no number is known at all."""
    fields = dict(fields)
    replaced: list[str] = []
    street, plz_ort, city = fields.pop("street", None), fields.pop("plz_ort", None), fields.pop("city", None)
    if street and plz_ort and _col(cur, "plz_ort") and not _col(cur, "street") and not imprint.place_known(cur, conn):
        # a town without a street, read off some page ("Nio Color"): the registered address replaces it whole
        for col, new in (("street", street), ("plz_ort", plz_ort), ("city", city)):
            if new and _col(cur, col) != new:
                conn.execute(f"UPDATE company_records SET {col} = ? WHERE domain = ?", (new, cur["domain"]))
                pipeline_db.log_activity(conn, cur["domain"], ACTOR, col, cur[col], new)
                replaced.append(col)
    else:
        fields.update(imprint.address_updates(cur, street, plz_ort, city))
    owner = _col(cur, "gesellschafter_name")
    if owner and _norm(owner) != _norm(fields.get("gesellschafter_name")):
        for col in _OWNER_COLS:
            fields.pop(col, None)  # share and age of somebody else
    if _col(cur, "revenue_tsd_eur") or not fields.get("revenue_tsd_eur"):
        fields.pop("revenue_fy", None)
    if _col(cur, "gf_phone"):
        fields.pop("owner_phone", None)
    changed = replaced
    for col in _FILL_COLS:
        new = fields.get(col)
        if new is None or cur[col] not in (None, ""):
            continue  # nothing to write, or a value already there (a person's or an earlier pull) wins
        conn.execute(f"UPDATE company_records SET {col} = ? WHERE domain = ?", (new, cur["domain"]))
        pipeline_db.log_activity(conn, cur["domain"], ACTOR, col, None, str(new))
        changed.append(col)
        if col == "owner_phone":
            conn.execute("UPDATE company_records SET owner_phone_kind = 'switchboard' WHERE domain = ?", (cur["domain"],))
    return changed


def write_result(conn: sqlite3.Connection, res: FirmResult) -> list[str]:
    """Fill-only write in one transaction; returns the columns that changed."""
    changed: list[str] = []
    cur = conn.execute(
        "SELECT * FROM company_records WHERE domain = ?", (res.domain,)
    ).fetchone()
    if cur is None or (cur["register_status"] or "").strip() not in ("", "not found"):
        return changed  # gone, or register data written meanwhile: never overwrite (a miss may be retried)
    changed = _fill(conn, cur, res.fields)
    if _company_name(conn, cur, res.register.get("entry")):
        changed.append("full_name")
    now = _now()
    conn.execute(
        "UPDATE company_records SET register_status = ?, register_json = ?,"
        " enriched_at = COALESCE(NULLIF(enriched_at, ''), ?) WHERE domain = ?",
        (res.status, json.dumps(res.register, ensure_ascii=False), now, res.domain),
    )  # a Phase 1 enriched_at is kept
    pipeline_db.log_activity(
        conn, res.domain, ACTOR, "register_status", cur["register_status"], res.status
    )
    if not (cur["enriched_at"] or "").strip():
        pipeline_db.log_activity(conn, res.domain, ACTOR, "enriched_at", None, now)
    return changed


# -- run ------------------------------------------------------------------------------------------


def run(
    db_path: Path,
    dry_run: bool = True,
    cap: Optional[int] = None,
    limit: Optional[int] = None,
    cache_path: Optional[Path] = None,
    requested_by: str = "cli",
    client: Optional[OpenRegisterClient] = None,
    domains: Optional[set[str]] = None,
    financials: bool = True,
    explicit: bool = False,
) -> dict:
    if not dry_run and cap is None:
        raise SystemExit("a paid run needs --cap")
    if not dry_run:  # a dry run writes nothing, not even the schema
        pipeline_db.ensure_schema(db_path)
    client = client or OpenRegisterClient(
        cache_path=cache_path, dry_run=dry_run, cap=cap
    )
    enrich.set_openregister_client(client)
    blocklist = enrich._load_corporate_blocklist()
    summary: dict = {
        "dry_run": dry_run,
        "cap": cap,
        "firms": 0,
        "status": {},
        "fields_filled": {},
        "miss_at": {},
        "est_low": 0,
        "est_expected": 0,
        "est_high": 0,
        "examples": [],
    }
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        if explicit and domains is not None:
            # a list Roman named: Enrich firms without register data, Phase 1 enriched_at or batch
            # tags notwithstanding (RD 11.12: a tag without proof is no approach); live deals stay out
            exclude = _load_exclude()
            rows = [
                r
                for r in conn.execute(
                    "SELECT * FROM company_records WHERE review_decision = 'enrich'"
                    " AND COALESCE(register_status, '') IN ('', 'not found') ORDER BY domain"
                ).fetchall()
                if r["domain"].lower() in domains
                and r["domain"].lower() not in exclude
                and (r["register_status"] != "not found" or retry_due(r))
            ]
        else:
            rows = waiting(conn, domains)
        if limit:
            rows = rows[:limit]
        summary["firms"] = len(rows)
        job_id = None
        if not dry_run:  # a dry run writes nothing
            ensure_job_schema(conn)
            job_id = conn.execute(
                "INSERT INTO enrich_jobs (kind, status, requested_by, requested_at, started_at, n_total)"
                " VALUES ('register', 'running', ?, ?, ?, ?)",
                (requested_by, _now(), _now(), len(rows)),
            ).lastrowid
            conn.commit()
        stop = None
        for i, row in enumerate(rows, 1):
            try:
                res = process_firm(conn, row, client, blocklist, financials)
            except CapReached as e:
                stop = f"cap reached: {e}"
                break
            except OutOfCredits as e:
                stop = f"out of credits: {e}"
                break
            except Exception as e:  # noqa: BLE001 - one firm must not stop the run
                logger.exception("register pull failed for %s", row["domain"])
                res = FirmResult(
                    row["domain"], "failed", register={"error": str(e)[:300]}
                )
            summary["status"][res.status] = summary["status"].get(res.status, 0) + 1
            if res.miss_at:
                summary["miss_at"][res.miss_at] = (
                    summary["miss_at"].get(res.miss_at, 0) + 1
                )
                summary["est_low"] += res.est[0]
                summary["est_expected"] += res.est[1]
                summary["est_high"] += res.est[2]
            for col in res.fields:
                summary["fields_filled"][col] = summary["fields_filled"].get(col, 0) + 1
            if (
                res.status in ("found", "no owner listed")
                and len(summary["examples"]) < 8
            ):
                summary["examples"].append(
                    {
                        "domain": res.domain,
                        "class": res.register.get("owner_class"),
                        **{
                            k: res.fields.get(k)
                            for k in (
                                "gesellschafter_name",
                                "gesellschafter_age",
                                "gf_name",
                                "revenue_tsd_eur",
                                "revenue_fy",
                                "ma_count",
                            )
                        },
                    }
                )
            if not dry_run and res.status != "failed":
                write_result(conn, res)
                conn.execute(
                    "UPDATE enrich_jobs SET n_done = ?, credits = ? WHERE id = ?",
                    (i, client.spent, job_id),
                )
                conn.commit()
        if job_id is not None:
            conn.execute(
                "UPDATE enrich_jobs SET status = ?, finished_at = ?, credits = ?, n_done = ?,"
                " result = ?, note = ? WHERE id = ?",
                (
                    "stopped" if stop else "done",
                    _now(),
                    client.spent,
                    sum(summary["status"].values()),
                    json.dumps(summary, ensure_ascii=False),
                    stop,
                    job_id,
                ),
            )
            conn.commit()
        summary["stopped"] = stop
        summary["client"] = client.stats()
        return summary
    finally:
        conn.close()
        enrich.set_openregister_client(None)


def financials_pass(
    db_path: Path,
    dry_run: bool = True,
    cap: Optional[int] = None,
    cache_path: Optional[Path] = None,
    domains: Optional[set[str]] = None,
    client: Optional[OpenRegisterClient] = None,
    limit: Optional[int] = None,
) -> dict:
    """Second step of an owners-first run (``financials_pending``): the company record (10 credits) with
    address, managing director, staff and revenue. Fill-only, logged as ``openregister``."""
    if not dry_run and cap is None:
        raise SystemExit("a paid run needs --cap")
    client = client or OpenRegisterClient(cache_path=cache_path, dry_run=dry_run, cap=cap)
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    out: dict = {"firms": 0, "cached": 0, "to_pay": 0, "filled": {}, "stopped": None}
    try:
        rows = conn.execute(
            "SELECT * FROM company_records WHERE register_json LIKE '%financials_pending%'"
        ).fetchall()
        for row in rows:
            if domains is not None and row["domain"].lower() not in domains:
                continue
            reg = json.loads(row["register_json"])
            if not reg.get("financials_pending") or not reg.get("company_id"):
                continue
            cid = reg["company_id"]
            if row["review_decision"] == "out" or row["is_subsidiary"] or row["is_pe_backed"] or str(row["rechtsform"] or "").lower() in ("ek", "e.k.", "gbr"):
                out["skipped"] = out.get("skipped", 0) + 1  # out of the funnel, or a sole trader who files no accounts
                continue
            if limit and out["firms"] >= limit:
                break
            out["firms"] += 1
            fields: dict = {}
            try:
                # figures paid for already are used before a company record is bought
                fin_cached = client.peek(f"fin:{cid}")
                if fin_cached is not None and client.peek(f"company:{cid}") is None:
                    out["cached"] += 1
                    fin = _financials(fin_cached)
                else:
                    if client.peek(f"company:{cid}") is not None:
                        out["cached"] += 1
                    comp = client.company(cid)
                    if comp is None:
                        out["no_answer"] = out.get("no_answer", 0) + 1
                        continue  # stays pending
                    fields.update(company_fields(comp, reg))
                    fin = _financials(comp)
            except DryRunMiss:
                out["to_pay"] += 1
                continue
            except (CapReached, OutOfCredits) as e:
                out["stopped"] = str(e)
                break
            reg["financials"] = fin
            reg.pop("financials_pending", None)
            fields.update(figure_fields(fin))
            if dry_run:
                continue
            for col in _fill(conn, row, {k: v for k, v in fields.items() if v not in (None, "")}):
                out["filled"][col] = out["filled"].get(col, 0) + 1
            conn.execute(
                "UPDATE company_records SET register_json = ? WHERE domain = ?",
                (json.dumps(reg, ensure_ascii=False), row["domain"]),
            )
            conn.commit()
        out["est_credits"] = out["to_pay"] * COST["company"]
        out["client"] = client.stats()
        return out
    finally:
        conn.close()


# what a register pull writes; a wrong match takes all of it back
_PULL_COLS = (
    "gesellschafter_name", "gesellschafter_share_pct", "gesellschafter_age", "all_gesellschafter", "parent_owners",
    "is_subsidiary", "is_pe_backed", "gesellschafter_note", "hrb_number", "rechtsform", "gf_name",
    "revenue_tsd_eur", "revenue_fy", "ma_count", "owner_phone", "owner_email", "contact_name", "contact_role",
    "street", "plz_ort", "city",
)


def audit_matches(
    db_path: Path, imprints: sqlite3.Connection, cache_path: Optional[Path] = None, write: bool = False
) -> list[dict]:
    """Stored matches that the firm's own imprint contradicts (another place and another number, or the general
    partner instead of the KG). No imprint, or nothing to compare: the match stays, absence proves nothing.

    ``write`` takes back what that pull wrote (only columns the log shows as written by the register or by the
    contact job on top of it, never a value a person entered) and leaves the firm due for a new search."""
    client = OpenRegisterClient(cache_path=cache_path, dry_run=True)
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    wrong: list[dict] = []
    try:
        for row in conn.execute(
            "SELECT * FROM company_records WHERE register_status IN ('found', 'no owner listed') ORDER BY domain"
        ).fetchall():
            cid = (json.loads(row["register_json"] or "{}") or {}).get("company_id") or ""
            entry = client.known_company(cid)
            f = imprint.facts(imprints, row["domain"], row["full_name"] or "") or {}
            names = list(dict.fromkeys([x for x in (f.get("name"), *search_names(row)) if x]))
            partner = bool(entry) and bool(_PARTNER_RE.search(entry.get("name") or "")) and not any(_PARTNER_RE.search(n) for n in names)
            if not entry or not (partner or f.get("plz") or f.get("hr_all")):
                continue
            if match_company([entry], names, f.get("hr_all") or [], f.get("plz") or "", f.get("town") or ""):
                continue
            a = entry.get("address") if isinstance(entry.get("address"), dict) else {}
            same_place = (a or {}).get("postal_code") == f.get("plz") or imprint.same_town((a or {}).get("city"), f.get("town"))
            if same_place and not partner and not (_KG_RE.search(" ".join(names)) and not _KG_RE.search(entry.get("name") or "")):
                continue  # same address under another spelling of the name
            wrong.append({
                "domain": row["domain"], "name": row["full_name"], "imprint": f"{f.get('name')}, {f.get('plz')} {f.get('town')}, {f.get('hr')}",
                "matched": f"{entry.get('name')}, {(a or {}).get('postal_code')} {(a or {}).get('city')}, {entry.get('register_type')} {entry.get('register_number')}",
                "owner_taken_back": row["gesellschafter_name"], "act_decision": row["act_decision"],
            })
            if not write:
                continue
            for col in _PULL_COLS:
                if row[col] in (None, "") or imprint.hand_edited(row, conn, col):
                    continue
                last = conn.execute(
                    "SELECT actor FROM activity_log WHERE domain = ? AND field = ? ORDER BY id DESC LIMIT 1", (row["domain"], col)
                ).fetchone()
                if last and last[0] in (ACTOR, "contact-research"):
                    conn.execute(f"UPDATE company_records SET {col} = NULL WHERE domain = ?", (row["domain"],))
                    pipeline_db.log_activity(conn, row["domain"], ACTOR, col, str(row[col]), None)
                    if col == "owner_phone":
                        conn.execute("UPDATE company_records SET owner_phone_kind = NULL WHERE domain = ?", (row["domain"],))
                    if col == "hrb_number" and f.get("hr"):
                        conn.execute("UPDATE company_records SET hrb_number = ? WHERE domain = ?", (f["hr"], row["domain"]))
                        pipeline_db.log_activity(conn, row["domain"], imprint.ACTOR, col, None, f["hr"])
            named = conn.execute(
                "SELECT actor, old_value FROM activity_log WHERE domain = ? AND field = 'full_name' ORDER BY id DESC LIMIT 1", (row["domain"],)
            ).fetchone()
            if named and named[0] == ACTOR and named[1]:
                conn.execute("UPDATE company_records SET full_name = ? WHERE domain = ?", (named[1], row["domain"]))
                pipeline_db.log_activity(conn, row["domain"], ACTOR, "full_name", row["full_name"], named[1])
            conn.execute(
                "UPDATE company_records SET register_status = 'not found', register_json = ? WHERE domain = ?",
                (json.dumps({"fetched_at": _now(), "owner_class": "None", "company_id": None, "queries": [],
                             "owner_reason": "the earlier match was another company", "wrong_match": cid}, ensure_ascii=False), row["domain"]),
            )
            pipeline_db.log_activity(conn, row["domain"], ACTOR, "register_status", row["register_status"], "not found")
        if write:
            conn.commit()
        return wrong
    finally:
        conn.close()


def recheck_owners(
    db_path: Path, dry_run: bool = True, cap: Optional[int] = None, cache_path: Optional[Path] = None, write: bool = False
) -> dict:
    """The main owner of every matched firm once more, by the rules new pulls use: the largest share of capital, never
    the general partner, and behind a company the person its register id names.

    Until 14.12.2026 that person came from the first company whose name held the same words: Demant A/S, a listed
    Danish group, became "Christian Demant, Family". A stored owner that the id contradicts is replaced by what the
    id says: the person with the majority, else the corporate owner itself. A typed owner stays. ``dry_run`` buys
    nothing (firms that need a call are counted), ``write`` stores."""
    if not dry_run and cap is None:
        raise SystemExit("a paid run needs --cap")
    client = OpenRegisterClient(cache_path=cache_path, dry_run=dry_run, cap=cap)
    blocklist = enrich._load_corporate_blocklist()
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    out: dict = {"corporate owners": 0, "to_pay": 0, "no_answer": 0, "changed": []}
    try:
        for row in conn.execute("SELECT * FROM company_records WHERE register_status = 'found' ORDER BY domain").fetchall():
            reg = json.loads(row["register_json"] or "{}")
            raw = shareholders(client.peek(f"owners:{reg.get('company_id')}"))
            if not raw or imprint.hand_edited(row, conn, "gesellschafter_name"):
                continue
            real = _real_owners(raw, reg.get("company_id"))
            main = real[0]
            parsed = enrich._parse_owners(real, blocklist)
            company = main.get("type") == "legal_person"
            if not company and len(real) == len(raw) and not any(o.get("relation_type") in ("general_partner", "limited_partner") for o in raw):
                continue  # a person with the largest filed share: nothing to correct
            ubo = None
            try:
                if company and parsed.get("needs_review"):
                    out["corporate owners"] += 1
                    ubo = _ubo(client, main, blocklist)
            except DryRunMiss:
                out["to_pay"] += 1
                continue
            except NoAnswer:
                out["no_answer"] += 1
                continue
            except (CapReached, OutOfCredits) as e:
                out["stopped"] = str(e)
                break
            new = ubo or parsed
            person = new.get("is_subsidiary") is False and enrich._is_natural_person_name(new.get("gesellschafter_name"))
            fields = {
                "gesellschafter_name": new["gesellschafter_name"],
                "gesellschafter_share_pct": parsed.get("gesellschafter_share_pct"),
                "gesellschafter_age": _age(new.get("gesellschafter_age")) if person else None,
                "all_gesellschafter": parsed.get("all_gesellschafter"),
                "parent_owners": (ubo or {}).get("parent_owners"),
                "is_subsidiary": None if new.get("is_subsidiary") is None else int(new["is_subsidiary"]),
                "is_pe_backed": None if new.get("is_pe_backed") is None else int(new["is_pe_backed"]),
                "gesellschafter_note": (ubo or {}).get("review_reason"),
            }
            reg["owners"] = _owner_list(raw)
            _behind(client, reg["owners"])
            reg["owner_class"], reg["owner_reason"] = owner_class({**new, "source": "openregister_ubo" if ubo else "openregister"})
            other = _norm(row["gesellschafter_name"]) != _norm(fields["gesellschafter_name"])
            if other or (row["gesellschafter_share_pct"] is None and fields["gesellschafter_share_pct"] is not None):
                if other:
                    out["changed"].append((row["domain"], row["gesellschafter_name"], fields["gesellschafter_name"], main.get("name")))
                for col, val in fields.items():
                    if (row[col] if row[col] not in ("",) else None) == val or imprint.hand_edited(row, conn, col):
                        continue
                    conn.execute(f"UPDATE company_records SET {col} = ? WHERE domain = ?", (val, row["domain"]))
                    pipeline_db.log_activity(conn, row["domain"], ACTOR, col, row[col], None if val is None else str(val))
            conn.execute("UPDATE company_records SET register_json = ? WHERE domain = ?", (json.dumps(reg, ensure_ascii=False), row["domain"]))
            if write:
                conn.commit()
        if not write:
            conn.rollback()
        out["client"] = client.stats()
        return out
    finally:
        conn.close()


# -- one owner, asked for by a person on the panel ---------------------------------------------------

LOOKUP_CAP = 11  # one name search and one owner list
LOOKUP_DAILY = 200  # credits a day through the button, all users


class LookupRefused(Exception):
    """The look-up cannot run; the text is shown to the user."""


def _nodes(owners: Optional[list[dict]]) -> list[dict]:
    out = []
    for o in owners or []:
        if isinstance(o, dict):
            out += [o, *_nodes(o.get("owners"))]
    return out


def _people(owners: Optional[list[dict]], own: Optional[str], part: float = 100.0, via: tuple = ()) -> list[tuple[str, float, Optional[int], tuple]]:
    """Every person in the tree with the share of the firm it stands for: (name, share, age, companies between)."""
    out = []
    for o in owners or []:
        x = part * (o.get("pct") or 0) / 100
        if o.get("type") != "company":
            out.append((o.get("name") or "", x, o.get("age"), via))
        elif o.get("id") != own and len(via) < 4:
            out += _people(o.get("owners"), o.get("id"), x, (*via, o.get("name") or ""))
    return out


def lookup_owner(db_path: Path, domain: str, owner_id: Optional[str], owner_name: str, actor: str, client: OpenRegisterClient) -> dict:
    """Who owns this shareholder: asked by a click next to a company in the owner list, at most ``LOOKUP_CAP`` credits.

    Only a company that stands in the firm's own list can be asked. The answer is hung under it; when it shows a
    person with at least half of the firm and no person was known as owner, the firm's owner is that person. A typed
    owner and a firm marked group-owned keep theirs. Logged under the person who clicked."""
    def find(owners: list[dict]) -> list[dict]:
        return [n for n in _nodes(owners) if n.get("type") == "company" and (n.get("id") == owner_id if owner_id else _norm(n.get("name")) == _norm(owner_name))]

    def read(conn: sqlite3.Connection) -> tuple[sqlite3.Row, dict]:
        row = conn.execute("SELECT * FROM company_records WHERE domain = ?", (domain,)).fetchone()
        reg = json.loads((row["register_json"] if row else None) or "{}")
        if not find(reg.get("owners") or []):
            raise LookupRefused("This owner is not in the firm's list any more, reload the page")
        return row, reg

    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        _, reg = read(conn)
        node = dict(find(reg["owners"])[0])
        try:
            cid = _owner_id(client, node)
            got = client.owners(cid) if cid else {"not_found": True}
        except OutOfCredits:
            raise LookupRefused("OpenRegister: no credits left") from None
        except (NoAnswer, CapReached):
            got = None
        if got is None:
            raise LookupRefused("OpenRegister did not answer, try again")
        below = _owner_list(shareholders(got))
        _behind(client, below)
        conn.execute("BEGIN IMMEDIATE")  # the call took seconds: read again, change only this company in the tree
        row, reg = read(conn)
        for n in find(reg["owners"]):
            n["looked_up"] = _now()[:10]
            if cid:
                n["id"] = cid
            if below:
                n["owners"] = below
        found = "; ".join(f"{o['pct']:g}% {o['name']}" if o.get("pct") is not None else str(o["name"]) for o in below) or "no owner in the register"
        changed: dict = {}
        group = str(reg.get("owner_reason") or "").startswith("group-owned")
        person_known = row["is_subsidiary"] == 0 and enrich._is_natural_person_name(row["gesellschafter_name"])
        if not group and not person_known and not imprint.hand_edited(row, conn, "gesellschafter_name"):
            held: dict[str, list] = {}
            for name, share, age, via in _people(reg["owners"], reg.get("company_id")):
                h = held.setdefault(_norm(name), [name, 0.0, age, via])
                h[1] += share
            top = max(held.values(), key=lambda h: h[1], default=None)
            if top and top[1] >= 49.95:
                changed = {
                    "gesellschafter_name": top[0], "gesellschafter_age": top[2], "is_subsidiary": 0, "is_pe_backed": 0,
                    "gesellschafter_note": "owns through " + ", ".join(top[3]) if top[3] else None,
                }
                reg["owner_class"], reg["owner_reason"] = "Family", f"a person holds {top[1]:.1f}%"
        for col, val in changed.items():
            if row[col] != val:
                conn.execute(f"UPDATE company_records SET {col} = ? WHERE domain = ?", (val, domain))
                pipeline_db.log_activity(conn, domain, actor, col, row[col], None if val is None else str(val))
        conn.execute("UPDATE company_records SET register_json = ? WHERE domain = ?", (json.dumps(reg, ensure_ascii=False), domain))
        pipeline_db.log_activity(conn, domain, actor, "owner_lookup", node.get("name"), f"{found} ({client.spent} credits)")
        conn.commit()
        return {"found": found, "credits": client.spent, "fields": changed}
    finally:
        conn.close()


def fill_from_cache(db_path: Path, cache_path: Optional[Path] = None, write: bool = False) -> dict:
    """Write what earlier runs paid for and never stored, without a call: address and legal form of every
    matched firm, and the company record where it is in the cache. Dry run unless ``write``."""
    client = OpenRegisterClient(cache_path=cache_path, dry_run=True)
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    out: dict = {"matched firms": 0, "filled": {}}
    try:
        for row in conn.execute(
            "SELECT * FROM company_records WHERE COALESCE(register_json, '') != '' ORDER BY domain"
        ).fetchall():
            reg = json.loads(row["register_json"])
            cid = reg.get("company_id")
            if not cid:
                continue
            out["matched firms"] += 1
            before = json.dumps(reg, sort_keys=True)
            entry = client.known_company(cid)
            fields = register_fields(entry)
            if entry and not reg.get("entry"):
                reg["entry"] = register_entry(entry)
            comp = client.peek(f"company:{cid}")
            if comp:
                fields.update(company_fields(comp, reg))
                fin = _financials(comp)
                reg["financials"] = reg.get("financials") or fin
                reg.pop("financials_pending", None)
                fields.update(figure_fields(reg["financials"]))
            paid = client.peek(f"owners:{cid}")
            if paid:
                reg["owners"] = _owner_list(shareholders(paid))
                _behind(client, reg["owners"])
                reg.pop("ubo", None)
            fin_cached = client.peek(f"fin:{cid}")
            if fin_cached:  # the only answer with a filed EBITDA
                reg["financials"] = _financials(fin_cached)
                if not reg.get("estimates") and (est := _estimates(fin_cached)):
                    reg["estimates"] = est
                reg.pop("financials_pending", None)
                fields.update({k: v for k, v in figure_fields(reg["financials"]).items() if fields.get(k) in (None, "")})
            _company_name(conn, row, reg.get("entry"))
            changed = _fill(conn, row, {k: v for k, v in fields.items() if v not in (None, "")})
            for col in changed:
                out["filled"][col] = out["filled"].get(col, 0) + 1
            if json.dumps(reg, sort_keys=True) != before:
                conn.execute(
                    "UPDATE company_records SET register_json = ? WHERE domain = ?",
                    (json.dumps(reg, ensure_ascii=False), row["domain"]),
                )
        if write:
            conn.commit()
        else:
            conn.rollback()
        return out
    finally:
        conn.close()


def _domains_file(p: Optional[Path]) -> Optional[set[str]]:
    if p is None:
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("domains") or list(data)
    return {d.lower() for d in data}


def main(argv: Optional[list[str]] = None) -> None:
    ap = argparse.ArgumentParser(
        description="Register pull for Enrich firms (dry run by default)"
    )
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument(
        "--cache", type=Path, default=None, help="openregister_cache.db (default data/)"
    )
    ap.add_argument("--paid", action="store_true", help="spend credits (needs --cap)")
    ap.add_argument(
        "--cap", type=int, default=None, help="hard credit cap for this run"
    )
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--by", default="cli", help="who started the run (logged)")
    ap.add_argument("--domains", type=Path, default=None, help="JSON list: only these firms")
    ap.add_argument("--no-financials", action="store_true", help="owners first, financials later")
    ap.add_argument("--explicit", action="store_true", help="--domains as named: ignore Phase 1 enriched_at and batch tags")
    ap.add_argument("--financials-pass", action="store_true", help="financials for owners that passed")
    ap.add_argument("--from-cache", action="store_true", help="free: store what earlier runs paid for")
    ap.add_argument("--write", action="store_true", help="with --from-cache: write (default dry run)")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    if a.paid:
        print(f"PAID run, hard cap {a.cap} credits", flush=True)
    if a.from_cache:
        s = fill_from_cache(a.db, a.cache, write=a.write)
    elif a.financials_pass:
        s = financials_pass(
            a.db, dry_run=not a.paid, cap=a.cap, cache_path=a.cache, domains=_domains_file(a.domains), limit=a.limit
        )
    else:
        s = run(
            a.db,
            dry_run=not a.paid,
            cap=a.cap,
            limit=a.limit,
            cache_path=a.cache,
            requested_by=a.by,
            domains=_domains_file(a.domains),
            financials=not a.no_financials,
            explicit=a.explicit,
        )
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    print(json.dumps(s, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

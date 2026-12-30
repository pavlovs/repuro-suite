"""Already approached: one truth for Phase 1 and Phase 2 (Roman 15.12.2026).

Every answer to "was this firm approached?" comes from here: the approach master
(data/approach_master.csv, built by tools/approach_master_build.py from every proof source) plus
the firm's own live ALLEX fields. Nothing else decides it: not a batch tag, not one field, not a
session's memory.

Rule (Roman 11.12.2026): approached only with proof. Proof = a sent letter (Sent sheets, tracker
dates), a mail to the firm (Flo's BA9/BA10 list, mailbox scan or export), a CRM status or HubSpot
engagement, a deal, a Phase 2 letter or contact, or an ALLEX outreach field. A batch tag alone
(BA8 to BA12, testbatch, "Uploaded (BA9)") is not proof: state "check", shown, never silent.

States, strongest first:
  approached  direct proof on this firm (domain, company name or register number match)
  related     a linked firm is approached: same address or same owning company
              (Roman 14.12: a sister firm of the same owner counts as approached)
  check       a person must look: tag without proof, same owner person, same name under another
              top-level domain, a one-word name or owner match without a second key
  ""          no record found in the sources of the master (listed in its build report)

An approached or related firm is never moved to Enrich, Call or Mail unless Roman marked it for
recontact (approach_manual.csv kind "recontact", e.g. the 14.12 call-again rule).
"""

from __future__ import annotations

import csv
import json
import logging
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date as _date
from pathlib import Path
from typing import Iterable, Optional

logger = logging.getLogger(__name__)

STATE_ORDER = ("approached", "related", "check", "")
BLOCKING_STATES = frozenset({"approached", "related"})
PHASE2_START = "2026-10-28"  # Strada Phase II (Letter sent on or after = Phase 2)

# Batch tags that are membership, never proof (Roman 11.12.2026). BA1-BA7 letters are proven by
# the Sent sheets, so their tag adds nothing either.
TAG_ONLY_BATCHES = frozenset(
    {f"BA{i}" for i in range(1, 13)} | {"testbatch", "BA11_src"}
)
# Batches with a letter or mail list. The tag says the firm was on the list, never that something went out
LISTED_BATCHES = tuple(f"BA{i}" for i in range(1, 11)) + ("testbatch",)
# ALLEX outreach statuses that record a contact (db.OUTREACH_STATUSES)
CONTACT_STATUSES = frozenset(
    {
        "sent",
        "contact",
        "declined",
        "financials",
        "followup1",
        "followup2",
        "hold",
        "meeting",
        "offer",
        "deal",
        "meetingset",
        "nda",
        "loi",
        # Phase 2 first contact (contact_log results): an attempt counts, nobody contacts twice
        "noanswer",
        "callback",
        "mailsent",
        "bounced",
    }
)
# vMaster / CRM stages that only exist after a contact (Hold = parked: not proof on its own)
CONTACT_STAGES = frozenset(
    {
        "letter sent",
        "follow-up sent",
        "follow-up 2 sent",
        "follow-up call done",
        "contact made",
        "initial meeting done",
        "financials received",
        "loi",
        "lost",
        "indicative offer sent",
        "nda signed",
        "dd",
        "signed",
        "converted to deal",
    }
)

# Mail domains that are mailbox providers, advisers or our own, never a target firm
# (from tools/funnel/funnel_engine.py SKIP_MAIL, 08.12.2026)
GENERIC_MAIL_DOMAINS = frozenset(
    {
        "gmx.de",
        "gmx.net",
        "web.de",
        "t-online.de",
        "icloud.com",
        "me.com",
        "online.de",
        "gmail.com",
        "googlemail.com",
        "outlook.com",
        "outlook.de",
        "hotmail.com",
        "hotmail.de",
        "yahoo.com",
        "yahoo.de",
        "freenet.de",
        "arcor.de",
        "aol.com",
        "posteo.de",
        "mail.de",
        "aquin.com",
        "everto-consulting.de",
        "quantum-partners.de",
        "repuro.de",
        "kamukapital.de",
        "kamu-kapital.de",
        "strada-partners.com",
    }
)
# Mail domain -> website domain of the same firm (funnel_engine ALIAS, 08.12.2026)
MAIL_ALIAS = {
    "sebagmbh.com": "sebagmbh.de",
    "medida.de": "medida-shop.de",
    "saarmed.de": "saar-med.de",
    "juntermanns.com": "juntermanns-medizintechnik.de",
    "schupp-gmbh.de": "schupp.shop",
    "vitamed-quinger.com": "vitamed4u.de",
    "pinoshop.com": "pinoshop.de",
    "pino-gmbh.de": "pinoshop.de",
    "hansagt.com": "hansagt.de",
}

# Second-level suffixes and hosting platforms: the firm is the label in front of them
_TWO_LEVEL_SUFFIXES = frozenset(
    {
        "co.uk",
        "org.uk",
        "com.au",
        "co.at",
        "or.at",
        "com.tr",
        "co.nz",
        "com.br",
        "co.za",
        "com.pl",
        "de.com",
        "us.com",
        "eu.com",
        "jimdofree.com",
        "jimdo.com",
        "jimdosite.com",
        "wixsite.com",
        "business.site",
        "myshopify.com",
        "webnode.com",
        "webnode.page",
    }
)

# Words that carry no identity in a firm name: a name made only of these never matches alone
_GENERIC_NAME_TOKENS = frozenset(
    """
    medizintechnik medizin technik medical medizinische medizinischer medizinprodukte medtech
    med service services praxisbedarf praxis bedarf handel handelsgesellschaft vertrieb vertriebs
    und and the der die das fuer fur for gesundheit health care healthcare klinik kliniken
    labor labortechnik dental systems system solutions solution products produkte germany
    deutschland international innovation innovations equipment instruments instrumente
    sanitaetshaus orthopaedie technologies technology tech trading partner partners group
    hygiene diagnostik diagnostics fachhandel versand shop online center centre zentrum
    holding beteiligungs beteiligung beteiligungen verwaltungs verwaltung gesellschaft
    """.split()
)
# Legal forms only. Holding, Beteiligungs and Verwaltungs stay in the key (review 15.12: "Müller
# Holding GmbH" and "Müller GmbH" are two firms) but count as generic words.
_LEGAL_FORMS = re.compile(
    r"\b(gmbh\s*&\s*co\.?\s*kgaa|gmbh\s*&\s*co\.?\s*kg|gmbh\s*&\s*co|ag\s*&\s*co\.?\s*kg|"
    r"ug\s*\(haftungsbeschr[a-z]*\)|e\.\s*k\.?|e\.\s*kfm\.?|e\.\s*kfr\.?|e\.\s*v\.?|"
    r"gmbh|mbh|ag|se|kg|kgaa|gbr|ohg|ug|inc|ltd|llc|plc|corp|b\.?\s*v\.?|s\.?\s*a\.?\s*s\.?|"
    r"s\.?\s*a\.?|a/s|co)\b\.?",
    re.IGNORECASE,
)
_TITLES = re.compile(
    r"\b(dr|prof|dipl|ing|med|rer|nat|kfm|mba|msc|bsc|herr|frau|mr|mrs|ms)\b\.?", re.I
)


# ---------------------------------------------------------------------------
# Normalizers
# ---------------------------------------------------------------------------


def fold(s: str) -> str:
    """Lowercase, umlauts written out, other accents dropped."""
    s = str(s or "").lower()
    s = s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def reg_domain(raw: Optional[str]) -> str:
    """Registrable domain: no scheme, path, port, www/shop/home subdomain. '' if none."""
    if not raw:
        return ""
    s = str(raw).strip().lower()
    if "@" in s:
        s = s.split("@", 1)[1]
    s = re.sub(r"^[a-z]+://", "", s)
    s = s.split("/")[0].split("?")[0].split(":")[0].strip(". ")
    if not s or "." not in s or " " in s:
        return ""
    labels = s.split(".")
    n = 3 if ".".join(labels[-2:]) in _TWO_LEVEL_SUFFIXES else 2
    return ".".join(labels[-n:])


def domain_label(dom: str) -> str:
    """The registrable domain without its suffix ('sebagmbh' of sebagmbh.de)."""
    d = reg_domain(dom)
    labels = d.split(".")
    if len(labels) >= 3 and ".".join(labels[-2:]) in _TWO_LEVEL_SUFFIXES:
        return labels[0]
    return d.rsplit(".", 1)[0] if "." in d else d


def name_key(name: Optional[str]) -> str:
    """Firm name without legal form, punctuation, case or umlaut differences."""
    s = fold(name or "")
    s = s.replace("+", " und ").replace("&", " und ")
    s = _LEGAL_FORMS.sub(" ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\b(und)\s*$", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def ident_tokens(key: str) -> list:
    """The words of a name key that identify a firm (3+ characters, not generic)."""
    return [
        t for t in (key or "").split() if len(t) >= 3 and t not in _GENERIC_NAME_TOKENS
    ]


def name_is_distinctive(key: str) -> bool:
    """A name key that can identify a firm: one non-generic word of 4+ characters."""
    if len(key) < 5:
        return False
    return any(len(t) >= 4 for t in ident_tokens(key))


def person_key(name: Optional[str]) -> str:
    """'first last' of a natural person; '' unless two name tokens are present."""
    s = fold(name or "")
    s = _TITLES.sub(" ", s)
    s = re.sub(r"[^a-z\- ]+", " ", s)
    toks = [t for t in s.split() if len(t) > 1]
    if len(toks) < 2:
        return ""
    return f"{toks[0]} {toks[-1]}"


def plz_region(plz: Optional[str]) -> str:
    """2-digit postcode region of the first 5-digit postcode in the text, or ''."""
    m = re.search(r"\b(\d{5})\b", str(plz or ""))
    return m.group(1)[:2] if m else ""


def hrb_key(raw: Optional[str], plz: Optional[str] = "") -> str:
    """'HRB12345|101' (register number and 3-digit postcode area) or ''. The court is rarely
    stored, so the postcode area stands in for it; two courts can still share an area, so a
    register match is one key among several, never the only check."""
    if not raw:
        return ""
    s = str(raw).upper().replace(" ", "")
    m = re.search(r"(HR[AB]|GNR|PR|VR)?(\d{3,7})", s)
    if not m:
        return ""
    kind = m.group(1) or "HRB"
    p = re.search(r"\b(\d{5})\b", str(plz or ""))
    if not p:
        return ""
    return f"{kind}{int(m.group(2))}|{p.group(1)[:3]}"


def addr_key(street: Optional[str], plz: Optional[str]) -> str:
    """'57080|marienhuette15' or '' (needs a 5-digit postcode and a street with a number)."""
    p = re.search(r"\b(\d{5})\b", str(plz or ""))
    if not p or not street:
        return ""
    s = fold(street)
    if "#ref" in s:
        return ""
    s = re.sub(r"str(asse|\.|\b)", "str", s)
    s = re.sub(r"[^a-z0-9]+", "", s)
    if not re.search(r"\d", s) or len(s) < 5:
        return ""
    return f"{p.group(1)}|{s}"


def norm_date(v) -> str:
    """ISO date from a datetime, 'dd/mm/yy', 'dd.mm.yyyy' or ISO text; '' if none or impossible."""
    if v is None or v == "":
        return ""
    if hasattr(v, "strftime"):
        return v.strftime("%Y-%m-%d")
    s = str(v).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        y, mo, d = m.groups()
    else:
        m = re.match(r"^(\d{1,2})[./](\d{1,2})[./](\d{2,4})$", s)
        if not m:
            return ""
        d, mo, y = m.groups()
        y = ("20" + y) if len(y) == 2 else y
    try:
        return _date(int(y), int(mo), int(d)).isoformat()
    except ValueError:  # 30.02.2026 is no date
        return ""


# ---------------------------------------------------------------------------
# Evidence and firms
# ---------------------------------------------------------------------------


# evidence kinds that are no proof of a contact: a batch tag, a listing on a broker list
NON_PROOF_KINDS = frozenset({"tag", "listed"})


@dataclass(frozen=True)
class Evidence:
    date: str  # ISO date, 'YYYY-MM' or ''
    kind: str  # letter, mail, crm, reply, call, meeting, status, stage, deal, contact, link, broker, tag, listed
    detail: str
    source: str
    proof: bool = True

    def text(self) -> str:
        d = (self.date + " ") if self.date else ""
        return f"{d}{self.kind}: {self.detail} [{self.source}]"

    def safe(self) -> str:
        """No detail: a Phase 2 login sees that a contact happened and when, never stages, deal
        names, LOI, NDA or comments (sharing rule 08.12, review 15.12)."""
        d = (self.date + " ") if self.date else ""
        if self.kind in ("letter", "mail"):
            return f"{d}{self.kind}"
        if self.kind == "tag":
            return "batch tag, no proof"
        if self.kind == "listed":
            return "on a broker list, no contact logged"
        return f"{d}contact recorded"

    @property
    def phase(self) -> str:
        if not self.date:
            return "1"
        return "2" if self.date >= PHASE2_START else "1"


_EV_RE = re.compile(r"^(?:(\d{4}-\d{2}(?:-\d{2})?) )?([a-z]+): (.*) \[([^\]]*)\]$")


def parse_evidence(text: str) -> Optional[Evidence]:
    m = _EV_RE.match(text.strip())
    if not m:
        return None
    date, kind, detail, source = m.groups()
    return Evidence(date or "", kind, detail, source, kind not in NON_PROOF_KINDS)


@dataclass
class Firm:
    """One firm of the approach master (all its domains, names and proof)."""

    domain: str = ""
    domains: set = field(default_factory=set)
    name: str = ""
    names: set = field(default_factory=set)
    hrbs: set = field(default_factory=set)
    addrs: set = field(default_factory=set)
    regions: set = field(default_factory=set)
    persons: set = field(default_factory=set)
    entities: set = field(default_factory=set)
    evidence: list = field(default_factory=list)
    recontact: str = ""

    @property
    def proven(self) -> list:
        return [e for e in self.evidence if e.proof]

    @property
    def state(self) -> str:
        return "approached" if self.proven else ("check" if self.evidence else "")

    def label(self) -> str:
        return self.name or self.domain or "?"

    def all_regions(self) -> set:
        return (
            set(self.regions)
            | {a.split("|")[0][:2] for a in self.addrs}
            | {h.split("|")[1][:2] for h in self.hrbs if "|" in h}
        )


MASTER_COLUMNS = (
    "domain",
    "other_domains",
    "name",
    "state",
    "phase",
    "first_contact",
    "last_contact",
    "last_outcome",
    "recontact",
    "evidence",
    "sources",
    "names",
    "register",
    "address",
    "regions",
    "owner_persons",
    "owner_companies",
)


def firm_to_row(f: Firm) -> dict:
    proven = sorted(f.proven, key=lambda e: e.date or "0")
    dated = [e.date for e in proven if e.date]
    statuses = [
        e
        for e in sorted(f.evidence, key=lambda e: e.date or "0")
        if e.kind in ("status", "stage", "deal")
    ]
    return {
        "domain": f.domain,
        "other_domains": "; ".join(sorted(f.domains - {f.domain})),
        "name": f.name,
        "state": "approached" if proven else "tag only",
        "phase": ("2" if any(e.phase == "2" for e in proven) else "1")
        if proven
        else "",
        "first_contact": dated[0] if dated else "",
        "last_contact": dated[-1] if dated else "",
        "last_outcome": statuses[-1].detail if statuses else "",
        "recontact": f.recontact,
        "evidence": " | ".join(
            e.text() for e in sorted(f.evidence, key=lambda e: (e.date or "0", e.kind))
        ),
        "sources": "; ".join(sorted({e.source.split(":")[0] for e in f.evidence})),
        "names": "; ".join(sorted(f.names)),
        "register": "; ".join(sorted(f.hrbs)),
        "address": "; ".join(sorted(f.addrs)),
        "regions": "; ".join(sorted(f.regions)),
        "owner_persons": "; ".join(sorted(f.persons)),
        "owner_companies": "; ".join(sorted(f.entities)),
    }


def _split(v: str) -> set:
    return {x.strip() for x in (v or "").split(";") if x.strip()}


def row_to_firm(row: dict) -> Firm:
    ev = [
        e
        for e in (
            parse_evidence(t)
            for t in (row.get("evidence") or "").split(" | ")
            if t.strip()
        )
        if e
    ]
    return Firm(
        domain=row.get("domain") or "",
        domains=_split(row.get("other_domains"))
        | ({row["domain"]} if row.get("domain") else set()),
        name=row.get("name") or "",
        names=_split(row.get("names")),
        hrbs=_split(row.get("register")),
        addrs=_split(row.get("address")),
        regions=_split(row.get("regions")),
        persons=_split(row.get("owner_persons")),
        entities=_split(row.get("owner_companies")),
        evidence=ev,
        recontact=row.get("recontact") or "",
    )


# ---------------------------------------------------------------------------
# Registry (the loaded master) and matching
# ---------------------------------------------------------------------------

_STRENGTHS = ("direct", "related", "check")


@dataclass
class Match:
    firm: Firm
    how: str  # domain, name, register, address, owner company, owner person, other tld
    strength: str  # direct, related, check


class Registry:
    def __init__(self, firms: Iterable[Firm], meta: Optional[dict] = None):
        self.firms = list(firms)
        self.meta = meta or {}
        self.by_domain: dict = {}
        self.by_label: dict = {}
        self.by_name: dict = {}
        self.by_hrb: dict = {}
        self.by_addr: dict = {}
        self.by_person: dict = {}
        self.by_owner: dict = {}  # owning company of a master firm -> the firms it owns
        for f in self.firms:
            for d in f.domains:
                self.by_domain.setdefault(d, []).append(f)
                lab = domain_label(d)
                if len(lab) >= 5:
                    self.by_label.setdefault(lab, []).append(f)
            for n in f.names:
                if name_is_distinctive(n):
                    self.by_name.setdefault(n, []).append(f)
            for h in f.hrbs:
                self.by_hrb.setdefault(h, []).append(f)
            for a in f.addrs:
                self.by_addr.setdefault(a, []).append(f)
            for p in f.persons:
                self.by_person.setdefault(p, []).append(f)
            for e in f.entities:
                if name_is_distinctive(e):
                    self.by_owner.setdefault(e, []).append(f)

    def __len__(self) -> int:
        return len(self.firms)

    def matches(self, rec: dict) -> list:
        """Every master firm this ALLEX record (or query dict) matches, strongest link first."""
        keys = record_keys(rec)
        regions = keys["regions"]
        labels = {domain_label(d) for d in keys["domains"]}
        out: dict = {}

        def add(firms, how, strength):
            for f in firms or ():
                k = id(f)
                if k not in out or _STRENGTHS.index(out[k].strength) > _STRENGTHS.index(
                    strength
                ):
                    out[k] = Match(f, how, strength)

        def confirmed(f: Firm, key: str) -> bool:
            """A one-word name needs a second key: the same postcode region, or the word in both
            firms' domains (zimeda.de / zimeda.eu)."""
            if len(ident_tokens(key)) >= 2:
                return True
            if regions & f.all_regions():
                return True
            word = (ident_tokens(key) or [""])[0]
            return (
                bool(word)
                and any(word in lab for lab in labels)
                and any(word in domain_label(d) for d in f.domains)
            )

        for d in keys["domains"]:
            add(self.by_domain.get(d), "domain", "direct")
        for n in keys["names"]:
            if name_is_distinctive(n):
                for f in self.by_name.get(n) or ():
                    add([f], "name", "direct" if confirmed(f, n) else "check")
        for h in keys["hrbs"]:
            add(self.by_hrb.get(h), "register", "direct")
        for a in keys["addrs"]:
            add(self.by_addr.get(a), "address", "related")
        for e in keys["entities"]:
            if name_is_distinctive(e):
                # the owning company itself was approached
                for f in self.by_name.get(e) or ():
                    add([f], "owner company", "related" if confirmed(f, e) else "check")
                # a sister firm under the same owning company was approached (review 15.12)
                for f in self.by_owner.get(e) or ():
                    add(
                        [f],
                        "same owning company",
                        "related" if confirmed(f, e) else "check",
                    )
        for n in keys["names"]:
            if name_is_distinctive(n):
                # this firm owns an approached firm
                for f in self.by_owner.get(n) or ():
                    add([f], "owns the firm", "related" if confirmed(f, n) else "check")
        for p in keys["persons"]:
            add(self.by_person.get(p), "owner person", "check")
        own = set(keys["domains"])
        for lab in labels:
            if len(lab) >= 5:
                add(
                    [f for f in self.by_label.get(lab, []) if not (f.domains & own)],
                    "other tld",
                    "check",
                )
        return sorted(out.values(), key=lambda m: _STRENGTHS.index(m.strength))


def _json_names(v) -> list:
    if not v:
        return []
    try:
        data = json.loads(v) if isinstance(v, str) else v
    except Exception:
        return [(str(v), "")]
    out = []
    for x in data if isinstance(data, list) else [data]:
        if isinstance(x, dict) and x.get("name"):
            out.append((x["name"], x.get("type") or ""))
        elif isinstance(x, str):
            out.append((x, ""))
    return out


def _is_company_name(n: str) -> bool:
    return bool(
        re.search(
            r"\b(gmbh|mbh|ag|kg|se|ug|holding|ltd|inc|b\.?v\.?|s\.?a\.?|stiftung|e\.?v\.?|erbengemeinschaft)\b",
            n or "",
            re.I,
        )
    )


def record_keys(rec: dict) -> dict:
    """Match keys of an ALLEX record or a query {domain, name, hrb, street, plz, owners}."""
    domains = {reg_domain(rec.get("domain"))} | {
        reg_domain(x) for x in (rec.get("domains") or [])
    }
    names = {
        name_key(rec.get(k))
        for k in ("full_name", "impressum_name", "name", "company_name")
        if rec.get(k)
    }
    plz = rec.get("plz") or rec.get("plz_ort") or ""
    street = rec.get("street") or ""
    hrbs = {hrb_key(rec.get("hrb_number") or rec.get("hrb"), plz)}
    addrs = {addr_key(street, plz)}
    regions = {plz_region(plz)}
    if rec.get("openregister_address"):
        oa = str(rec["openregister_address"])
        m = re.search(r"^(.*?),?\s*(\d{5})\b", oa)
        if m:
            addrs.add(addr_key(m.group(1), m.group(2)))
        regions.add(plz_region(oa))
        if not plz:
            hrbs.add(hrb_key(rec.get("hrb_number") or rec.get("hrb"), oa))
    persons: set = set()
    entities: set = set()
    owners = list(_json_names(rec.get("all_gesellschafter"))) + list(
        _json_names(rec.get("parent_owners"))
    )
    for n in (rec.get("gesellschafter_name"), rec.get("owner_name")) + tuple(
        rec.get("owners") or ()
    ):
        if n:
            owners.append((n, ""))
    for n, typ in owners:
        if typ == "legal_person" or _is_company_name(n):
            k = name_key(n)
            if k and k not in names:
                entities.add(k)
        else:
            p = person_key(n)
            if p:
                persons.add(p)
    return {
        "domains": {d for d in domains if d},
        "names": {n for n in names if n},
        "hrbs": {h for h in hrbs if h},
        "addrs": {a for a in addrs if a},
        "regions": {r for r in regions if r},
        "persons": persons,
        "entities": entities,
    }


def internal_evidence(rec: dict, contact_rows: Iterable[dict] = ()) -> list:
    """Proof the ALLEX record itself carries (live fields, Phase 1 and Phase 2)."""
    ev: list = []
    src = "ALLEX"
    if rec.get("outreach_sent_at"):
        ev.append(
            Evidence(
                norm_date(rec["outreach_sent_at"]), "letter", "outreach sent date", src
            )
        )
    st = (rec.get("outreach_status") or "").strip().lower()
    if st in CONTACT_STATUSES:
        ev.append(Evidence("", "status", f"outreach status {st}", src))
    for k in ("followup1_at", "followup2_at"):
        if rec.get(k):
            ev.append(Evidence(norm_date(rec[k]), "mail", k.replace("_at", ""), src))
    if rec.get("already_approached") in (1, True, "1"):
        ev.append(Evidence("", "status", "already approached flag", src))
    if (rec.get("pipeline_stage") or "") == "approached":
        ev.append(Evidence("", "status", "pipeline stage approached", src))
    if (rec.get("master_approached") or "").strip():
        ev.append(
            Evidence(
                "",
                "stage",
                f"vMaster Approached = {rec['master_approached']}",
                "ALLEX:vMaster mirror",
            )
        )
    ms = (rec.get("master_stage") or "").strip()
    if ms.lower() in CONTACT_STAGES:
        ev.append(Evidence("", "stage", f"vMaster stage {ms}", "ALLEX:vMaster mirror"))
    elif (
        ms.lower() == "hold"
    ):  # parked by us or the owner: the stage alone proves no contact
        ev.append(
            Evidence(
                "",
                "tag",
                "vMaster stage Hold (parked)",
                "ALLEX:vMaster mirror",
                proof=False,
            )
        )
    try:
        sn = int(rec.get("master_stage_no") or 0)
    except (TypeError, ValueError):
        sn = 0
    if sn >= 4 and ms.lower() not in CONTACT_STAGES and ms.lower() != "hold":
        ev.append(
            Evidence("", "stage", f"vMaster stage no. {sn}", "ALLEX:vMaster mirror")
        )
    for c in contact_rows:
        what = f"{c.get('channel') or 'contact'} {c.get('result') or ''}".strip()
        ev.append(
            Evidence(norm_date(c.get("at")), "contact", what, "ALLEX:contact log")
        )
    tag = (rec.get("briefaktion") or "").strip()
    if tag in TAG_ONLY_BATCHES:
        ev.append(Evidence("", "tag", f"batch tag {tag}", src, proof=False))
    return ev


@dataclass
class Assessment:
    state: str
    proof: list  # evidence texts on this firm (direct), latest first
    links: list  # "related to <firm>, <how>: <evidence>" / "check ..." / tag lines
    recontact: str
    sources: list
    phase: str = "1"  # "2" when a proof is dated on or after the Phase 2 start
    safe_items: list = field(default_factory=list)  # the same items without any detail
    contacts: list = field(default_factory=list)  # one dict per contact, newest first (contacts())

    def short(self, safe: bool = False, n: int = 3) -> str:
        """One line for the screen: latest proof first. safe=True: no stage, deal, LOI, NDA or
        comment wording, only that a contact happened and when (a Phase 2 login, sharing rule)."""
        items = list(self.safe_items) if safe else list(self.proof) + list(self.links)
        seen: set = set()
        items = [t for t in items if not (t in seen or seen.add(t))]
        head = items[:n]
        more = f" (+{len(items) - n})" if len(items) > n else ""
        return "; ".join(head) + more


_CHANNEL = {"letter": "letter", "mail": "mail", "crm": "mail", "reply": "reply", "call": "call", "meeting": "call"}
_CHANNEL_RANK = {"call": 3, "reply": 2}  # on one day: the call, the answer, then what we sent
_NOT_A_CONTACT = ("deal", "status", "stage", "reply")  # listed, but not one more time that we approached them
_MAIL_RESULTS = ("Mail sent", "Replied", "Bounced", "Follow-up 1 sent", "Follow-up 2 sent")
_CALL_RESULTS = ("Reached", "No answer", "Call back", "Not interested", "Meeting arranged", "Meeting agreed", "Meeting held")
_SAME_MAIL_DAYS = 3
_SAME_LETTER_DAYS = 14  # two sources date the same letter differently (tracker 12.05., ALLEX 20.05.2026)


def _dmy(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}"


def _days_apart(a: str, b: str) -> int:
    """Days between two ISO dates; a month without a day is near nothing."""
    try:
        return abs((_date.fromisoformat(a) - _date.fromisoformat(b)).days) if len(a) == len(b) == 10 else 9999
    except ValueError:  # an impossible date in a source never stops the page
        return 9999


def _log_channel(row: dict) -> str:
    """What a row of the ALLEX call log was: 'mail', 'call', 'letter' or '' (a plain note, a deal step)."""
    ch, result = row.get("channel") or "", row.get("result") or ""
    if ch == "Mail" or result in _MAIL_RESULTS:
        return "mail"
    if ch in ("Call", "Meeting") or (not ch and result in _CALL_RESULTS):
        return "call"
    return "letter" if ch == "Letter" else ""


def _last_mail(group: list) -> str:
    """The last day of a mail thread ("..., 2025-08-19 to 2025-10-14"), else its latest date."""
    ends = [m.group(1) for m in (re.search(r" to (\d{4}-\d{2}-\d{2})\)?$", e.detail) for e in group) if m]
    return max(ends + [e.date for e in group])


def _source_label(e: Evidence, via: str = "") -> str:
    s = re.sub(r" live( copy)?$", "", e.source.split(":")[0])
    m = re.match(r" \(as (.+), .+ match\)$", via)
    return f"{s} as {m.group(1)}" if m else s


def _contact_words(channel: str, group: list, other_days: Iterable[str] = ()) -> tuple:
    """(what, note) of one contact from every record that proves it. other_days have their own row."""
    details = [e.detail for e in group]
    if channel == "letter":
        return "Letter sent", ""
    if channel in ("call", "reply"):
        # the words after the colon come from approach_manual.csv, "(who, when)" at the end stays out
        note = next((re.sub(r"\s*\([^()]*\)$", "", e.detail) for e in group if e.source == "manual"), "")
        if channel == "reply":
            return "Reply by mail", note
        return ("Call" if any(e.kind == "call" for e in group) else "Call or meeting"), note
    if channel == "either":
        return "Letter or mail sent", ""
    if channel == "broker":
        return ("Broker enquiry" if any(": enquired" in d for d in details) else "On a broker list, no contact logged"), ""
    if channel != "mail":
        nda = next((m.group(0) for m in (re.match(r"NDA [a-z]+", d) for d in details) if m), "")
        return nda or ("Deal folder opened" if channel == "deal" else "Contact recorded"), ""
    sent = [e for e in group if e.kind != "crm"]
    nums = [re.match(r"followup(\d)$", d) for d in details]
    if any(nums):
        what = f"Follow-up {next(m for m in nums if m).group(1)} sent"
    elif not sent:
        what = "Mail"  # HubSpot does not say who wrote it
    elif any(re.search("follow-?up", d, re.I) for d in details) and not any("first contact" in d for d in details):
        what = "Follow-up mail sent"
    else:
        what = "Mail sent"
    back = max((int(m.group(1)) for m in (re.search(r"(\d+) received", d) for d in details) if m), default=0)
    if back:
        what += f", {back} mail{'s' if back > 1 else ''} back"
    last = _last_mail(group)
    if last > max(e.date for e in group) and last not in other_days:
        what += f", last mail {_dmy(last)}"
    return what, ""


def contacts(rec: dict, proof: list, contact_rows: Iterable[dict] = (), via: Optional[dict] = None) -> list:
    """The contacts with this firm outside its ALLEX call log, newest first: one row per letter, mail,
    answer, call or meeting, however many sources prove it (Roman 30.12.2026: MedCare Visions was mailed
    on 24.09.2026, the record said "2025 Phase 1, Batch 9" and the badge "Approached 4 times").

    Row: date (ISO, 'YYYY-MM' or ''), what, note, src (list), n (1 = counts as a contact). A logged contact
    is left out, the log shows it. Without any dated proof one row says so: a proof without a date, or only
    a batch tag, which is no record of a send (Roman 11.12.2026)."""
    via = via or {}
    logs = list(contact_rows)
    logged: dict = {"mail": set(), "call": set(), "letter": set(), "": set()}  # channel -> days in the ALLEX call log
    for c in logs:
        logged[_log_channel(c)].add(norm_date(c.get("at")))
    logged["broker"] = logged["mail"] | logged["call"]  # an enquiry to a broker is the mail or call logged that day
    groups: dict = {}  # (date, channel) -> evidence
    undated: list = []
    for e in proof:
        if not e.date:
            # the status a logged result set is that result, an undated enquiry is the one logged: no second contact
            if not (logged["broker"] if e.kind == "broker" else logs and e.detail.startswith("outreach status")):
                undated.append(e)
            continue
        ch = _CHANNEL.get(e.kind, e.kind)
        if ch == "letter" and "letter or mail" in e.detail:
            ch = "either"  # the vMaster has one column for both
        if ch == "contact" and e.source.startswith("ALLEX"):
            continue  # the live log is the truth: a result taken back stays away
        if e.date in logged.get(ch, ()):
            continue
        if e.kind == "crm" and any(_days_apart(e.date, d) <= _SAME_MAIL_DAYS for d in logged["mail"]):
            continue
        groups.setdefault((e.date, ch), []).append(e)
    for (day, ch), evs in sorted(groups.items()):  # "September 2026" is the mail of 10.09.2026 when there is one
        if len(day) == 7:
            full = [k for k in sorted(groups) if k[1] == ch and len(k[0]) == 10 and k[0].startswith(day)]
            if full:
                groups[full[0]].extend(groups.pop((day, ch)))
    letters = sorted(k for k in groups if k[1] == "letter" and len(k[0]) == 10)
    for a, b in zip(letters, letters[1:]):
        near = _days_apart(a[0], b[0]) <= _SAME_LETTER_DAYS
        if a in groups and near and not {_source_label(e) for e in groups[a]} & {_source_label(e) for e in groups[b]}:
            keep, drop = (a, b) if any(e.source.startswith("ALLEX") for e in groups[a]) else (b, a)
            groups[keep].extend(groups.pop(drop))
    for day in [k[0] for k in groups if k[1] == "either"]:  # the mail of that day, else the letter around it
        if (day[:7], "mail") in groups:  # "September 2026" and the day in one other source
            groups[(day, "mail")] = groups.pop((day[:7], "mail"))
        near = [k for k in groups if k[1] == "mail" and _days_apart(k[0], day) <= _SAME_MAIL_DAYS]
        near = near or [k for k in groups if k[1] == "letter" and _days_apart(k[0], day) <= _SAME_LETTER_DAYS]
        if near:
            groups[min(near, key=lambda k: _days_apart(k[0], day))].extend(groups.pop((day, "either")))
    for k in [k for k, evs in groups.items() if k[1] == "mail" and all(e.kind == "crm" for e in evs)]:
        near = [  # HubSpot logs a mail of the thread in our mailbox, or that mail a day or two later
            m
            for m in groups
            if m[1] == "mail" and any(e.kind != "crm" for e in groups[m])
            and (m[0] <= k[0] <= _last_mail(groups[m]) or min(_days_apart(m[0], k[0]), _days_apart(_last_mail(groups[m]), k[0])) <= _SAME_MAIL_DAYS)
        ]
        if near:
            groups[min(near, key=lambda m: _days_apart(m[0], k[0]))].extend(groups.pop(k))
    tag = rec.get("briefaktion") or ""
    sent_at = norm_date(rec.get("outreach_sent_at"))
    rows = []
    for (day, ch), evs in groups.items():
        what, note = _contact_words(ch, evs, {k[0] for k in groups if k[1] == "mail"})
        if ch == "letter" and day == sent_at and tag in LISTED_BATCHES:
            word = "Mail" if tag in ("BA9", "BA10") else "Letter"  # those two batches went out by mail
            what = "Test letter sent" if tag == "testbatch" else f"{word} sent, batch {tag[2:]}"
        rows.append(
            {
                "date": day,
                "what": what,
                "note": note,
                "src": list(dict.fromkeys(_source_label(e, via.get(e, "")) for e in evs)),
                "n": 0 if ch in _NOT_A_CONTACT or what.startswith("On a broker list") else 1,
                "_rank": _CHANNEL_RANK.get(ch, 1),
            }
        )
    rows.sort(key=lambda x: (x["date"], x.pop("_rank")), reverse=True)
    if not rows and undated:
        kinds = {e.kind for e in undated}
        first = "Letter sent" if "letter" in kinds else _contact_words("broker", undated)[0] if "broker" in kinds else "Marked as approached"
        rows.append(
            {
                "date": "",
                "what": first + ("" if "no contact" in first else ", no date on record"),
                "note": "",
                "src": list(dict.fromkeys(_source_label(e, via.get(e, "")) for e in undated)),
                "n": 0,
            }
        )
    elif not rows and tag in LISTED_BATCHES:
        batch = "the test batch" if tag == "testbatch" else f"batch {tag[2:]}"
        rows.append({"date": "", "what": f"On the list for {batch}, no record of a send", "note": "", "src": [], "n": 0})
    return rows


def safe_contacts(rows: list) -> list:
    """The rows for a Phase 2 login: that and when, no source, note, answer, broker or deal (sharing rule 08.12)."""

    def words(what: str) -> str:
        if what.startswith("On a broker list"):
            return "Marked as approached, no date on record"
        what = re.sub(r", (\d+ mails? back|last mail [\d.]+)", "", what)  # the last mail can be their answer
        return what.replace("Broker enquiry", "Contact recorded")

    return [{**c, "what": words(c["what"]), "note": "", "src": []} for c in rows if c["n"] or not c["date"]]


def deal_contacts(rows: list) -> list:
    """safe_contacts of a deal firm: a letter or a mail by name, anything else (a call, a meeting) as Contacted."""
    named = re.compile(r"(Letter|Test letter|Mail|Follow-up|On the list|Marked as)")
    return [c if named.match(c["what"]) else {**c, "what": "Contacted"} for c in safe_contacts(rows)]


def assess(
    rec: dict, reg: Optional[Registry], contact_rows: Iterable[dict] = ()
) -> Assessment:
    """The approach state of one ALLEX record: master matches plus its own live fields."""
    contact_rows = list(contact_rows)
    own = internal_evidence(rec, contact_rows)
    proof = [e for e in own if e.proof]
    tags = [e for e in own if not e.proof]
    links: list = []
    safe_links: list = []
    state = "approached" if proof else ""
    recontact = ""
    via: dict = {}  # evidence -> "as <firm>, <how> match" when the master firm is not this domain
    for m in reg.matches(rec) if reg else []:
        f = m.firm
        if f.recontact and m.strength == "direct":
            recontact = recontact or f.recontact
        fp = sorted(f.proven, key=lambda e: e.date or "0", reverse=True)
        if m.strength == "direct":
            if fp:
                for e in fp:
                    if e not in proof:
                        proof.append(e)
                        if m.how != "domain":
                            via[e] = f" (as {f.domain or f.name}, {m.how} match)"
                state = "approached"
            else:
                tags.extend(e for e in f.evidence if e not in tags)
        elif fp:
            # the outcome says most about a linked firm (meeting, declined, deal), else the latest
            outcome = [e for e in fp if e.kind in ("deal", "status", "stage")]
            best = (outcome or fp)[0]
            # an outcome without a date comes with the last dated contact ("callback", mailed 18.12.2026)
            shown = [best] if best.date or not fp[0].date else [fp[0], best]
            where = f.label() + (
                f" ({f.domain})" if f.domain and f.domain != f.label() else ""
            )
            if m.strength == "related":
                links.extend(f"related to {where}, {m.how}: {e.text()}" for e in shown)
                safe_links.append(f"linked firm contacted ({m.how})")
                if state != "approached":
                    state = "related"
            else:
                links.extend(f"check {where}, {m.how}: {e.text()}" for e in shown)
                safe_links.append(f"check: similar firm contacted ({m.how})")
                if not state:
                    state = "check"
    if not state and tags:
        state = "check"
    ordered = sorted(proof, key=lambda e: e.date or "0", reverse=True)
    seen: set = set()
    proof_txt = [
        t
        for t in (e.text() + via.get(e, "") for e in ordered)
        if not (t in seen or seen.add(t))
    ]
    safe_items = [e.safe() for e in ordered] + safe_links
    if state == "check" and not links:
        tag_txt = {
            e.detail: e for e in tags
        }  # one line per tag, whichever source carried it
        links = [f"tag: {d} (no proof)" for d in tag_txt]
        safe_items += ["batch tag, no proof"] if tags else []
    srcs = sorted({e.source.split(":")[0] for e in proof})
    phase = "2" if any(e.date and e.date >= PHASE2_START for e in proof) else "1"
    return Assessment(
        state, proof_txt, links, recontact, srcs, phase, safe_items, contacts(rec, proof, contact_rows, via)
    )


def blocks(a: Assessment) -> bool:
    """True when the firm may not move to Enrich, Call or Mail: approached before Phase 2 (or a
    linked firm was) and no recontact mark. A firm someone contacted in Phase 2 is in the funnel's
    CRM already and stays workable there (15.12: Roman's broker inquiries)."""
    if a.recontact or a.state not in BLOCKING_STATES:
        return False
    return not (a.state == "approached" and a.phase == "2")


# ---------------------------------------------------------------------------
# Loading the master
# ---------------------------------------------------------------------------

MASTER_NAME = "approach_master.csv"
_CACHE: dict = {}


def master_path() -> Path:
    """APPROACH_MASTER_PATH, else next to the pipeline database (Fly: /data), else data/."""
    env = os.environ.get("APPROACH_MASTER_PATH")
    if env:
        return Path(env)
    db = os.environ.get("PIPELINE_DB_PATH")
    if db and (Path(db).parent / MASTER_NAME).exists():
        return Path(db).parent / MASTER_NAME
    return Path(__file__).resolve().parents[2] / "data" / MASTER_NAME


def load_master(path: Optional[Path] = None) -> Optional[Registry]:
    """The master as a Registry (cached by file time). None when the file is missing; when it
    cannot be read (half-copied upload, locked, wrong encoding) the last good copy, else None."""
    p = Path(path) if path else master_path()
    try:
        mt = p.stat().st_mtime
    except OSError:
        return None
    hit = _CACHE.get(str(p))
    if hit and hit[0] == mt:
        return hit[1]
    try:
        with open(p, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        if rows and "evidence" not in rows[0]:
            raise ValueError("no evidence column")
        firms = [row_to_firm(r) for r in rows]
    except (OSError, UnicodeDecodeError, csv.Error, ValueError, KeyError) as exc:
        logger.error("approach master unreadable (%s): %s", p, exc)
        return hit[1] if hit else None
    meta: dict = {}
    meta_p = p.with_name(p.stem + ".meta.json")
    if meta_p.exists():
        try:
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    meta.setdefault("rows", len(rows))
    meta["path"] = str(p)
    reg = Registry(firms, meta)
    _CACHE[str(p)] = (mt, reg)
    return reg


# ---------------------------------------------------------------------------
# Broker listings (Roman 15.12.2026, after the Med-Tec miss)
# ---------------------------------------------------------------------------
# A listing on DUB, nexxt-change, Calandi, biz-trade, itukv, Sparrings & Partner ... is anonymous:
# no domain, often no name. Repuro enquired about many of them (Flo 2025 and 2026, Roman 15.12),
# so a listing is matched by its own keys: platform listing number, listing URL, project name
# ("Projekt Med-Tec") and title. A listing whose firm is known also puts its record on that firm
# in the master. approach_broker.csv is written by approach_master_build.py from every broker list
# plus data/approach_broker_manual.csv (broker threads, identified firms).

BROKER_NAME = "approach_broker.csv"
BROKER_COLUMNS = (
    "platform",
    "broker",
    "project",
    "listing_ref",
    "url",
    "title",
    "region",
    "contact",  # enquired (proof: a message, NDA, teaser, call) | listed (on a Repuro broker list)
    "date",
    "by",
    "status",
    "firm_name",
    "domain",
    "source",
)
# words every second listing title carries: a title match needs other shared words
_TITLE_STOP = frozenset(
    """
    medizintechnik medizintechnische medizintechnischer medizinische medizinischer medizinischen
    medizin unternehmen unternehmens gmbh handel handels handelsunternehmen service services
    dienstleister dienstleistung vertrieb sanitaetshaus sanitaetsfachhandel fachhandel fachhandels
    etabliertes etablierter etablierte erfolgreiches erfolgreicher langjaehrig profitables
    profitabler spezialisierter spezialisiertes innovatives mit fuer und der die das von im in
    zur zum des bereich region deutschland nachfolge verkauf projekt sucht systeme system
    gesundheitswesen schwerpunkt standorten standort zwei drei bester lage eigener eigene
    medical care health healthcare technik technology group holding solutions
    """.split()
)


@dataclass
class BrokerListing:
    platform: str = ""
    broker: str = ""
    project: str = ""
    listing_ref: str = ""
    url: str = ""
    title: str = ""
    region: str = ""
    contact: str = ""
    date: str = ""
    by: str = ""
    status: str = ""
    firm_name: str = ""
    domain: str = ""
    source: str = ""

    @property
    def enquired(self) -> bool:
        return self.contact == "enquired"

    @property
    def approached(self) -> bool:
        """Roman 15.12.2026: a listing on a Repuro broker list counts as approached (blocking),
        also when the list logs no contact, like an enquiry or a teaser the broker sent us."""
        return self.contact in ("enquired", "listed")

    def text(self) -> str:
        d = (self.date + " ") if self.date else ""
        return f"{d}broker: {self.detail()} [{self.source}]"

    def detail(self) -> str:
        """One line without | [ ] (the master joins evidence with ' | ' and ends it with [source])."""
        what = " ".join(
            x
            for x in (
                self.platform,
                f"Projekt {self.project}" if self.project else "",
                self.listing_ref,
            )
            if x
        )
        via = (
            f" via {self.broker}"
            if self.broker and self.broker != self.platform
            else ""
        )
        firm = (
            f" = {self.firm_name or self.domain}"
            if (self.firm_name or self.domain)
            else ""
        )
        how = (
            "enquired"
            if self.enquired
            else "on Repuro broker list, contact not logged there"
        )
        who = f" by {self.by}" if self.by else ""
        st = f", {self.status}" if self.status else ""
        line = f"{what}{via}{firm}: {how}{who}{st}; {self.title[:90]}"
        return re.sub(
            r"\s+", " ", line.replace("|", "/").replace("[", "(").replace("]", ")")
        )


def url_key(u: Optional[str]) -> str:
    """host label + listing id of a listing URL: nexxt adId, else the last path segment."""
    s = (u or "").strip().lower()
    if not s or "." not in s:
        return ""
    s = re.sub(r"^[a-z]+://", "", s)
    s = re.sub(r"^www\.", "", s)
    host, _, rest = s.partition("/")
    m = re.search(r"adid=(\d+)", rest)
    if m:
        lid = m.group(1)
    else:
        segs = [x for x in re.split(r"[/?#]", rest) if x]
        if not segs:
            return ""
        lid = re.sub(r"\.html?$", "", segs[-1])
    return f"{domain_label(host)}:{lid}"


def ref_keys(text: Optional[str]) -> set:
    """Listing numbers in a text: UUIDs, ma-/mb-/ad-numbers, 5+ digit ids, 'Chiffre' codes."""
    s = fold(text or "")
    out = set(
        re.findall(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", s)
    )
    out |= {f"{a}{b}" for a, b in re.findall(r"\b(ma|mb|ad|ac|lm|m)[ -]?(\d{2,})\b", s)}
    out |= set(re.findall(r"\b\d{5,}\b", s))
    return out


def project_key(text: Optional[str]) -> str:
    s = fold(text or "")
    s = re.sub(r"^\s*(projekt|project|proj\.?)\s+", "", s)
    return re.sub(r"[^a-z0-9]", "", s)


def title_tokens(text: Optional[str]) -> set:
    return {
        t for t in re.findall(r"[a-z0-9]{4,}", fold(text or "")) if t not in _TITLE_STOP
    }


def broker_path(master: Optional[Path] = None) -> Path:
    return (Path(master) if master else master_path()).with_name(BROKER_NAME)


def load_broker(path: Optional[Path] = None) -> list:
    p = Path(path) if path else broker_path()
    if not p.exists():
        return []
    with open(p, encoding="utf-8-sig", newline="") as fh:
        return [
            BrokerListing(**{k: (r.get(k) or "").strip() for k in BROKER_COLUMNS})
            for r in csv.DictReader(fh)
        ]


def broker_hits(
    query: str, listings: Iterable[BrokerListing], name: str = "", by_title: bool = True
) -> list:
    """Listings a query (URL, listing number, project name, title, domain or firm name) names.
    Returns (listing, how, strength) with strength direct (number, URL, project, firm) or check
    (title words only)."""
    q = (query or "").strip()
    qf = fold(q)
    q_url = url_key(q) if ("/" in q and "." in q) else ""
    q_refs = ref_keys(q)
    q_dom = reg_domain(q) if (" " not in q and "." in q and "/" not in q) else ""
    q_names = {name_key(x) for x in (q, name) if x and name_is_distinctive(name_key(x))}
    q_proj = project_key(q) if re.match(r"^\s*(projekt|project|proj\.?)\s", qf) else ""
    q_title = title_tokens(q)
    out = []
    for b in listings:
        how = ""
        if q_url and b.url and url_key(b.url) == q_url:
            how = "listing URL"
        elif q_refs & (ref_keys(b.listing_ref) | ref_keys(b.url)):
            how = "listing number"
        elif q_proj and b.project and project_key(b.project) == q_proj:
            how = "project name"
        elif q_dom and b.domain and reg_domain(b.domain) == q_dom:
            how = "firm domain"
        elif q_names and b.firm_name and name_key(b.firm_name) in q_names:
            how = "firm name"
        if how:
            out.append((b, how, "direct"))
            continue
        # the same title (or the query is the listing's full title) = the same listing
        bt_full = re.sub(r"[^a-z0-9]", "", fold(b.title))
        q_full = re.sub(r"[^a-z0-9]", "", qf)
        if (
            by_title
            and len(q_full) >= 20
            and bt_full
            and (q_full == bt_full or (len(q_full) >= 30 and q_full in bt_full))
        ):
            out.append((b, "listing title", "direct"))
            continue
        # a domain or a firm name from a list matches a listing by its firm only, never by
        # title words (15.12: "optimIT Medical Care" matched Projekt CARE on two words)
        if q_dom or not by_title:
            continue
        bt = title_tokens(b.title)
        shared = q_title & bt
        if len(shared) >= 2 and len(shared) >= 0.6 * min(len(q_title), len(bt)):
            out.append((b, "title words: " + ", ".join(sorted(shared)[:5]), "check"))
    return out

"""SQLite pipeline database — shared by all pipeline stages M3-M11."""

from __future__ import annotations

import logging
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator, Optional

from src.pipeline import records as repuro_records
from src.pipeline.models import CompanyRecord

log = logging.getLogger(__name__)

# Pipeline stage values (set as records progress through the pipeline)
STAGE_INGESTED = "ingested"
STAGE_FILTERED = "filtered"
STAGE_SCRAPED = "scraped"
STAGE_SCRAPE_FAILED = "scrape_failed"
STAGE_CLASSIFIED = "classified"
STAGE_OWNERSHIP_ENRICHED = "ownership_enriched"
STAGE_OWNERSHIP_REVIEW_NEEDED = "ownership_review_needed"
STAGE_OWNERSHIP_GATED = "ownership_gated"
STAGE_EMAIL_ENRICHED = "email_enriched"


_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS company_records (
    id                       TEXT PRIMARY KEY,
    domain                   TEXT UNIQUE NOT NULL,
    full_name                TEXT NOT NULL,
    profile_id               TEXT NOT NULL,
    source                   TEXT NOT NULL,
    pipeline_stage           TEXT NOT NULL DEFAULT 'ingested',
    hrb_number               TEXT,
    rechtsform               TEXT,
    street                   TEXT,
    plz_ort                  TEXT,
    city                     TEXT,
    region                   TEXT,
    ma_count                 INTEGER,
    revenue_tsd_eur          REAL,
    klass                    TEXT,
    services_score           INTEGER,
    service_flag             INTEGER,
    distributor_flag         INTEGER,
    ssb_flag                 INTEGER,
    leistung_text            TEXT,
    reasoning                TEXT,
    compliment_draft         TEXT,
    compliment_2             TEXT,
    reclassify_reason        TEXT,
    gesellschafter_name      TEXT,
    gesellschafter_share_pct REAL,
    gesellschafter_age       INTEGER,
    is_subsidiary            INTEGER,
    is_pe_backed             INTEGER,
    owner_name               TEXT,
    gf_name                  TEXT,
    gf_email                 TEXT,
    gf_phone                 TEXT,
    anrede                   TEXT,
    salutation               TEXT,
    already_approached       INTEGER NOT NULL DEFAULT 0,
    filter_pass              INTEGER,
    filter_reason            TEXT,
    ownership_pass           INTEGER,
    ownership_reason         TEXT,
    scraped_text             TEXT,
    scraped_at               TEXT,
    classified_at            TEXT,
    enriched_at              TEXT,
    ingested_at              TEXT NOT NULL,
    outreach_status          TEXT,
    outreach_sent_at         TEXT,
    outreach_comment         TEXT,
    followup1_at             TEXT,
    followup2_at             TEXT,
    followup_comment         TEXT
)
"""


_warned_this_session: set[str] = set()


def _check_other_agent_active(db_path: Path) -> None:
    """Warn once per session if the other agent is active and claims DB-related files."""
    active_dir = db_path.resolve().parent
    for _ in range(4):
        active_dir = active_dir.parent
        candidate = active_dir / ".active"
        if candidate.is_dir():
            break
    else:
        return
    my_user = os.environ.get("USERNAME", os.environ.get("USER", "")).lower()
    db_name = db_path.name
    for md in candidate.glob("*.md"):
        agent_name = md.stem.lower()
        if agent_name == my_user:
            continue
        warn_key = f"{agent_name}:{db_name}"
        if warn_key in _warned_this_session:
            continue
        try:
            text = md.read_text(encoding="utf-8")
        except OSError:
            continue
        status_m = re.search(r"^status:\s*(\S+)", text, re.MULTILINE)
        if not status_m or status_m.group(1) != "active":
            continue
        if db_name in text or "pipeline" in text.lower():
            _warned_this_session.add(warn_key)
            log.warning(
                "OTHER AGENT ACTIVE: %s may be using %s -- coordinate or wait.",
                agent_name.title(),
                db_name,
            )
            print(
                f"WARNING: {agent_name.title()}'s agent is active and may be using {db_name}. "
                f"Risk of OneDrive conflict."
            )


@contextmanager
def get_connection(db_path: Path) -> Generator[sqlite3.Connection, None, None]:
    """Context manager yielding a committed-or-rolled-back SQLite connection."""
    _check_other_agent_active(db_path)
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute(
        "PRAGMA journal_mode=DELETE"
    )  # DELETE not WAL -- OneDrive can't sync WAL's 3-file set safely
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


_OUTREACH_COLUMNS: list[tuple[str, str]] = [
    ("outreach_status", "TEXT"),
    ("outreach_sent_at", "TEXT"),
    ("outreach_comment", "TEXT"),
    ("followup1_at", "TEXT"),
    ("followup2_at", "TEXT"),
    ("followup_comment", "TEXT"),
    ("hubspot_company_id", "TEXT"),
    ("hubspot_contact_id", "TEXT"),
    ("briefaktion", "TEXT"),
    ("compliment_2", "TEXT"),
    ("owner_name", "TEXT"),
    ("approved_for_sendout", "INTEGER NOT NULL DEFAULT 0"),
    ("region_prep", "TEXT"),
    ("leistung_absatz_2", "TEXT"),
    ("mehrwerte", "TEXT"),
    ("impressum_name", "TEXT"),
    ("impressum_address", "TEXT"),
    ("impressum_url", "TEXT"),  # the imprint page the name was read from (Roman 14.12: verify the name in one click)
    (
        "all_gesellschafter",
        "TEXT",
    ),  # JSON array of all OpenRegister owners, sorted by % desc
    (
        "parent_owners",
        "TEXT",
    ),  # JSON array: holding company's shareholders (from _resolve_ubo)
    ("manual_note", "TEXT"),  # free-text note field for manual review comments
    (
        "sections_reviewed",
        "TEXT",
    ),  # JSON: {"gesellschafter":1,"stammdaten":1,"briefvorbereitung":0,"notizen":0}
    (
        "prio",
        "TEXT",
    ),  # M36: queue priority — 'Prio 1', 'Prio 2 (small/big/intl/other)', 'Duplicate', 'Excluded'
    ("gruppe_1", "TEXT"),  # M36: category-driven letter field
    ("gruppe_2", "TEXT"),  # M36: category-driven letter field
    ("gesellschafter_field", "TEXT"),  # M36: gendered from Anrede for letter merge
    ("gesellschafter_note", "TEXT"),
    ("openregister_address", "TEXT"),
    (
        "klass_oem",
        "TEXT",
    ),  # M37: OEM profile class D1 / D2 / C / D (ambulatory klass untouched)
    ("klass_oem_reason", "TEXT"),  # M37: '<reason_code>: <one sentence>'
    ("klass_mti", "TEXT"),  # M39: MTI profile class A / B / C / D / E
    (
        "mti_sector",
        "TEXT",
    ),  # M39: comma list of DEV, POC, INFRA, SERV, LAB (first = primary; empty for D)
    ("klass_mti_reason", "TEXT"),  # M39: '<reason_code>: <one sentence>'
    (
        "mti_keyword_hit",
        "TEXT",
    ),  # M39b: sectors the keyword hint matched at classify time, or 'none'
    # M41: taxonomy review (taxonomy 08.12.2026); review_set = membership of a review run (e.g. DISCOVERY)
    ("klass_taxo", "TEXT"),  # POC, ITH, SER, MSP, DST, DEV, INF, OTH
    ("prio_taxo", "TEXT"),  # '1 Platform', '2 Add-on', '3 Review', '4 Out'
    ("review_decision", "TEXT"),  # 'long list', 'enrich', 'out'
    ("out_reason", "TEXT"),  # taxonomy section 6 out reason (Prio 4 Out)
    ("review_comment", "TEXT"),
    (
        "taxo_set_by",
        "TEXT",
    ),  # 'auto' (ingest) or 'manual' (dashboard); manual is never overwritten
    ("taxo_updated_at", "TEXT"),  # ISO timestamp of the last taxo / review write
    ("review_set", "TEXT"),  # review run membership, e.g. 'DISCOVERY'
    # M42: taxonomy v2, two axes (taxonomy 09.12.2026 11:00; codes in profiles/taxonomy_v2.json).
    # klass_taxo / prio_taxo stay as the v1 legacy columns.
    ("klass_segment", "TEXT"),  # POC, MIT, FIT, DEV, OTH
    ("klass_role", "TEXT"),  # OEM, ASM, CDM, DST, SER
    ("klass_role2", "TEXT"),  # optional second role, NULL by default
    ("customer", "TEXT"),  # comma list: Hospital, Practice, ...
    (
        "prio_v2",
        "TEXT",
    ),  # '1 Platform' .. '4 Out', from the Role x Segment matrix unless set by hand
    ("prio_v2_hand", "INTEGER"),  # 1 = Roman set prio_v2 by hand (no matrix recompute)
    ("taxo_cell", "TEXT"),  # matrix cell prio before staff / flag rules
    ("taxo_flags", "TEXT"),  # M40 flags, '; ' list
    ("segment_quote", "TEXT"),
    ("role_quote", "TEXT"),
    ("taxo_staff", "INTEGER"),  # staff stated on the site (M40 crawl), parsed
    (
        "taxo2_set_by",
        "TEXT",
    ),  # 'm40-v2', 'v1-mapping', 'vmaster' (ingest) or a person's login (dashboard; never overwritten)
    ("taxo2_set_at", "TEXT"),
    # Roman 10.12: funnel Category picked in review ('MTI', 'Hygiene', 'Other'); NULL = derived from
    # klass_segment (taxonomy_v2.effective_category)
    ("category", "TEXT"),
    # Roman 11.12: Actionable step (Reviewed -> Actionable) for firms kept with Enrich:
    # 'call' / 'mail' = Actionable plus the channel, 'deeper' = stays Reviewed, act_note says what to find
    ("act_decision", "TEXT"),
    ("act_note", "TEXT"),
    ("act_set_by", "TEXT"),  # deciding login (server-set)
    ("act_set_at", "TEXT"),
    # Roman 11.12: automatic register pull for Enrich firms (register_job.py)
    (
        "revenue_fy",
        "TEXT",
    ),  # fiscal year end (YYYY-MM-DD) of revenue_tsd_eur / ma_count
    (
        "register_status",
        "TEXT",
    ),  # 'found', 'no owner listed', 'not found', 'skipped: <why>'
    (
        "register_json",
        "TEXT",
    ),  # owners, UBO, managing directors, financials by year, sources
    # Roman 11.12: owner / managing director direct contact research (contact_job.py)
    (
        "contact_name",
        "TEXT",
    ),  # person researched (owner if a natural person, else gf_name)
    ("contact_role", "TEXT"),  # 'Owner' / 'Managing director'
    ("owner_email", "TEXT"),
    ("owner_phone", "TEXT"),
    ("owner_phone_kind", "TEXT"),  # direct (beside the person's name) or switchboard (imprint), from the contact job
    (
        "contact_source",
        "TEXT",
    ),  # site, imprint, register, pattern verified, pattern unverified
    (
        "contact_confidence",
        "TEXT",
    ),  # found on a page / confirmed by the mail server / not verifiable
    ("contact_url", "TEXT"),  # page the address or number was found on
    ("contact_checked_at", "TEXT"),
    # Roman 15.12: best route per firm (contact_job.route_label: Own line and email ... Switchboard only)
    # and its detail as JSON (profiles from search snippets, second MD's email, assistant, guesses)
    ("contact_route", "TEXT"),
    ("contact_route_detail", "TEXT"),
    # Roman 11.12: Phase 2 funnel screen. CRM next step (free text) and its date (YYYY-MM-DD);
    # the "Find <name>'s own mail and phone" request (server-set: when, which login). The research
    # job itself (contact_job.py) picks up rows with contact_research_at set.
    ("next_step", "TEXT"),
    ("next_step_at", "TEXT"),
    ("contact_research_at", "TEXT"),
    ("contact_research_by", "TEXT"),
    # Roman 11.12 (Enriched panel): who works the firm ('roman' / 'chris') and the EBITDA band picked by hand
    ("target_owner", "TEXT"),
    ("target_owner_src", "TEXT"),
    # Roman 11.12 (Enriched facts editable like a CRM): revenue year typed by hand, and who set which
    # register fact by hand ({"ma_count": {"by": "chris", "at": "..."}}); the register pull keeps those
    ("revenue_year", "INTEGER"),
    (
        "field_edits",
        "TEXT",
    ),  # 'master' (import_target_owners) or the login that picked it in ALLEX
    ("ebitda_band", "TEXT"),
    ("red_flags", "TEXT"),  # Roman 11.12: red flags as edited in the funnel, one per line; NULL = the research list
    # Roman 11.12 (Funnel analysis): mirror of the Phase 2 target master (import_master). Read-only
    # copies of the master's own values, never edited in ALLEX; in_master = 1 for the master's rows.
    ("in_master", "INTEGER"),
    ("master_segment", "TEXT"),
    ("master_role", "TEXT"),
    ("master_prio", "TEXT"),
    ("master_stage_no", "INTEGER"),
    ("master_stage", "TEXT"),  # the master's Funnel stage text (Hold, Lost, ...)
    ("master_approached", "TEXT"),  # 'Phase 1' or empty
    ("master_imported_at", "TEXT"),
]

# M41: taxonomy vocabularies (261208_Repuro_Taxonomy.md sections 1 to 3)
TAXO_CODES: tuple[str, ...] = ("POC", "ITH", "SER", "MSP", "DST", "DEV", "INF", "OTH")
TAXO_PRIOS: tuple[str, ...] = ("1 Platform", "2 Add-on", "3 Review", "4 Out")
# M41 per-firm review outcome (Roman 08.12.2026): stays on the long list, enrich for the next
# step (owner, size: towards Actionable), or out with a reason
REVIEW_DECISIONS: tuple[str, ...] = ("long list", "enrich", "out")
# Out reasons (Roman 11.12.2026: a few, not 20). Segment, role and customer already say what the
# firm does, so the reason only says why it is out. The 20 older reasons stay stored as they are and
# count as their group (display, filters, exports); a new pick always stores the group.
OUT_REASONS: tuple[str, ...] = (
    "Too small (under 5 staff)",
    "Group or PE-owned",
    "Wrong business (not medtech, pharma, lab)",
    "Wrong customer (B2C, dental, vet)",
    "Abroad",
    "No website or duplicate",
)
_WRONG_BUSINESS, _WRONG_CUSTOMER = OUT_REASONS[2], OUT_REASONS[3]
OUT_REASON_GROUP: dict[str, str] = {
    "Subsidiary": OUT_REASONS[1],
    "PE-owned": OUT_REASONS[1],
    "Group/PE-owned": OUT_REASONS[1],
    "Not medtech": _WRONG_BUSINESS,
    "Contract manufacturer": _WRONG_BUSINESS,
    "Consumables / hygiene": _WRONG_BUSINESS,
    "Pharma / reagents": _WRONG_BUSINESS,
    "Therapy devices": _WRONG_BUSINESS,
    "Implants": _WRONG_BUSINESS,
    "Lab": _WRONG_BUSINESS,
    "Big imaging": _WRONG_BUSINESS,
    "Operator": _WRONG_BUSINESS,
    "Software only": _WRONG_BUSINESS,
    "Healthcare-adjacent": _WRONG_BUSINESS,
    "Homecare / B2C": _WRONG_CUSTOMER,
    "Dental only": _WRONG_CUSTOMER,
    "Veterinary": _WRONG_CUSTOMER,
    "No website": OUT_REASONS[5],
    "Duplicate": OUT_REASONS[5],
}


def out_reason_group(value: Optional[str]) -> Optional[str]:
    """The current Out reason for a stored value (an older detailed reason -> its group)."""
    if not value:
        return value
    return OUT_REASON_GROUP.get(value.strip(), value)


TAXO_REVIEW_FIELDS: frozenset[str] = frozenset(
    {"klass_taxo", "prio_taxo", "review_decision", "review_comment", "out_reason"}
)

# Roman 11.12: outreach_status values. The 2025 letter chain (ingest _FU_STATUS_MAP, Follow-Up view)
# plus the Phase 2 first-contact results logged in the funnel's Actionable stage.
OUTREACH_STATUSES: tuple[str, ...] = (
    "sent",
    "followup1",
    "followup2",
    "contact",
    "meeting",
    "financials",
    "offer",
    "deal",
    "hold",
    "declined",
    # Phase 2 first contact (contact_log results)
    "noanswer",
    "callback",
    "mailsent",
    "bounced",
    # Phase 2 CRM steps (Roman 16.12): a booked meeting is not a held one ("meeting" stays the held one, as in
    # the 2025 chain), the NDA, the LOI
    "meetingset",
    "nda",
    "loi",
)
# Enriched panel picks (Roman 11.12): target owner and EBITDA band (NULL = not set)
TARGET_OWNERS: tuple[str, ...] = ("roman", "chris")
EBITDA_BANDS: tuple[str, ...] = (
    "Under 0.5 M€",
    "0.5 to 1 M€",
    "1 to 3 M€",
    "3 to 5 M€",
    "Over 5 M€",
)
# Enriched facts a person may edit (PATCH); field_edits records who and when, the register pull skips them
FACT_FIELDS: tuple[str, ...] = (
    "full_name",
    "ma_count",
    "revenue_tsd_eur",
    "revenue_year",
    "gesellschafter_name",
    "gesellschafter_share_pct",
    "gesellschafter_age",
    "gf_name",
    "gf_phone",
    "gf_email",
    "street",
    "plz_ort",
)
# contact_log: one row per call or mail (Actionable result, CRM entries). result -> outreach_status
CONTACT_CHANNELS: tuple[str, ...] = ("Call", "Mail", "Letter", "Meeting", "Note")
CONTACT_RESULT_STATUS: dict[str, Optional[str]] = {
    "Reached": "contact",
    "No answer": "noanswer",
    "Call back": "callback",
    "Not interested": "declined",
    "Mail sent": "mailsent",
    "Replied": "contact",  # a reply to a mail reaches the person (Roman 16.12)
    "Bounced": "bounced",
    # CRM status buttons (the next step of the chain), Hold and Lost
    "Follow-up 1 sent": "followup1",
    "Follow-up 2 sent": "followup2",
    "Contact made": "contact",
    "Back in contact": "contact",
    "Meeting arranged": "meetingset",  # CRM result list (Roman 16.12)
    "Meeting agreed": "meetingset",
    "Meeting held": "meeting",
    "NDA signed": "nda",
    "Financials received": "financials",
    "Offer sent": "offer",
    "LOI signed": "loi",
    "Hold": "hold",
    "Lost": "declined",
    "Follow-up": None,  # rows of v2.1.52 to v2.1.55, status unchanged; no longer offered (Roman 23.12)
    "Note": None,  # a plain entry, status unchanged
}
# how far a contact got; a status that is not here has reached nobody yet
_CONTACT_RANK: dict[str, int] = {
    s: i
    for i, s in enumerate(
        ("contact", "meetingset", "meeting", "nda", "financials", "offer", "loi", "deal"), 1
    )
}
_CALL_OR_MAIL = ("noanswer", "callback", "mailsent", "bounced", "contact", "meetingset")


def status_after(current: Optional[str], result: str) -> Optional[str]:
    """outreach_status once `result` is logged on a firm with `current`; None = leave it as it is.

    A call or a mail never takes a firm back: Reached stays Reached after a No answer, a booked
    meeting stays booked after a reminder mail (Mirror: p2StatusAfter in dashboard_v2.html).
    """
    status = CONTACT_RESULT_STATUS[result]
    if status in _CALL_OR_MAIL and _CONTACT_RANK.get(current or "", 0) > _CONTACT_RANK.get(status, 0):
        return None
    return status

_CREATE_CONTACT_LOG = """
CREATE TABLE IF NOT EXISTS contact_log (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    domain   TEXT NOT NULL,
    at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')),
    by       TEXT NOT NULL DEFAULT 'unknown',
    channel  TEXT,
    result   TEXT,
    note     TEXT
)
"""


def _ensure_contact_log(conn: sqlite3.Connection) -> None:
    conn.execute(_CREATE_CONTACT_LOG)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_contact_log_domain ON contact_log (domain)"
    )
    # idempotency key of the POST (one per click): a retried request finds its row (review 11.12)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(contact_log)").fetchall()}
    if "idem_key" not in cols:
        conn.execute("ALTER TABLE contact_log ADD COLUMN idem_key TEXT")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_contact_log_idem ON contact_log (idem_key)"
        " WHERE idem_key IS NOT NULL"
    )


def contact_log_by_key(conn: sqlite3.Connection, idem_key: str) -> Optional[sqlite3.Row]:
    """The contact_log row written under this idempotency key, else None."""
    return conn.execute(
        "SELECT id, domain, at, by, channel, result, note FROM contact_log WHERE idem_key = ?",
        (idem_key,),
    ).fetchone()


def add_contact_log(
    conn: sqlite3.Connection,
    domain: str,
    by: str,
    channel: Optional[str],
    result: Optional[str],
    note: Optional[str],
    at: Optional[str] = None,
    idem_key: Optional[str] = None,
) -> int:
    """Append one contact_log row inside an open get_connection block; returns its id."""
    cur = conn.execute(
        "INSERT INTO contact_log (domain, at, by, channel, result, note, idem_key)"
        " VALUES (?, COALESCE(?, strftime('%Y-%m-%dT%H:%M:%S', 'now')), ?, ?, ?, ?, ?)",
        (domain, at, by or "unknown", channel, result, note, idem_key),
    )
    return int(cur.lastrowid or 0)


def register_events_by_domain(conn: sqlite3.Connection) -> dict[str, list[dict]]:
    """Register history rows (table register_events, written by the register pull) by domain; {} while
    the table does not exist. Columns are read as stored; the funnel shows date and text."""
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='register_events'"
    ).fetchone():
        return {}
    out: dict[str, list[dict]] = {}
    for r in conn.execute("SELECT * FROM register_events").fetchall():
        d = dict(r)
        if d.get("domain"):
            out.setdefault(d["domain"], []).append(
                {
                    k: (v if isinstance(v, (str, int, float)) or v is None else str(v))
                    for k, v in d.items()
                }
            )
    return out


def contact_log_by_domain(conn: sqlite3.Connection) -> dict[str, list[dict]]:
    """All contact_log rows grouped by domain, oldest first."""
    out: dict[str, list[dict]] = {}
    for r in conn.execute(
        "SELECT id, domain, at, by, channel, result, note FROM contact_log ORDER BY at, id"
    ).fetchall():
        out.setdefault(r["domain"], []).append(dict(r))
    return out


FUNNEL_EVENT_FIELDS: tuple[str, ...] = ("review_decision", "act_decision")


def funnel_events_by_domain(conn: sqlite3.Connection, days: int = 70) -> dict[str, list[dict]]:
    """The funnel decisions of the last `days` days from activity_log (Longlist outcome, Call / Mail), by
    domain, oldest first: {at (UTC as stored), by, field, value, old}. Read only; the Today view dates the
    stages with them (Roman 16.12.2026)."""
    out: dict[str, list[dict]] = {}
    marks = ", ".join("?" * len(FUNNEL_EVENT_FIELDS))
    for r in conn.execute(
        f"SELECT domain, changed_at, actor, field, new_value, old_value FROM activity_log WHERE field IN ({marks})"
        " AND changed_at >= strftime('%Y-%m-%dT%H:%M:%S', 'now', ?) ORDER BY changed_at, id",
        (*FUNNEL_EVENT_FIELDS, f"-{int(days)} days"),
    ).fetchall():
        out.setdefault(r["domain"], []).append(
            {"at": r["changed_at"], "by": r["actor"], "field": r["field"], "value": r["new_value"], "old": r["old_value"]}
        )
    return out


# M39: MTI classes (rework 23.11.2026: A light fit, B heavy fit, C unclear, D out, E plain trader)
# and sectors. MTI_EXCLUSION_SQL = "never contacted" (reporting split and BA12 tag guard);
# BA11 counts as never contacted (a tag, never sent).
MTI_CLASSES: tuple[str, ...] = ("A", "B", "C", "D", "E")
MTI_LIVE_DEAL_DOMAINS: tuple[str, ...] = (
    "baaske-medical.de",
)  # deal Rabbit / Projekt CARE
_MTI_LIVE_DEAL_SQL = ", ".join(f"'{d}'" for d in MTI_LIVE_DEAL_DOMAINS)
MTI_SELECTION_EXCLUSION_SQL = (
    "COALESCE(outreach_status, '') != 'declined'"
    f" AND COALESCE(domain, '') NOT IN ({_MTI_LIVE_DEAL_SQL})"
)
MTI_SECTORS: tuple[str, ...] = ("DEV", "POC", "INFRA", "SERV", "LAB")
MTI_SENT_BATCHES: tuple[str, ...] = tuple(f"BA{i}" for i in range(1, 11)) + (
    "testbatch",
)
_MTI_SENT_SQL = ", ".join(f"'{b}'" for b in MTI_SENT_BATCHES)
MTI_EXCLUSION_SQL = (
    "COALESCE(pipeline_stage, '') != 'approached'"
    " AND COALESCE(already_approached, 0) = 0"
    f" AND COALESCE(briefaktion, '') NOT IN ({_MTI_SENT_SQL})"
    " AND outreach_status IS NULL"
)
# M39: profile output columns a second-profile classifier may write (whitelist for the generic writer)
PROFILE_OUTPUT_COLUMNS: dict[str, tuple[str, ...]] = {
    "klass_oem": ("D1", "D2", "C", "D"),
    "klass_mti": MTI_CLASSES,
}
PROFILE_REASON_COLUMNS: frozenset[str] = frozenset(
    {"klass_oem_reason", "klass_mti_reason"}
)
PROFILE_SECTOR_COLUMNS: frozenset[str] = frozenset({"mti_sector"})
PROFILE_COLUMN_SETS: dict[str, frozenset[str]] = {
    "klass_oem": frozenset({"klass_oem", "klass_oem_reason"}),
    "klass_mti": frozenset(
        {"klass_mti", "klass_mti_reason", "mti_sector", "mti_keyword_hit"}
    ),
}

# M37: OEM classes and the exclusion fragment shared by OEM scrape / rescan / BA11 tagging.
OEM_CLASSES: tuple[str, ...] = ("D1", "D2", "C", "D")
OEM_SOURCE_TAG = "BA11_src"
OEM_EXCLUSION_SQL = (
    "COALESCE(pipeline_stage, '') != 'approached'"
    " AND COALESCE(already_approached, 0) = 0"
    " AND (briefaktion IS NULL OR briefaktion = '')"
)


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Add any missing columns to an existing table (forward-only migration)."""
    existing = {
        row[1] for row in conn.execute("PRAGMA table_info(company_records)").fetchall()
    }
    newly_added: set[str] = set()
    for col_name, col_type in _OUTREACH_COLUMNS:
        if col_name not in existing:
            conn.execute(
                f"ALTER TABLE company_records ADD COLUMN {col_name} {col_type}"
            )
            newly_added.add(col_name)
    # Data migration: backfill owner_name from gf_name for existing records.
    # gf_name previously stored the owner/addressee; owner_name is the correct column going forward.
    if "owner_name" in newly_added and "gf_name" in existing:
        # Copy old owner data to owner_name, then clear gf_name.
        # gf_name previously stored the owner/addressee. After rename it is
        # reserved for impressum GF (M20). Clearing avoids COALESCE blocking M20.
        conn.execute(
            "UPDATE company_records SET owner_name = gf_name WHERE owner_name IS NULL AND gf_name IS NOT NULL"
        )
        conn.execute("UPDATE company_records SET gf_name = NULL")
    # M36: backfill prio from klass — idempotent (WHERE prio IS NULL)
    if "klass" in existing:
        conn.execute(
            "UPDATE company_records SET prio = 'Prio 1' WHERE klass IN ('A', 'B') AND prio IS NULL"
        )
        conn.execute(
            "UPDATE company_records SET prio = 'Prio 2 (other)' WHERE klass IN ('C', 'D', 'E') AND prio IS NULL"
        )
        conn.execute(
            "UPDATE company_records SET prio = 'Excluded' WHERE klass = 'S' AND prio IS NULL"
        )
    # Backfill gesellschafter_field from anrede — idempotent (WHERE ... IS NULL)
    conn.execute("""
        UPDATE company_records
        SET gesellschafter_field = CASE anrede
            WHEN 'Frau' THEN 'Gesellschafterin'
            ELSE 'Gesellschafter'
        END
        WHERE (gesellschafter_field IS NULL OR gesellschafter_field = '')
        AND anrede IS NOT NULL AND anrede != ''
    """)


_CREATE_ACTIVITY_LOG = """
CREATE TABLE IF NOT EXISTS activity_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    domain      TEXT NOT NULL,
    actor       TEXT NOT NULL DEFAULT 'unknown',
    field       TEXT NOT NULL,
    old_value   TEXT,
    new_value   TEXT,
    changed_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
)
"""


def _ensure_activity_log(conn: sqlite3.Connection) -> None:
    conn.execute(_CREATE_ACTIVITY_LOG)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_activity_domain ON activity_log (domain)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_activity_changed_at ON activity_log (changed_at)"
    )


def log_activity(
    conn: sqlite3.Connection,
    domain: str,
    actor: str,
    field: str,
    old_value: "str | None",
    new_value: "str | None",
) -> None:
    """Append one field-change row to activity_log. Call inside an open get_connection block."""
    conn.execute(
        "INSERT INTO activity_log (domain, actor, field, old_value, new_value) VALUES (?, ?, ?, ?, ?)",
        (domain, actor or "unknown", field, old_value, new_value),
    )


# Roman 27.12.2026, out of the Funnel analysis: "build custom batches out of it ... so that we can look at ONLY
# those". A batch is a name and a fixed list of review-set firms; the firms keep their review_set and their stage.
# Deleting a batch marks it, the rows stay.
_CREATE_CUSTOM_BATCHES = (
    """
CREATE TABLE IF NOT EXISTS custom_batches (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT 'unknown',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')),
    deleted_by TEXT,
    deleted_at TEXT
)
""",
    """
CREATE TABLE IF NOT EXISTS custom_batch_firms (
    batch_id INTEGER NOT NULL,
    domain   TEXT NOT NULL,
    added_by TEXT NOT NULL DEFAULT 'unknown',
    added_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')),
    PRIMARY KEY (batch_id, domain)
)
""",
)


class BatchRefused(ValueError):
    """A batch that cannot be saved or deleted; ``status`` is the HTTP answer."""

    def __init__(self, status: int, text: str) -> None:
        super().__init__(text)
        self.status = status


def custom_batches(conn: sqlite3.Connection) -> list[dict]:
    """The saved batches, newest first: id, name, by, at and their firms."""
    out = [
        {"id": r[0], "name": r[1], "by": r[2], "at": r[3], "domains": []}
        for r in conn.execute(
            "SELECT id, name, created_by, created_at FROM custom_batches"
            " WHERE deleted_at IS NULL ORDER BY id DESC"
        )
    ]
    by_id = {b["id"]: b["domains"] for b in out}
    for batch_id, domain in conn.execute(
        "SELECT f.batch_id, f.domain FROM custom_batch_firms f JOIN company_records r ON r.domain = f.domain"
        " WHERE COALESCE(r.review_set, '') <> '' ORDER BY f.rowid"  # a firm taken off the lists since counts nowhere
    ):
        if batch_id in by_id:
            by_id[batch_id].append(domain)
    return out


def _live_batch(conn: sqlite3.Connection, batch_id: int) -> None:
    if not conn.execute(
        "SELECT 1 FROM custom_batches WHERE id = ? AND deleted_at IS NULL", (batch_id,)
    ).fetchone():
        raise BatchRefused(404, "This batch was deleted")


def save_custom_batch(
    conn: sqlite3.Connection,
    batch_id: Optional[int],
    name: str,
    domains: list[str],
    by: str,
) -> tuple[int, int]:
    """A new batch of these firms (``batch_id`` None), or more firms into a saved one. Returns its id and how many
    firms came in. Call inside an open write transaction."""
    domains = list(dict.fromkeys(domains))
    if not domains:
        raise BatchRefused(400, "No firm picked")
    known = {
        r[0]
        for r in conn.execute(
            "SELECT domain FROM company_records WHERE COALESCE(review_set, '') != ''"
        )
    }
    if any(d not in known for d in domains):
        raise BatchRefused(400, "Only firms on the list can go into a batch")
    if batch_id is None:
        names = {r[0].casefold() for r in conn.execute("SELECT name FROM custom_batches WHERE deleted_at IS NULL")}
        if name.casefold() in names:
            raise BatchRefused(409, "There is a batch with this name already")
        batch_id = conn.execute(
            "INSERT INTO custom_batches (name, created_by) VALUES (?, ?)", (name, by)
        ).lastrowid
    else:
        _live_batch(conn, batch_id)
    before = conn.total_changes
    conn.executemany(
        "INSERT OR IGNORE INTO custom_batch_firms (batch_id, domain, added_by) VALUES (?, ?, ?)",
        [(batch_id, d, by) for d in domains],
    )
    return batch_id, conn.total_changes - before


def delete_custom_batch(conn: sqlite3.Connection, batch_id: int, by: str) -> None:
    _live_batch(conn, batch_id)
    conn.execute(
        "UPDATE custom_batches SET deleted_by = ?, deleted_at = strftime('%Y-%m-%dT%H:%M:%S', 'now') WHERE id = ?",
        (by, batch_id),
    )


def ensure_schema(db_path: Path) -> None:
    """Create tables if they don't exist and migrate any missing columns. Safe to call repeatedly."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with get_connection(db_path) as conn:
        conn.execute(_CREATE_TABLE)
        _migrate_schema(conn)
        _ensure_activity_log(conn)
        _ensure_contact_log(conn)
        for sql in _CREATE_CUSTOM_BATCHES:
            conn.execute(sql)
        repuro_records.ensure_schema(conn)


def upsert_company(
    conn: sqlite3.Connection, rec: CompanyRecord, ingested_at: str
) -> None:
    """
    Insert or update a company record.
    On domain conflict: fill NULL fields from the new record via COALESCE.
    Caller controls source priority by inserting high-priority records first
    (ORBIS before WLW), so COALESCE keeps the first non-null value.
    """
    conn.execute(
        """
        INSERT INTO company_records (
            id, domain, full_name, profile_id, source, pipeline_stage,
            hrb_number, rechtsform, street, plz_ort, city, region,
            ma_count, revenue_tsd_eur,
            gesellschafter_name, gesellschafter_share_pct, gesellschafter_age,
            is_subsidiary, is_pe_backed,
            owner_name, gf_name, gf_email, gf_phone, anrede, salutation,
            already_approached, scraped_text, ingested_at
        ) VALUES (
            :id, :domain, :full_name, :profile_id, :source, 'ingested',
            :hrb_number, :rechtsform, :street, :plz_ort, :city, :region,
            :ma_count, :revenue_tsd_eur,
            :gesellschafter_name, :gesellschafter_share_pct, :gesellschafter_age,
            :is_subsidiary, :is_pe_backed,
            :owner_name, :gf_name, :gf_email, :gf_phone, :anrede, :salutation,
            :already_approached, :scraped_text, :ingested_at
        )
        ON CONFLICT(domain) DO UPDATE SET
            hrb_number               = COALESCE(company_records.hrb_number,               excluded.hrb_number),
            rechtsform               = COALESCE(company_records.rechtsform,               excluded.rechtsform),
            street                   = COALESCE(company_records.street,                   excluded.street),
            plz_ort                  = COALESCE(company_records.plz_ort,                  excluded.plz_ort),
            city                     = COALESCE(company_records.city,                     excluded.city),
            region                   = COALESCE(company_records.region,                   excluded.region),
            ma_count                 = COALESCE(company_records.ma_count,                 excluded.ma_count),
            revenue_tsd_eur          = COALESCE(company_records.revenue_tsd_eur,          excluded.revenue_tsd_eur),
            gesellschafter_name      = COALESCE(company_records.gesellschafter_name,      excluded.gesellschafter_name),
            gesellschafter_share_pct = COALESCE(company_records.gesellschafter_share_pct, excluded.gesellschafter_share_pct),
            gesellschafter_age       = COALESCE(company_records.gesellschafter_age,       excluded.gesellschafter_age),
            is_subsidiary            = COALESCE(company_records.is_subsidiary,            excluded.is_subsidiary),
            owner_name               = COALESCE(company_records.owner_name,               excluded.owner_name),
            gf_name                  = COALESCE(company_records.gf_name,                  excluded.gf_name),
            anrede                   = COALESCE(company_records.anrede,                   excluded.anrede),
            scraped_text             = COALESCE(company_records.scraped_text,             excluded.scraped_text),
            already_approached       = MAX(company_records.already_approached,            excluded.already_approached)
        """,
        {
            "id": rec.id,
            "domain": rec.domain,
            "full_name": rec.full_name,
            "profile_id": rec.profile_id,
            "source": rec.source,
            "hrb_number": rec.hrb_number,
            "rechtsform": rec.rechtsform,
            "street": rec.street,
            "plz_ort": rec.plz_ort,
            "city": rec.city,
            "region": rec.region,
            "ma_count": rec.ma_count,
            "revenue_tsd_eur": rec.revenue_tsd_eur,
            "gesellschafter_name": rec.gesellschafter_name,
            "gesellschafter_share_pct": rec.gesellschafter_share_pct,
            "gesellschafter_age": rec.gesellschafter_age,
            "is_subsidiary": int(rec.is_subsidiary)
            if rec.is_subsidiary is not None
            else None,
            "is_pe_backed": int(rec.is_pe_backed)
            if rec.is_pe_backed is not None
            else None,
            "owner_name": rec.owner_name,
            "gf_name": rec.gf_name,
            "gf_email": rec.gf_email,
            "gf_phone": rec.gf_phone,
            "anrede": rec.anrede,
            "salutation": rec.salutation,
            "already_approached": 1 if rec.already_approached else 0,
            "scraped_text": rec.scraped_text,
            "ingested_at": ingested_at,
        },
    )


def mark_approached(conn: sqlite3.Connection, domains: frozenset[str]) -> int:
    """Set already_approached=1 for all matching domains. Returns count updated."""
    if not domains:
        return 0
    placeholders = ",".join("?" * len(domains))
    cursor = conn.execute(
        f"UPDATE company_records SET already_approached=1 WHERE domain IN ({placeholders})",
        list(domains),
    )
    return cursor.rowcount


def get_stage_counts(db_path: Path) -> dict[str, int]:
    """Return {pipeline_stage: count} for the status command."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT pipeline_stage, COUNT(*) FROM company_records GROUP BY pipeline_stage"
        ).fetchall()
    return {row[0]: row[1] for row in rows}


def get_total_count(db_path: Path) -> int:
    """Return total number of company records."""
    with get_connection(db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM company_records").fetchone()[0]


def get_klass_counts(db_path: Path) -> dict[str, int]:
    """Return {klass: count} for classified records."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT klass, COUNT(*) FROM company_records WHERE klass IS NOT NULL GROUP BY klass"
        ).fetchall()
    return {row[0]: row[1] for row in rows}


def get_records_for_filter(db_path: Path) -> "list[CompanyRecord]":
    """Return all records not yet filtered (filter_pass IS NULL).

    M37: BA11_src maker leads skip the ambulatory hard filter (OEM scrape picks them up).
    """
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM company_records WHERE filter_pass IS NULL"
            " AND COALESCE(source, '') <> 'BA11_src'"
        ).fetchall()
    return [_row_to_company_record(row) for row in rows]


def update_filter_result(
    conn: sqlite3.Connection,
    domain: str,
    filter_pass: bool,
    filter_reason: "str | None",
) -> None:
    """Write filter outcome for one record. Advances stage to 'filtered' if passing."""
    new_stage = STAGE_FILTERED if filter_pass else STAGE_INGESTED
    conn.execute(
        """
        UPDATE company_records
        SET filter_pass = ?, filter_reason = ?, pipeline_stage = ?
        WHERE domain = ?
        """,
        (1 if filter_pass else 0, filter_reason, new_stage, domain),
    )


def upsert_serienbriefe_record(
    conn: sqlite3.Connection, rec: dict, ingested_at: str
) -> str:
    """Upsert one Serienbriefe record into company_records.

    - New domain: INSERT with source='serienbriefe', pipeline_stage='approached'.
    - Existing domain: UPDATE briefaktion (always), fill NULL outreach/enrichment fields.

    Returns 'inserted' or 'updated'.
    """
    existing = conn.execute(
        "SELECT domain FROM company_records WHERE domain = ?", (rec["domain"],)
    ).fetchone()

    if existing:
        conn.execute(
            """
            UPDATE company_records SET
                already_approached    = 1,
                briefaktion           = :briefaktion,
                outreach_status       = :outreach_status,
                outreach_sent_at      = COALESCE(outreach_sent_at,      :outreach_sent_at),
                outreach_comment      = COALESCE(outreach_comment,      :outreach_comment),
                klass                 = COALESCE(klass,                 :klass),
                owner_name            = COALESCE(owner_name,            :owner_name),
                gesellschafter_name   = COALESCE(gesellschafter_name,   :gesellschafter_name),
                gf_email              = COALESCE(gf_email,              :gf_email),
                gf_phone              = COALESCE(gf_phone,              :gf_phone),
                gesellschafter_age    = COALESCE(gesellschafter_age,    :gesellschafter_age),
                anrede                = COALESCE(anrede,                :anrede),
                salutation            = COALESCE(salutation,            :salutation),
                hrb_number            = COALESCE(hrb_number,            :hrb_number),
                rechtsform            = COALESCE(rechtsform,            :rechtsform),
                ma_count              = COALESCE(ma_count,              :ma_count),
                city                  = COALESCE(city,                  :city),
                street                = COALESCE(street,                :street),
                plz_ort               = COALESCE(plz_ort,               :plz_ort),
                compliment_draft      = COALESCE(compliment_draft,      :compliment_draft),
                compliment_2          = COALESCE(compliment_2,          :compliment_2)
            WHERE domain = :domain
            """,
            rec,
        )
        return "updated"

    conn.execute(
        """
        INSERT INTO company_records (
            id, domain, full_name, profile_id, source, pipeline_stage,
            already_approached, briefaktion, outreach_status, outreach_sent_at,
            outreach_comment, klass, owner_name, gesellschafter_name, gf_email, gf_phone,
            gesellschafter_age, anrede, salutation, hrb_number, rechtsform,
            ma_count, city, street, plz_ort, compliment_draft, compliment_2, ingested_at
        ) VALUES (
            :id, :domain, :full_name, :profile_id, :source, :pipeline_stage,
            1, :briefaktion, :outreach_status, :outreach_sent_at,
            :outreach_comment, :klass, :owner_name, :gesellschafter_name, :gf_email, :gf_phone,
            :gesellschafter_age, :anrede, :salutation, :hrb_number, :rechtsform,
            :ma_count, :city, :street, :plz_ort, :compliment_draft, :compliment_2, :ingested_at
        )
        """,
        {**rec, "ingested_at": ingested_at},
    )
    return "inserted"


def get_unapproached_for_audit(db_path: Path) -> list[dict]:
    """Return all records with already_approached=0 for dedup audit.

    Returns list of dicts with keys: domain, full_name, klass, pipeline_stage.
    """
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT domain, full_name, klass, pipeline_stage
            FROM company_records
            WHERE already_approached = 0
            """
        ).fetchall()
    return [dict(row) for row in rows]


def fix_approached_bulk(conn: sqlite3.Connection, domains: list[str]) -> int:
    """Set already_approached=1 for given domains (dedup gate only).

    Does NOT set outreach_status — that is managed exclusively by ingest_serienbriefe
    which has the BA assignment and FU status from the sheet.
    Idempotent — records already marked are not affected.
    Returns number of rows actually updated.
    """
    if not domains:
        return 0
    placeholders = ",".join("?" * len(domains))
    cursor = conn.execute(
        f"""
        UPDATE company_records
        SET already_approached = 1
        WHERE domain IN ({placeholders})
          AND already_approached = 0
        """,
        domains,
    )
    return cursor.rowcount


def get_filter_counts(db_path: Path) -> dict[str, int]:
    """Return {pass: N, fail: N, pending: N} for filter status display."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                SUM(CASE WHEN filter_pass = 1 THEN 1 ELSE 0 END),
                SUM(CASE WHEN filter_pass = 0 THEN 1 ELSE 0 END),
                SUM(CASE WHEN filter_pass IS NULL THEN 1 ELSE 0 END)
            FROM company_records
            """
        ).fetchone()
    return {"pass": row[0] or 0, "fail": row[1] or 0, "pending": row[2] or 0}


def get_records_for_scrape(db_path: Path) -> list[CompanyRecord]:
    """Return all records at pipeline_stage='filtered' (not yet scraped)."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM company_records WHERE pipeline_stage = 'filtered'"
        ).fetchall()
    return [_row_to_company_record(row) for row in rows]


def update_scrape_result(
    conn: sqlite3.Connection,
    domain: str,
    scraped_text: str,
    scraped_at: str,
) -> None:
    """Write scrape result for one record. Advances stage to 'scraped' if text non-empty."""
    new_stage = STAGE_SCRAPED if scraped_text else STAGE_SCRAPE_FAILED
    conn.execute(
        """
        UPDATE company_records
        SET scraped_text = ?, scraped_at = ?, pipeline_stage = ?
        WHERE domain = ?
        """,
        (scraped_text, scraped_at, new_stage, domain),
    )


def get_scrape_counts(db_path: Path) -> dict[str, int]:
    """Return {scraped: N, failed: N, pending: N} for status display."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                SUM(CASE WHEN pipeline_stage = 'scraped'       THEN 1 ELSE 0 END),
                SUM(CASE WHEN pipeline_stage = 'scrape_failed' THEN 1 ELSE 0 END),
                SUM(CASE WHEN pipeline_stage = 'filtered'      THEN 1 ELSE 0 END)
            FROM company_records
            """
        ).fetchone()
    return {"scraped": row[0] or 0, "failed": row[1] or 0, "pending": row[2] or 0}


def get_records_for_oem_scrape(db_path: Path, any_stage: bool = False) -> list[dict]:
    """M37: OEM scrape targets: domain set, no usable text (<200 chars), stage ingested or
    scrape_failed or source BA11_src, minus OEM exclusions. Rows as dicts.

    M39b: any_stage=True (`scrape --oem-targets --any-stage`) drops the stage condition, so
    never-contacted records at stage scraped / classified with short text are fetched too
    (their stage is never changed by update_oem_scrape_result)."""
    stage_sql = (
        "1 = 1"
        if any_stage
        else "(pipeline_stage IN ('ingested', 'scrape_failed') OR source = ?)"
    )
    params: tuple[str, ...] = (
        (OEM_SOURCE_TAG,) if any_stage else (OEM_SOURCE_TAG, OEM_SOURCE_TAG)
    )
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""SELECT domain, full_name, pipeline_stage, source
                FROM company_records
                WHERE domain IS NOT NULL AND domain != ''
                  AND (scraped_text IS NULL OR length(scraped_text) < 200)
                  AND {stage_sql}
                  AND {OEM_EXCLUSION_SQL}
                ORDER BY CASE WHEN source = ? THEN 0 ELSE 1 END, domain""",
            params,
        ).fetchall()
    return [dict(r) for r in rows]


def update_oem_scrape_result(
    conn: sqlite3.Connection, domain: str, scraped_text: str, scraped_at: str
) -> None:
    """M37: write an OEM scrape result. Writes scraped_text, scraped_at and pipeline_stage only.

    Stage moves only from ingested / scrape_failed: usable text (>=200) -> scraped, else
    scrape_failed. An empty result never wipes existing text.
    """
    usable = len(scraped_text or "") >= 200
    conn.execute(
        """UPDATE company_records
           SET scraped_text = CASE WHEN ? != '' THEN ? ELSE scraped_text END,
               scraped_at = ?,
               pipeline_stage = CASE
                   WHEN pipeline_stage IN ('ingested', 'scrape_failed') THEN ?
                   ELSE pipeline_stage END
           WHERE domain = ?""",
        (
            scraped_text or "",
            scraped_text or "",
            scraped_at,
            STAGE_SCRAPED if usable else STAGE_SCRAPE_FAILED,
            domain,
        ),
    )


def get_records_for_oem_classify(db_path: Path, rescan: bool = False) -> list[dict]:
    """M37: OEM classify selection (klass_oem IS NULL, scraped text > 200 chars, minus exclusions).

    Default: source BA11_src only (new maker leads). rescan=True adds every record with
    ambulatory klass NULL or D (the M37 rescan of the existing base).
    """
    scope = "(klass IS NULL OR klass = 'D' OR source = ?)" if rescan else "source = ?"
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""SELECT domain, full_name, city, region, ma_count, scraped_text, source
                FROM company_records
                WHERE klass_oem IS NULL
                  AND length(scraped_text) >= 200
                  AND {scope}
                  AND {OEM_EXCLUSION_SQL}
                ORDER BY CASE WHEN source = ? THEN 0 ELSE 1 END, domain""",
            (OEM_SOURCE_TAG, OEM_SOURCE_TAG),
        ).fetchall()
    return [dict(r) for r in rows]


def update_oem_classify_result(
    conn: sqlite3.Connection, domain: str, klass_oem: str, klass_oem_reason: str
) -> int:
    """M37: write the OEM class. Touches klass_oem + klass_oem_reason only. Returns rowcount."""
    return update_profile_classify_result(
        conn,
        domain,
        {"klass_oem": klass_oem, "klass_oem_reason": klass_oem_reason},
        "klass_oem",
    )


def update_profile_classify_result(
    conn: sqlite3.Connection, domain: str, values: dict[str, str], class_column: str
) -> int:
    """M39: write a second-profile result (OEM or MTI). Columns must be on the profile-output
    whitelist; the class must be valid for its column. Writes only where the class column is
    NULL (never overwrites a hand edit made while the CLI call ran). Returns rowcount."""
    allowed = PROFILE_OUTPUT_COLUMNS.get(class_column)
    if allowed is None:
        raise ValueError(f"not a profile class column: {class_column!r}")
    if values.get(class_column) not in allowed:
        raise ValueError(f"invalid {class_column} {values.get(class_column)!r}")
    # review M3: per-class column set, so a wrong profile column name can never cross profiles
    ok_cols = PROFILE_COLUMN_SETS[class_column]
    bad = [k for k in values if k not in ok_cols]
    if bad:
        raise ValueError(f"columns not writable by a profile classifier: {bad}")
    cols = list(values)
    cur = conn.execute(
        f"UPDATE company_records SET {', '.join(f'{c} = ?' for c in cols)}"
        f" WHERE domain = ? AND {class_column} IS NULL",
        [values[c] for c in cols] + [domain],
    )
    return cur.rowcount


def _mti_base_sql() -> str:
    return (
        "klass_mti IS NULL AND length(scraped_text) >= 200"
        " AND domain IS NOT NULL AND domain != ''"  # review M3: writer keys on domain
    )


def get_records_for_mti_classify(db_path: Path) -> list[dict]:
    """M39 (rework 23.11.2026): MTI rescan selection: klass_mti IS NULL, scraped text >= 200
    chars, minus outreach_status 'declined' and the live deal (Baaske Medical). Phase I
    contacted records are INCLUDED (Roman reviews Phase I fits for re-contact). Rows as dicts."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""SELECT domain, full_name, city, region, ma_count, scraped_text, source
                FROM company_records
                WHERE {_mti_base_sql()} AND {MTI_SELECTION_EXCLUSION_SQL}
                ORDER BY domain"""
        ).fetchall()
    return [dict(r) for r in rows]


def mti_selection_breakdown(db_path: Path) -> dict[str, int]:
    """M39: counts per selection rule for the MTI dry run ('selected' is the net)."""
    base = _mti_base_sql()
    sel = f"{base} AND {MTI_SELECTION_EXCLUSION_SQL}"
    q = {
        "base (klass_mti NULL, text >= 200)": f"{base}",
        "excluded: outreach_status declined": f"{base} AND outreach_status = 'declined'",
        "excluded: live deal (Baaske Medical)": f"{base} AND domain IN ({_MTI_LIVE_DEAL_SQL})",
        "selected": sel,
        "  of which never contacted": f"{sel} AND {MTI_EXCLUSION_SQL}",
        "  of which Phase I contacted": f"{sel} AND NOT ({MTI_EXCLUSION_SQL})",
        "  of which BA11": f"{sel} AND briefaktion = 'BA11'",
    }
    with get_connection(db_path) as conn:
        return {
            k: conn.execute(
                f"SELECT COUNT(*) FROM company_records WHERE {w}"
            ).fetchone()[0]
            for k, w in q.items()
        }


def get_records_for_classify(db_path: Path) -> list[CompanyRecord]:
    """Return all records at pipeline_stage='scraped' (not yet classified).

    M37: BA11_src maker leads are OEM-profile only; the ambulatory classifier skips them.
    """
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM company_records WHERE pipeline_stage = 'scraped'"
            " AND COALESCE(source, '') <> 'BA11_src'"
        ).fetchall()
    return [_row_to_company_record(row) for row in rows]


def update_classify_result(
    conn: sqlite3.Connection,
    domain: str,
    klass: str,
    services_score: int,
    service_flag: bool,
    distributor_flag: bool,
    ssb_flag: bool,
    leistung_text: str,
    leistung_absatz_2: str,
    mehrwerte: str,
    reason_code: str,
    reasoning: str,
    classified_at: str,
) -> int:
    """Write classification result. Advances stage to 'classified'.

    Returns rowcount (0 = domain not found — caller must log error).
    compliment_draft excluded — generated at export stage only.
    """
    # Derive prio from klass so prio-based queries find newly classified records
    if klass in ("A", "B"):
        prio = "Prio 1"
    elif klass == "S":
        prio = "Excluded"
    elif klass in ("C", "D", "E"):
        prio = "Prio 2 (other)"
    else:
        prio = None

    from src.pipeline.category_defaults import TARGET_CATEGORIES, _SHARED_DEFAULTS

    # Set gruppe_1/gruppe_2 for target-quality records (A/B or new category codes)
    is_target = klass in ("A", "B") or klass in TARGET_CATEGORIES
    gruppe_1 = _SHARED_DEFAULTS["gruppe_1"] if is_target else None
    gruppe_2 = _SHARED_DEFAULTS["gruppe_2"] if is_target else None

    cursor = conn.execute(
        """
        UPDATE company_records
        SET klass=?, services_score=?, service_flag=?, distributor_flag=?,
            ssb_flag=?, leistung_text=?, leistung_absatz_2=?, mehrwerte=?,
            reclassify_reason=?, reasoning=?, classified_at=?,
            prio=COALESCE(prio, ?),
            gruppe_1=COALESCE(gruppe_1, ?),
            gruppe_2=COALESCE(gruppe_2, ?),
            gesellschafter_field=COALESCE(gesellschafter_field,
                CASE anrede WHEN 'Frau' THEN 'Gesellschafterin' ELSE 'Gesellschafter' END),
            pipeline_stage='classified'
        WHERE domain=?
        """,
        (
            klass,
            services_score,
            1 if service_flag else 0,
            1 if distributor_flag else 0,
            1 if ssb_flag else 0,
            leistung_text,
            leistung_absatz_2,
            mehrwerte,
            reason_code,
            reasoning,
            classified_at,
            prio,
            gruppe_1,
            gruppe_2,
            domain,
        ),
    )
    return cursor.rowcount


def get_classify_counts(db_path: Path) -> dict[str, int]:
    """Return {classified: N, pending: N} + per-klass counts."""
    with get_connection(db_path) as conn:
        total_row = conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE pipeline_stage = 'classified'"
        ).fetchone()
        pending_row = conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE pipeline_stage = 'scraped'"
        ).fetchone()
        klass_rows = conn.execute(
            "SELECT klass, COUNT(*) FROM company_records WHERE klass IS NOT NULL GROUP BY klass"
        ).fetchall()
    result = {
        "classified": total_row[0] or 0,
        "pending": pending_row[0] or 0,
    }
    for row in klass_rows:
        result[row[0]] = row[1]
    return result


def get_records_for_enrich(
    db_path: Path, include_oem: bool = False
) -> list[CompanyRecord]:
    """Return A/B classified records not yet ownership-enriched.

    M37: with include_oem=True (explicit `enrich --include-oem` only), also OEM D1 / C
    records (klass_oem) that never reached an ownership stage and were never contacted.
    The S ownership gate downstream is unchanged.
    """
    # Default branch excludes OEM D1/C records: they wait for Roman's review even when an
    # ambulatory Prio 1 path would otherwise reach OpenRegister (codex finding 1, 10.11.2026).
    sql = """SELECT * FROM company_records
               WHERE (pipeline_stage = 'classified'
                      AND prio = 'Prio 1'
                      AND COALESCE(klass_oem, '') NOT IN ('D1', 'C'))"""
    if include_oem:
        sql += """
                  OR (klass_oem IN ('D1', 'C')
                      AND pipeline_stage IN ('ingested', 'filtered', 'scraped', 'scrape_failed', 'classified')
                      AND COALESCE(already_approached, 0) = 0)"""
    with get_connection(db_path) as conn:
        rows = conn.execute(sql).fetchall()
    return [_row_to_company_record(row) for row in rows]


def update_ownership_result(
    conn: sqlite3.Connection,
    domain: str,
    gesellschafter_name: "str | None",
    gesellschafter_share_pct: "float | None",
    gesellschafter_age: "int | None",
    is_subsidiary: "bool | None",
    is_pe_backed: "bool | None",
    gf_name: "str | None",
    hrb_number: "str | None",
    enriched_at: str,
    stage: str = STAGE_OWNERSHIP_ENRICHED,
    ownership_reason: "str | None" = None,
    all_gesellschafter: "str | None" = None,
    parent_owners: "str | None" = None,
    openregister_address: "str | None" = None,
) -> None:
    """Write ownership enrichment result. Advances stage to given stage (default: ownership_enriched)."""
    conn.execute(
        """
        UPDATE company_records
        SET gesellschafter_name = COALESCE(gesellschafter_name, ?),
            gesellschafter_share_pct = COALESCE(gesellschafter_share_pct, ?),
            gesellschafter_age = COALESCE(gesellschafter_age, ?),
            is_subsidiary = COALESCE(is_subsidiary, ?),
            is_pe_backed = COALESCE(is_pe_backed, ?),
            gf_name = COALESCE(gf_name, ?),
            hrb_number = COALESCE(hrb_number, ?),
            ownership_reason = COALESCE(ownership_reason, ?),
            all_gesellschafter = COALESCE(all_gesellschafter, ?),
            parent_owners = COALESCE(?, parent_owners),
            openregister_address = COALESCE(?, openregister_address),
            enriched_at = ?,
            pipeline_stage = ?
        WHERE domain = ?
        """,
        (
            gesellschafter_name,
            gesellschafter_share_pct,
            gesellschafter_age,
            int(is_subsidiary) if is_subsidiary is not None else None,
            int(is_pe_backed) if is_pe_backed is not None else None,
            gf_name,
            hrb_number,
            ownership_reason,
            all_gesellschafter,
            parent_owners,
            openregister_address,
            enriched_at,
            stage,
            domain,
        ),
    )


def update_gf_enrichment(
    conn: sqlite3.Connection,
    domain: str,
    gf_name: "str | None",
    impressum_address: "str | None",
    gf_email: "str | None",
) -> None:
    """Write GF enrichment fields. Only overwrites gf_email if currently empty."""
    conn.execute(
        """
        UPDATE company_records
        SET gf_name = COALESCE(?, gf_name),
            impressum_address = COALESCE(?, impressum_address),
            gf_email = CASE WHEN (gf_email IS NULL OR gf_email = '') THEN COALESCE(?, gf_email)
                            ELSE gf_email END
        WHERE domain = ?
        """,
        (gf_name, impressum_address, gf_email, domain),
    )


def apply_ownership_gate_db(
    conn: sqlite3.Connection,
    domain: str,
    reclassify_reason: str,
) -> None:
    """Set prio='Excluded' for subsidiary/PE-backed records. Category (klass) stays unchanged."""
    conn.execute(
        """
        UPDATE company_records
        SET prio = 'Excluded', reclassify_reason = ?, pipeline_stage = 'ownership_gated'
        WHERE domain = ?
        """,
        (reclassify_reason, domain),
    )


def advance_ownership_gate(conn: sqlite3.Connection, domain: str) -> None:
    """Advance record that passed ownership gate to 'ownership_gated' stage."""
    conn.execute(
        "UPDATE company_records SET pipeline_stage = 'ownership_gated' WHERE domain = ?",
        (domain,),
    )


def update_compliment_draft(
    conn: sqlite3.Connection, domain: str, compliment: str
) -> None:
    """Write generated compliment_draft. Only sets if currently NULL or empty."""
    conn.execute(
        "UPDATE company_records SET compliment_draft = ? WHERE domain = ? AND (compliment_draft IS NULL OR compliment_draft = '')",
        (compliment, domain),
    )


def update_compliments(
    conn: sqlite3.Connection,
    domain: str,
    k1: "str | None",
    k2: "str | None",
) -> None:
    """Write both compliment slots. Only fills NULL/empty slots (COALESCE semantics)."""
    conn.execute(
        """UPDATE company_records
           SET compliment_draft = CASE WHEN compliment_draft IS NULL OR compliment_draft = '' THEN ? ELSE compliment_draft END,
               compliment_2     = CASE WHEN compliment_2     IS NULL OR compliment_2     = '' THEN ? ELSE compliment_2     END
           WHERE domain = ?""",
        (k1, k2, domain),
    )


def update_email_result(
    conn: sqlite3.Connection,
    domain: str,
    gf_email: "str | None",
    owner_name: "str | None",
    anrede: "str | None",
    salutation: "str | None",
) -> None:
    """Write email enrichment result. Advances stage to 'email_enriched'."""
    conn.execute(
        """
        UPDATE company_records
        SET gf_email = COALESCE(NULLIF(gf_email, ''), ?),
            owner_name = COALESCE(NULLIF(owner_name, ''), ?),
            anrede = COALESCE(NULLIF(anrede, ''), ?),
            salutation = COALESCE(NULLIF(salutation, ''), ?),
            pipeline_stage = 'email_enriched'
        WHERE domain = ?
        """,
        (gf_email, owner_name, anrede, salutation, domain),
    )


def _row_to_company_record(row: sqlite3.Row) -> "CompanyRecord":
    """Convert a sqlite3.Row from company_records to a CompanyRecord dataclass."""
    import dataclasses
    from datetime import datetime

    d = dict(row)
    # Convert INTEGER booleans back to Python bool / None
    for key in (
        "filter_pass",
        "is_subsidiary",
        "is_pe_backed",
        "service_flag",
        "distributor_flag",
        "ssb_flag",
        "ownership_pass",
    ):
        val = d.get(key)
        d[key] = None if val is None else bool(val)
    d["already_approached"] = bool(d.get("already_approached", 0))
    # Deserialize datetime fields stored as ISO strings in the DB
    for key in ("scraped_at", "classified_at", "enriched_at"):
        val = d.get(key)
        if val and str(val) not in ("", "None"):
            try:
                d[key] = datetime.fromisoformat(str(val))
            except ValueError:
                d[key] = None
        else:
            d[key] = None
    # Remove id — recomputed by CompanyRecord.__post_init__
    d.pop("id", None)
    # Remove DB-only field not in CompanyRecord
    d.pop("ingested_at", None)
    valid_fields = {f.name for f in dataclasses.fields(CompanyRecord) if f.name != "id"}
    return CompanyRecord(**{k: d[k] for k in valid_fields if k in d})


_BRIEFAKTION_FIELDS = [
    ("anrede", "anrede IN ('Herr','Frau')"),
    ("salutation", "salutation IS NOT NULL AND salutation != ''"),
    ("street", "street IS NOT NULL AND street != ''"),
    ("plz_ort", "plz_ort IS NOT NULL AND plz_ort != ''"),
    ("region_prep", "region_prep IS NOT NULL AND region_prep != ''"),
    ("leistung", "leistung_text IS NOT NULL AND leistung_text != ''"),
    ("K1", "compliment_draft IS NOT NULL AND compliment_draft != ''"),
    ("K2", "compliment_2 IS NOT NULL AND compliment_2 != ''"),
]


def briefaktion_fill_rates(db_path: Path) -> dict[str, tuple[int, int]]:
    """Return {field_label: (filled_count, total_count)} for A/B records."""
    with get_connection(db_path) as conn:
        total = conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE prio = 'Prio 1'"
        ).fetchone()[0]
        rates = {}
        for label, condition in _BRIEFAKTION_FIELDS:
            filled = conn.execute(
                f"SELECT COUNT(*) FROM company_records WHERE prio = 'Prio 1' AND ({condition})"
            ).fetchone()[0]
            rates[label] = (filled, total)
    return rates


def print_fill_rates(db_path: Path, label: str = "") -> dict[str, tuple[int, int]]:
    """Print Briefaktion fill rates and return the dict."""
    rates = briefaktion_fill_rates(db_path)
    total = next(iter(rates.values()))[1] if rates else 0
    header = f"  FILL RATES ({label})" if label else "  FILL RATES"
    print(f"\n{header} — {total} A/B records")
    for field, (filled, tot) in rates.items():
        pct = (filled / tot * 100) if tot else 0
        bar = "OK" if pct >= 90 else "LOW" if pct >= 50 else "GAP"
        print(f"    {field:12s}: {filled:4d}/{tot} ({pct:5.1f}%) [{bar}]")
    print()
    return rates


def import_target_owners(
    xlsx: Path, db_path: Path, dry_run: bool = False
) -> dict[str, int]:
    """Phase 2 target master -> company_records.target_owner (Roman 11.12, master to ALLEX).

    Reads sheet Targets (header row 4: Domain, Who; RD = roman, CS = chris) of a COPY of the master.
    Idempotent; a value picked in ALLEX (target_owner_src = a login) is never overwritten, only empty
    rows and rows the import set before. Returns counts: rows, matched, set, kept, unchanged.
    """
    import openpyxl

    who_map = {"RD": "roman", "CS": "chris"}
    ws = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)["Targets"]
    rows = list(ws.iter_rows(min_row=4, values_only=True))
    head = {c: i for i, c in enumerate(rows[0]) if c}
    wanted = {}
    for r in rows[1:]:
        dom, who = r[head["Domain"]], r[head["Who"]]
        if dom and who_map.get(str(who or "").strip().upper()):
            wanted[str(dom).strip().lower()] = who_map[str(who).strip().upper()]
    n = {"rows": len(wanted), "matched": 0, "set": 0, "kept": 0, "unchanged": 0}
    with get_connection(db_path) as conn:
        for dom, who in wanted.items():
            bare = dom[4:] if dom.startswith("www.") else dom
            for rec in conn.execute(
                "SELECT domain, target_owner, target_owner_src FROM company_records WHERE LOWER(domain) IN (?, ?)",
                (bare, "www." + bare),
            ).fetchall():
                n["matched"] += 1
                if rec["target_owner"] == who:
                    n["unchanged"] += 1
                elif rec["target_owner"] and rec["target_owner_src"] != "master":
                    n["kept"] += 1  # picked in ALLEX: ALLEX wins
                else:
                    n["set"] += 1
                    if not dry_run:
                        conn.execute(
                            "UPDATE company_records SET target_owner = ?, target_owner_src = 'master' WHERE domain = ?",
                            (who, rec["domain"]),
                        )
                        log_activity(
                            conn,
                            rec["domain"],
                            "master-import",
                            "target_owner",
                            rec["target_owner"],
                            who,
                        )
        if dry_run:
            conn.rollback()
    return n


MASTER_IMPORT_SOURCE = (
    "master import"  # source of firms the master has and ALLEX lacked
)
MASTER_IMPORT_SET = "vMaster"  # master rows ALLEX lacked join Roman's set (Roman 12.12: no batch of its own)


def master_domain(raw: object) -> str:
    """A master Domain cell as ALLEX stores it: lower case, no scheme, no www., no trailing slash.
    '' for an empty cell or 'n/a'."""
    d = str(raw or "").strip().lower()
    for pre in ("https://", "http://"):
        if d.startswith(pre):
            d = d[len(pre) :]
    d = d.split("/")[0].strip()
    if d.startswith("www."):
        d = d[4:]
    return "" if d in ("", "n/a", "na", "-") or "." not in d else d


def _master_no_domain_key(name: str) -> str:
    """Stable ALLEX domain key for a master row without a domain: 'nodomain-<name slug>'."""
    import unicodedata

    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")
    return "nodomain-" + (slug or "unnamed")


def import_master(xlsx: Path, db_path: Path, dry_run: bool = False) -> dict[str, int]:
    """Phase 2 target master -> ALLEX (Roman 11.12, Funnel analysis). Reads a COPY of the master.

    Sheet Targets, header row 4. Per master row: Segment, Role, Prio, Stage no., Funnel stage and
    Approached go into the read-only mirror columns master_*; in_master = 1. Who goes to
    target_owner unless a login picked an owner in ALLEX (same rule as import_target_owners).
    Domains are matched without scheme, www. and trailing slash. A master row ALLEX lacks (or one
    without a domain) becomes a record: source 'master import', review set vMaster (12.12),
    segment, role and prio from the master; a row without a domain gets the key
    'nodomain-<name>'. Every other record of a review set gets in_master = 0. Nothing a person set
    in ALLEX is overwritten, nor the stage of a firm whose stage is kept in the Repuro records.
    Idempotent: a second run changes nothing.

    Returns counts: rows, matched, created, mirror_changed, owner_set, owner_kept, duplicates, not_in_master
    (review-set records outside the master), in_master (records flagged after the run).
    """
    import hashlib
    from datetime import datetime

    import openpyxl

    ws = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)["Targets"]
    sheet = list(ws.iter_rows(min_row=4, values_only=True))
    head = {str(c).strip(): i for i, c in enumerate(sheet[0]) if c}

    def cell(line: tuple, col: str) -> object:
        v = line[head[col]] if col in head and head[col] < len(line) else None
        return v.strip() if isinstance(v, str) else v

    who_map = {"RD": "roman", "CS": "chris"}
    now = datetime.now().isoformat(timespec="seconds")
    n = {
        k: 0
        for k in (
            "rows",
            "matched",
            "created",
            "mirror_changed",
            "owner_set",
            "owner_kept",
            "not_in_master",
            "in_master",
            "duplicates",
            "review_set_added",
        )
    }
    mirror_cols = (
        "master_segment",
        "master_role",
        "master_prio",
        "master_stage_no",
        "master_stage",
        "master_approached",
    )
    with get_connection(db_path) as conn:
        by_dom = {
            (r["domain"] or "").lower(): r["domain"]
            for r in conn.execute("SELECT domain FROM company_records").fetchall()
        }
        own_stage = repuro_records.firms_with_stage(conn)
        seen: set[str] = set()
        for line in sheet[1:]:
            name = cell(line, "Name")
            if not any(v not in (None, "") for v in line) or not (
                name or cell(line, "Domain")
            ):
                continue
            n["rows"] += 1
            stage_no = cell(line, "Stage no.")
            try:
                stage_no = int(stage_no) if stage_no not in (None, "") else None
            except (TypeError, ValueError):
                stage_no = None
            mirror = {
                "master_segment": cell(line, "Segment") or None,
                "master_role": cell(line, "Role") or None,
                "master_prio": cell(line, "Prio") or None,
                "master_stage_no": stage_no,
                "master_stage": cell(line, "Funnel stage") or None,
                "master_approached": cell(line, "Approached") or None,
            }
            who = who_map.get(str(cell(line, "Who") or "").upper())
            dom = master_domain(cell(line, "Domain"))
            key = dom or _master_no_domain_key(str(name or ""))
            rec_dom = by_dom.get(key) or by_dom.get("www." + key)
            if rec_dom and rec_dom.lower() in seen:
                # the master lists the firm twice: the second row is a record of its own
                # ('master-dup<No.>-<domain>'), so ALLEX still holds every master row
                log.warning(
                    "import_master: %s twice in the master (row %s)",
                    key,
                    cell(line, "No."),
                )
                n["duplicates"] += 1
                key = f"master-dup{cell(line, 'No.')}-{key}"
                rec_dom = by_dom.get(key)
            if rec_dom:
                n["matched"] += 1
            else:
                n["created"] += 1
                rec_dom = key
                prio = mirror["master_prio"]
                out_reason = cell(line, "Out reason")
                new = {
                    "id": hashlib.md5(key.encode()).hexdigest()[:12],
                    "domain": key,
                    "full_name": str(name or key),
                    "profile_id": "master_import",
                    "source": MASTER_IMPORT_SOURCE,
                    "ingested_at": now,
                    "review_set": MASTER_IMPORT_SET,
                    "city": cell(line, "City") or None,
                    "klass_segment": mirror["master_segment"],
                    "klass_role": mirror["master_role"],
                    "customer": cell(line, "Customer") or None,
                    "prio_v2": prio,
                    # reviewed on the master and out there: Out in ALLEX too, so the firm leaves the long list
                    "review_decision": "out"
                    if prio == "4 Out" and (stage_no or 0) >= 2
                    else None,
                    "out_reason": out_reason if out_reason in OUT_REASONS else None,
                    "taxo2_set_by": "master",
                }
                if not dry_run:
                    conn.execute(
                        f"INSERT INTO company_records ({', '.join(new)}) VALUES ({', '.join('?' * len(new))})",
                        list(new.values()),
                    )
                    log_activity(
                        conn, key, "master-import", "created", None, str(name or key)
                    )
                by_dom[key] = key
            seen.add(rec_dom.lower())
            cur = conn.execute(
                "SELECT in_master, target_owner, target_owner_src, review_set, "
                + ", ".join(mirror_cols)
                + " FROM company_records WHERE domain = ?",
                (rec_dom,),
            ).fetchone()
            if cur is not None and rec_dom in own_stage:
                mirror.update({c: cur[c] for c in ("master_stage_no", "master_stage")})
            upd: dict[str, object] = {}
            if (
                cur is None
                or any(cur[c] != mirror[c] for c in mirror_cols)
                or cur["in_master"] != 1
            ):
                n["mirror_changed"] += 1
                upd.update(mirror, in_master=1, master_imported_at=now)
            if cur is not None and not (cur["review_set"] or "").strip():
                # matched record without a review set: Phase 2 logins see review-set firms only (review 11.12)
                n["review_set_added"] += 1
                upd["review_set"] = MASTER_IMPORT_SET
                if not dry_run:
                    log_activity(conn, rec_dom, "master-import", "review_set", cur["review_set"], MASTER_IMPORT_SET)
            if who and (cur is None or cur["target_owner"] != who):
                if (
                    cur is not None
                    and cur["target_owner"]
                    and cur["target_owner_src"] != "master"
                ):
                    n["owner_kept"] += 1  # picked in ALLEX: ALLEX wins
                else:
                    n["owner_set"] += 1
                    upd.update(target_owner=who, target_owner_src="master")
                    if not dry_run:
                        log_activity(
                            conn,
                            rec_dom,
                            "master-import",
                            "target_owner",
                            cur["target_owner"] if cur else None,
                            who,
                        )
            if upd and not dry_run:
                conn.execute(
                    f"UPDATE company_records SET {', '.join(k + ' = ?' for k in upd)} WHERE domain = ?",
                    [*upd.values(), rec_dom],
                )
        for r in conn.execute(
            "SELECT domain, in_master FROM company_records WHERE COALESCE(review_set, '') != '' OR in_master = 1"
        ).fetchall():
            if r["domain"].lower() in seen:
                continue
            n["not_in_master"] += 1
            if r["in_master"] != 0 and not dry_run:
                conn.execute(
                    "UPDATE company_records SET in_master = 0 WHERE domain = ?",
                    (r["domain"],),
                )
        n["in_master"] = conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE in_master = 1"
        ).fetchone()[0]
        if dry_run:
            conn.rollback()
    return n


FUNNEL_NOTES_SINCE = "2026-12-11"  # the funnel's one Notes field went live


def master_writeback(
    master_xlsx: Path, db_path: Path
) -> list[tuple[str, str, object, object]]:
    """ALLEX -> Phase 2 target master (Roman 11.12, the other half of import_target_owners). Read only.

    For every master row (sheet Targets, header row 4) whose domain is in ALLEX: Funnel stage from the
    ALLEX decisions (review.funnel_stage plus the contact log: a logged call or mail = at least Letter
    Sent; Reached = Contact Made, meeting = Initial meeting done, Financials, Hold, Lost; an Out firm =
    Reviewed with "Out: <reason>" in Notes), Who from target_owner (RD / CS), Notes from the ALLEX Notes
    field (manual_note). A firm never moves backwards on the master (only Hold, Lost and Out may).

    Returns the diff [(domain, column, old, new)]. Writing it into the master goes through the Office
    server on a copy (openpyxl would destroy the master's formatting); the live master stays Roman's.
    """
    import openpyxl

    from src.pipeline import review as rv

    ws = openpyxl.load_workbook(master_xlsx, read_only=True, data_only=True)["Targets"]
    sheet = list(ws.iter_rows(min_row=4, values_only=True))
    head = {str(c).strip(): i for i, c in enumerate(sheet[0]) if c}
    order = {name: i + 1 for i, name in enumerate(rv.FUNNEL_STAGES)}
    with get_connection(db_path) as conn:
        rows = {
            (r["domain"] or "").lower(): dict(r)
            for r in conn.execute(
                "SELECT * FROM company_records WHERE COALESCE(review_set, '') != ''"
            ).fetchall()
        }
        logs = contact_log_by_domain(conn)
        # Notes go back only when edited in the funnel (Phase 1 notes in manual_note stay in ALLEX)
        noted = {
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT domain FROM activity_log WHERE field = 'manual_note' AND changed_at >= ?",
                (FUNNEL_NOTES_SINCE,),
            )
        }
    diff: list[tuple[str, str, object, object]] = []
    for line in sheet[1:]:
        dom = line[head["Domain"]]
        if not dom:
            continue
        d = str(dom).strip().lower()
        r = rows.get(d) or rows.get(d[4:] if d.startswith("www.") else "www." + d)
        if not r:
            continue
        no, name = rv.funnel_stage(r)
        if logs.get(r["domain"]) and no is not None and no < 4:
            no, name = 4, rv.FUNNEL_STAGES[3]
        out = no is None and name == "" and r.get("review_decision") == "out"
        new: dict[str, object] = {}
        cur_stage = str(line[head["Funnel stage"]] or "").strip()
        if out:
            new["Funnel stage"] = rv.FUNNEL_STAGES[
                1
            ]  # Out = Reviewed + Prio 4 Out, as the master counts it
        elif name in ("Hold", "Lost"):
            new["Funnel stage"] = name
        elif no and cur_stage not in ("Hold", "Lost") and order.get(cur_stage, 0) < no:
            new["Funnel stage"] = name
        who = {"roman": "RD", "chris": "CS"}.get(r.get("target_owner") or "")
        if who:
            new["Who"] = who
        notes = str(line[head["Notes"]] or "").strip()
        mine = (r.get("manual_note") or "").strip() if r["domain"] in noted else ""
        merged = notes
        if mine and mine not in notes:
            merged = (
                mine
                if notes and notes in mine
                else " | ".join(x for x in (notes, mine) if x)
            )
        if out:
            tag = "Out: " + (out_reason_group(r.get("out_reason")) or "no reason given")
            if tag not in merged:
                merged = " | ".join(x for x in (merged, tag) if x)
        if merged != notes:
            new["Notes"] = merged
        for col, val in new.items():
            if col in head and (line[head[col]] or "") != (val or ""):
                diff.append((str(dom), col, line[head[col]], val))
    return diff

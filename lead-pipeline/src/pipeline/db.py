"""SQLite pipeline database — shared by all pipeline stages M3-M11."""

from __future__ import annotations

import logging
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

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
]

# M41: taxonomy vocabularies (261208_Repuro_Taxonomy.md sections 1 to 3)
TAXO_CODES: tuple[str, ...] = ("POC", "ITH", "SER", "MSP", "DST", "DEV", "INF", "OTH")
TAXO_PRIOS: tuple[str, ...] = ("1 Platform", "2 Add-on", "3 Review", "4 Out")
# M41 per-firm review outcome (Roman 08.12.2026): stays on the long list, enrich for the next
# step (owner, size: towards Actionable), or out with a reason
REVIEW_DECISIONS: tuple[str, ...] = ("long list", "enrich", "out")
OUT_REASONS: tuple[str, ...] = (
    "Not medtech",
    "Contract manufacturer",
    "Consumables / hygiene",
    "Pharma / reagents",
    "Therapy devices",
    "Homecare / B2C",
    "Implants",
    "Lab",
    "Dental only",
    "Veterinary",
    "Big imaging",
    "Operator",
    "Software only",
    "Healthcare-adjacent",
    "Abroad",
    "Subsidiary",
    "PE-owned",
    "Too small (under 5 staff)",
    "No website",
    "Duplicate",
)
TAXO_REVIEW_FIELDS: frozenset[str] = frozenset(
    {"klass_taxo", "prio_taxo", "review_decision", "review_comment", "out_reason"}
)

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


def ensure_schema(db_path: Path) -> None:
    """Create tables if they don't exist and migrate any missing columns. Safe to call repeatedly."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with get_connection(db_path) as conn:
        conn.execute(_CREATE_TABLE)
        _migrate_schema(conn)
        _ensure_activity_log(conn)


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

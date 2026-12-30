"""HTML dashboard generator — funnel visualization + review UI (M11)."""

from __future__ import annotations

import base64
import http.server
import json
import logging
import os
import re
import socketserver
import sqlite3
import subprocess
import threading
import time
import webbrowser
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse


from src.config import settings
from src.config.profile import IndustryProfile
from src.pipeline import approach
from src.pipeline import db as pipeline_db
from src.pipeline import taxonomy_v2
from src.pipeline.db import get_connection, log_activity
from src.pipeline.records import deal_firms

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Template feature flags — set via CLI flags
# ---------------------------------------------------------------------------
_USE_V2: bool = False
_USE_V1: bool = False
_LOOKUP_LOCK = threading.Lock()
_USE_DEV: bool = False  # --dev flag: serve on separate port, shows [DEV] badge

DASHBOARD_VERSION = "v2.1.74"  # bump on every prod deploy; shown in LIVE badge


def _template_name() -> str:
    """Return the template filename based on the active feature flags."""
    if _USE_V1:
        return "dashboard_v1.html"
    if _USE_V2:
        return "dashboard_v2.html"
    return "dashboard_v2.html"  # v2 is now default (M29 promotion)


# Whitelisted fields for PATCH write-back
_WRITEBACK_FIELDS = frozenset(
    {
        "klass",
        "outreach_status",
        "outreach_sent_at",
        "outreach_comment",
        "followup1_at",
        "followup2_at",
        "followup_comment",
        "gf_email",
        # Roman 11.12: Phase 2 Contact step (the GF / owner's phone for a call)
        "gf_phone",
        "compliment_draft",
        "compliment_2",
        # M17: approval gate + letter fields
        "approved_for_sendout",
        "region",
        "region_prep",
        "anrede",
        "salutation",
        "owner_name",
        "leistung_text",
        "leistung_absatz_2",
        "mehrwerte",
        "gesellschafter_name",
        "all_gesellschafter",
        "impressum_name",
        "gf_name",
        "street",
        "plz_ort",
        "pipeline_stage",
        "is_subsidiary",
        "is_pe_backed",
        "reclassify_reason",
        "manual_note",
        "sections_reviewed",
        "full_name",
        "name_ueberschrift",
        "name_absatz_1",
        "name_absatz_3",
        "prio",
        "gruppe_1",
        "gruppe_2",
        "gesellschafter_field",
        "gesellschafter_note",
        # 2026-09-23: reasons are curated by hand in the Lead-Liste (Roman); pipeline stages overwrite them on re-run
        "filter_reason",
        "ownership_reason",
        # M37: OEM class, editable so Roman can downgrade D1 to D2 (values checked in _check_oem_value)
        "klass_oem",
        # M39: MTI class and sector list, editable (values checked in _check_oem_value)
        "klass_mti",
        "mti_sector",
        # M41: taxonomy review (Phase 2); taxo_set_by / taxo_updated_at are set by the server, not the client
        "klass_taxo",
        "prio_taxo",
        "review_decision",
        "review_comment",
        "out_reason",
        # M42: taxonomy v2 axes; taxo2_set_by / taxo2_set_at / taxo_cell / prio_v2_hand are set by the server
        "klass_segment",
        "klass_role",
        "klass_role2",
        "customer",
        "prio_v2",
        # Roman 10.12: Category (MTI / Hygiene / Other) picked in review, checked in taxonomy_v2
        "category",
        # Roman 11.12: Actionable step (call / mail / deeper + note); act_set_by / act_set_at are server-set
        "act_decision",
        "act_note",
        # Roman 11.12: Phase 2 funnel screen. CRM next step and date; the contact research request
        # (contact_research_by is server-set together with it)
        "next_step",
        "next_step_at",
        "contact_research_at",
        "target_owner",
        "ebitda_band",
        "red_flags",
        # Enriched facts edited by hand (Roman 11.12); field_edits is server-set
        "ma_count",
        "revenue_tsd_eur",
        "revenue_year",
        "gesellschafter_share_pct",
        "gesellschafter_age",
    }
)

_KLASS_OEM_VALUES = frozenset({"D1", "D2", "C", "D"})
# M39: one validator table for every profile class column
_PROFILE_CLASS_VALUES: dict[str, tuple[str, ...]] = {
    "klass_oem": ("D1", "D2", "C", "D"),
    "klass_mti": pipeline_db.MTI_CLASSES,
}


_TAXO_VALUES: dict[str, tuple[str, ...]] = {
    "klass_taxo": pipeline_db.TAXO_CODES,
    "prio_taxo": pipeline_db.TAXO_PRIOS,
    "review_decision": pipeline_db.REVIEW_DECISIONS,
    "out_reason": pipeline_db.OUT_REASONS,
}


def _check_taxo_value(updates: dict) -> Optional[str]:
    """M41: validate taxonomy review fields in place ('' / null -> NULL). Returns an error or None.

    When any review field is present, the server adds taxo_set_by='manual' and taxo_updated_at.
    """
    for fld, allowed in _TAXO_VALUES.items():
        if fld not in updates:
            continue
        v = updates[fld]
        if v is None or (isinstance(v, str) and v.strip() == ""):
            updates[fld] = None
            continue
        if not isinstance(v, str):
            return f"{fld} must be one of {', '.join(allowed)} or empty (got {v!r})"
        cand = v.strip().upper() if fld == "klass_taxo" else v.strip()
        match = next((a for a in allowed if a.lower() == cand.lower()), None)
        if match is None and fld == "out_reason":
            # an older detailed reason (stale page, import): stored as its group
            match = next(
                (
                    g
                    for old, g in pipeline_db.OUT_REASON_GROUP.items()
                    if old.lower() == cand.lower()
                ),
                None,
            )
        if match is None:
            return f"{fld} must be one of {', '.join(allowed)} or empty (got {v!r})"
        updates[fld] = match
    if "review_comment" in updates:
        v = updates["review_comment"]
        if v is not None and not isinstance(v, str):
            return f"review_comment must be text (got {v!r})"
        updates["review_comment"] = (v or "").strip() or None
    if pipeline_db.TAXO_REVIEW_FIELDS & updates.keys():
        updates["taxo_set_by"] = "manual"
        updates["taxo_updated_at"] = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S"
        )
    return None


def _apply_outcome_rules(updates: dict, current: dict) -> Optional[str]:
    """M41: keep Prio and outcome consistent against the stored row (the page may be stale).

    Out -> Prio 4 Out, unless the firm got a 2025 letter (never Prio 4; reason goes to Notes).
    Long list / enrich -> no out reason; a stored or sent 4 Out becomes 3 Review.
    Prio 4 Out alone -> outcome Out; Prio 1-3 on an Out firm -> outcome long list, reason cleared.
    """
    sent = (current.get("briefaktion") or "") in pipeline_db.MTI_SENT_BATCHES or bool(
        current.get("outreach_sent_at")
    )
    decision = updates.get("review_decision", current.get("review_decision"))
    prio = updates.get("prio_taxo", current.get("prio_taxo"))
    if sent and updates.get("prio_taxo") == "4 Out":
        if "review_decision" not in updates:
            return "letter sent in 2025: never Prio 4 (use outcome Out; the reason goes to Notes)"
        updates.pop("prio_taxo")  # a stale page may think the firm was never contacted
        prio = current.get("prio_taxo")
    if "review_decision" in updates:
        if decision == "out":
            if not sent:
                updates["prio_taxo"] = "4 Out"
        elif decision in ("long list", "enrich"):
            updates["out_reason"] = None
            if prio == "4 Out":
                updates["prio_taxo"] = "3 Review"
    elif "prio_taxo" in updates:
        if prio == "4 Out":
            if sent:
                return "letter sent in 2025: never Prio 4 (use outcome Out; the reason goes to Notes)"
            updates["review_decision"] = "out"
        elif current.get("review_decision") == "out":
            updates["review_decision"] = "long list"
            updates["out_reason"] = None
    if (
        updates.get("out_reason")
        and "review_decision" not in updates
        and current.get("review_decision") != "out"
    ):
        updates["review_decision"] = "out"  # picking a reason means Out
        if not sent:
            updates["prio_taxo"] = "4 Out"
    return None


def _ci_tokens_style() -> str:
    """M41: the :root token blocks of context/repuro-ci.css as a <style> tag ('' when the file is absent).

    Injected before the ALLEX stylesheet, so ALLEX's own tokens win on shared names (--radius-sm)."""
    try:
        css = settings.REPURO_CI_CSS_PATH.read_text(encoding="utf-8")
    except OSError:
        return ""
    blocks = re.findall(r":root\s*\{[^}]*\}", css)
    return f'<style id="repuro-ci-tokens">{"".join(blocks)}</style>' if blocks else ""


def _check_oem_value(updates: dict) -> Optional[str]:
    """M37 / M39: validate / normalize profile class fields in a PATCH payload in place.

    klass_oem: D1, D2, C, D; klass_mti: A, B, C, D, E; both also empty ('' / null -> NULL).
    mti_sector: comma list of DEV, POC, INFRA, SERV, LAB (normalized, deduped) or empty.
    Returns an error string or None.
    """
    for field, allowed in _PROFILE_CLASS_VALUES.items():
        if field not in updates:
            continue
        v = updates[field]
        if v is None or (isinstance(v, str) and v.strip() == ""):
            updates[field] = None
        elif isinstance(v, str) and v.strip().upper() in allowed:
            updates[field] = v.strip().upper()
        else:
            return f"{field} must be one of {', '.join(allowed)} or empty (got {v!r})"
    if "mti_sector" in updates:
        v = updates["mti_sector"]
        if v is None or (isinstance(v, str) and v.strip() == ""):
            updates["mti_sector"] = None
        elif not isinstance(v, str):
            return f"mti_sector must be a comma list of {', '.join(pipeline_db.MTI_SECTORS)} (got {v!r})"
        else:
            codes = [c.strip().upper() for c in v.split(",") if c.strip()]
            bad = [c for c in codes if c not in pipeline_db.MTI_SECTORS]
            if bad:
                return f"mti_sector codes must be {', '.join(pipeline_db.MTI_SECTORS)} (got {bad})"
            updates["mti_sector"] = ",".join(dict.fromkeys(codes))
    return None


# ---------------------------------------------------------------------------
# Dropoff computation
# ---------------------------------------------------------------------------


def _compute_dropoff(rows: list) -> list[dict]:
    """Compute per-stage pass/drop counts for the drop-off view."""
    total = len(rows)
    stages = []

    stages.append(
        {
            "stage": "Ingest",
            "sub": "ORBIS · WLW · Manual",
            "passed": total,
            "dropped": 0,
            "reasons": [],
        }
    )

    filtered_pass = [
        r for r in rows if r["filter_pass"] == 1 or r["filter_pass"] is None
    ]
    filtered_drop = [r for r in rows if r["filter_pass"] == 0]
    reason_counts: dict[str, int] = {}
    for r in filtered_drop:
        reason = r["filter_reason"] or "Unknown"
        reason_counts[reason] = reason_counts.get(reason, 0) + 1
    stages.append(
        {
            "stage": "Hard Filter",
            "sub": "Branche · Größe · Land",
            "passed": len(filtered_pass),
            "dropped": len(filtered_drop),
            "reasons": [
                {"label": k, "n": v}
                for k, v in sorted(reason_counts.items(), key=lambda x: -x[1])
            ],
        }
    )

    scrape_fail = [r for r in filtered_pass if r["pipeline_stage"] == "scrape_failed"]
    scrape_pass = [r for r in filtered_pass if r["pipeline_stage"] != "scrape_failed"]
    stages.append(
        {
            "stage": "Scrape",
            "sub": "Website + Impressum",
            "passed": len(scrape_pass),
            "dropped": len(scrape_fail),
            "reasons": [{"label": "Domain nicht erreichbar", "n": len(scrape_fail)}]
            if scrape_fail
            else [],
        }
    )

    classified = [r for r in scrape_pass if r["klass"] is not None]
    not_classified = [r for r in scrape_pass if r["klass"] is None]
    klass_d = [r for r in classified if r["klass"] in ("D", "E")]
    klass_pass = [r for r in classified if r["klass"] not in ("D", "E")]
    stages.append(
        {
            "stage": "Classify",
            "sub": "AI · A/B/C/D/E",
            "passed": len(klass_pass),
            "dropped": len(klass_d) + len(not_classified),
            "reasons": [{"label": "D/E — No-fit", "n": len(klass_d)}]
            + (
                [{"label": "Nicht klassifiziert", "n": len(not_classified)}]
                if not_classified
                else []
            ),
        }
    )

    ownership_excluded = [r for r in klass_pass if r["prio"] == "Excluded"]
    ownership_pass = [
        r
        for r in klass_pass
        if r["prio"] != "Excluded" and r["klass"] not in ("D", "E", None)
    ]
    stages.append(
        {
            "stage": "Ownership Gate",
            "sub": "OpenRegister · Blocklist",
            "passed": len(ownership_pass),
            "dropped": len(ownership_excluded),
            "reasons": [
                {"label": "S — Konzerntochter / PE", "n": len(ownership_excluded)}
            ]
            if ownership_excluded
            else [],
        }
    )

    ab_records = [r for r in ownership_pass if r["prio"] == "Prio 1"]
    approved = [r for r in ab_records if r["approved_for_sendout"] == 1]
    not_approved = [r for r in ab_records if r["approved_for_sendout"] != 1]
    stages.append(
        {
            "stage": "Approval",
            "sub": "Manueller Review",
            "passed": len(approved),
            "dropped": len(not_approved),
            "reasons": [
                {"label": "In Bearbeitung / Felder fehlen", "n": len(not_approved)}
            ]
            if not_approved
            else [],
        }
    )

    return stages


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------


def _load_data(db_path: Path, source_filter: Optional[str] = None) -> dict:
    """Query pipeline.db and return all data needed for the dashboard.

    Args:
        source_filter: if set, only load records matching this source value.

    Returns a dict with keys:
    - records: list[dict] — all company_records as raw dicts (all columns; scraped_text cut to
      settings.DASHBOARD_SCRAPED_EXCERPT_CHARS, the full text stays in the DB for pipeline stages)
    - funnel: dict — {stage: count} for funnel visualization
    - klass_counts: dict — {klass: count}
    - d_reasons: list[dict] — [{reason, count}] for D records (reclassify_reason with filter_reason fallback)
    - source_quality: list[dict] — [{source, A, B, C, D, E, S, total}]
    - size_dist: list[dict] — [{bucket, count}] for A/B records by ma_count
    - age_dist: list[dict] — [{bucket, count}] for A/B records by gesellschafter_age
    - briefaktion_counts: list[dict] — [{briefaktion, total, sent, followup1, followup2, contact, meeting, declined, ...}]
    """
    sf = ""
    sf_and = ""
    sf_params: tuple = ()
    if source_filter:
        sf = " WHERE source = ?"
        sf_and = " AND source = ?"
        sf_params = (source_filter,)

    from src.pipeline.db import ensure_schema

    ensure_schema(db_path)

    with get_connection(db_path) as conn:
        # All records as raw dicts
        if source_filter:
            rows = conn.execute(
                "SELECT * FROM company_records WHERE source = ? ORDER BY full_name",
                sf_params,
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM company_records ORDER BY full_name"
            ).fetchall()
        records: list[dict] = []
        # who last wrote the typed contact fields (Roman 15.12: every phone and mail says where it comes from)
        prov: dict[str, dict] = {}
        for dom, fld, actor in conn.execute(
            "SELECT a.domain, a.field, a.actor FROM activity_log a JOIN (SELECT domain, field, MAX(id) AS mid"
            " FROM activity_log WHERE field IN ('gf_email', 'gf_phone') GROUP BY domain, field) m ON a.id = m.mid"
        ):
            prov.setdefault(dom, {})[fld] = actor
        lusha = lusha_state(conn)
        for row in rows:
            d = dict(row)
            # Convert any non-serialisable types to strings
            for k, v in d.items():
                if v is not None and not isinstance(v, (str, int, float, bool)):
                    d[k] = str(v)
            # Raw website text stays in the DB for the pipeline stages; the dashboard only shows an excerpt.
            # Review-set firms get the first phone number of the full text (Roman 11.12: Actionable needs it)
            if d.get("review_set"):
                d["register_info"] = register_info(row)
                d["contact_prov"] = prov.get(d["domain"]) or {}
                if d["domain"] in lusha:
                    d["lusha"] = {"at": lusha[d["domain"]], "found": lusha_found(d)}
            if d.get("scraped_text"):
                if d.get("review_set"):
                    d["site_phone"] = site_phone(d["scraped_text"])
                d["scraped_text"] = d["scraped_text"][
                    : settings.DASHBOARD_SCRAPED_EXCERPT_CHARS
                ]
            records.append(d)

        # Funnel counts
        total = conn.execute(
            "SELECT COUNT(*) FROM company_records" + sf, sf_params
        ).fetchone()[0]
        filtered = conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE filter_pass IS NOT NULL"
            + sf_and,
            sf_params,
        ).fetchone()[0]
        scraped = conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE pipeline_stage IN ('scraped','scrape_failed','classified','ownership_enriched','ownership_review_needed','ownership_gated','email_enriched')"
            + sf_and,
            sf_params,
        ).fetchone()[0]
        classified = conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE klass IS NOT NULL" + sf_and,
            sf_params,
        ).fetchone()[0]
        # Approached = records with a briefaktion (proper BA assignment)
        approached = conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE briefaktion IS NOT NULL"
            + sf_and,
            sf_params,
        ).fetchone()[0]

        # Per-klass counts for funnel
        klass_rows = conn.execute(
            "SELECT klass, COUNT(*) as cnt FROM company_records WHERE klass IS NOT NULL"
            + sf_and
            + " GROUP BY klass ORDER BY klass",
            sf_params,
        ).fetchall()
        klass_counts: dict[str, int] = {row[0]: row[1] for row in klass_rows}

        funnel: dict[str, int] = {
            "Total": total,
            "Filtered": filtered,
            "Scraped": scraped,
            "Classified": classified,
        }
        for k in ("A", "B", "C", "D", "E", "S"):
            funnel[k] = klass_counts.get(k, 0)
        funnel["Approached"] = approached

        # Outreach status breakdown (for KPI summary)
        outreach_rows = conn.execute(
            "SELECT outreach_status, COUNT(*) as cnt FROM company_records"
            " WHERE outreach_status IS NOT NULL" + sf_and + " GROUP BY outreach_status",
            sf_params,
        ).fetchall()
        outreach_breakdown: dict[str, int] = {row[0]: row[1] for row in outreach_rows}

        # D-reason breakdown
        d_reason_rows = conn.execute(
            "SELECT COALESCE(reclassify_reason, filter_reason, 'unknown') as reason,"
            " COUNT(*) as cnt FROM company_records WHERE klass = 'D'"
            + sf_and
            + " GROUP BY reason ORDER BY cnt DESC",
            sf_params,
        ).fetchall()
        d_reasons: list[dict] = [
            {"reason": row[0], "count": row[1]} for row in d_reason_rows
        ]

        # Source quality table
        if source_filter:
            sources = [(source_filter,)]
        else:
            sources = conn.execute(
                "SELECT DISTINCT source FROM company_records ORDER BY source"
            ).fetchall()
        source_quality: list[dict] = []
        for src_row in sources:
            src = src_row[0]
            entry: dict = {"source": src, "total": 0}
            for k in ("A", "B", "C", "D", "E", "S"):
                cnt_row = conn.execute(
                    "SELECT COUNT(*) FROM company_records WHERE source = ? AND klass = ?",
                    (src, k),
                ).fetchone()
                entry[k] = cnt_row[0]
                entry["total"] += cnt_row[0]
            source_quality.append(entry)

        # Size distribution (A/B only) — ma_count buckets
        size_buckets = [
            ("<10", "ma_count < 10"),
            ("10-20", "ma_count >= 10 AND ma_count < 20"),
            ("20-40", "ma_count >= 20 AND ma_count < 40"),
            ("40-80", "ma_count >= 40 AND ma_count < 80"),
            ("80+", "ma_count >= 80"),
        ]
        size_dist: list[dict] = []
        for bucket, where in size_buckets:
            cnt = conn.execute(
                f"SELECT COUNT(*) FROM company_records WHERE prio = 'Prio 1' AND {where}"
                + sf_and,
                sf_params,
            ).fetchone()[0]
            size_dist.append({"bucket": bucket, "count": cnt})
        null_cnt = conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE prio = 'Prio 1' AND ma_count IS NULL"
            + sf_and,
            sf_params,
        ).fetchone()[0]
        if null_cnt:
            size_dist.append({"bucket": "unknown", "count": null_cnt})

        # Age distribution (A/B only) — gesellschafter_age buckets
        age_buckets = [
            ("<40", "gesellschafter_age < 40"),
            ("40-50", "gesellschafter_age >= 40 AND gesellschafter_age < 50"),
            ("50-60", "gesellschafter_age >= 50 AND gesellschafter_age < 60"),
            ("60-70", "gesellschafter_age >= 60 AND gesellschafter_age < 70"),
            ("70+", "gesellschafter_age >= 70"),
        ]
        age_dist: list[dict] = []
        for bucket, where in age_buckets:
            cnt = conn.execute(
                f"SELECT COUNT(*) FROM company_records WHERE prio = 'Prio 1' AND {where}"
                + sf_and,
                sf_params,
            ).fetchone()[0]
            age_dist.append({"bucket": bucket, "count": cnt})
        null_age = conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE prio = 'Prio 1' AND gesellschafter_age IS NULL"
            + sf_and,
            sf_params,
        ).fetchone()[0]
        if null_age:
            age_dist.append({"bucket": "unknown", "count": null_age})

        # Briefaktion breakdown — {BA: {status: count, sent: count}}
        ba_status_rows = conn.execute(
            "SELECT briefaktion, outreach_status, COUNT(*) as cnt,"
            " SUM(CASE WHEN outreach_sent_at IS NOT NULL AND outreach_sent_at != '' THEN 1 ELSE 0 END) as sent_cnt"
            " FROM company_records WHERE briefaktion IS NOT NULL"
            + sf_and
            + " GROUP BY briefaktion, outreach_status",
            sf_params,
        ).fetchall()
        ba_map: dict[str, dict] = {}
        for row in ba_status_rows:
            ba = row[0]
            status = row[1] or "pending"
            cnt = row[2]
            sent_cnt = row[3]
            if ba not in ba_map:
                ba_map[ba] = {"briefaktion": ba, "total": 0, "sent": 0}
            ba_map[ba][status] = ba_map[ba].get(status, 0) + cnt
            ba_map[ba]["total"] += cnt
            ba_map[ba]["sent"] += sent_cnt
        briefaktion_counts: list[dict] = sorted(
            ba_map.values(), key=lambda x: x["briefaktion"]
        )

        # Dropoff data for v2 Drop-off view
        dropoff_rows = conn.execute(
            "SELECT pipeline_stage, filter_pass, filter_reason, klass, approved_for_sendout, prio"
            " FROM company_records"
        ).fetchall()

    dropoff_stages = _compute_dropoff(dropoff_rows)

    from src.pipeline.check_letter import _REQUIRED_FIELDS

    # Last edited domain from activity_log (fallback for first-load without localStorage)
    last_edited_domain = ""
    try:
        with get_connection(db_path) as conn2:
            row = conn2.execute(
                "SELECT domain FROM activity_log ORDER BY changed_at DESC LIMIT 1"
            ).fetchone()
            if row:
                last_edited_domain = row[0]
    except Exception:
        pass

    # Roman 11.12: Phase 2 funnel contact log (Actionable results, CRM entries), by domain
    try:
        with get_connection(db_path) as conn3:
            contact_log = pipeline_db.contact_log_by_domain(conn3)
            register_events = pipeline_db.register_events_by_domain(conn3)
    except sqlite3.Error as exc:
        logger.warning("contact_log / register_events read failed: %s", exc)
        contact_log, register_events = {}, {}
    # Roman 16.12.2026: the Today / week funnel dates Reviewed, Enrich and Call / Mail from activity_log
    try:
        with get_connection(db_path) as conn4:
            funnel_events = pipeline_db.funnel_events_by_domain(conn4)
    except sqlite3.Error as exc:
        logger.warning("funnel_events read failed: %s", exc)
        funnel_events = {}

    # Roman 27.12.2026: the batches saved out of the Funnel analysis
    try:
        with get_connection(db_path) as conn5:
            batches = pipeline_db.custom_batches(conn5)
    except sqlite3.Error as exc:
        logger.warning("custom batches read failed: %s", exc)
        batches = []

    # Roman 15.12.2026: already approached = the approach master plus the firm's own live fields,
    # matched on domain, name, register number, address and owners (src/pipeline/approach.py)
    approach_meta = _annotate_approach(records, contact_log)

    return {
        "records": records,
        "approach_master": approach_meta,
        "contact_log": contact_log,
        "funnel_events": funnel_events,
        "batches": batches,
        "register_events": register_events,
        "funnel": funnel,
        "klass_counts": klass_counts,
        "d_reasons": d_reasons,
        "source_quality": source_quality,
        "size_dist": size_dist,
        "age_dist": age_dist,
        "briefaktion_counts": briefaktion_counts,
        "outreach_breakdown": outreach_breakdown,
        "dropoff": {"stages": dropoff_stages, "total": len(dropoff_rows)},
        "required_fields": [{"field": f, "label": lbl} for f, lbl in _REQUIRED_FIELDS],
        "last_edited_domain": last_edited_domain,
        # M41: research.db evidence for review-set records (read-only; {} when research.db is absent)
        "review_research": _review_research(records),
        # Roman 17.12: hook, problem and solution per firm for the call (talking_points.json next to pipeline.db)
        "talking_points": _talking_points(records),
        # Roman 11.12: register sidecar (owners, people behind a holding, financials) for review-set firms
        "review_register": _review_register(records),
    }


def _annotate_approach(records: list[dict], contact_log: dict) -> dict:
    """Write appr (approached / related / check), appr_proof, appr_safe, appr_phase and
    appr_recontact on every record that has a record in the approach master or its own fields."""
    reg = approach.load_master()
    for d in records:
        a = approach.assess(d, reg, contact_log.get(d.get("domain"), ()))
        if not a.state:
            continue
        d["appr"] = a.state
        d["appr_proof"] = a.short(n=3)
        d["appr_safe"] = a.short(safe=True, n=2)
        # every proof line for the Approach block of the record (Roman 15.12: show the proof)
        d["appr_lines"] = list(dict.fromkeys(list(a.proof) + list(a.links)))[:12]
        d["appr_safe_lines"] = list(dict.fromkeys(a.safe_items))[:6]
        d["appr_phase"] = a.phase
        # one row per contact for the History and the badge (Roman 30.12: a mailing is one contact, not four sources)
        d["appr_contacts"] = a.contacts
        if a.recontact:
            d["appr_recontact"] = a.recontact
    m = reg.meta if reg else {}
    return {
        "loaded": reg is not None,
        "built_at": m.get("built_at") or "",
        "rows": m.get("rows") or 0,
        "approached": m.get("approached") or 0,
    }


# Moves an approached firm may not make without Roman's recontact mark (Roman 15.12.2026)
_APPROACH_MOVES: tuple = (
    ("review_decision", ("enrich",)),
    ("act_decision", ("call", "mail", "deeper")),
)


def _approach_block(conn: sqlite3.Connection, domain: str, updates: dict, safe: bool = False) -> Optional[str]:
    """Refusal text when `updates` moves an approached (or related) firm to Enrich, Call, Mail, Dig
    deeper or contact research and the firm has no recontact mark; None otherwise."""
    moves = [k for k, vals in _APPROACH_MOVES if updates.get(k) in vals]
    if updates.get("contact_research_at"):
        moves.append("contact_research_at")
    if not moves:
        return None
    row = conn.execute("SELECT * FROM company_records WHERE domain = ?", (domain,)).fetchone()
    if row is None:
        return None
    cur = dict(row)
    if not [k for k in moves if cur.get(k) != updates.get(k)]:
        return None  # the same decision saved again
    try:
        logs = [dict(r) for r in conn.execute("SELECT at, channel, result FROM contact_log WHERE domain = ?", (domain,))]
    except sqlite3.Error:
        logs = []
    a = approach.assess(cur, approach.load_master(), logs)
    if not approach.blocks(a):
        return None
    return (
        f"{cur.get('full_name') or domain} was already approached: {a.short(safe=safe, n=2)}. "
        "Only Roman can clear it for another try."
    )


# ---------------------------------------------------------------------------
# Phase 2-only logins (Roman 10.12.2026: Chris sees the Taxonomy view, nothing of Phase 1)
# ---------------------------------------------------------------------------

# Suite logins with the full dashboard (Phase 1 + 2). Any other login behind Caddy is Phase 2 only
# (fail-closed). Local runs without Caddy have no login and keep the full dashboard.
_PHASE1_USERS_DEFAULT = "roman,team"

# What the Taxonomy view reads from a record (computed from the functions reachable from
# renderP2* / p2* / t2*; test_phase2_fields_cover_taxonomy_view keeps it in step) plus GF contact
# data and the scraped-text excerpt (Roman 10.12.2026). Letter drafts, HubSpot ids, notes and the
# other Phase 1 stamps stay on the server.
PHASE2_FIELDS: frozenset[str] = frozenset(
    {
        "briefaktion",
        "category",
        "city",
        "customer",
        "domain",
        "followup1_at",
        "followup2_at",
        "full_name",
        "gesellschafter_name",
        "gf_email",
        "gf_name",
        "gf_phone",
        "klass",
        "klass_mti",
        "klass_oem",
        "klass_role",
        "klass_role2",
        "klass_segment",
        "klass_taxo",
        "ma_count",
        "mti_sector",
        "out_reason",
        "outreach_sent_at",
        "outreach_status",
        "owner_name",
        "prio",
        "prio_taxo",
        "prio_v2",
        "prio_v2_hand",
        "review_comment",
        "review_decision",
        "review_set",
        "role_quote",
        "scraped_text",
        "segment_quote",
        "source",
        "taxo2_set_at",
        "taxo2_set_by",
        "taxo_cell",
        "taxo_flags",
        "taxo_set_by",
        "taxo_staff",
        "taxo_updated_at",
        # Actionable panel (Roman 11.12): the decision, register owners and size
        "act_decision",
        "act_note",
        "act_set_at",
        "act_set_by",
        "all_gesellschafter",
        "enriched_at",
        "gesellschafter_age",
        "gesellschafter_share_pct",
        "hrb_number",
        "is_pe_backed",
        "is_subsidiary",
        "ownership_reason",
        "parent_owners",
        "rechtsform",
        "revenue_tsd_eur",
        "site_phone",
        # the register entry behind the facts: number, court, link, what was searched (Roman 14.12)
        "register_info",
        "register_status",
        "impressum_name",
        "impressum_url",
        # Contact and Outreach steps (Roman 11.12): the Phase 1 contact and outreach fields
        "anrede",
        "followup_comment",
        # Funnel screen (Roman 11.12): one Notes field per firm, CRM 2025 comment, next step,
        # contact research request and what the register job stored
        "manual_note",
        "outreach_comment",
        "next_step",
        "next_step_at",
        "contact_research_at",
        "contact_research_by",
        "revenue_fy",
        "contact_name",
        "contact_role",
        "owner_email",
        "owner_phone",
        "owner_phone_kind",
        # Roman 15.12: best route per firm and its detail (contact_job.route_label / route_detail)
        "contact_route",
        "contact_route_detail",
        "contact_checked_at",  # the search ended: the panel offers the button again (Roman 16.12)
        "contact_prov",
        "contact_confidence",
        "contact_source",  # "phone: Lusha (mobile)": the panel names Lusha as the source (17.12)
        "lusha",  # when the firm was looked up in Lusha and what that gave (Roman 27.12)
        # Enriched panel (Roman 11.12): target owner, EBITDA band, address, region; record id (log rows)
        "target_owner",
        "ebitda_band",
        "red_flags",
        "street",
        "plz_ort",
        "region",
        "id",
        "revenue_year",
        "field_edits",
        # Funnel analysis (Roman 11.12): the master mirror (db.import_master), read only
        "in_master",
        "master_segment",
        "master_role",
        "master_prio",
        "master_stage_no",
        "master_stage",
        "master_approached",
        # Roman 15.12: approach master state (appr_proof is replaced by the safe text for Phase 2)
        "appr",
        "appr_proof",
        "appr_lines",
        "appr_contacts",
        "appr_phase",
        "appr_recontact",
    }
)
# What a Phase 2 login still gets of a deal firm (records.deal_firms): public facts, the classification and
# that it was approached. Everything else of the record (stage, status, notes, next step, figures) is empty,
# also any field added later that nobody puts on this list.
DEAL_PUBLIC_FIELDS: frozenset[str] = frozenset(
    {
        # identity, address, website, imprint and register
        "id", "domain", "full_name", "source", "street", "plz_ort", "city", "region", "rechtsform", "hrb_number",
        "scraped_text", "site_phone", "impressum_name", "impressum_url", "register_info", "register_status",
        "gesellschafter_name", "gesellschafter_share_pct", "gesellschafter_age", "all_gesellschafter",
        "parent_owners", "ownership_reason", "is_pe_backed", "is_subsidiary", "enriched_at",
        # contact data
        "anrede", "owner_name", "gf_name", "gf_email", "gf_phone", "contact_name", "contact_role", "owner_email",
        "owner_phone", "owner_phone_kind", "contact_route", "contact_route_detail", "contact_checked_at",
        "contact_prov", "contact_confidence", "contact_source", "contact_research_at", "contact_research_by", "lusha",
        # classification and review outcome
        "category", "customer", "klass", "klass_mti", "klass_oem", "klass_role", "klass_role2", "klass_segment",
        "klass_taxo", "mti_sector", "prio", "prio_taxo", "prio_v2", "prio_v2_hand", "taxo_cell", "taxo_flags",
        "role_quote", "segment_quote", "taxo_set_by", "taxo_updated_at", "taxo2_set_by", "taxo2_set_at",
        "review_set", "review_decision", "out_reason", "target_owner", "field_edits",
        "in_master", "master_segment", "master_role", "master_prio",
        # already approached: letter dates and the safe proof text, so nobody writes to the firm again
        "briefaktion", "outreach_sent_at", "followup1_at", "followup2_at", "master_approached",
        "appr", "appr_proof", "appr_lines", "appr_phase", "appr_contacts",
    }
)
# Contact and CRM fields a later Phase 2 step will write (the Phase 1 contact and outreach columns).
# NOT in PHASE2_PATCH_KEYS: Chris's write access to them is Roman's call when the step is wired
# (test_phase2_scope keeps them refused for a Phase 2 login until then).
PHASE2_CRM_FIELDS: frozenset[str] = frozenset(
    {
        "owner_name",
        "anrede",
        "gf_phone",
        "gf_email",
        "outreach_sent_at",
        "outreach_status",
        "followup1_at",
        "followup2_at",
        "followup_comment",
    }
)
# Funnel screen fields (Roman 11.12): Notes, CRM status buttons and follow-up dates, next step, the
# contact research request. A Phase 2 login works the whole funnel, so it may write these too.
PHASE2_FUNNEL_FIELDS: frozenset[str] = frozenset(
    {
        "manual_note",
        "outreach_status",
        "followup1_at",
        "followup2_at",
        "next_step",
        "next_step_at",
        "contact_research_at",
        "target_owner",
        "ebitda_band",
        "red_flags",
    }
) | frozenset(pipeline_db.FACT_FIELDS)  # Enriched facts edited inline (Roman 11.12)
# Keys a Phase 2 login may PATCH (the funnel's saves and undo)
PHASE2_PATCH_KEYS: frozenset[str] = (
    pipeline_db.TAXO_REVIEW_FIELDS
    | taxonomy_v2.TAXO2_FIELDS
    | taxonomy_v2.EXTRA_FIELDS
    | taxonomy_v2.ACT_FIELDS
    | PHASE2_FUNNEL_FIELDS
    | frozenset({"restore_taxo_set_by", "restore_taxo2_set_by", "restore_prio_v2_hand", "restore_field_edits"})
)


def _fit_rules() -> dict:
    """The thesis-fit rules as stored (profiles/taxonomy_v2.json) for the funnel's fit rules screen."""
    c = taxonomy_v2.config()
    return {
        k: c.get(k)
        for k in (
            "version",
            "matrix",
            "platform_min_staff",
            "one_axis_missing_prio",
            "soft_flags",
            "soft_flags_without_segment_evidence",
            "hard_out_reasons",
        )
    }


_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _check_funnel_value(updates: dict, actor: str) -> Optional[str]:
    """Validate and normalise the funnel fields in place; None when fine, else the error.

    outreach_status: a db.OUTREACH_STATUSES value or empty (NULL). next_step_at / follow-up dates:
    YYYY-MM-DD or empty. Notes and next step: text. contact_research_at: any truthy value asks for
    the research (server stamps now and the login into contact_research_at / _by), empty clears both.
    """
    if "outreach_status" in updates:
        v = updates["outreach_status"]
        v = v.strip() if isinstance(v, str) else v
        if v in (None, ""):
            updates["outreach_status"] = None
        elif v not in pipeline_db.OUTREACH_STATUSES:
            return f"outreach_status must be one of {', '.join(pipeline_db.OUTREACH_STATUSES)} or empty"
        else:
            updates["outreach_status"] = v
    for f in ("next_step_at", "followup1_at", "followup2_at"):
        if f in updates:
            v = updates[f]
            if v in (None, ""):
                updates[f] = None
            elif not isinstance(v, str) or not _ISO_DATE_RE.match(v.strip()[:10]) or not approach.norm_date(v.strip()[:10]):
                return f"{f} must be a date YYYY-MM-DD or empty"
            elif f == "next_step_at":
                updates[f] = v.strip()[:10]
    for f in ("next_step", "manual_note", "red_flags"):
        if f in updates:
            v = updates[f]
            if v is not None and not isinstance(v, str):
                return f"{f} must be text"
            if v is not None and len(v) > 5000:
                return f"{f} is too long"
            if f in ("manual_note", "red_flags") and v is not None:
                updates[f] = v.strip()  # '' stays '': an emptied note is not NULL (review_comment stays hidden)
            else:
                updates[f] = (v or "").strip() or None
    if "target_owner" in updates:
        v = updates["target_owner"]
        v = v.strip().lower() if isinstance(v, str) else v
        if v in (None, ""):
            updates["target_owner"] = None
        elif v not in pipeline_db.TARGET_OWNERS:
            return f"target_owner must be one of {', '.join(pipeline_db.TARGET_OWNERS)} or empty"
        else:
            updates["target_owner"] = v
        updates["target_owner_src"] = (
            actor  # picked in ALLEX: the master import never overwrites it
        )
    if "ebitda_band" in updates:
        v = updates["ebitda_band"]
        if v in (None, "", "Not set"):
            updates["ebitda_band"] = None
        elif v not in pipeline_db.EBITDA_BANDS:
            return f"ebitda_band must be one of {', '.join(pipeline_db.EBITDA_BANDS)} or empty"
    nums = {
        "ma_count": (0, 100000, int),
        "revenue_tsd_eur": (0, 10_000_000, float),
        "revenue_year": (1990, 2100, int),
        "gesellschafter_share_pct": (0, 100, float),
        "gesellschafter_age": (18, 100, int),
    }
    for f, (lo, hi, typ) in nums.items():
        if f in updates:
            v = updates[f]
            if v in (None, ""):
                updates[f] = None
                continue
            try:
                n = float(str(v).replace(",", "."))
            except ValueError:
                return f"{f} must be a number"
            if not lo <= n <= hi:
                return f"{f} must be between {lo} and {hi}"
            updates[f] = int(round(n)) if typ is int else n
    for f in (
        "gesellschafter_name",
        "gf_name",
        "gf_phone",
        "gf_email",
        "street",
        "plz_ort",
    ):
        if f in updates:
            v = updates[f]
            if v is not None and (not isinstance(v, str) or len(v) > 300):
                return f"{f} must be text"
            updates[f] = (v or "").strip() or None
    if "full_name" in updates:
        v = updates["full_name"]
        if not isinstance(v, str) or not v.strip() or len(v) > 300:
            return "full_name must be text and cannot be empty"
        updates["full_name"] = " ".join(v.split())
    if "contact_research_at" in updates:
        if updates["contact_research_at"]:
            updates["contact_research_at"] = datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%S"
            )
            updates["contact_research_by"] = actor
        else:
            updates["contact_research_at"] = None
            updates["contact_research_by"] = None
    return None


def _phase1_users() -> frozenset[str]:
    raw = os.environ.get("ALLEX_PHASE1_USERS", _PHASE1_USERS_DEFAULT)
    return frozenset(u.strip() for u in raw.split(",") if u.strip())


def scope_for(remote_user: Optional[str]) -> str:
    """'full' (Phase 1 + 2) or 'phase2' (Taxonomy view only) for a suite login."""
    remote = (remote_user or "").strip()
    if not remote:
        return "full"
    return "full" if remote in _phase1_users() else "phase2"


def _proxy_prefix(headers) -> str:
    """The site copy's link prefix. Fly ends TLS before Caddy, so X-Forwarded-Proto reaches us as http
    while the page is https and the browser blocks the links as mixed content (Roman 12.12, dengg-med.at).
    https when Fly or Caddy says so, else http. Always with a scheme: the copy carries the firm's own
    <base href>, so a scheme-relative link would take the firm site's scheme, not the page's."""
    proto = (headers.get("Fly-Forwarded-Proto") or headers.get("X-Forwarded-Proto") or "").lower()
    host = headers.get("X-Forwarded-Host") or headers.get("Host", "localhost")
    base = os.environ.get("BASE_PATH", "").rstrip("/")
    return f"{'https' if proto == 'https' else 'http'}://{host}{base}/api/site-proxy"


_WITH_ROMAN = "Roman handles this firm: it can't be changed from this login"


def _deal_view(rec: dict, names: list[str]) -> dict:
    """A deal firm's record as a Phase 2 login gets it: DEAL_PUBLIC_FIELDS, every other key empty, and the
    name without the deal's codename in brackets ("Muster GmbH (TIGER)")."""
    out = {k: v if k in DEAL_PUBLIC_FIELDS else None for k, v in rec.items()}
    codes = "|".join(re.escape(n) for n in names if n)
    if rec.get("appr_contacts"):
        out["appr_contacts"] = approach.deal_contacts(rec["appr_contacts"])
    out["full_name"] = re.sub(
        r"\s*\((?:[A-Z\u00c4\u00d6\u00dc]{3,}" + (f"|(?i:{codes})" if codes else "") + r")\)", "", rec.get("full_name") or ""
    )
    return out


def _deals(db_path: Path) -> dict[str, list[str]]:
    with get_connection(db_path) as conn:
        return deal_firms(conn)


def _phase2_payload(data: dict, deals: dict[str, list[str]]) -> dict:
    """The dashboard payload for a Phase 2 login: review-set firms only, Taxonomy fields only,
    no Phase 1 aggregates (empty values of the same type, so the page never breaks).
    `deals` = records.deal_firms: these firms come as _deal_view, without log text and talking points."""
    recs = [
        dict(
            {k: v for k, v in r.items() if k in PHASE2_FIELDS},
            # no LOI or deal wording for a Phase 2 login (sharing rule 08.12): the safe text
            # always replaces the full proof, also when it is empty
            **(
                {
                    "appr_proof": r.get("appr_safe") or "",
                    "appr_lines": r.get("appr_safe_lines") or [],
                    "appr_contacts": approach.safe_contacts(r.get("appr_contacts") or []),
                    "appr_recontact": "yes" if r.get("appr_recontact") else None,  # his words stay on Roman's page
                }
                if r.get("appr")
                else {}
            ),
        )
        for r in data.get("records", [])
        if r.get("review_set")
    ]
    recs = [_deal_view(r, deals[r["domain"]]) if r.get("domain") in deals else r for r in recs]
    doms = {r.get("domain") for r in recs}
    last = data.get("last_edited_domain") or ""
    return {
        "records": recs,
        "funnel": {},
        "klass_counts": {},
        "d_reasons": [],
        "source_quality": [],
        "size_dist": [],
        "age_dist": [],
        "briefaktion_counts": [],
        "outreach_breakdown": {},
        "dropoff": {"stages": [], "total": 0},
        "required_fields": data.get("required_fields", []),
        "approach_master": data.get("approach_master") or {},
        "last_edited_domain": last if last in doms and last not in deals else "",
        "review_research": {
            d: v for d, v in (data.get("review_research") or {}).items() if d in doms
        },
        "review_register": {
            d: v for d, v in (data.get("review_register") or {}).items() if d in doms
        },
        "talking_points": {
            d: v for d, v in (data.get("talking_points") or {}).items() if d in doms and d not in deals
        },
        "contact_log": {
            # a deal firm: that and when someone called or wrote, not what came of it, and no meeting
            d: [
                {**e, "result": "Contacted", "note": None}
                for e in v
                if e["channel"] in ("Call", "Mail", "Letter")
            ]
            if d in deals
            else v
            for d, v in (data.get("contact_log") or {}).items()
            if d in doms
        },
        "funnel_events": {
            d: [e for e in v if e["field"] in DEAL_PUBLIC_FIELDS] if d in deals else v
            for d, v in (data.get("funnel_events") or {}).items()
            if d in doms
        },
        "batches": data.get("batches") or [],  # review-set firms only, as every save checks
        "register_events": {
            d: v for d, v in (data.get("register_events") or {}).items() if d in doms
        },
    }


_SITE_PHONE_RE = None


def _national(number: str) -> str:
    import re

    return re.sub(r"^(?:00)?49(?=\d{5})|^0+", "", re.sub(r"\D", "", number.replace("(0)", "")))


def _one_number(found: str, after: str) -> str:
    """The first whole number in ``found``: it ends where a second number, "\u2013 24h" or a postcode with its city starts."""
    import re

    for m in re.finditer(r"\s*[/\u2013]\s*|\s+", found):
        head, rest = found[: m.start()], found[m.end() :]
        if len(_national(head)) < 7:
            continue
        second = len(re.sub(r"\D", "", rest)) >= 7
        hours = "\u2013" in m.group() and (
            not re.fullmatch(r"\d{1,4}", rest) or re.match(r"\s*(?:h\b|std|stunden|uhr|:)", after, re.I)
        )
        city = re.fullmatch(r"\d{5}", rest) and re.match(
            r"\s+(?!Fax|Tel|Mobil|E-?[Mm]ail|Mail|Web|Www)[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df]{2}", after
        )
        if second or hours or city:
            return head
    return found


def site_phone(text: Optional[str]) -> Optional[str]:
    """First phone number after a Telefon / Tel. / Fon / Phone label in website text, or None. A number cut off after
    its area code ("+49 (0) 421" before a dash the pattern did not know) is none: the next one counts (27.12)."""
    import re

    global _SITE_PHONE_RE
    if _SITE_PHONE_RE is None:
        _SITE_PHONE_RE = re.compile(
            r"(?:Telefon|Tel\.?|Fon|Phone)\s*[:.]?\s*((?:\+|00)?\d[\d \xa0/().\-\u2013]{5,}\d)",
            re.I,
        )
    for m in _SITE_PHONE_RE.finditer(text or ""):
        number = _one_number(m.group(1), text[m.end() : m.end() + 16])
        if 7 <= len(_national(number)) <= 13:
            return " ".join(number.split())
    return None


def lusha_state(conn: sqlite3.Connection) -> dict[str, str]:
    """{domain: when it was last looked up in Lusha}; {} before the first paid lookup created the table."""
    try:
        return dict(conn.execute("SELECT domain, MAX(at) FROM lusha_calls GROUP BY domain").fetchall())
    except sqlite3.OperationalError:
        return {}


def lusha_found(d: dict) -> list[str]:
    """What the Lusha lookup of a firm left in the record: "mail", "phone", both or nothing usable."""
    try:
        detail = json.loads(d.get("contact_route_detail") or "{}")
    except (ValueError, TypeError):
        detail = {}
    detail = detail if isinstance(detail, dict) else {}
    line = detail.get("phone_kind") == "direct" and not detail.get("phone_url")  # a line from their website has its page
    return [w for w, ok in (("mail", str(d.get("contact_confidence") or "").startswith("found in Lusha")),
                            ("phone", "phone: Lusha" in str(d.get("contact_source") or "") or line)) if ok]


def register_info(row: sqlite3.Row) -> Optional[dict]:
    """The register entry of a firm for the panels: id (link), name, number and court, every owner with share and
    age (and who is behind a holding), the directors, the filed years, the register's estimates. Without an entry:
    the name that was searched, and ``due`` when the firm's name was corrected after that search. None = nothing
    pulled yet."""
    from src.pipeline import imprint

    def dicts(x: object) -> list[dict]:
        return [d for d in x if isinstance(d, dict)] if isinstance(x, list) else []

    def tree(x: object) -> list[dict]:
        return [{**o, "owners": tree(o.get("owners"))} if o.get("owners") else o for o in dicts(x)]

    try:
        reg = json.loads(row["register_json"] or "{}")
    except (ValueError, TypeError):
        reg = {}
    if not isinstance(reg, dict) or not (reg or row["register_status"]):
        return None
    e = reg.get("entry") if isinstance(reg.get("entry"), dict) else {}
    out = {k: e.get(k) for k in ("name", "type", "number", "court", "active")}
    cid = reg.get("company_id") if isinstance(reg.get("company_id"), str) else None
    m = re.match(r"DE-(HR[AB]|GnR|PR|VR)-[^-]+-(\d+)", cid or "")
    if m and not out["number"]:
        out["type"], out["number"] = m.group(1), m.group(2)
    out["id"] = cid
    out["at"] = reg.get("fetched_at")
    if cid:
        out["founded"] = reg.get("founded")
        out["owners"] = tree(reg.get("owners")) or None
        out["directors"] = dicts(reg.get("managing_directors")) or None
        out["estimates"] = reg.get("estimates") if isinstance(reg.get("estimates"), dict) else None
        out["years"] = [
            f for f in dicts(reg.get("financials"))
            if any(f.get(k) is not None for k in ("employees", "revenue_eur", "ebitda_eur", "equity_eur", "balance_sheet_total_eur"))
        ][:3] or None
        out["pending"] = reg.get("financials_pending")  # figures and directors not asked for yet
        g = re.match(r"group-owned:\s*([^(]+)", str(reg.get("owner_reason") or ""))  # set by the look-through, stop list applied
        out["group"] = g.group(1).strip() if g else None
    else:
        queries = reg.get("queries") if isinstance(reg.get("queries"), list) else []
        out["query"] = next((q for q in queries if isinstance(q, str)), None)
        out["foreign"] = bool(reg.get("foreign")) or None
        out["due"] = (imprint.retry_due(row) and not reg.get("foreign")) or None
    return {k: v for k, v in out.items() if v not in (None, "")}


def _review_register(records: list[dict]) -> dict:
    from src.pipeline.review import load_review_register

    doms = [r["domain"] for r in records if r.get("review_set") and r.get("domain")]
    try:
        return load_review_register(doms) if doms else {}
    except Exception as exc:  # a read-only extra; never break the dashboard
        logger.warning("review register lookup failed: %s", exc)
        return {}


def _talking_points(records: list[dict]) -> dict:
    from src.pipeline.review import load_talking_points

    try:
        return load_talking_points([r["domain"] for r in records if r.get("review_set") and r.get("domain")])
    except Exception as exc:  # a read-only extra; never break the dashboard
        logger.warning("talking points lookup failed: %s", exc)
        return {}


def _review_research(records: list[dict]) -> dict:
    from src.pipeline.review import load_review_research

    doms = [r["domain"] for r in records if r.get("review_set") and r.get("domain")]
    if not doms:
        return {}
    try:
        return load_review_research(doms)
    except Exception as exc:  # research is a read-only extra; never break the dashboard
        logger.warning("review research lookup failed: %s", exc)
        return {}


# ---------------------------------------------------------------------------
# Logo helper
# ---------------------------------------------------------------------------


def _load_logo_b64(logo_path: Path) -> str:
    """Return base64-encoded PNG as data URI, or empty string if file missing."""
    if not logo_path.exists():
        return ""
    data = base64.b64encode(logo_path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{data}"


# ---------------------------------------------------------------------------
# Changelog parser
# ---------------------------------------------------------------------------


import re as _re


def _parse_latest_changelog() -> dict:
    """The newest ALLEX entry of suite/CHANGELOG.md for the What's new popup (Roman 17.12: "include the popup with
    the changelog again"; the ALLEX changelog it read was merged into the suite changelog on 13.11).

    Returns {"version": "v2.1.53", "date": "2026-12-17", "sections": {"A call or mail ...": [...], ...}}: the first
    entry with an "ALLEX" section, only its ALLEX sections, their titles without "ALLEX — ".
    """
    changelog_path = Path(__file__).resolve().parents[3] / "suite" / "CHANGELOG.md"  # in the image: /app/suite
    empty = {"version": DASHBOARD_VERSION, "date": "", "sections": {}}
    try:
        text = changelog_path.read_text(encoding="utf-8")
    except (FileNotFoundError, IndexError):
        return empty
    heads = list(_re.finditer(r"^## (.+)", text, _re.MULTILINE))
    for i, head in enumerate(heads):
        block = text[head.end() : heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        sections: dict[str, list[str]] = {}
        current = None
        for line in block.splitlines():
            sec = _re.match(r"^### (.+)", line)
            if sec:
                title = sec.group(1).strip()
                current = _re.sub(r"^ALLEX\s*[—–-]\s*", "", title) if title.startswith("ALLEX") else None
                if current is not None:
                    sections[current] = []
            elif current is not None and line.strip().startswith("- "):
                sections[current].append(line.strip()[2:])
        if not any(sections.values()):
            continue
        parts = _re.split(r"\s*[—–]\s*", head.group(1).strip(), maxsplit=1)
        date = _re.sub(r"\s*\(.*\)\s*$", "", parts[1]).strip() if len(parts) > 1 else ""
        return {"version": parts[0].strip(), "date": date, "sections": sections}
    return empty


# ---------------------------------------------------------------------------
# HTML builder
# ---------------------------------------------------------------------------


def _payload_json(data: dict) -> str:
    """JSON for the embedded page data and /api/data.

    Records are serialised without null fields: 58% of the 74 columns are null per record, and the
    repeated key names + nulls were half of the payload on the 512 MB prod machine (2026-09-22). The
    JS reads fields as `r.x || ''` / `r.x == null`, so a missing key behaves like null.
    """
    slim = dict(data)
    slim["records"] = [
        {k: v for k, v in r.items() if v is not None} for r in data.get("records", [])
    ]
    return json.dumps(slim, ensure_ascii=False, default=str)


def _build_html(
    data: dict,
    serve_mode: bool,
    logo_b64: str = "",
    hubspot_portal_id: int = 0,
    scope: str = "full",
) -> str:
    """Build self-contained HTML dashboard from template file.

    serve_mode=True: JS uses fetch('/api/data') for live data and enables write-back.
    serve_mode=False: JS reads from embedded JSON constant (read-only).
    Template: src/pipeline/templates/dashboard.html
    """
    from src.pipeline.region_lookup import load_region_mapping

    template_path = Path(__file__).parent / "templates" / _template_name()
    template = template_path.read_text(encoding="utf-8")

    # '<' escaped: a record value such as "</script>" must never close the inline script
    data_json = _payload_json(data).replace("<", "\\u003c")
    logo_img = (
        f'<img class="header-logo" src="{logo_b64}" alt="ALLEX">' if logo_b64 else ""
    )

    # Build region mapping JS constant {city_lower: {region, region_prep}}
    mapping_js = {
        city: {"region": region, "region_prep": region_prep}
        for city, (region, region_prep) in load_region_mapping().items()
    }
    region_mapping_json = json.dumps(mapping_js, ensure_ascii=False)

    # Load letter template from config file
    letter_template_path = (
        Path(__file__).parent.parent / "config" / "letter_template.html"
    )
    try:
        letter_template_raw = letter_template_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        letter_template_raw = (
            "<p>Letter template not found at src/config/letter_template.html</p>"
        )
    # Escape for JS string embedding (backslash, backtick, newlines)
    if scope == "phase2":  # the Serienbrief template is Phase 1 material
        letter_template_raw = ""
    letter_template_js = (
        letter_template_raw.replace("\\", "\\\\")
        .replace("`", "\\`")
        .replace("${", "\\${")
    )

    version_str = f"[DEV] {DASHBOARD_VERSION}" if _USE_DEV else DASHBOARD_VERSION
    badge_text = f"{'LIVE' if serve_mode else 'STATIC'} · {version_str}"

    release_notes_json = json.dumps(
        _parse_latest_changelog(), ensure_ascii=False
    ).replace("<", "\\u003c")

    # BASE_PATH is injected by supervisord (e.g. "/allex"). Caddy strips the
    # prefix before proxying, so the browser must include it in every API call.
    api_base = os.environ.get("BASE_PATH", "").rstrip("/")

    html = (
        template.replace("__CI_TOKENS__", _ci_tokens_style())
        .replace(
            "__OUT_REASONS_JSON__",
            json.dumps(list(pipeline_db.OUT_REASONS), ensure_ascii=False),
        )
        .replace(
            "__OUT_REASON_GROUP_JSON__",
            json.dumps(pipeline_db.OUT_REASON_GROUP, ensure_ascii=False),
        )
        .replace(
            "__TAXO2_JSON__",
            json.dumps(taxonomy_v2.client_config(), ensure_ascii=False),
        )
        .replace("__FIT_RULES_JSON__", json.dumps(_fit_rules(), ensure_ascii=False))
        .replace("__SERVE_MODE_JS__", "true" if serve_mode else "false")
        .replace("__LIVE_BADGE__", badge_text)
        .replace("__DATE_STR__", date.today().isoformat())
        .replace("__LOGO_IMG__", logo_img)
        .replace("__HUBSPOT_PORTAL_ID__", str(hubspot_portal_id))
        .replace("__REGION_MAPPING_JSON__", region_mapping_json)
        .replace("__LETTER_TEMPLATE__", letter_template_js)
        .replace("__RELEASE_NOTES_JSON__", release_notes_json)
        .replace("__API_BASE__", api_base)
        .replace("__ALLEX_SCOPE__", scope)
        # last: record values must never be read as placeholders
        .replace("__DATA_JSON__", data_json)
    )
    return html


# ---------------------------------------------------------------------------
# HTTP request handler (serve mode)
# ---------------------------------------------------------------------------


class _DashboardHandler(http.server.BaseHTTPRequestHandler):
    """HTTP request handler for --serve mode."""

    # Set by dashboard_cmd before starting server
    _db_path: Path = settings.PIPELINE_DB_PATH
    _html_content: str = ""
    _source_filter: str | None = None
    _logo_b64: str = ""
    _hubspot_portal_id: int = 0

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        logger.debug("HTTP %s", format % args)

    def _send_auth_challenge(self) -> None:
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="ALLEX Dashboard"')
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _scope(self) -> str:
        return scope_for(self.headers.get("X-Remote-User"))

    def _in_review_set(self, domain: str, exact: bool = False) -> bool:
        """The firm sits in a Phase 2 review set: exact stored domain (PATCH), or with or without
        www. (site view, where the domain arrives normalised)."""
        d = (domain or "").strip()
        if exact:
            sql, params = "domain = ?", (d,)
        else:
            low = d.lower()
            bare = low[4:] if low.startswith("www.") else low
            sql, params = "LOWER(domain) IN (?, ?)", (bare, "www." + bare)
        try:
            with get_connection(self.__class__._db_path) as conn:
                row = conn.execute(
                    f"SELECT 1 FROM company_records WHERE {sql} AND COALESCE(review_set, '') != ''",
                    params,
                ).fetchone()
            return row is not None
        except Exception as exc:  # fail closed
            logger.warning("review-set check failed for %s: %s", domain, exc)
            return False

    def _phase2_may_write(self, domain: str) -> bool:
        """A Phase 2 login changes firms of a review set, but no deal firm: it does not see what is stored there."""
        if not self._in_review_set(domain, exact=True):
            return False
        try:
            return domain.strip() not in _deals(self.__class__._db_path)
        except sqlite3.Error as exc:  # fail closed
            logger.warning("deal check failed for %s: %s", domain, exc)
            return False

    def _phase2_forbid(self, what: str) -> bool:
        """403 and True when a Phase 2 login asks for a Phase 1 surface."""
        if self._scope() != "phase2":
            return False
        self._json_error(403, f"{what} is not part of the Phase 2 view")
        return True

    def _actor(self, client_actor: Optional[str]) -> str:
        """Who made this change. Behind the suite, Caddy sets X-Remote-User from the basic-auth login
        (overwriting any client value), and that wins over the browser's stored choice; local runs
        without Caddy keep the client-sent actor (10.12.2026, logins beyond Roman)."""
        remote = (self.headers.get("X-Remote-User") or "").strip()
        if remote:
            return remote
        return client_actor or "unknown"

    def _check_auth(self) -> bool:
        """Verify HTTP Basic Auth. If AUTH_USER/AUTH_PASS env vars are unset, allow all (local dev)."""
        user = os.environ.get("AUTH_USER", "")
        password = os.environ.get("AUTH_PASS", "")
        if not user or not password:
            return True
        auth_header = self.headers.get("Authorization", "")
        if not auth_header.startswith("Basic "):
            self._send_auth_challenge()
            return False
        try:
            decoded = base64.b64decode(auth_header[6:]).decode("utf-8")
            req_user, req_pass = decoded.split(":", 1)
        except Exception:
            self._send_auth_challenge()
            return False
        if req_user != user or req_pass != password:
            self._send_auth_challenge()
            return False
        return True

    def _json_error(self, code: int, message: str) -> None:
        body = json.dumps({"error": message}, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if not self._check_auth():
            return
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            self._serve_html()
        elif path == "/api/me":
            # the suite login behind Caddy, null locally; the UI shows it and stops offering the toggle
            remote = (self.headers.get("X-Remote-User") or "").strip() or None
            body = json.dumps({"user": remote, "scope": self._scope()}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/data":
            self._serve_data()
        elif path.startswith("/api/activity"):
            qs = parse_qs(parsed.query)
            domain_filter = qs.get("domain", [None])[0]
            if self._scope() == "phase2":  # history holds notes and letter drafts
                self._json_error(403, "the change log is not part of the Phase 2 view")
                return
            limit = int(qs.get("limit", ["100"])[0])
            db_path = self.__class__._db_path
            try:
                with get_connection(db_path) as conn:
                    if domain_filter:
                        rows = conn.execute(
                            "SELECT id, domain, actor, field, old_value, new_value, changed_at "
                            "FROM activity_log WHERE domain = ? ORDER BY changed_at DESC LIMIT ?",
                            (domain_filter, limit),
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            "SELECT id, domain, actor, field, old_value, new_value, changed_at "
                            "FROM activity_log ORDER BY changed_at DESC LIMIT ?",
                            (limit,),
                        ).fetchall()
                entries = [dict(r) for r in rows]
            except Exception as exc:
                logger.warning("activity_log query failed: %s", exc)
                entries = []
            content = json.dumps(entries, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        elif path in ("/api/site-mode", "/api/site-proxy"):
            qs = parse_qs(parsed.query)
            self._serve_site(
                path,
                qs.get("domain", [""])[0],
                qs.get("url", [""])[0],
                warm=qs.get("warm", [""])[0] == "1",
            )
        elif path == "/api/export-leadliste":
            if not self._phase2_forbid("the lead list export"):
                self._export_leadliste(parsed)
        elif path == "/api/export-briefmarken":
            if not self._phase2_forbid("the Briefmarken export"):
                self._export_briefmarken(parsed)
        elif path == "/api/export-vmaster":
            self._export_vmaster(parsed)
        else:
            self._json_error(404, "Not found")

    def do_PATCH(self) -> None:
        if not self._check_auth():
            return
        parsed = urlparse(self.path)
        parts = parsed.path.strip("/").split("/")
        # /api/company/{domain} — single record
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "company":
            domain = parts[2]
            self._patch_company(domain)
        # /api/batch — multiple records
        elif len(parts) == 2 and parts[0] == "api" and parts[1] == "batch":
            if not self._phase2_forbid("batch editing"):
                self._patch_batch()
        else:
            self._json_error(404, "Not found")

    def do_DELETE(self) -> None:
        """DELETE /api/contact-log/<id> {restore: {outreach_status, followup1_at, followup2_at}}: undo
        of the newest log row of a firm (the funnel's Undo after a logged result)."""
        if not self._check_auth():
            return
        parts = urlparse(self.path).path.strip("/").split("/")
        if parts[:2] == ["api", "custom-batches"]:
            self._custom_batch(parts[2:], delete=True)
            return
        if not (
            len(parts) == 3
            and parts[:2] == ["api", "contact-log"]
            and parts[2].isdigit()
        ):
            self._json_error(404, "Not found")
            return
        try:
            payload = self._read_body()
        except (json.JSONDecodeError, ValueError):
            self._json_error(400, "Invalid JSON body")
            return
        if payload is None:
            return
        restore = payload.get("restore") if isinstance(payload, dict) else None
        restore = {
            k: v
            for k, v in (restore if isinstance(restore, dict) else {}).items()
            if k in ("outreach_status", "followup1_at", "followup2_at")
        }
        actor = self._actor(parse_qs(urlparse(self.path).query).get("actor", [None])[0])
        err = _check_funnel_value(restore, actor)
        if err:
            self._json_error(400, err)
            return
        row_id = int(parts[2])
        try:
            with get_connection(self.__class__._db_path) as conn:
                conn.execute("BEGIN IMMEDIATE")  # the status check and the restore in one write transaction
                row = conn.execute(
                    "SELECT domain FROM contact_log WHERE id = ?", (row_id,)
                ).fetchone()
                if row is None:
                    self._json_error(404, "This entry is gone already")
                    return
                domain = row["domain"]
                if self._scope() == "phase2" and not self._phase2_may_write(domain):
                    self._json_error(403, _WITH_ROMAN)
                    return
                newest = conn.execute(
                    "SELECT id, result, at FROM contact_log WHERE domain = ? ORDER BY at DESC, id DESC LIMIT 1",
                    (domain,),
                ).fetchone()
                if newest["id"] != row_id:
                    self._json_error(
                        409, "Only the newest entry of a firm can be undone"
                    )
                    return
                # restore only while the firm still has the status this row set; a later change by
                # someone else (or a Note, which sets none) is never overwritten (review 11.12)
                row_status = pipeline_db.CONTACT_RESULT_STATUS.get(newest["result"])
                now_status = conn.execute(
                    "SELECT outreach_status FROM company_records WHERE domain = ?", (domain,)
                ).fetchone()
                if row_status is None or now_status is None or now_status[0] != row_status:
                    restore = {}
                if "outreach_status" in restore:
                    # the status before this row is the one the activity log holds, not the page's guess: a row
                    # that changed nothing (Reached on a firm already Reached) restores nothing (review 23.12)
                    change = conn.execute(
                        "SELECT old_value, new_value, changed_at FROM activity_log"
                        " WHERE domain = ? AND field = 'outreach_status' ORDER BY id DESC LIMIT 1",
                        (domain,),
                    ).fetchone()
                    if change and change["new_value"] == row_status and change["changed_at"] >= newest["at"]:
                        restore["outreach_status"] = change["old_value"]
                    else:
                        del restore["outreach_status"]
                conn.execute("DELETE FROM contact_log WHERE id = ?", (row_id,))
                log_activity(conn, domain, actor, "contact_log", f"#{row_id}", None)
                for f, v in restore.items():
                    old = conn.execute(
                        f"SELECT {f} FROM company_records WHERE domain = ?", (domain,)
                    ).fetchone()
                    if old is not None and old[0] != v:
                        conn.execute(
                            f"UPDATE company_records SET {f} = ? WHERE domain = ?",
                            (v, domain),
                        )
                        log_activity(conn, domain, actor, f, old[0], v)
                rec = dict(
                    conn.execute(
                        "SELECT outreach_status, followup1_at, followup2_at, next_step_at FROM company_records WHERE domain = ?",
                        (domain,),
                    ).fetchone()
                )
        except sqlite3.Error as exc:
            logger.warning("contact-log undo failed for #%s: %s", row_id, exc)
            self._json_error(503, "Database busy, please retry")
            return
        body = json.dumps({"ok": True, "record": rec}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _post_owner_lookup(self) -> None:
        """{domain, id, name}: who owns this shareholder, asked in OpenRegister (paid, 10 or 11 credits, cache first)."""
        from src.pipeline import register_job
        from src.pipeline.openregister_client import OpenRegisterClient

        try:
            data = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4000)) or b"{}")
            domain, owner_id, name = (str(data.get(k) or "").strip()[:200] for k in ("domain", "id", "name"))
        except (ValueError, AttributeError):
            self._json_error(400, "bad request")
            return
        if not domain or not (owner_id or name) or not self._in_review_set(domain, exact=True):
            self._json_error(404, "firm not found")
            return
        if self._scope() == "phase2" and not self._phase2_may_write(domain):
            self._json_error(403, _WITH_ROMAN)
            return
        db = Path(self.__class__._db_path)
        cache = Path(os.environ.get("OPENREGISTER_CACHE_PATH") or db.parent / "openregister_cache.db")
        with _LOOKUP_LOCK:  # one paid call at a time: a double click reads the first answer from the cache
            client = OpenRegisterClient(cache_path=cache, dry_run=False, cap=register_job.LOOKUP_CAP, delay_s=0)
            try:
                if not settings.OPENREGISTER_API_KEY:
                    client.dry_run = True  # answers paid for already still come
                elif client.spent_today() >= register_job.LOOKUP_DAILY:
                    self._json_error(429, f"Daily limit of {register_job.LOOKUP_DAILY} credits for look-ups reached")
                    return
                out = register_job.lookup_owner(db, domain, owner_id or None, name, self._actor(data.get("actor")), client)
            except register_job.LookupRefused as exc:
                self._json_error(409, str(exc))
                return
            except register_job.DryRunMiss:
                self._json_error(503, "OpenRegister is not connected on this server yet")
                return
            except sqlite3.Error as exc:
                logger.warning("owner look-up failed for %s: %s", domain, exc)
                self._json_error(503, "Database busy, please retry")
                return
            finally:
                client.close()
        with sqlite3.connect(db, timeout=10) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM company_records WHERE domain = ?", (domain,)).fetchone()
        body = json.dumps({**out, "record": {**out["fields"], "register_info": register_info(row)}}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        if not self._check_auth():
            return
        if urlparse(self.path).path.rstrip("/") == "/api/contact-log":
            self._post_contact_log()  # the funnel's call / mail log: Phase 2 logins too
            return
        if urlparse(self.path).path.rstrip("/") == "/api/owner-lookup":
            self._post_owner_lookup()  # the button next to a corporate owner: Phase 2 logins too
            return
        if urlparse(self.path).path.strip("/").split("/")[:2] == ["api", "custom-batches"]:
            self._custom_batch(urlparse(self.path).path.strip("/").split("/")[2:])  # Phase 2 logins too
            return
        if self._phase2_forbid("this action"):  # every other POST is a Phase 1 tool
            return
        parsed = urlparse(self.path)
        parts = parsed.path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "compliment":
            self._post_compliment(parts[2])
        elif len(parts) == 2 and parts[0] == "api" and parts[1] == "ingest-domain":
            self._post_ingest_domain()
        elif len(parts) == 2 and parts[0] == "api" and parts[1] == "export-pdf":
            self._post_export_pdf()
        elif len(parts) == 3 and parts[0] == "api" and parts[1] == "re-enrich":
            self._post_re_enrich(parts[2])
        elif len(parts) == 3 and parts[0] == "api" and parts[1] == "resolve-parent":
            self._post_resolve_parent(parts[2])
        elif len(parts) == 2 and parts[0] == "api" and parts[1] == "batch-send":
            self._post_batch_send()
        else:
            self._json_error(404, "Not found")

    def _serve_html(self) -> None:
        if self._scope() == "phase2":
            # built per request from the Phase 2 payload; the cached page embeds every record
            data = _phase2_payload(
                _load_data(
                    self.__class__._db_path,
                    source_filter=getattr(self.__class__, "_source_filter", None),
                ),
                _deals(self.__class__._db_path),
            )
            content = _build_html(
                data,
                serve_mode=True,
                logo_b64=self.__class__._logo_b64,
                hubspot_portal_id=self.__class__._hubspot_portal_id,
                scope="phase2",
            ).encode("utf-8")
        elif _USE_DEV:
            # Hot-reload: re-read template from disk on every request
            data = _load_data(
                self.__class__._db_path,
                source_filter=self.__class__._source_filter,
            )
            html = _build_html(
                data,
                serve_mode=True,
                logo_b64=self.__class__._logo_b64,
                hubspot_portal_id=self.__class__._hubspot_portal_id,
            )
            content = html.encode("utf-8")
        else:
            content = self.__class__._html_content.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def _serve_data(self) -> None:
        try:
            data = _load_data(
                self.__class__._db_path,
                source_filter=getattr(self.__class__, "_source_filter", None),
            )
            if self._scope() == "phase2":
                data = _phase2_payload(data, _deals(self.__class__._db_path))
            content = _payload_json(data).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(content)
        except Exception as exc:
            logger.exception("Error loading data: %s", exc)
            self._json_error(500, "Internal server error")

    def _export_leadliste(self, parsed) -> None:
        """GET /api/export-leadliste?batch=BA8&all=0 — .xlsx Serienbrief data source."""
        import io as _io  # noqa: PLC0415

        import openpyxl  # noqa: PLC0415
        from openpyxl.styles import Alignment, Font, PatternFill  # noqa: PLC0415
        from openpyxl.utils import get_column_letter  # noqa: PLC0415

        qs = parse_qs(parsed.query)
        batch = qs.get("batch", [None])[0] or None
        export_all = qs.get("all", ["0"])[0] == "1"
        db_path = self.__class__._db_path

        _BATCH_ORDER = [
            "BA1",
            "BA2",
            "BA3",
            "BA4",
            "BA5",
            "BA6",
            "BA7",
            "BA8",
            "testbatch",
        ]
        _COLS = [
            ("# (ID)", "_ref_id"),
            ("Name", "full_name"),
            ("Domain", "domain"),
            ("Beschreibung", "reasoning"),
            ("Klass", "klass"),
            ("Priorität", "prio"),
            ("Batch", "briefaktion"),
            ("Freigabe", "approved_for_sendout"),
            ("Anrede", "anrede"),
            ("Salutation", "salutation"),
            ("Ansprechpartner", "owner_name"),
            ("Firmenname Briefkopf", "full_name"),
            ("Name Überschrift", "name_ueberschrift"),
            ("Name Absatz 1", "name_absatz_1"),
            ("Name Absatz 3", "name_absatz_3"),
            ("Straße", "street"),
            ("PLZ Ort", "plz_ort"),
            ("Stadt", "city"),
            ("Region", "region"),
            ("Region Brief", "region_prep"),
            ("Kompliment 1", "compliment_draft"),
            ("Kompliment 2", "compliment_2"),
            ("Leistung 1", "leistung_text"),
            ("Leistung 2", "leistung_absatz_2"),
            ("Mehrwerte", "mehrwerte"),
        ]

        def _bi(ba):
            try:
                return _BATCH_ORDER.index(ba)
            except ValueError:
                return 999

        try:
            with get_connection(db_path) as conn:
                all_refs = conn.execute(
                    "SELECT domain, briefaktion FROM company_records"
                ).fetchall()
                q = "SELECT * FROM company_records WHERE 1=1"
                params: list = []
                if batch:
                    q += " AND briefaktion = ?"
                    params.append(batch)
                if not export_all:
                    q += " AND approved_for_sendout = 1"
                rows = conn.execute(q, params).fetchall()
        except Exception as exc:
            logger.error("export-leadliste DB error: %s", exc)
            self._json_error(500, "Internal server error")
            return

        sorted_refs = sorted(
            all_refs, key=lambda r: (_bi(r["briefaktion"] or ""), r["domain"] or "")
        )
        ref_map = {r["domain"]: i + 1 for i, r in enumerate(sorted_refs)}

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = batch or "Export"

        hdr_fill = PatternFill("solid", fgColor="1A6B6B")
        hdr_font = Font(bold=True, color="FFFFFF")
        hdr_align = Alignment(horizontal="left", vertical="center")

        for ci, (header, _) in enumerate(_COLS, 1):
            c = ws.cell(row=1, column=ci, value=header)
            c.font = hdr_font
            c.fill = hdr_fill
            c.alignment = hdr_align

        for ri, r in enumerate(rows, 2):
            for ci, (_, field) in enumerate(_COLS, 1):
                if field == "_ref_id":
                    val = ref_map.get(r["domain"], "")
                elif field == "approved_for_sendout":
                    val = "Ja" if r[field] else "Nein"
                elif field in ("name_ueberschrift", "name_absatz_1", "name_absatz_3"):
                    val = r[field] if r[field] else (r["full_name"] or "")
                else:
                    val = r[field] if r[field] is not None else ""
                ws.cell(row=ri, column=ci, value=val)

        for ci, (header, _) in enumerate(_COLS, 1):
            ws.column_dimensions[get_column_letter(ci)].width = max(len(header) + 4, 14)

        buf = _io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        content = buf.read()

        scope = "alle" if export_all else "freigegeben"
        fname = f"leadliste_{batch or 'alle'}_{scope}.xlsx"

        self.send_response(200)
        self.send_header(
            "Content-Type",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def _export_vmaster(self, parsed) -> None:
        """GET /api/export-vmaster?set=vMaster&all=0 — Phase 2 master columns as .xlsx (Taxonomy view)."""
        from src.pipeline.review import vmaster_xlsx_bytes  # noqa: PLC0415

        qs = parse_qs(parsed.query)
        review_set = (qs.get("set", ["vMaster"])[0] or "vMaster").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", review_set):
            self._json_error(400, "Bad 'set' parameter")
            return
        export_all = qs.get("all", ["0"])[0] == "1"
        try:
            view = None
            if self._scope() == "phase2":
                deals = _deals(self.__class__._db_path)

                def view(rec: dict) -> dict:
                    return _deal_view(rec, deals[rec["domain"]]) if rec["domain"] in deals else rec

            n, content = vmaster_xlsx_bytes(
                review_set, self.__class__._db_path, reviewed_only=not export_all, view=view
            )
        except Exception as exc:
            logger.exception("export-vmaster error: %s", exc)
            self._json_error(500, "Internal server error")
            return
        if n == 0:
            self._json_error(
                404,
                f"No {'firms' if export_all else 'reviewed firms'} in set {review_set}",
            )
            return
        fname = f"{datetime.now().strftime('%y%m%d')}_{review_set}_{'all' if export_all else 'reviewed'}.xlsx"
        self.send_response(200)
        self.send_header(
            "Content-Type",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def _export_briefmarken(self, parsed) -> None:
        """GET /api/export-briefmarken?batch=BA8 — Deutsche Post Briefmarken CSV."""
        import tempfile as _tmpfile  # noqa: PLC0415

        from src.pipeline.export_briefmarken import export_briefmarken  # noqa: PLC0415

        qs = parse_qs(parsed.query)
        batch = qs.get("batch", [None])[0]
        if not batch:
            self._json_error(400, "Missing 'batch' parameter")
            return
        db_path = self.__class__._db_path
        try:
            tmp_dir = Path(_tmpfile.mkdtemp())
            out_path = tmp_dir / f"briefmarken_{batch}.csv"
            result = export_briefmarken(db_path, batch, out_path)
            if result["exported"] == 0:
                self._json_error(404, f"No approved records in batch {batch}")
                return
            content = out_path.read_bytes()
            fname = f"briefmarken_{batch}.csv"
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=latin-1")
            self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        except Exception as exc:
            logger.exception("export-briefmarken error: %s", exc)
            self._json_error(500, "Internal server error")

    _MAX_BODY_BYTES = 10_485_760  # 10 MB general cap

    def _serve_site(
        self, path: str, domain: str, page_url: str = "", warm: bool = False
    ) -> None:
        """M41: /api/site-mode -> {mode, url, reason}; /api/site-proxy -> static copy of a site that
        refuses framing. Known company_records domains only (no open proxy)."""
        from src.pipeline import site_frame

        known = site_frame.known_domain(self.__class__._db_path, domain)
        if not known:
            self._json_error(404, "Unknown domain")
            return
        if self._scope() == "phase2" and not self._in_review_set(known):
            self._json_error(403, "site view: firms in a review set only")
            return
        if page_url and path == "/api/site-proxy":
            # a site that allows framing needs no browser render (fast); one that refuses it does
            home = site_frame.fetch_site(known)
            fetch = site_frame.fetch_page(known, page_url, render=home.mode != "direct")
        else:
            fetch = site_frame.fetch_site(known, priority=1 if warm else 0)
            if path == "/api/site-proxy" and fetch.mode == "direct":
                # Roman 11.12: every site through the proxy, so a click inside it loads the page in the pane
                page_url = fetch.url or f"https://{known}/"
                if (
                    fetch.html
                ):  # the home page as fetched (also when it redirected to another host)
                    fetch = site_frame.SiteFetch(
                        "proxy", page_url, "direct", html=fetch.html
                    )
                else:
                    fetch = site_frame.fetch_page(known, page_url, render=False)
        if path == "/api/site-mode":
            body = json.dumps(
                {
                    "mode": fetch.mode,
                    "url": fetch.url or f"https://{known}/",
                    "reason": fetch.reason,
                    # the site's own pages for the page picker (menus of the static copy need scripts)
                    "pages": [{"label": lb, "url": u} for lb, u in fetch.pages],
                },
                ensure_ascii=False,
            ).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        else:
            if fetch.mode != "proxy":
                if not page_url and fetch.mode != "error":
                    self._json_error(409, f"site mode is {fetch.mode}, not proxy")
                    return
                import html as _h

                link = _h.escape(page_url or f"https://{known}/")
                # Roman 11.12: a site that blocks our server (e.g. http 403) still loads directly in the pane;
                # the message stays as the fallback when the site also refuses framing
                body = (
                    f'<meta http-equiv="refresh" content="0;url={link}">'
                    '<p id="site-blocked" style="font:14px Arial,sans-serif;padding:24px">Page could not be loaded here '
                    f'({_h.escape(fetch.reason)}). <a href="{link}" target="_blank" rel="noopener">Open in a new tab</a></p>'
                ).encode("utf-8")
            else:
                # absolute prefix: the copy carries a <base> to the site, so relative links would leave
                body = site_frame.proxy_html(fetch, known, _proxy_prefix(self.headers)).encode("utf-8")
            ctype = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if path == "/api/site-proxy":
            # the copy may load the site's own styles and images, nothing else; no scripts at all
            self.send_header(
                "Content-Security-Policy",
                "script-src 'none'; object-src 'none'; frame-ancestors 'self'",
            )
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict:
        raw = self.headers.get("Content-Length", "")
        if not raw or not raw.strip().lstrip("-").isdigit():
            return {}
        length = int(raw)
        if length < 0 or length > self._MAX_BODY_BYTES:
            self._json_error(413, "Request body too large or invalid Content-Length")
            return None  # type: ignore[return-value]
        body = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(body.decode("utf-8"))

    def _patch_company(self, domain: str) -> None:
        try:
            payload = self._read_body()
        except (json.JSONDecodeError, ValueError):
            self._json_error(400, "Invalid JSON body")
            return

        if payload is None:  # _read_body already answered (413)
            return
        if not isinstance(payload, dict):
            self._json_error(400, "JSON object expected")
            return
        if self._scope() == "phase2":
            extra = sorted(set(payload) - PHASE2_PATCH_KEYS)
            if not extra and self._in_review_set(domain, exact=True) and not self._phase2_may_write(domain):
                self._json_error(403, _WITH_ROMAN)
                return
            if extra or not self._in_review_set(domain, exact=True):
                self._json_error(
                    403,
                    "Phase 2 view: only taxonomy fields of firms in a review set"
                    + (f" (not allowed: {', '.join(extra)})" if extra else ""),
                )
                return
        updates = {k: v for k, v in payload.items() if k in _WRITEBACK_FIELDS}
        if not updates:
            self._json_error(400, "No writable fields in payload")
            return
        oem_err = (
            _check_oem_value(updates)
            or _check_taxo_value(updates)
            or taxonomy_v2.check_v2_value(updates)
            or taxonomy_v2.check_extra_value(updates)
        )
        if oem_err:
            self._json_error(400, oem_err)
            return

        actor = self._actor(parse_qs(urlparse(self.path).query).get("actor", [None])[0])
        funnel_err = _check_funnel_value(updates, actor)
        if funnel_err:
            self._json_error(400, funnel_err)
            return
        funnel_patch = bool(PHASE2_FUNNEL_FIELDS & updates.keys())
        facts = [f for f in pipeline_db.FACT_FIELDS if f in updates]
        db_path = self.__class__._db_path
        taxo_patch = bool(
            (
                pipeline_db.TAXO_REVIEW_FIELDS
                | taxonomy_v2.TAXO2_FIELDS
                | taxonomy_v2.EXTRA_FIELDS
                | taxonomy_v2.ACT_FIELDS
            )
            & updates.keys()
        )
        base_updates = dict(updates)

        def _expand(conn: sqlite3.Connection) -> Optional[tuple[int, str]]:
            """Inside the write transaction (review 11.12): the row and field_edits are read under the
            write lock, so two edits never lose each other's provenance or derived state. Fills
            `updates` from base_updates; returns (status, error) to answer instead of writing."""
            updates.clear()
            updates.update(base_updates)
            if taxo_patch:
                cur_row = conn.execute(
                    "SELECT * FROM company_records WHERE domain = ?", (domain,)
                ).fetchone()
                if cur_row is None:
                    return 404, f"Domain not found: {domain}"
                rule_err = (
                    _apply_outcome_rules(updates, dict(cur_row))
                    if (pipeline_db.TAXO_REVIEW_FIELDS & updates.keys())
                    else None
                )
                # M42: v2 rules after the M41 rules (they may have set review_decision / out_reason)
                rule_err = rule_err or taxonomy_v2.apply_v2_rules(
                    updates, dict(cur_row), taxonomy_v2.human_set_by(actor)
                )
                # Roman 11.12: Actionable fields last (an outcome change above may clear them)
                rule_err = rule_err or taxonomy_v2.apply_act_rules(
                    updates, dict(cur_row), taxonomy_v2.human_set_by(actor)
                )
                if rule_err:
                    return 400, rule_err
                restore = payload.get(
                    "restore_taxo_set_by"
                )  # undo: put back auto when the undone edit was the first
                if restore in ("auto", "manual"):
                    updates["taxo_set_by"] = restore
                restore2 = payload.get(
                    "restore_taxo2_set_by"
                )  # M42 undo: provenance and hand flag of the v2 prio
                if (
                    isinstance(restore2, str)
                    and (
                        restore2 in taxonomy_v2.SYSTEM_SET_BY
                        or taxonomy_v2.human_set_by(restore2) == restore2
                    )
                ):  # an ingest marker or a person's login (undo may restore another person's decision)
                    updates["taxo2_set_by"] = restore2
                if payload.get("restore_prio_v2_hand") in (0, 1):
                    updates["prio_v2_hand"] = payload["restore_prio_v2_hand"]
            if facts:  # a person set these register facts: the register pull keeps them (field_edits)
                row = conn.execute(
                    "SELECT field_edits FROM company_records WHERE domain = ?",
                    (domain,),
                ).fetchone()
                try:
                    edits = json.loads(row[0]) if row and row[0] else {}
                except ValueError:
                    edits = {}
                if not isinstance(edits, dict):
                    edits = {}
                stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
                # undo sends the marks as they were: a value put back to what the register or the imprint wrote
                # is not "typed", else no later run could correct it
                before = payload.get("restore_field_edits")
                for f in facts:
                    if isinstance(before, dict) and "restore_field_edits" in payload:
                        mark = before.get(f)
                        edits.pop(f, None)
                        if isinstance(mark, dict):
                            edits[f] = {"by": str(mark.get("by") or actor)[:40], "at": str(mark.get("at") or stamp)[:25]}
                    else:
                        edits[f] = {"by": actor, "at": stamp}
                updates["field_edits"] = json.dumps(edits, ensure_ascii=False)
            blocked = _approach_block(conn, domain, updates, safe=self._scope() == "phase2")
            if blocked:
                return 409, blocked
            return None

        last_exc: Exception = RuntimeError("no attempts made")
        for attempt in range(5):
            try:
                with get_connection(db_path) as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    answer = _expand(conn)
                    if answer:
                        self._json_error(*answer)
                        return
                    if not updates:  # nothing changed (e.g. the same Actionable step again)
                        body = b'{"ok": true, "record": null}'
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
                    set_clause = ", ".join(f"{k} = ?" for k in updates)
                    values = list(updates.values()) + [domain]
                    # Read old values before update for activity log
                    fields_str = ", ".join(updates.keys())
                    old_row = conn.execute(
                        f"SELECT {fields_str} FROM company_records WHERE domain = ?",
                        (domain,),
                    ).fetchone()
                    cursor = conn.execute(
                        f"UPDATE company_records SET {set_clause} WHERE domain = ?",
                        values,
                    )
                    if cursor.rowcount == 0:
                        self._json_error(404, f"Domain not found: {domain}")
                        return
                    if old_row:
                        for i, field in enumerate(updates.keys()):
                            old_val = old_row[i]
                            new_val = updates[field]
                            if field in (
                                "taxo_set_by",
                                "taxo_updated_at",
                                "taxo2_set_by",
                                "taxo2_set_at",
                                "taxo_cell",
                                "prio_v2_hand",
                                "act_set_by",
                                "act_set_at",
                                "contact_research_by",
                                "target_owner_src",
                                "field_edits",
                            ):
                                continue  # M41: bookkeeping, not an edit
                            if str(old_val) != str(new_val):
                                log_activity(
                                    conn,
                                    domain,
                                    actor,
                                    field,
                                    str(old_val) if old_val is not None else None,
                                    str(new_val) if new_val is not None else None,
                                )
                logger.info(
                    "PATCH /api/company/%s: updated %s", domain, list(updates.keys())
                )
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                if (
                    taxo_patch or funnel_patch
                ):  # send the stored review state back, so a stale page re-syncs
                    with get_connection(db_path) as conn:
                        rec = conn.execute(
                            "SELECT klass_taxo, prio_taxo, review_decision, out_reason, review_comment,"
                            " taxo_set_by, taxo_updated_at, klass_segment, klass_role, klass_role2, customer,"
                            " prio_v2, prio_v2_hand, taxo_cell, taxo_flags, taxo2_set_by, taxo2_set_at,"
                            " category, act_decision, act_note, act_set_by, act_set_at,"
                            " manual_note, red_flags, outreach_status, followup1_at, followup2_at, next_step,"
                            " next_step_at, contact_research_at, contact_research_by, target_owner, ebitda_band,"
                            " ma_count, revenue_tsd_eur, revenue_year, gesellschafter_name, gesellschafter_share_pct,"
                            " gesellschafter_age, full_name, gf_name, gf_phone, gf_email, street, plz_ort, field_edits"
                            " FROM company_records WHERE domain = ?",
                            (domain,),
                        ).fetchone()
                    self.wfile.write(
                        json.dumps(
                            {"ok": True, "record": dict(rec) if rec else None}
                        ).encode("utf-8")
                    )
                else:
                    self.wfile.write(b'{"ok": true}')
                return
            except sqlite3.OperationalError as exc:
                last_exc = exc
                if "locked" in str(exc).lower() and attempt < 4:
                    logger.warning(
                        "DB locked on attempt %d, retrying in %ds…",
                        attempt + 1,
                        attempt + 1,
                    )
                    time.sleep(attempt + 1)
                else:
                    break
            except Exception as exc:
                last_exc = exc
                break
        logger.exception("DB write error: %s", last_exc)
        self._json_error(500, "Internal server error")

    def _custom_batch(self, rest: list[str], delete: bool = False) -> None:
        """The batches of the Funnel analysis (Roman 27.12): POST /api/custom-batches {name, domains} saves one,
        POST /api/custom-batches/<id> {domains} adds firms to it, DELETE /api/custom-batches/<id> deletes it.
        Answers with every saved batch, so the page shows what is stored."""
        if len(rest) > 1 or (rest and not re.fullmatch(r"\d{1,9}", rest[0])) or (delete and not rest):
            self._json_error(404, "Not found")
            return
        batch_id = int(rest[0]) if rest else None
        try:
            payload = self._read_body()
        except (json.JSONDecodeError, ValueError):
            self._json_error(400, "Invalid JSON body")
            return
        if payload is None:
            return
        if not isinstance(payload, dict):
            self._json_error(400, "JSON object expected")
            return
        name, domains = payload.get("name"), payload.get("domains")
        if not delete:
            if not isinstance(domains, list) or not all(isinstance(d, str) for d in domains):
                self._json_error(400, "domains must be a list of firms")
                return
            name = " ".join(name.split()) if isinstance(name, str) else ""
            if batch_id is None and not 1 <= len(name) <= 60:
                self._json_error(400, "A batch needs a name of up to 60 characters")
                return
        actor = self._actor(parse_qs(urlparse(self.path).query).get("actor", [None])[0])
        added = 0
        try:
            with get_connection(self.__class__._db_path) as conn:
                conn.execute("BEGIN IMMEDIATE")
                if delete:
                    pipeline_db.delete_custom_batch(conn, batch_id, actor)
                else:
                    batch_id, added = pipeline_db.save_custom_batch(conn, batch_id, name, domains, actor)
                batches = pipeline_db.custom_batches(conn)
        except pipeline_db.BatchRefused as exc:
            self._json_error(exc.status, str(exc))
            return
        except sqlite3.Error as exc:
            logger.warning("custom batch not saved: %s", exc)
            self._json_error(503, "Database busy, please retry")
            return
        logger.info("custom batch #%s %s by %s, %d firms in", batch_id, "deleted" if delete else "saved", actor, added)
        body = json.dumps({"ok": True, "id": batch_id, "added": added, "batches": batches}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _post_contact_log(self) -> None:
        """POST /api/contact-log {domain, channel, result, note, by} (Roman 11.12, funnel screen).

        Writes one contact_log row and, in the same transaction, the outreach_status the result stands
        for (db.status_after; "Note" keeps the status) plus the follow-up date for a
        follow-up result. An Actionable result therefore moves the firm to CRM. Review-set firms only
        for a Phase 2 login. by = who made the call (the screen's Roman / Chris toggle), else the login.
        """
        try:
            payload = self._read_body()
        except (json.JSONDecodeError, ValueError):
            self._json_error(400, "Invalid JSON body")
            return
        if payload is None:
            return
        if not isinstance(payload, dict):
            self._json_error(400, "JSON object expected")
            return
        domain = payload.get("domain")
        channel = payload.get("channel") or None
        result = payload.get("result")
        note = payload.get("note")
        by = payload.get("by")
        idem_key = payload.get("idem_key")
        if idem_key is not None and (
            not isinstance(idem_key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", idem_key)
        ):
            self._json_error(400, "idem_key must be 8 to 64 letters, digits, - or _")
            return
        if not isinstance(domain, str) or not domain.strip():
            self._json_error(400, "domain missing")
            return
        if channel is not None and channel not in pipeline_db.CONTACT_CHANNELS:
            self._json_error(
                400, f"channel must be one of {', '.join(pipeline_db.CONTACT_CHANNELS)}"
            )
            return
        if result not in pipeline_db.CONTACT_RESULT_STATUS:
            self._json_error(
                400,
                f"result must be one of {', '.join(pipeline_db.CONTACT_RESULT_STATUS)}",
            )
            return
        if note is not None and (not isinstance(note, str) or len(note) > 5000):
            self._json_error(400, "note must be text")
            return
        actor = self._actor(parse_qs(urlparse(self.path).query).get("actor", [None])[0])
        if not isinstance(by, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z .-]{0,39}", by.strip()
        ):
            by = actor
        domain = domain.strip()
        if self._scope() == "phase2" and not self._phase2_may_write(domain):
            self._json_error(403, _WITH_ROMAN)
            return
        today = date.today().isoformat()
        try:
            with get_connection(self.__class__._db_path) as conn:
                conn.execute("BEGIN IMMEDIATE")  # the key lookup and the insert in one write transaction
                cur = conn.execute(
                    "SELECT outreach_status, followup1_at, followup2_at, next_step_at FROM company_records WHERE domain = ?",
                    (domain,),
                ).fetchone()
                if cur is None:
                    self._json_error(404, f"Domain not found: {domain}")
                    return
                seen = pipeline_db.contact_log_by_key(conn, idem_key) if idem_key else None
                if seen is not None:  # a retry or double click: the row written the first time, nothing changes
                    if seen["domain"] != domain:
                        self._json_error(409, "idem_key already used for another firm")
                        return
                    body = json.dumps(
                        {"ok": True, "entry": dict(seen), "record": dict(cur), "repeat": True},
                        ensure_ascii=False,
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                row_id = pipeline_db.add_contact_log(
                    conn,
                    domain,
                    by.strip(),
                    channel,
                    result,
                    (note or "").strip() or None,
                    idem_key=idem_key,
                )
                upd: dict = {}
                status = pipeline_db.status_after(cur["outreach_status"], result)
                if status and status != cur["outreach_status"]:
                    upd["outreach_status"] = status
                if result == "Follow-up 1 sent" and not cur["followup1_at"]:
                    upd["followup1_at"] = today
                if result == "Follow-up 2 sent" and not cur["followup2_at"]:
                    upd["followup2_at"] = today
                for f, v in upd.items():
                    conn.execute(
                        f"UPDATE company_records SET {f} = ? WHERE domain = ?",
                        (v, domain),
                    )
                    log_activity(conn, domain, actor, f, cur[f], v)
                entry = dict(
                    conn.execute(
                        "SELECT id, domain, at, by, channel, result, note FROM contact_log WHERE id = ?",
                        (row_id,),
                    ).fetchone()
                )
                rec = dict(
                    conn.execute(
                        "SELECT outreach_status, followup1_at, followup2_at, next_step_at FROM company_records WHERE domain = ?",
                        (domain,),
                    ).fetchone()
                )
        except sqlite3.Error as exc:
            logger.warning("contact-log write failed for %s: %s", domain, exc)
            self._json_error(503, "Database busy, please retry")
            return
        logger.info("POST /api/contact-log %s: %s (%s)", domain, result, by)
        body = json.dumps(
            {"ok": True, "entry": entry, "record": rec}, ensure_ascii=False
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _patch_batch(self) -> None:
        """PATCH /api/batch — apply same field updates to multiple domains."""
        try:
            payload = self._read_body()
        except (json.JSONDecodeError, ValueError):
            self._json_error(400, "Invalid JSON body")
            return

        if payload is None:  # _read_body already answered (413)
            return
        if not isinstance(payload, dict) or not isinstance(
            payload.get("updates", {}), dict
        ):
            self._json_error(400, "JSON object expected")
            return
        domains = payload.get("domains", [])
        updates = {
            k: v
            for k, v in payload.get("updates", {}).items()
            if k in _WRITEBACK_FIELDS
        }
        if not domains or not updates:
            self._json_error(400, "Need domains[] and updates{}")
            return
        oem_err = _check_oem_value(updates)
        if oem_err:
            self._json_error(400, oem_err)
            return
        if (
            (
                taxonomy_v2.TAXO2_FIELDS
                | taxonomy_v2.EXTRA_FIELDS
                | taxonomy_v2.ACT_FIELDS
            )
            & updates.keys()
        ):  # M42: v2 fields (Category, Actionable) need the per-row rules
            self._json_error(
                400, "taxonomy v2 fields are set per firm (PATCH /api/company/<domain>)"
            )
            return

        db_path = self.__class__._db_path
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        batch_actor = self._actor(
            parse_qs(urlparse(self.path).query).get("actor", [None])[0]
        )
        last_exc: Exception = RuntimeError("no attempts made")
        for attempt in range(5):
            try:
                with get_connection(db_path) as conn:
                    # Roman 15.12.2026: no batch moves an approached firm to Enrich or contact
                    # research; checked and written in one write transaction
                    conn.execute("BEGIN IMMEDIATE")
                    refused = [b for b in (_approach_block(conn, d, updates) for d in domains) if b]
                    if refused:
                        conn.rollback()
                        self._json_error(
                            409,
                            f"{len(refused)} of {len(domains)} firms were already approached, nothing saved. "
                            + " | ".join(refused[:3]),
                        )
                        return
                    for domain in domains:
                        values = list(updates.values()) + [domain]
                        conn.execute(
                            f"UPDATE company_records SET {set_clause} WHERE domain = ?",
                            values,
                        )
                        if (
                            "review_decision" in updates
                            and updates["review_decision"] != "enrich"
                        ):  # leaving Enrich leaves the Actionable step (as the per-firm PATCH)
                            old_act = conn.execute(
                                "SELECT act_decision FROM company_records WHERE domain = ?",
                                (domain,),
                            ).fetchone()
                            if old_act and old_act[0]:
                                conn.execute(
                                    "UPDATE company_records SET act_decision = NULL, act_set_by = ?,"
                                    " act_set_at = ? WHERE domain = ?",
                                    (
                                        taxonomy_v2.human_set_by(batch_actor),
                                        datetime.now(timezone.utc).strftime(
                                            "%Y-%m-%dT%H:%M:%S"
                                        ),
                                        domain,
                                    ),
                                )
                                log_activity(
                                    conn,
                                    domain,
                                    batch_actor,
                                    "act_decision",
                                    old_act[0],
                                    None,
                                )
                logger.info(
                    "PATCH /api/batch: updated %d records, fields=%s",
                    len(domains),
                    list(updates.keys()),
                )
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(
                    json.dumps({"ok": True, "updated": len(domains)}).encode()
                )
                return
            except sqlite3.OperationalError as exc:
                last_exc = exc
                if "locked" in str(exc).lower() and attempt < 4:
                    logger.warning(
                        "DB locked on batch attempt %d, retrying in %ds…",
                        attempt + 1,
                        attempt + 1,
                    )
                    time.sleep(attempt + 1)
                else:
                    break
            except Exception as exc:
                last_exc = exc
                break
        logger.exception("Batch write error: %s", last_exc)
        self._json_error(500, "Internal server error")

    def _post_compliment(self, domain: str) -> None:
        try:
            db_path = self.__class__._db_path
            # Fetch company name and leistung_text for prompt
            with get_connection(db_path) as conn:
                row = conn.execute(
                    "SELECT full_name, leistung_text, reasoning FROM company_records WHERE domain = ?",
                    (domain,),
                ).fetchone()
            if not row:
                self._json_error(404, f"Domain not found: {domain}")
                return

            full_name = row["full_name"] or domain
            leistung = row["leistung_text"] or ""
            reasoning = row["reasoning"] or ""

            prompt = (
                f"Schreibe einen kurzen, persönlichen Einstiegssatz (1-2 Sätze) für einen Akquisitionsbrief "
                f"an {full_name}. Bezug auf das Leistungsportfolio: {leistung}. "
                f"Kontext: {reasoning[:300]}. Auf Deutsch, professionell, ohne Floskeln."
            )

            # Run claude CLI subprocess (OAuth; strip API key to prevent SDK-LEAK)
            env = os.environ.copy()
            env.pop("ANTHROPIC_API_KEY", None)
            result = subprocess.run(
                [settings.CLAUDE_CMD, "-p", "--output-format", "text"],
                input=prompt,
                capture_output=True,
                text=True,
                timeout=60,
                encoding="utf-8",
                env=env,
            )
            compliment = result.stdout.strip() if result.returncode == 0 else ""

            if not compliment:
                self._json_error(500, "claude CLI returned empty output")
                return

            with get_connection(db_path) as conn:
                conn.execute(
                    "UPDATE company_records SET compliment_draft = ? WHERE domain = ?",
                    (compliment, domain),
                )

            logger.info("POST /api/compliment/%s: regenerated compliment", domain)
            content = json.dumps(
                {"compliment_draft": compliment}, ensure_ascii=False
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        except subprocess.TimeoutExpired:
            self._json_error(504, "claude CLI timed out")
        except Exception as exc:
            logger.exception("Compliment regen error: %s", exc)
            self._json_error(500, "Internal server error")

    def _post_batch_send(self) -> None:
        """POST /api/batch-send — mark approved records in a batch as sent."""
        body = self._read_body()
        if body is None:
            return
        batch = body.get("batch")
        actor = self._actor(body.get("actor"))
        if not batch:
            self._json_error(400, "Missing 'batch' field")
            return
        sent_at = date.today().isoformat()
        db_path = self.__class__._db_path
        try:
            with get_connection(db_path) as conn:
                # Collect candidate domain IDs first (pre-UPDATE snapshot).
                candidates = [
                    r[0]
                    for r in conn.execute(
                        "SELECT domain FROM company_records "
                        "WHERE briefaktion = ? AND approved_for_sendout = 1 "
                        "AND (outreach_sent_at IS NULL OR outreach_sent_at = '')",
                        (batch,),
                    ).fetchall()
                ]
                if not candidates:
                    domains = []
                else:
                    # UPDATE only the rows that were still unsent at SELECT time.
                    # Use an IN clause over the explicit candidate set so concurrent
                    # requests cannot audit rows they didn't actually change.
                    placeholders = ",".join("?" * len(candidates))
                    conn.execute(
                        f"UPDATE company_records SET outreach_sent_at = ? "
                        f"WHERE domain IN ({placeholders}) "
                        f"AND (outreach_sent_at IS NULL OR outreach_sent_at = '')",
                        [sent_at] + candidates,
                    )
                    # Re-query to find exactly which rows were changed by THIS request
                    # (rowcount is unreliable across concurrent connections in WAL mode).
                    domains = [
                        r[0]
                        for r in conn.execute(
                            f"SELECT domain FROM company_records "
                            f"WHERE domain IN ({placeholders}) "
                            f"AND outreach_sent_at = ?",
                            candidates + [sent_at],
                        ).fetchall()
                    ]
                    for domain in domains:
                        log_activity(
                            conn, domain, actor, "outreach_sent_at", "", sent_at
                        )
            updated = len(domains)
            logger.info(
                "batch-send: %s — %d records marked sent by %s", batch, updated, actor
            )
            resp = json.dumps({"updated": updated, "sent_at": sent_at}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)
        except Exception as exc:
            logger.exception("batch-send error: %s", exc)
            self._json_error(500, "Internal server error")

    def _post_export_pdf(self) -> None:
        """POST /api/export-pdf — generate PDF and return as file download."""
        try:
            from src.pipeline.export_pdf import export_pdf_cmd

            domain_filter: list[str] | None = None
            _PDF_MAX_BODY = 1_048_576  # 1 MB cap for export-pdf
            raw_cl = self.headers.get("Content-Length", "")
            content_length = int(raw_cl) if raw_cl.strip().lstrip("-").isdigit() else 0
            if content_length < 0 or content_length > _PDF_MAX_BODY:
                self._json_error(
                    413, "Request body too large or invalid Content-Length"
                )
                return
            if content_length > 0:
                import json as _json

                body = _json.loads(self.rfile.read(content_length))
                domain_filter = body.get("domains")

            out_path = export_pdf_cmd(
                approved_only=True,
                db_path=self.__class__._db_path,
                domain_filter=domain_filter,
            )
            if not out_path or not out_path.exists():
                self._json_error(
                    400,
                    "No approved records to export",
                )
                return
            data = out_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header(
                "Content-Disposition", f'attachment; filename="{out_path.name}"'
            )
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception as exc:
            logger.exception("PDF export error: %s", exc)
            self._json_error(500, "Internal server error")

    def _post_ingest_domain(self) -> None:
        """POST /api/ingest-domain — add one or more domains manually to the pipeline."""
        import hashlib
        from datetime import datetime, timezone

        try:
            payload = self._read_body()
        except (json.JSONDecodeError, ValueError):
            self._json_error(400, "Invalid JSON body")
            return

        raw_domains = payload.get("domains", [])
        if not raw_domains or not isinstance(raw_domains, list):
            self._json_error(400, "domains must be a non-empty list")
            return

        # Normalise domains (strip protocol, www, path)
        import re as _re

        _prefix = _re.compile(r"^(https?://)?(www\.)?", _re.IGNORECASE)

        def _norm(d: str) -> str:
            s = str(d).strip().lower()
            s = _prefix.sub("", s)
            return s.split("/")[0].strip()

        domains = [_norm(d) for d in raw_domains if str(d).strip()]
        domains = list(dict.fromkeys(d for d in domains if d))  # dedupe, preserve order

        added, skipped, details = 0, 0, []
        db_path = self.__class__._db_path
        ingested_at = datetime.now(timezone.utc).isoformat()

        try:
            with get_connection(db_path) as conn:
                for domain in domains:
                    exists = conn.execute(
                        "SELECT 1 FROM company_records WHERE domain = ?", (domain,)
                    ).fetchone()
                    if exists:
                        skipped += 1
                        details.append({"domain": domain, "status": "skipped"})
                        continue
                    rec_id = hashlib.md5(domain.encode()).hexdigest()
                    conn.execute(
                        """INSERT INTO company_records
                           (id, domain, full_name, profile_id, source, pipeline_stage,
                            already_approached, ingested_at)
                           VALUES (?, ?, ?, ?, ?, ?, 0, ?)""",
                        (
                            rec_id,
                            domain,
                            domain,
                            "medtech_germany",
                            "manual",
                            "ingested",
                            ingested_at,
                        ),
                    )
                    added += 1
                    details.append({"domain": domain, "status": "added"})

            logger.info("POST /api/ingest-domain: added=%d skipped=%d", added, skipped)
            result = {"added": added, "skipped": skipped, "details": details}
            content = json.dumps(result, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        except Exception as exc:
            logger.exception("ingest-domain error: %s", exc)
            self._json_error(500, "Internal server error")

    def _post_re_enrich(self, domain: str) -> None:
        """POST /api/re-enrich/{domain} — re-run ownership enrichment with waterfall."""
        from src.pipeline.enrich import re_enrich_single_domain

        try:
            result = re_enrich_single_domain(domain, db_path=self.__class__._db_path)
            content = json.dumps(result, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        except Exception as exc:
            logger.exception("re-enrich error for %s: %s", domain, exc)
            self._json_error(500, "Internal server error")

    def _post_resolve_parent(self, domain: str) -> None:
        """POST /api/resolve-parent/{domain} — UBO lookup on corporate parent entity."""
        from src.pipeline.enrich import resolve_parent_for_domain

        try:
            payload = self._read_body()
        except (json.JSONDecodeError, ValueError):
            self._json_error(400, "Invalid JSON body")
            return

        parent_name = payload.get("parent_name", "").strip()
        if not parent_name:
            self._json_error(400, "parent_name is required")
            return

        try:
            result = resolve_parent_for_domain(
                domain, parent_name, db_path=self.__class__._db_path
            )
            content = json.dumps(result, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        except Exception as exc:
            logger.exception("resolve-parent error for %s: %s", domain, exc)
            self._json_error(500, "Internal server error")


# ---------------------------------------------------------------------------
# Threaded HTTP server (handles concurrent API + UI requests)
# ---------------------------------------------------------------------------


class _ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


# ---------------------------------------------------------------------------
# Main command
# ---------------------------------------------------------------------------


def dashboard_cmd(
    profile: IndustryProfile,
    dry_run: bool = False,
    serve: bool = False,
    port: int = 8080,
    db_path: Optional[Path] = None,
    source_filter: Optional[str] = None,
    no_open: bool = False,
) -> Optional[Path]:
    """Generate HTML dashboard. With --serve, also starts local HTTP server."""
    if db_path is None:
        db_path = settings.PIPELINE_DB_PATH

    if not db_path.exists():
        if serve:
            # Cloud deployment: start server with empty DB until push-db.sh is run
            db_path.parent.mkdir(parents=True, exist_ok=True)
            sqlite3.connect(db_path).close()
            logger.warning("pipeline.db not found — created empty DB at %s", db_path)
        else:
            logger.error("pipeline.db not found at %s — run ingest first.", db_path)
            return None

    label = f" (source={source_filter})" if source_filter else ""
    logger.info("Loading pipeline data from %s%s", db_path, label)
    try:
        data = _load_data(db_path, source_filter=source_filter)
    except sqlite3.OperationalError as exc:
        if serve:
            logger.warning("DB has no schema yet (%s) — serving empty dashboard", exc)
            data = {
                "records": [],
                "funnel": {},
                "klass_counts": {},
                "d_reasons": [],
                "source_quality": [],
                "size_dist": [],
                "age_dist": [],
                "briefaktion_counts": [],
                "outreach_breakdown": {},
                "dropoff": {"stages": [], "total": 0},
                "required_fields": [],
            }
        else:
            raise

    total = len(data["records"])
    klass_summary = " ".join(
        f"{k}:{v}" for k, v in sorted(data["klass_counts"].items())
    )
    logger.info(
        "Loaded %d records. Classifications: %s",
        total,
        klass_summary or "(none)",
    )

    logo_b64 = _load_logo_b64(settings.ALLEX_LOGO_PATH)
    html = _build_html(
        data,
        serve_mode=serve,
        logo_b64=logo_b64,
        hubspot_portal_id=settings.HUBSPOT_PORTAL_ID,
    )

    out_path: Optional[Path] = None
    if not dry_run:
        settings.DATA_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        filename = f"dashboard_{date.today().strftime('%Y%m%d')}.html"
        out_path = settings.DATA_OUTPUT_DIR / filename
        out_path.write_text(html, encoding="utf-8")
        size_kb = out_path.stat().st_size // 1024
        logger.info("Dashboard written to %s (%d KB)", out_path, size_kb)
        print(f"Dashboard written: {out_path}  ({size_kb} KB)")
    else:
        logger.info("DRY RUN — HTML not written (would be %d chars)", len(html))
        print(f"DRY RUN — dashboard would be {len(html):,} chars")

    if serve:
        _DashboardHandler._db_path = db_path
        _DashboardHandler._source_filter = source_filter
        _DashboardHandler._logo_b64 = logo_b64
        _DashboardHandler._hubspot_portal_id = settings.HUBSPOT_PORTAL_ID
        _DashboardHandler._html_content = _build_html(
            data,
            serve_mode=True,
            logo_b64=logo_b64,
            hubspot_portal_id=settings.HUBSPOT_PORTAL_ID,
        )

        server = _ThreadedHTTPServer(("0.0.0.0", port), _DashboardHandler)
        url = f"http://localhost:{port}"
        logger.info("Dashboard server started at %s (Ctrl+C to stop)", url)
        try:
            import socket as _socket

            lan_ip = _socket.gethostbyname(_socket.gethostname())
        except Exception:
            lan_ip = "unknown"
        print(f"Server running at {url} (network: http://{lan_ip}:{port})")

        if not no_open:

            def _open_browser() -> None:
                import time

                time.sleep(0.5)
                webbrowser.open(url)

            threading.Thread(target=_open_browser, daemon=True).start()

        try:
            server.serve_forever()
        except KeyboardInterrupt:
            logger.info("Dashboard server stopped.")

    return out_path

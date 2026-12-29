"""M41: taxonomy review sets (DISCOVERY): ingest from CSV, research lookup, long-list export.

Writes only the M41 columns of company_records (klass_taxo, prio_taxo, review_decision,
review_comment, taxo_set_by, taxo_updated_at, review_set) plus briefaktion where it is empty,
and inserts new rows for domains not yet in pipeline.db. research.db is read-only here.
"""

from __future__ import annotations

import csv
import hashlib
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from src.config import settings
from src.pipeline import db as pipeline_db
from src.pipeline import taxonomy_v2
from src.pipeline.ingest import normalize_domain

logger = logging.getLogger(__name__)

REVIEW_SET_DISCOVERY = "DISCOVERY"
NEW_ROW_PROFILE_ID = "mti_germany"
CSV_REQUIRED_COLUMNS: tuple[str, ...] = ("domain", "name", "klass_taxo", "prio_taxo")


@dataclass
class IngestReviewResult:
    total_rows: int = 0
    existing_matched: int = 0
    new_created: int = 0
    briefaktion_set: int = 0
    briefaktion_kept: int = 0
    taxo_set_auto: int = 0
    taxo_kept_manual: int = 0
    skipped_bad: list[str] = field(default_factory=list)
    in_other_set: list[str] = field(
        default_factory=list
    )  # skipped: already in another review set
    moved: int = 0  # taken over from another set (--move)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _read_csv(csv_path: Path) -> list[dict[str, str]]:
    with csv_path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [
            c for c in CSV_REQUIRED_COLUMNS if c not in (reader.fieldnames or [])
        ]
        if missing:
            raise ValueError(f"{csv_path.name}: missing columns {missing}")
        return [{k: (v or "").strip() for k, v in row.items()} for row in reader]


def ingest_review_set(
    csv_path: Path,
    review_set: str = REVIEW_SET_DISCOVERY,
    dry_run: bool = False,
    db_path: Optional[Path] = None,
    move: bool = False,
) -> IngestReviewResult:
    """Load a review set CSV into pipeline.db (idempotent).

    Existing rows (matched by normalized domain): review_set set; briefaktion = review_set only
    when empty; klass_taxo / prio_taxo from the CSV with taxo_set_by='auto' unless a manual value
    exists. New rows: source = briefaktion = review_set, name, city, domain, stage 'ingested'.
    review_set is one value per firm: a firm already in another set is skipped (reported in
    in_other_set) unless move=True, which takes it over (and its briefaktion when it carried the
    old set's tag). Re-running an older, overlapping CSV therefore never steals firms from a newer set.
    """
    db_path = db_path or settings.PIPELINE_DB_PATH
    rows = _read_csv(csv_path)
    res = IngestReviewResult(total_rows=len(rows))
    pipeline_db.ensure_schema(db_path)
    now = _now_iso()

    with pipeline_db.get_connection(db_path) as conn:
        by_norm: dict[str, sqlite3.Row] = {}
        for r in conn.execute(
            "SELECT domain, briefaktion, taxo_set_by, review_set FROM company_records"
        ).fetchall():
            n = normalize_domain(r["domain"])
            if n:
                by_norm.setdefault(n, r)

        for row in rows:
            dom = normalize_domain(row.get("domain"))
            code = row.get("klass_taxo", "").upper()
            prio = row.get("prio_taxo", "")
            if (
                not dom
                or code not in pipeline_db.TAXO_CODES
                or prio not in pipeline_db.TAXO_PRIOS
            ):
                res.skipped_bad.append(row.get("domain", "") or "<empty>")
                continue
            hit = by_norm.get(dom)
            other = (hit["review_set"] or "") if hit is not None else ""
            if other and other != review_set:
                if not move:
                    res.in_other_set.append(dom)
                    continue
                res.moved += 1
            if hit is not None:
                res.existing_matched += 1
                db_dom = hit["domain"]
                if other and other != review_set and hit["briefaktion"] == other:
                    if not dry_run:
                        conn.execute(
                            "UPDATE company_records SET briefaktion = ? WHERE domain = ?",
                            (review_set, db_dom),
                        )
                    res.briefaktion_set += 1
                elif not (hit["briefaktion"] or "").strip():
                    res.briefaktion_set += 1
                    if not dry_run:
                        conn.execute(
                            "UPDATE company_records SET briefaktion = ? WHERE domain = ?",
                            (review_set, db_dom),
                        )
                else:
                    res.briefaktion_kept += 1
                manual = (hit["taxo_set_by"] or "") == "manual"
            else:
                res.new_created += 1
                db_dom = dom
                manual = False
                if not dry_run:
                    conn.execute(
                        """INSERT INTO company_records
                           (id, domain, full_name, profile_id, source, pipeline_stage,
                            city, ingested_at, briefaktion)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            hashlib.md5(dom.encode()).hexdigest()[:12],
                            dom,
                            row.get("name") or dom,
                            NEW_ROW_PROFILE_ID,
                            review_set,
                            pipeline_db.STAGE_INGESTED,
                            row.get("city") or None,
                            now,
                            review_set,
                        ),
                    )
                # a second CSV row of the same new domain now matches this one instead of a second INSERT
                by_norm[dom] = {
                    "domain": dom,
                    "briefaktion": review_set,
                    "taxo_set_by": None,
                    "review_set": review_set,
                }  # type: ignore[assignment]
            if not dry_run:
                conn.execute(
                    "UPDATE company_records SET review_set = ? WHERE domain = ?",
                    (review_set, db_dom),
                )
            if manual:
                res.taxo_kept_manual += 1
                continue
            res.taxo_set_auto += 1
            if not dry_run:
                conn.execute(
                    """UPDATE company_records
                       SET klass_taxo = ?, prio_taxo = ?, taxo_set_by = 'auto', taxo_updated_at = ?
                       WHERE domain = ? AND COALESCE(taxo_set_by, '') != 'manual'""",
                    (code, prio, now, db_dom),
                )
        if dry_run:
            conn.rollback()
    logger.info(
        "ingest-review %s%s: %d rows, %d matched, %d new, %d auto taxo, %d manual kept, %d bad",
        review_set,
        " (DRY RUN)" if dry_run else "",
        res.total_rows,
        res.existing_matched,
        res.new_created,
        res.taxo_set_auto,
        res.taxo_kept_manual,
        len(res.skipped_bad),
    )
    return res


# ---------------------------------------------------------------------------
# research.db lookup (read-only)
# ---------------------------------------------------------------------------


def _version_key(v: Optional[str]) -> tuple[int, str]:
    """'fit-v12' > 'fit-v3': numeric suffix first, then the raw string."""
    import re as _re

    m = _re.search(r"(\d+)$", v or "")
    return (int(m.group(1)) if m else -1, v or "")


def research_snapshot_path() -> Path:
    """Next to pipeline.db (on Fly the persistent volume)."""
    return Path(settings.PIPELINE_DB_PATH).parent / "review_research.json"


def _from_snapshot(norm: dict[str, str]) -> dict[str, dict]:
    import json

    path = research_snapshot_path()
    if not path.exists():
        return {}
    try:
        snap = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("research snapshot unreadable (%s): %s", path, exc)
        return {}
    return {orig: snap[n] for n, orig in norm.items() if n in snap}


def write_research_snapshot(out_path: Path, db_path: Optional[Path] = None) -> int:
    """Research of every review-set firm as JSON (for a server without research.db). Returns firms written."""
    import json

    db_path = db_path or settings.PIPELINE_DB_PATH
    with pipeline_db.get_connection(db_path) as conn:
        doms = [
            r[0]
            for r in conn.execute(
                "SELECT domain FROM company_records WHERE review_set IS NOT NULL"
            )
        ]
    data = load_review_research(doms)
    snap = {normalize_domain(d): v for d, v in data.items()}
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    tmp.replace(out_path)
    return len(snap)


def register_snapshot_path() -> Path:
    """Register sidecar of the enrichment session, next to pipeline.db (on Fly /data/review_register.json)."""
    return Path(settings.PIPELINE_DB_PATH).parent / "review_register.json"


def load_review_register(domains: list[str]) -> dict[str, dict]:
    """{domain: sidecar entry} for these domains (owners, ubo, managing_directors, owner_class,
    financials, sources, ...; keys as written by the enrichment session). {} when the file is absent."""
    import json

    path = register_snapshot_path()
    if not path.exists():
        return {}
    try:
        snap = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("register sidecar unreadable (%s): %s", path, exc)
        return {}
    if not isinstance(snap, dict):
        return {}
    by_norm = {normalize_domain(k): v for k, v in snap.items() if isinstance(v, dict)}
    out: dict[str, dict] = {}
    for d in domains:
        v = by_norm.get(normalize_domain(d))
        if v is not None:
            out[d] = v
    return out


def talking_points_path() -> Path:
    """The talking points per firm, next to pipeline.db (on Fly /data/talking_points.json)."""
    return Path(settings.PIPELINE_DB_PATH).parent / "talking_points.json"


def load_talking_points(domains: list[str]) -> dict[str, dict]:
    """{domain: {hook, problem, loesung, sources}} for these domains; {} when the file is absent or unreadable."""
    import json

    path = talking_points_path()
    if not path.exists():
        return {}
    try:
        snap = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("talking points unreadable (%s): %s", path, exc)
        return {}
    if not isinstance(snap, dict):
        return {}
    return {
        d: snap[normalize_domain(d)]
        for d in domains
        if isinstance(snap.get(normalize_domain(d)), dict)
    }


def write_talking_points(out_path: Path, research_db: Optional[Path] = None) -> int:
    """The talking points of research.db (table talking_points, Roman's go of 17.12.2026) as the JSON the dashboard
    reads. The newest prompt version of a firm counts, and only when it fits, carries no flag and every quote was found
    on the firm's website. Returns firms written."""
    import json

    db = research_db or settings.RESEARCH_DB_PATH
    conn = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT * FROM talking_points").fetchall()
    finally:
        conn.close()
    newest: dict[str, sqlite3.Row] = {}
    for row in rows:
        key = normalize_domain(row["domain"])
        if key not in newest or _version_key(row["prompt_version"]) > _version_key(newest[key]["prompt_version"]):
            newest[key] = row
    snap = {}
    for key, row in newest.items():
        if row["fit"] != "yes" or not row["quotes_verified"] or json.loads(row["flags"] or "[]"):
            continue
        snap[key] = {
            "hook": json.loads(row["hook"] or "[]"),
            "problem": [{"text": x["text"], "quote": x.get("quote") or ""} for x in json.loads(row["problem"] or "[]")],
            "loesung": json.loads(row["loesung"] or "[]"),
            "sources": json.loads(row["sources"] or "[]"),
        }
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    tmp.replace(out_path)
    return len(snap)


def load_review_research(
    domains: list[str],
    research_db: Optional[Path] = None,
    prompt_version: str = settings.RESEARCH_PROMPT_VERSION,
) -> dict[str, dict]:
    """{domain: {primary, avenues, summary, activities:[{activity, level, quote, url}], fit}}.

    fit = newest thesis_fit row per domain (highest prompt_version number, error-free), when the
    table exists (written by tools/fit_score.py; read-only here).

    Uses the latest avenue mapping present for the prompt version. Empty dict when research.db
    is missing (e.g. on Fly) or unreadable; the dashboard then shows no research block.
    """
    research_db = research_db or settings.RESEARCH_DB_PATH
    norm = {normalize_domain(d): d for d in domains if normalize_domain(d)}
    if not norm:
        return {}
    if (
        not research_db.exists()
    ):  # e.g. on Fly: the snapshot written by write_research_snapshot
        return _from_snapshot(norm)
    import json

    out: dict[str, dict] = {}
    try:
        conn = sqlite3.connect(f"file:{research_db.as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error as exc:
        logger.warning("research.db not readable (%s): %s", research_db, exc)
        return {}
    try:
        keys = list(norm)
        has_fit = (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='thesis_fit'"
            ).fetchone()
            is not None
        )
        mv_row = conn.execute(
            "SELECT mapping_version FROM avenues WHERE prompt_version = ? "
            "ORDER BY mapping_version DESC LIMIT 1",
            (prompt_version,),
        ).fetchone()
        mapping_version = mv_row[0] if mv_row else None
        for i in range(0, len(keys), 400):
            chunk = keys[i : i + 400]
            q = ",".join("?" * len(chunk))
            for r in conn.execute(
                f"SELECT domain, activity, level, evidence_quote, evidence_url FROM activities "
                f"WHERE prompt_version = ? AND domain IN ({q}) "
                "ORDER BY domain, CASE level WHEN 'main' THEN 0 WHEN 'secondary' THEN 1 ELSE 2 END",
                [prompt_version, *chunk],
            ):
                d = out.setdefault(norm[r["domain"]], {"activities": [], "avenues": []})
                d["activities"].append(
                    {
                        "activity": r["activity"],
                        "level": r["level"],
                        "quote": r["evidence_quote"] or "",
                        "url": r["evidence_url"] or "",
                    }
                )
            if mapping_version:
                for r in conn.execute(
                    f"SELECT domain, avenue, level, primary_flag, main_flag FROM avenues "
                    f"WHERE mapping_version = ? AND prompt_version = ? AND domain IN ({q}) "
                    "ORDER BY domain, primary_flag DESC, main_flag DESC",
                    [mapping_version, prompt_version, *chunk],
                ):
                    d = out.setdefault(
                        norm[r["domain"]], {"activities": [], "avenues": []}
                    )
                    if r["primary_flag"]:
                        d["primary"] = r["avenue"]
                    d["avenues"].append(
                        {
                            "avenue": r["avenue"],
                            "level": r["level"] or "",
                            "main": bool(r["main_flag"]),
                        }
                    )
            for r in conn.execute(
                f"SELECT domain, raw_json FROM profiles WHERE prompt_version = ? AND domain IN ({q})",
                [prompt_version, *chunk],
            ):
                try:
                    summary = (json.loads(r["raw_json"] or "{}") or {}).get(
                        "summary_en"
                    ) or ""
                except (ValueError, TypeError):
                    summary = ""
                if summary:
                    out.setdefault(
                        norm[r["domain"]], {"activities": [], "avenues": []}
                    )["summary"] = summary
        if has_fit:
            for i in range(0, len(keys), 400):
                chunk = keys[i : i + 400]
                q = ",".join("?" * len(chunk))
                best: dict[str, sqlite3.Row] = {}
                for r in conn.execute(
                    "SELECT domain, prompt_version, fit, code, staff_estimate, staff_basis, group_signal,"
                    f" itris_like, reason, red_flags, evidence FROM thesis_fit WHERE domain IN ({q})"
                    " AND error IS NULL AND fit IS NOT NULL",
                    chunk,
                ):
                    cur = best.get(r["domain"])
                    if cur is None or _version_key(r["prompt_version"]) > _version_key(
                        cur["prompt_version"]
                    ):
                        best[r["domain"]] = r
                for dom, r in best.items():
                    try:
                        flags = json.loads(r["red_flags"] or "[]")
                    except (ValueError, TypeError):
                        flags = []
                    out.setdefault(norm[dom], {"activities": [], "avenues": []})[
                        "fit"
                    ] = {
                        "fit": r["fit"],
                        "version": r["prompt_version"],
                        "code": r["code"] or "",
                        "staff": r["staff_estimate"],
                        "staff_basis": r["staff_basis"] or "",
                        "ownership": r["group_signal"] or "",
                        "itris_like": bool(r["itris_like"]),
                        "reason": r["reason"] or "",
                        "red_flags": [str(f) for f in flags if f]
                        if isinstance(flags, list)
                        else [],
                        "evidence": r["evidence"] or "",
                    }
    except sqlite3.Error as exc:
        logger.warning("research.db query failed: %s", exc)
        return out
    finally:
        conn.close()
    return out


# ---------------------------------------------------------------------------
# Long-list export
# ---------------------------------------------------------------------------

# Column order of the funnel workbook's Targets tab (261208_Repuro_Target funnel_v3.xlsx, B4:W4), so a
# paste at Targets!B5 lands column for column. No., Category and Stage no. are formulas there; here values.
EXPORT_COLUMNS: tuple[str, ...] = (
    "No.",
    "Source",
    "Domain",
    "Name",
    "Classification",
    "Category",
    "Prio",
    "Funnel stage",
    "Who",
    "Staff",
    "Revenue (M\u20ac)",
    "Owner",
    "Out reason",
    "Postcode",
    "City",
    "Region",
    "Contact",
    "E-mail",
    "Stage no.",
    "Letter sent",
    "Last activity",
    "Notes",
)
EXPORT_FONT = "Aptos Narrow"
EXPORT_HEADER_FILL = "0891B2"  # CI --ci-brand
EXPORT_WIDTHS: dict[str, float] = {
    "No.": 6,
    "Source": 20,
    "Domain": 28,
    "Name": 36,
    "Classification": 13,
    "Category": 10,
    "Prio": 11,
    "Funnel stage": 14,
    "Who": 6,
    "Staff": 7,
    "Revenue (M\u20ac)": 10,
    "Owner": 24,
    "Out reason": 24,
    "Postcode": 9,
    "City": 18,
    "Region": 16,
    "Contact": 22,
    "E-mail": 28,
    "Stage no.": 8,
    "Letter sent": 14,
    "Last activity": 12,
    "Notes": 50,
}
SENT_BATCHES: frozenset[str] = frozenset(pipeline_db.MTI_SENT_BATCHES)

# Funnel stages, cumulative, as on the master's Stages tab (13, 11.12.2026); Hold and Lost sit outside.
FUNNEL_STAGES: tuple[str, ...] = (
    "Long list",
    "Reviewed",
    "Actionable",
    "Letter Sent",
    "Follow-Up Sent",
    "Follow-Up 2 Sent",
    "Follow-Up Call done",
    "Contact Made",
    "Initial meeting done",
    "Financials Received",
    "Indicative offer sent",
    "LOI",
    "Converted to deal",
)
_STATUS_STAGE: dict[str, int] = {
    "followup1": 5,
    "followup2": 6,
    "contact": 8,
    "meetingset": 8,  # a booked meeting is no meeting done (Roman 16.12)
    "meeting": 9,
    "nda": 9,
    "financials": 10,
    "offer": 11,
    "loi": 12,
    "deal": 13,
}
# Roman 11.12: Actionable is a decision by hand (Actionable step: call or mail), never derived
ACTIONABLE_DECISIONS: frozenset[str] = frozenset({"call", "mail"})
SOURCE_LABEL_ALLEX = "ALLEX, review Dec 2026"
SOURCE_LABEL_WEB = "Web discovery, Dec 2026"


def letter_sent(r: dict) -> bool:
    """2025 letter campaign: a sent batch tag or a send date."""
    return (r.get("briefaktion") or "") in SENT_BATCHES or bool(
        r.get("outreach_sent_at")
    )


def funnel_stage(r: dict) -> tuple[Optional[int], str]:
    """(stage no., stage name) of a record per taxonomy section 3; (None, '') for Prio 4 Out.

    Out of the funnel: declined -> Lost, hold -> Hold. A firm approached in 2025 is never Prio 4.
    Reviewed: any review outcome (long list, enrich, out; Roman 11.12). Actionable: Actionable step
    call or mail. An Out firm is Prio 4 Out and drops out here; the vMaster export writes it as
    stage Reviewed with Prio 4 Out, as the master counts it.
    """
    status = r.get("outreach_status") or ""
    if status == "declined":
        return None, "Lost"
    if status == "hold":
        return None, "Hold"
    sent = letter_sent(r)
    if r.get("prio_taxo") == "4 Out" and not sent:
        return None, ""
    n = 1
    if r.get("review_decision"):
        n = 2
    if r.get("review_decision") == "enrich" and r.get("act_decision") in ACTIONABLE_DECISIONS:
        n = 3
    if sent:
        n = 4
    if r.get("followup1_at"):
        n = max(n, 5)
    if r.get("followup2_at"):
        n = max(n, 6)
    n = max(n, _STATUS_STAGE.get(status, 0))
    return n, FUNNEL_STAGES[n - 1]


def funnel_matrix(records: list[dict]) -> dict[str, dict[str, int]]:
    """KPI summary of the funnel workbook: {row: {code: count, 'Total': n}}; rows = stages (cumulative,
    Prio 4 Out excluded), 'Hold', 'Lost', 'Out (Prio)'. Records without a code are counted in Total only."""
    rows = [*FUNNEL_STAGES, "Hold", "Lost", "Out (Prio)"]
    m = {row: {c: 0 for c in (*pipeline_db.TAXO_CODES, "Total")} for row in rows}
    for r in records:
        code = r.get("klass_taxo") or ""
        no, name = funnel_stage(r)
        hits: list[str] = []
        if r.get("prio_taxo") == "4 Out" and no is None and name == "":
            hits.append("Out (Prio)")
        elif name in ("Hold", "Lost"):
            hits.append(name)
        elif no is not None:
            hits.extend(FUNNEL_STAGES[:no])
        for h in hits:
            if code in m[h]:
                m[h][code] += 1
            m[h]["Total"] += 1
    return m


def _ddmmyyyy(iso: Optional[str]) -> str:
    if not iso:
        return ""
    try:  # stored timestamps are UTC; the review date is the local (Berlin) date
        dt = datetime.fromisoformat(str(iso)[:19]).replace(tzinfo=timezone.utc)
        return dt.astimezone().strftime("%d.%m.%Y")
    except ValueError:
        return str(iso)[:10]


def _postcode(plz_ort: Optional[str]) -> str:
    if not plz_ort:
        return ""
    head = str(plz_ort).strip().split(" ", 1)[0]
    return head if head.isdigit() else ""


def _city_from_plz_ort(plz_ort: Optional[str]) -> str:
    parts = str(plz_ort or "").strip().split(" ", 1)
    return parts[1].strip().title() if len(parts) == 2 and parts[0].isdigit() else ""


def review_rows(
    review_set: str, db_path: Optional[Path] = None, reviewed_only: bool = True
) -> list[dict[str, object]]:
    """One dict per reviewed record of the set, keys = EXPORT_COLUMNS, sorted by outcome then name."""
    db_path = db_path or settings.PIPELINE_DB_PATH
    pipeline_db.ensure_schema(db_path)
    with pipeline_db.get_connection(db_path) as conn:
        recs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM company_records WHERE review_set = ?"
                + (" AND COALESCE(review_decision, '') != ''" if reviewed_only else "")
                + " ORDER BY CASE review_decision WHEN 'enrich' THEN 0 WHEN 'long list' THEN 1 ELSE 2 END,"
                " full_name COLLATE NOCASE",
                (review_set,),
            ).fetchall()
        ]
        last_act: dict[str, str] = {
            r[0]: r[1]
            for r in conn.execute(
                "SELECT domain, MAX(changed_at) FROM activity_log GROUP BY domain"
            ).fetchall()
        }
    out: list[dict[str, object]] = []
    for i, r in enumerate(recs, 1):
        decision = r["review_decision"] or ""
        comment = (r["review_comment"] or "").strip()
        code = r["klass_taxo"] or ""
        ba = r["briefaktion"] or ""
        sent = letter_sent(r)
        if r["outreach_sent_at"]:
            letter = _ddmmyyyy(r["outreach_sent_at"]) + (
                f" ({ba})" if ba in SENT_BATCHES else ""
            )
        else:
            letter = ba if ba in SENT_BATCHES else ""
        stage_no, stage = funnel_stage(r)
        reason = (pipeline_db.out_reason_group(r["out_reason"]) or "") if decision == "out" else ""
        notes = [comment]
        if (
            reason and sent
        ):  # taxonomy: a firm approached in 2025 is never Prio 4; the reason goes to Notes
            notes.append(f"Out: {reason}")
            reason = ""
        if decision == "enrich":
            notes.append("Next: enrich (owner, size)")
        notes.append(f"{review_set} review {_ddmmyyyy(r['taxo_updated_at'])}".strip())
        revenue = r["revenue_tsd_eur"]
        out.append(
            {
                "No.": i,
                "Source": SOURCE_LABEL_WEB
                if r["source"] == review_set
                else SOURCE_LABEL_ALLEX,
                "Domain": r["domain"],
                "Name": r["full_name"],
                "Classification": code,
                # effective Category (Roman's pick, else from the v2 segment); v1 code as the last fallback
                "Category": taxonomy_v2.effective_category(r)
                or (("Other" if code == "OTH" else "MTI") if code else ""),
                "Prio": r["prio_taxo"] or "",
                "Funnel stage": stage,
                "Who": "RD",
                "Staff": r["ma_count"] if r["ma_count"] is not None else "",
                "Revenue (M\u20ac)": round(revenue / 1000, 1) if revenue else "",
                "Owner": r["gesellschafter_name"] or r["owner_name"] or "",
                "Out reason": reason,
                "Postcode": _postcode(r["plz_ort"]),
                "City": r["city"] or _city_from_plz_ort(r["plz_ort"]),
                "Region": r["region"] or "",
                "Contact": r["gf_name"] or r["impressum_name"] or "",
                "E-mail": r["gf_email"] or "",
                "Stage no.": stage_no if stage_no is not None else "",
                "Letter sent": letter,
                "Last activity": _ddmmyyyy(
                    last_act.get(r["domain"]) or r["taxo_updated_at"]
                ),
                "Notes": " | ".join(p for p in notes if p),
            }
        )
    return out


# M42: taxonomy v2 sheet (second sheet of the export), column order set in the M42 brief
V2_EXPORT_COLUMNS: tuple[str, ...] = (
    "Domain",
    "Name",
    "Segment",
    "Role",
    "Role 2",
    "Customer",
    "Prio",
    "Review",
    "Review comment",
    "Set by",
)
V2_EXPORT_WIDTHS: dict[str, float] = {
    "Domain": 28,
    "Name": 36,
    "Segment": 9,
    "Role": 7,
    "Role 2": 7,
    "Customer": 28,
    "Prio": 11,
    "Review": 10,
    "Review comment": 50,
    "Set by": 11,
}
_DECISION_LABEL = {"long list": "Long list", "enrich": "Enrich", "out": "Out"}


def review_rows_v2(
    review_set: str, db_path: Optional[Path] = None, reviewed_only: bool = True
) -> list[dict[str, object]]:
    """One dict per record of the set, keys = V2_EXPORT_COLUMNS; Role 2 empty stays empty."""
    db_path = db_path or settings.PIPELINE_DB_PATH
    pipeline_db.ensure_schema(db_path)
    with pipeline_db.get_connection(db_path) as conn:
        recs = conn.execute(
            "SELECT * FROM company_records WHERE review_set = ?"
            + (" AND COALESCE(review_decision, '') != ''" if reviewed_only else "")
            + " ORDER BY CASE review_decision WHEN 'enrich' THEN 0 WHEN 'long list' THEN 1 ELSE 2 END,"
            " full_name COLLATE NOCASE",
            (review_set,),
        ).fetchall()
    return [
        {
            "Domain": r["domain"],
            "Name": r["full_name"],
            "Segment": r["klass_segment"] or "",
            "Role": r["klass_role"] or "",
            "Role 2": r["klass_role2"] or "",
            "Customer": r["customer"] or "",
            "Prio": r["prio_v2"] or "",
            "Review": _DECISION_LABEL.get(r["review_decision"] or "", ""),
            "Review comment": (r["review_comment"] or "").strip(),
            # Roman's Unclear axes travel with the provenance (codes stay empty)
            "Set by": "; ".join(
                [r["taxo2_set_by"] or ""]
                + [
                    f
                    for f in (r["taxo_flags"] or "").split("; ")
                    if f.startswith("unclear")
                ]
            ).strip("; "),
        }
        for r in recs
    ]


def export_review(
    review_set: str, out_path: Path, db_path: Optional[Path] = None
) -> int:
    """Write the reviewed records of a set as a long-list xlsx (table at B2, gutter column A)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    rows = review_rows(review_set, db_path)
    wb = Workbook()
    ws = wb.active
    ws.title = f"{review_set} review"[:31]
    base = Font(name=EXPORT_FONT, size=10)
    head = Font(name=EXPORT_FONT, size=10, bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor=EXPORT_HEADER_FILL)
    link = Font(name=EXPORT_FONT, size=10, color=EXPORT_HEADER_FILL, underline="single")
    ws.column_dimensions["A"].width = 2
    for j, col in enumerate(EXPORT_COLUMNS, start=2):
        c = ws.cell(row=2, column=j, value=col)
        c.font, c.fill = head, fill
        c.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(j)].width = EXPORT_WIDTHS.get(col, 12)
    for i, rec in enumerate(rows, start=3):
        for j, col in enumerate(EXPORT_COLUMNS, start=2):
            v = rec[col]
            c = ws.cell(row=i, column=j, value=v if v != "" else None)
            c.font = base
            c.alignment = Alignment(vertical="top")
            if col == "Domain" and v:
                c.hyperlink = f"https://{v}"
                c.font = link
            if col == "Revenue (M\u20ac)" and v != "":
                c.number_format = "0.0"
    last_col = get_column_letter(1 + len(EXPORT_COLUMNS))
    ws.auto_filter.ref = f"B2:{last_col}{max(2, 2 + len(rows))}"
    ws.freeze_panes = "D3"
    ws.sheet_view.showGridLines = False
    # M42: second sheet, taxonomy v2
    ws2 = wb.create_sheet("Taxonomy v2")
    rows2 = review_rows_v2(review_set, db_path)
    ws2.column_dimensions["A"].width = 2
    for j, col in enumerate(V2_EXPORT_COLUMNS, start=2):
        c = ws2.cell(row=2, column=j, value=col)
        c.font, c.fill = head, fill
        c.alignment = Alignment(vertical="center", wrap_text=True)
        ws2.column_dimensions[get_column_letter(j)].width = V2_EXPORT_WIDTHS.get(
            col, 12
        )
    for i, rec in enumerate(rows2, start=3):
        for j, col in enumerate(V2_EXPORT_COLUMNS, start=2):
            v = rec[col]
            c = ws2.cell(row=i, column=j, value=v if v != "" else None)
            c.font = base
            c.alignment = Alignment(vertical="top")
            if col == "Domain" and v:
                c.hyperlink = f"https://{v}"
                c.font = link
    ws2.auto_filter.ref = (
        f"B2:{get_column_letter(1 + len(V2_EXPORT_COLUMNS))}{max(2, 2 + len(rows2))}"
    )
    ws2.freeze_panes = "D3"
    ws2.sheet_view.showGridLines = False
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp.xlsx")
    wb.save(tmp)
    tmp.replace(out_path)
    logger.info("export-review %s: %d rows -> %s", review_set, len(rows), out_path)
    return len(rows)


def review_counts(review_set: str, db_path: Optional[Path] = None) -> dict[str, int]:
    db_path = db_path or settings.PIPELINE_DB_PATH
    with pipeline_db.get_connection(db_path) as conn:
        total = conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE review_set = ?", (review_set,)
        ).fetchone()[0]
        reviewed = conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE review_set = ? AND COALESCE(review_decision,'') != ''",
            (review_set,),
        ).fetchone()[0]
        scraped = conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE review_set = ? AND scraped_text IS NOT NULL",
            (review_set,),
        ).fetchone()[0]
    return {"total": total, "reviewed": reviewed, "scraped": scraped}


# ---------------------------------------------------------------------------
# Phase 2 master export (export-vmaster): the way back from ALLEX into
# `Sanovello x Repuro/1_Targets/Repuro_Target funnel_vMaster.xlsx`
# ---------------------------------------------------------------------------

VMASTER_EXPORT_COLUMNS: tuple[str, ...] = (
    "Domain",
    "Name",
    "Segment",
    "Role",
    "Role 2",
    "Customer",
    "Prio",
    "Funnel stage",
    "Review decision",
    "Out reason",
    "Comment",
    "Set by",
    "Set at",
    "Category",
    # Roman 11.12, Actionable step (appended: earlier columns keep place); names as in the master
    "Staff",
    "Revenue (M EUR)",
    "Owner",
    "Channel",
    "Next step",
)
_CHANNEL_LABEL = {"call": "Call", "mail": "Mail"}
VMASTER_EXPORT_WIDTHS: dict[str, float] = {
    **V2_EXPORT_WIDTHS,
    "Funnel stage": 16,
    "Review decision": 14,
    "Out reason": 24,
    "Comment": 50,
    "Set at": 18,
    "Category": 10,
    "Staff": 8,
    "Revenue (M EUR)": 10,
    "Owner": 28,
    "Channel": 9,
    "Next step": 40,
}


def _local_hhmm(iso_utc: str) -> str:
    """UTC ISO stamp (as stored by the dashboard) -> 'YYYY-MM-DD HH:MM' in the machine's local time."""
    if not iso_utc:
        return ""
    try:
        dt = datetime.fromisoformat(iso_utc.replace("Z", ""))
    except ValueError:
        return iso_utc.replace("T", " ")[:16]
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().strftime("%Y-%m-%d %H:%M")


def _next_step(rd: dict) -> str:
    """'Dig deeper: <what to find>' for a firm parked in the Actionable step; else ''."""
    if rd.get("review_decision") != "enrich" or rd.get("act_decision") != "deeper":
        return ""
    note = (rd.get("act_note") or "").strip()
    if note == "What to find out before the call":  # the old placeholder, never a question (Roman 15.12)
        note = ""
    return f"Dig deeper: {note}" if note else "Dig deeper"


def vmaster_rows(
    review_set: str = "vMaster",
    db_path: Optional[Path] = None,
    reviewed_only: bool = True,
    view: Optional[Callable[[dict], dict]] = None,
) -> list[dict[str, object]]:
    """One dict per record of the set, keys = VMASTER_EXPORT_COLUMNS, sorted by outcome then name.

    Set by = who last set the v2 axes (a person's login such as roman or chris, or vmaster, m40-v2, v1-mapping) plus the unclear flags;
    Set at = the newer of the v2 stamp and the review stamp, so a decision without an axis change still dates.
    Funnel stage follows the master's Stages tab (review.funnel_stage); an outcome Out is stage
    Reviewed with Prio 4 Out (the master's convention: its KPI rows drop Prio 4 Out), a 2025 letter keeps
    its letter stage.
    Read-only: the DB is opened with mode=ro and must exist (no schema migration, no file created).
    view: what the reader may see of a record (dashboard._deal_view for a Phase 2 login); None = all.
    """
    db_path = Path(db_path or settings.PIPELINE_DB_PATH)
    if not db_path.is_file():
        raise FileNotFoundError(f"pipeline DB not found: {db_path}")
    with sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        recs = conn.execute(
            "SELECT * FROM company_records WHERE review_set = ?"
            + (" AND COALESCE(review_decision, '') != ''" if reviewed_only else "")
            + " ORDER BY CASE review_decision WHEN 'enrich' THEN 0 WHEN 'long list' THEN 1 WHEN 'out' THEN 2"
            " ELSE 3 END, full_name COLLATE NOCASE",
            (review_set,),
        ).fetchall()
    out: list[dict[str, object]] = []
    for r in recs:
        rd = view(dict(r)) if view else dict(r)
        _, stage = funnel_stage(rd)
        set_at = max(rd.get("taxo2_set_at") or "", rd.get("taxo_updated_at") or "")
        out.append(
            {
                "Domain": rd["domain"],
                "Name": rd["full_name"],
                "Segment": rd.get("klass_segment") or "",
                "Role": rd.get("klass_role") or "",
                "Role 2": rd.get("klass_role2") or "",
                "Customer": rd.get("customer") or "",
                "Prio": rd.get("prio_v2") or "",
                "Funnel stage": stage or ("Reviewed" if rd.get("review_decision") else ""),
                "Review decision": _DECISION_LABEL.get(
                    rd.get("review_decision") or "", ""
                ),
                "Out reason": pipeline_db.out_reason_group(rd.get("out_reason")) or "",
                "Comment": (rd.get("review_comment") or "").strip(),
                "Set by": "; ".join(
                    [rd.get("taxo2_set_by") or ""]
                    + [
                        f
                        for f in (rd.get("taxo_flags") or "").split("; ")
                        if f.startswith("unclear")
                    ]
                ).strip("; "),
                "Set at": _local_hhmm(set_at),
                # Roman 10.12: stored Category, else derived from the segment (appended: earlier columns keep place)
                "Category": taxonomy_v2.effective_category(rd) or "",
                "Staff": rd.get("ma_count") if rd.get("ma_count") else "",
                "Revenue (M EUR)": round(rd["revenue_tsd_eur"] / 1000, 1)
                if rd.get("revenue_tsd_eur")
                else "",
                "Owner": rd.get("gesellschafter_name") or rd.get("owner_name") or "",
                "Channel": _CHANNEL_LABEL.get(rd.get("act_decision") or "", "")
                if rd.get("review_decision") == "enrich"
                else "",
                "Next step": _next_step(rd),
            }
        )
    return out


def _vmaster_sheet(rows: list[dict[str, object]], title: str):
    """Workbook with one sheet in the style of the M41 export (table at B2, gutter column A)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = (
        Workbook()
    )  # same from-scratch style as export_review (M41, accepted after Excel render)
    ws = wb.active
    ws.title = title[:31]
    base = Font(name=EXPORT_FONT, size=10)
    head = Font(name=EXPORT_FONT, size=10, bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor=EXPORT_HEADER_FILL)
    link = Font(name=EXPORT_FONT, size=10, color=EXPORT_HEADER_FILL, underline="single")
    ws.column_dimensions["A"].width = 2
    for j, col in enumerate(VMASTER_EXPORT_COLUMNS, start=2):
        c = ws.cell(row=2, column=j, value=col)
        c.font, c.fill = head, fill
        c.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(j)].width = VMASTER_EXPORT_WIDTHS.get(
            col, 12
        )
    for i, rec in enumerate(rows, start=3):
        for j, col in enumerate(VMASTER_EXPORT_COLUMNS, start=2):
            v = rec[col]
            c = ws.cell(row=i, column=j, value=v if v != "" else None)
            c.font = base
            c.alignment = Alignment(vertical="top")
            if col == "Domain" and v:
                c.hyperlink = f"https://{v}"
                c.font = link
    ws.auto_filter.ref = f"B2:{get_column_letter(1 + len(VMASTER_EXPORT_COLUMNS))}{max(2, 2 + len(rows))}"
    ws.freeze_panes = "D3"
    ws.sheet_view.showGridLines = False
    return wb


def vmaster_xlsx_bytes(
    review_set: str = "vMaster",
    db_path: Optional[Path] = None,
    reviewed_only: bool = True,
    view: Optional[Callable[[dict], dict]] = None,
) -> tuple[int, bytes]:
    """(row count, xlsx bytes) for the dashboard download `GET /api/export-vmaster`."""
    import io

    rows = vmaster_rows(review_set, db_path, reviewed_only, view)
    buf = io.BytesIO()
    _vmaster_sheet(rows, f"{review_set} export").save(buf)
    return len(rows), buf.getvalue()


def export_vmaster(
    review_set: str,
    out_path: Path,
    db_path: Optional[Path] = None,
    reviewed_only: bool = True,
) -> int:
    """Write the set in the Phase 2 master's column format; .csv (UTF-8 BOM, ';') or .xlsx by suffix."""
    rows = vmaster_rows(review_set, db_path, reviewed_only)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + ".tmp")
    try:
        if out_path.suffix.lower() == ".csv":
            with tmp.open("w", encoding="utf-8-sig", newline="") as fh:
                w = csv.DictWriter(
                    fh, fieldnames=list(VMASTER_EXPORT_COLUMNS), delimiter=";"
                )
                w.writeheader()
                w.writerows(rows)
        else:
            _vmaster_sheet(rows, f"{review_set} export").save(tmp)
        tmp.replace(out_path)
    except BaseException:
        tmp.unlink(missing_ok=True)  # never leave <name>.tmp next to the output
        raise
    logger.info("export-vmaster %s: %d rows -> %s", review_set, len(rows), out_path)
    return len(rows)

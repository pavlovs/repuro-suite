"""Automatic register pull for Enrich firms (Roman 11.12.2026, Phase 2 Enriched stage).

Picks up every firm with ``review_decision='enrich'`` and ``enriched_at`` empty, skips firms already
approached in Phase 1 and the exclusion list, and pulls register data through the one OpenRegister
client (cache first, credit cap, dry run by default):

1. company id: free match against ``openregister_screen`` (HRB digits plus zip or name), else the
   enrich.py autocomplete waterfall (1 credit per query, cached).
2. owners (10): enrich._parse_owners; a corporate owner that is not on the blocklist gets the
   one-level UBO lookup (enrich._resolve_ubo, about 11), the existing enrich.py convention.
3. managing director (company endpoint, 10) only when the owner is not a natural person and
   ``gf_name`` is empty: the contact research needs a person.
4. financials (10) only when the owner is interesting (a natural person, directly or behind a
   holding, not group, not PE): revenue, its fiscal year, staff.

Writes are fill-only (a value a person entered wins), logged to ``activity_log`` as ``openregister``,
in one short transaction per firm. ``enriched_at`` is set also when the register lists no owner or
the firm is not found, so a firm is never paid for twice. ``enrich_jobs`` holds one row per run
(status for the UI: "Pulling register data for N firms").

CLI::

    python -m src.pipeline.register_job --db PATH                 # dry run (default)
    python -m src.pipeline.register_job --db PATH --paid --cap 500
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
from src.pipeline import enrich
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

# Estimated credits for the steps a dry run could not see (calibrated 11.12.2026: the paid owner
# run spent 466 credits on about 40 firms, 11.6 per firm for autocomplete plus owners plus UBO).
EST_RESOLVE_AND_OWNERS = (
    11,
    12,
    26,
)  # low, expected, high (1-5 autocomplete, 10 owners, UBO 11)
EST_COMPANY = 10
EST_FINANCIALS = 10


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
        f"SELECT * FROM company_records WHERE {WAITING_SQL} AND NOT {APPROACHED_SQL} ORDER BY domain"
    ).fetchall()
    return [
        r
        for r in rows
        if r["domain"].lower() not in emailed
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


def _norm(s: Optional[str]) -> str:
    s = (s or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = re.sub(
        r"\b(gmbh|co|kg|ag|ug|mbh|haftungsbeschraenkt|ohg|e\.?k\.?|gbr|se)\b", " ", s
    )
    return re.sub(r"[^a-z0-9]", "", s)


def _zip(row: sqlite3.Row) -> str:
    m = re.search(
        r"\b(\d{5})\b",
        " ".join(str(row[k] or "") for k in ("plz_ort", "street", "impressum_address")),
    )
    return m.group(1) if m else ""


def _hrb(row: sqlite3.Row) -> Optional[str]:
    if row["hrb_number"]:
        return row["hrb_number"]
    m = enrich._extract_hrb_from_text(row["scraped_text"] or "")
    return f"HRB {m}" if m else None


def screen_match(conn: sqlite3.Connection, row: sqlite3.Row) -> Optional[str]:
    """Free company id from the 2026-09 screen: HRB digits equal the id's number, plus zip or name."""
    hrb = _digits(_hrb(row))
    if not hrb:
        return None
    try:
        cands = conn.execute(
            "SELECT company_id, name, zip FROM openregister_screen WHERE company_id LIKE ?",
            (f"%-{hrb}",),
        ).fetchall()
    except sqlite3.OperationalError:
        return None
    cands = [c for c in cands if c["company_id"].rsplit("-", 1)[-1] == hrb]
    z, n = _zip(row), _norm(row["full_name"])
    for c in cands:
        if (z and c["zip"] == z) or (n and _norm(c["name"]) == n):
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
    out = []
    for r in (company or {}).get("representation") or []:
        if r.get("end_date") or r.get("type") != "natural_person":
            continue
        role = (r.get("role") or "").upper()
        if "DIRECTOR" in role or "MANAG" in role or "GESCHAEFTSF" in role:
            out.append(
                {"name": r.get("name"), "role": role, "since": r.get("start_date")}
            )
    return out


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
    steps_left = ["resolve", "owners", "company", "financials"]
    try:
        cid = screen_match(conn, row)
        if cid:
            reg["sources"]["company_id"] = "openregister_screen (free)"
            owners = (client.owners(cid) or {}).get("owners")
            steps_left = ["company", "financials"]
            if owners is None:
                return FirmResult(domain, "failed", register=reg)
            parsed = enrich._parse_owners(owners, blocklist)
            parsed["company_id"] = cid
            parsed["source"] = "openregister"
            if parsed.get("needs_review") and parsed.get("gesellschafter_name"):
                ubo = enrich._resolve_ubo(parsed["gesellschafter_name"], blocklist)
                if ubo and ubo.get("gesellschafter_name"):
                    ubo.update(
                        gesellschafter_share_pct=parsed.get("gesellschafter_share_pct"),
                        source="openregister_ubo",
                        all_gesellschafter=parsed.get("all_gesellschafter"),
                        company_id=cid,
                    )
                    parsed = ubo
        else:
            parsed = enrich._enrich_ownership_openregister(
                row["full_name"], _hrb(row), domain, blocklist, None
            )
            steps_left = ["company", "financials"]
            if parsed is None:
                return FirmResult(
                    domain,
                    "not found",
                    fields={},
                    register={**reg, "owner_class": "None"},
                )
            cid = parsed.get("company_id")
            reg["sources"]["company_id"] = (
                "autocomplete" if cid else parsed.get("source")
            )
            if parsed.get("source") == "impressum":
                # enrich's imprint fallback books the imprint name as 100 % owner: a guess, not
                # register data. Keep the name for the contact research, write no owner.
                reg.update(
                    owner_class="None",
                    owner_reason="not found in the register",
                    imprint_person=parsed.get("gesellschafter_name"),
                )
                reg["sources"]["owner"] = "imprint (not written as owner)"
                return FirmResult(domain, "not found", fields={}, register=reg)

        oc, why = owner_class(parsed)
        reg.update(company_id=cid, owner_class=oc, owner_reason=why)
        try:
            reg["owners"] = json.loads(parsed.get("all_gesellschafter") or "[]")
        except ValueError:
            reg["owners"] = []
        if parsed.get("parent_owners"):
            reg["ubo"] = json.loads(parsed["parent_owners"])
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

        # managing director: only when no person owner and none known
        steps_left = ["company", "financials"]
        # Group / PE-owned firms are out anyway: no 10 credits for their managing director
        if (
            cid
            and oc in ("Holding", "None")
            and not (row["gf_name"] or "").strip()
        ):
            comp = client.company(cid)
            mds = _managing_directors(comp)
            reg["managing_directors"] = mds
            reg["legal_form"] = (comp or {}).get("legal_form")
            if mds:
                fields["gf_name"] = mds[0]["name"]
            if comp and comp.get("legal_form"):
                fields["rechtsform"] = comp["legal_form"]
        steps_left = ["financials"] if oc == "Family" and financials else []
        if cid and oc == "Family" and not financials:
            reg["financials_pending"] = True  # owners-first run: financials in a later pass

        # financials: only for interesting owners
        if cid and oc == "Family" and financials:
            fin = _financials(client.financials(cid))
            reg["financials"] = fin
            rev = next((f for f in fin if f["revenue_eur"] is not None), None)
            emp = next((f for f in fin if f["employees"] is not None), None)
            if rev:
                fields["revenue_tsd_eur"] = round(rev["revenue_eur"] / 1000, 1)
                fields["revenue_fy"] = rev["fy"]
            if emp:
                fields["ma_count"] = int(emp["employees"])
        steps_left = []
        st = "found" if parsed.get("gesellschafter_name") else "no owner listed"
        return FirmResult(
            domain,
            st,
            fields={k: v for k, v in fields.items() if v not in (None, "")},
            register=reg,
        )
    except DryRunMiss as miss:
        lo, ex, hi = 0, 0, 0
        if "resolve" in steps_left or "owners" in steps_left:
            lo, ex, hi = EST_RESOLVE_AND_OWNERS
            # financials for an expected share of firms; company for the rest
            ex += round(0.5 * EST_FINANCIALS + 0.3 * EST_COMPANY)
            hi += EST_FINANCIALS + EST_COMPANY
        else:
            if "company" in steps_left:
                ex += EST_COMPANY
                hi += EST_COMPANY
            if "financials" in steps_left:
                lo += EST_FINANCIALS if miss.endpoint == "financials" else 0
                ex += EST_FINANCIALS
                hi += EST_FINANCIALS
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
    "revenue_tsd_eur",
    "revenue_fy",
    "ma_count",
)


def write_result(conn: sqlite3.Connection, res: FirmResult) -> list[str]:
    """Fill-only write in one transaction; returns the columns that changed."""
    changed: list[str] = []
    cur = conn.execute(
        "SELECT * FROM company_records WHERE domain = ?", (res.domain,)
    ).fetchone()
    if cur is None or (cur["register_status"] or "").strip():
        return changed  # gone, or register data written meanwhile: never overwrite
    for col in _FILL_COLS:
        new = res.fields.get(col)
        if new is None:
            continue
        old = cur[col]
        if old not in (None, ""):
            continue  # a value already there (a person's or an earlier pull) wins
        conn.execute(
            f"UPDATE company_records SET {col} = ? WHERE domain = ?", (new, res.domain)
        )
        pipeline_db.log_activity(conn, res.domain, ACTOR, col, None, str(new))
        changed.append(col)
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
                    " AND COALESCE(register_status, '') = '' ORDER BY domain"
                ).fetchall()
                if r["domain"].lower() in domains and r["domain"].lower() not in exclude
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
) -> dict:
    """Second step of an owners-first run: financials (10 credits) only for firms whose owner
    passed (owner_class Family, ``financials_pending``). Fill-only, logged as ``openregister``."""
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
            out["firms"] += 1
            cid = reg["company_id"]
            if client.peek(f"fin:{cid}") is not None:
                out["cached"] += 1
            try:
                fin = _financials(client.financials(cid))
            except DryRunMiss:
                out["to_pay"] += 1
                continue
            except (CapReached, OutOfCredits) as e:
                out["stopped"] = str(e)
                break
            reg["financials"] = fin
            reg.pop("financials_pending", None)
            fields: dict = {}
            rev = next((f for f in fin if f["revenue_eur"] is not None), None)
            emp = next((f for f in fin if f["employees"] is not None), None)
            if rev:
                fields["revenue_tsd_eur"] = round(rev["revenue_eur"] / 1000, 1)
                fields["revenue_fy"] = rev["fy"]
            if emp:
                fields["ma_count"] = int(emp["employees"])
            if dry_run:
                continue
            for col, val in fields.items():
                if row[col] not in (None, ""):
                    continue
                conn.execute(f"UPDATE company_records SET {col} = ? WHERE domain = ?", (val, row["domain"]))
                pipeline_db.log_activity(conn, row["domain"], ACTOR, col, None, str(val))
                out["filled"][col] = out["filled"].get(col, 0) + 1
            conn.execute(
                "UPDATE company_records SET register_json = ? WHERE domain = ?",
                (json.dumps(reg, ensure_ascii=False), row["domain"]),
            )
            conn.commit()
        out["est_credits"] = out["to_pay"] * COST["financials"]
        out["client"] = client.stats()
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
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    if a.paid:
        print(f"PAID run, hard cap {a.cap} credits", flush=True)
    if a.financials_pass:
        s = financials_pass(
            a.db, dry_run=not a.paid, cap=a.cap, cache_path=a.cache, domains=_domains_file(a.domains)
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

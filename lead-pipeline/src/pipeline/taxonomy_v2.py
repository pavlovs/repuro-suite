"""M42: taxonomy v2 (two axes, Segment x Role) for the review sets.

Config: profiles/taxonomy_v2.json (codes, prio matrix, soft flags, v1 mapping), read from
261208_Repuro_Taxonomy.md sections 1 and 2. Writes only the v2 columns of company_records:
klass_segment, klass_role, klass_role2, customer, prio_v2, prio_v2_hand, taxo_cell, taxo_flags,
segment_quote, role_quote, taxo_staff, taxo2_set_by, taxo2_set_at.
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Optional

from src.config import settings
from src.pipeline import db as pipeline_db
from src.pipeline.ingest import normalize_domain

logger = logging.getLogger(__name__)

CONFIG_PATH = Path(__file__).resolve().parents[2] / "profiles" / "taxonomy_v2.json"
SET_BY_CSV = "m40-v2"
SET_BY_V1 = "v1-mapping"
SET_BY_VMASTER = "vmaster"
# A person's decision stores their suite login (roman, chris, team; 10.12.2026), never overwritten by an
# ingest. SET_BY_ROMAN stays the fallback when no login is known (local dev, scripts).
SET_BY_ROMAN = "roman"
SYSTEM_SET_BY: tuple[str, ...] = (SET_BY_CSV, SET_BY_V1, SET_BY_VMASTER)
# SQL guard for ingest updates: only rows no person has decided
SQL_NOT_HUMAN_SET = (
    "COALESCE(taxo2_set_by, '') IN ('', 'm40-v2', 'v1-mapping', 'vmaster')"
)
_LOGIN_RE = re.compile(r"[a-z][a-z0-9._-]{0,31}")


def is_human_set(value: Optional[str]) -> bool:
    """True when a person set the v2 values (any login), False for empty or an ingest marker."""
    return bool(value) and value not in SYSTEM_SET_BY


def human_set_by(actor: Optional[str]) -> str:
    """The taxo2_set_by value for a decision by this actor: the login, or SET_BY_ROMAN when unusable."""
    a = (actor or "").strip().lower()
    if not a or a == "unknown" or a in SYSTEM_SET_BY or not _LOGIN_RE.fullmatch(a):
        return SET_BY_ROMAN
    return a


# Roman's "Unclear" (09.12): axis stored NULL plus this flag per axis; the customer list stores the value alone
UNCLEAR = "UNCLEAR"
UNCLEAR_FLAG = {"klass_segment": "unclear segment", "klass_role": "unclear role"}
CUSTOMER_UNCLEAR = "Unclear"
CSV_REQUIRED_COLUMNS: tuple[str, ...] = (
    "domain",
    "segment",
    "role",
    "role2",
    "customer",
    "flags_v2",
)


@lru_cache(maxsize=1)
def config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def segments() -> list[str]:
    return [s["code"] for s in config()["segments"]]


def roles() -> list[str]:
    return [r["code"] for r in config()["roles"]]


def customers() -> list[str]:
    c = config()
    return [*c["customers"], *c.get("customers_extra", []), CUSTOMER_UNCLEAR]


def prios() -> list[str]:
    return list(config()["prios"])


def categories() -> list[str]:
    return list(config().get("categories", ["MTI", "Other"]))


def segment_category(segment: Optional[str]) -> Optional[str]:
    """Category a segment implies (the `category` key of its entry in taxonomy_v2.json), or None."""
    seg = (segment or "").strip().upper()
    return next(
        (s.get("category") for s in config()["segments"] if s["code"] == seg), None
    )


def effective_category(row: dict) -> Optional[str]:
    """Stored category (Roman's pick) if valid, else derived from klass_segment; None when neither."""
    stored = (row.get("category") or "").strip()
    match = next((c for c in categories() if c.lower() == stored.lower()), None)
    return match or segment_category(row.get("klass_segment"))


def norm_code(v: Optional[str], allowed: list[str]) -> Optional[str]:
    s = (v or "").strip().upper()
    return s if s in allowed else None


def norm_customer(v: Optional[str]) -> Optional[str]:
    """Comma list in config order, known values only (case-insensitive), None when empty."""
    parts = [p.strip().lower() for p in re.split(r"[;,|]", v or "") if p.strip()]
    out = [c for c in customers() if c.lower() in parts]
    if CUSTOMER_UNCLEAR in out:  # exclusive: Unclear stands alone
        return CUSTOMER_UNCLEAR
    return ", ".join(out) or None


def unknown_customers(v: Optional[str]) -> list[str]:
    known = {c.lower() for c in customers()}
    return [
        p.strip()
        for p in re.split(r"[;,|]", v or "")
        if p.strip() and p.strip().lower() not in known
    ]


def parse_staff(v: Optional[str]) -> Optional[int]:
    """'30+', 'rund 50', 'über 100 Mitarbeitende', '24 Mitarbeiter (Lauf); 6 ...' -> first number."""
    m = re.search(r"\d[\d.]*", str(v or ""))
    if not m:
        return None
    try:
        return int(m.group(0).replace(".", ""))
    except ValueError:
        return None


def flag_list(flags: Optional[str]) -> list[str]:
    return [f.strip() for f in re.split(r"[;|]", flags or "") if f.strip()]


def cell_prio(segment: Optional[str], role: Optional[str]) -> Optional[int]:
    """Matrix cell (1-4); one axis missing -> 3 Review; both missing -> None."""
    if not segment and not role:
        return None
    if segment and role:
        return int(config()["matrix"][role][segment])
    return int(config()["one_axis_missing_prio"])


def _hard_reason(out_reason: Optional[str]) -> bool:
    """A hard out reason means 4 Out: the stored value or its current group (an older detailed reason
    stays hard when listed; since 11.12.2026 the groups Group or PE-owned and Wrong customer are hard)."""
    if not out_reason:
        return False
    hard = set(config()["hard_out_reasons"])
    return out_reason in hard or pipeline_db.out_reason_group(out_reason) in hard


def compute_prio(
    segment: Optional[str],
    role: Optional[str],
    flags: Optional[str] = None,
    staff: Optional[int] = None,
    segment_quote: Optional[str] = None,
    out_reason: Optional[str] = None,
    letter_sent: bool = False,
) -> tuple[Optional[str], Optional[str]]:
    """(taxo_cell, prio_v2) per taxonomy section 2.

    1 Platform only with platform_min_staff or more staff, else 2 Add-on; a soft flag caps at 3 Review;
    a hard out reason means 4 Out; a firm approached in 2025 is never 4 Out (3 Review instead).
    """
    cfg = config()
    labels = cfg["prios"]
    c = cell_prio(segment, role)
    if any(f.lower().startswith("unclear") for f in flag_list(flags)):
        # Roman marked an axis unclear: 3 Review, whatever the other axis gives (a hard out reason still wins)
        hard = (
            _hard_reason(out_reason)
            and not letter_sent
        )
        return (labels[c - 1] if c else None), labels[3 if hard else 2]
    if c is None:
        return None, None
    p = c
    if p == 1 and (staff or 0) < int(cfg["platform_min_staff"]):
        p = 2
    fl = {f.lower() for f in flag_list(flags)}
    soft = {f.lower() for f in cfg["soft_flags"]}
    if not (segment_quote or "").strip():
        soft |= {f.lower() for f in cfg.get("soft_flags_without_segment_evidence", [])}
    if p < 3 and fl & soft:
        p = 3
    if _hard_reason(out_reason):
        p = 4
    if p == 4 and letter_sent:
        p = 3
    return labels[c - 1], labels[p - 1]


def v1_map(klass_taxo: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    seg_role = config()["v1_mapping"].get((klass_taxo or "").upper())
    return (seg_role[0], seg_role[1]) if seg_role else (None, None)


def staff_of(row: dict) -> Optional[int]:
    """Register (ma_count) or site (taxo_staff), the larger one."""
    vals = [
        v
        for v in (row.get("ma_count"), row.get("taxo_staff"))
        if isinstance(v, (int, float))
    ]
    return int(max(vals)) if vals else None


def letter_sent(row: dict) -> bool:
    return (row.get("briefaktion") or "") in pipeline_db.MTI_SENT_BATCHES or bool(
        row.get("outreach_sent_at")
    )


def prio_for_row(row: dict) -> tuple[Optional[str], Optional[str]]:
    """Matrix prio for a stored row; outcome Out (not sent) -> 4 Out, as in the M41 outcome rules."""
    sent = letter_sent(row)
    cell, prio = compute_prio(
        row.get("klass_segment"),
        row.get("klass_role"),
        row.get("taxo_flags"),
        staff_of(row),
        row.get("segment_quote"),
        row.get("out_reason"),
        sent,
    )
    if row.get("review_decision") == "out" and not sent:
        prio = "4 Out"
    elif row.get("review_decision") in ("long list", "enrich") and prio == "4 Out":
        prio = "3 Review"  # Roman kept it: never Out by the matrix alone
    return cell, prio


# ---------------------------------------------------------------------------
# ingest-taxo-v2
# ---------------------------------------------------------------------------


@dataclass
class IngestTaxoV2Result:
    rows_in_scope: int = 0
    csv_rows: int = 0
    from_csv: int = 0
    from_v1: int = 0
    no_basis: list[str] = field(default_factory=list)
    kept_roman: int = 0
    unchanged: int = 0
    changed: int = 0
    prio_differs_from_csv: list[str] = field(default_factory=list)
    unknown_customer_values: dict[str, int] = field(default_factory=dict)


def _read_csv(path: Path) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [
            c for c in CSV_REQUIRED_COLUMNS if c not in (reader.fieldnames or [])
        ]
        if missing:
            raise ValueError(f"{path.name}: missing columns {missing}")
        out: dict[str, dict[str, str]] = {}
        for row in reader:
            dom = normalize_domain(row.get("domain"))
            if dom:
                out.setdefault(dom, {k: (v or "").strip() for k, v in row.items()})
        return out


_V2_WRITE = (
    "klass_segment",
    "klass_role",
    "klass_role2",
    "customer",
    "taxo_cell",
    "prio_v2",
    "taxo_flags",
    "segment_quote",
    "role_quote",
    "taxo_staff",
    "taxo2_set_by",
)


def ingest_taxo_v2(
    csv_path: Path,
    review_set: Optional[str] = None,
    dry_run: bool = False,
    db_path: Optional[Path] = None,
) -> IngestTaxoV2Result:
    """Fill the v2 columns of every review-set row (or one set). Idempotent.

    CSV hit with at least one axis -> CSV values, taxo2_set_by='m40-v2'. Otherwise v1 klass_taxo mapped
    per section 1, taxo2_set_by='v1-mapping'. Rows a person decided (taxo2_set_by = a login) are never touched. prio_v2 is
    computed from the matrix (config), not copied from the CSV; differences are reported.
    """
    db_path = db_path or settings.PIPELINE_DB_PATH
    pipeline_db.ensure_schema(db_path)
    csv_rows = _read_csv(csv_path)
    res = IngestTaxoV2Result(csv_rows=len(csv_rows))
    segs, rls = segments(), roles()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    with pipeline_db.get_connection(db_path) as conn:
        q = "SELECT * FROM company_records WHERE review_set IS NOT NULL AND review_set != ''"
        params: list[str] = []
        if review_set:
            q += " AND review_set = ?"
            params.append(review_set)
        rows = [dict(r) for r in conn.execute(q, params).fetchall()]
        res.rows_in_scope = len(rows)
        for row in rows:
            if is_human_set(row.get("taxo2_set_by")):
                res.kept_roman += 1
                continue
            hit = csv_rows.get(normalize_domain(row["domain"]) or "")
            seg = norm_code(hit.get("segment"), segs) if hit else None
            role = norm_code(hit.get("role"), rls) if hit else None
            new: dict[str, object]
            if hit and (seg or role):
                role2 = norm_code(hit.get("role2"), rls)
                for u in unknown_customers(hit.get("customer")):
                    res.unknown_customer_values[u] = (
                        res.unknown_customer_values.get(u, 0) + 1
                    )
                new = {
                    "klass_segment": seg,
                    "klass_role": role,
                    "klass_role2": role2 if role2 and role2 != role else None,
                    "customer": norm_customer(hit.get("customer")),
                    "taxo_flags": hit.get("flags_v2") or None,
                    "segment_quote": hit.get("segment_quote") or None,
                    "role_quote": hit.get("role_quote") or None,
                    "taxo_staff": parse_staff(hit.get("staff_stated")),
                    "taxo2_set_by": SET_BY_CSV,
                }
                res.from_csv += 1
            else:
                seg, role = v1_map(row.get("klass_taxo"))
                if not seg:
                    res.no_basis.append(row["domain"])
                    continue
                new = {
                    "klass_segment": seg,
                    "klass_role": role,
                    "klass_role2": None,
                    "customer": None,
                    "taxo_flags": (hit.get("flags_v2") or None) if hit else None,
                    "segment_quote": None,
                    "role_quote": None,
                    "taxo_staff": parse_staff(hit.get("staff_stated")) if hit else None,
                    "taxo2_set_by": SET_BY_V1,
                }
                res.from_v1 += 1
            merged = {**row, **new}
            cell, prio = prio_for_row(merged)
            if row.get("prio_v2_hand") and row.get("prio_v2"):
                prio = row["prio_v2"]  # hand prio survives a re-ingest
            new["taxo_cell"], new["prio_v2"] = cell, prio
            if (
                hit
                and (hit.get("prio_v2") or "")
                and hit.get("prio_v2") != prio
                and new["taxo2_set_by"] == SET_BY_CSV
            ):
                res.prio_differs_from_csv.append(
                    f"{row['domain']}: csv {hit.get('prio_v2')} -> {prio}"
                )
            if all(row.get(k) == new[k] for k in _V2_WRITE):
                res.unchanged += 1
                continue
            res.changed += 1
            if not dry_run:
                sets = ", ".join(f"{k} = ?" for k in _V2_WRITE)
                conn.execute(
                    f"UPDATE company_records SET {sets}, taxo2_set_at = ? WHERE domain = ?"
                    f" AND {SQL_NOT_HUMAN_SET}",
                    [*(new[k] for k in _V2_WRITE), now, row["domain"]],
                )
        if dry_run:
            conn.rollback()
    logger.info(
        "ingest-taxo-v2%s: %d in scope, %d csv, %d v1, %d roman kept, %d changed, %d unchanged, %d no basis",
        " (DRY RUN)" if dry_run else "",
        res.rows_in_scope,
        res.from_csv,
        res.from_v1,
        res.kept_roman,
        res.changed,
        res.unchanged,
        len(res.no_basis),
    )
    return res


# ---------------------------------------------------------------------------
# PATCH rules (dashboard)
# ---------------------------------------------------------------------------

TAXO2_FIELDS: frozenset[str] = frozenset(
    {"klass_segment", "klass_role", "klass_role2", "customer", "prio_v2"}
)


def check_v2_value(updates: dict) -> Optional[str]:
    """Validate v2 fields in place ('' / null -> NULL). 'prio_v2': '' means back to the matrix."""
    allowed = {
        "klass_segment": segments(),
        "klass_role": roles(),
        "klass_role2": roles(),
    }
    for fld, vals in allowed.items():
        if fld not in updates:
            continue
        v = updates[fld]
        if v is None or (isinstance(v, str) and not v.strip()):
            updates[fld] = None
            continue
        if fld in UNCLEAR_FLAG and isinstance(v, str) and v.strip().upper() == UNCLEAR:
            updates[fld] = UNCLEAR  # turned into NULL + flag by apply_v2_rules
            continue
        code = norm_code(v if isinstance(v, str) else None, vals)
        if code is None:
            return f"{fld} must be one of {', '.join(vals)} or empty (got {v!r})"
        updates[fld] = code
    if "customer" in updates:
        v = updates["customer"]
        if v is not None and not isinstance(v, str):
            return f"customer must be a comma list (got {v!r})"
        bad = unknown_customers(v)
        if bad:
            return f"customer values must be among {', '.join(customers())} (got {bad})"
        parts = [p.strip().lower() for p in re.split(r"[;,|]", v or "") if p.strip()]
        if CUSTOMER_UNCLEAR.lower() in parts and len(parts) > 1:
            return "customer Unclear stands alone (clear the other customers first)"
        updates["customer"] = norm_customer(v)
    if "prio_v2" in updates:
        v = updates["prio_v2"]
        if v is None or (isinstance(v, str) and not v.strip()):
            updates["prio_v2"] = None  # back to the matrix
        else:
            match = next(
                (
                    p
                    for p in prios()
                    if isinstance(v, str) and p.lower() == v.strip().lower()
                ),
                None,
            )
            if match is None:
                return (
                    f"prio_v2 must be one of {', '.join(prios())} or empty (got {v!r})"
                )
            updates["prio_v2"] = match
    return None


# Roman 10.12: Category (MTI / Hygiene / Other) set by hand in review; it does not feed the prio matrix
EXTRA_FIELDS: frozenset[str] = frozenset({"category"})


def check_extra_value(updates: dict) -> Optional[str]:
    """Validate category in place (case-insensitive; '' / null -> NULL = derived from the segment).

    Setting it marks the row taxo_set_by='manual' with a fresh taxo_updated_at (the Fly merge keys on that).
    """
    if "category" not in updates:
        return None
    v = updates["category"]
    if v is None or (isinstance(v, str) and not v.strip()):
        updates["category"] = None
    else:
        match = (
            next((c for c in categories() if c.lower() == v.strip().lower()), None)
            if isinstance(v, str)
            else None
        )
        if match is None:
            return f"category must be one of {', '.join(categories())} or empty (got {v!r})"
        updates["category"] = match
    updates["taxo_set_by"] = "manual"
    updates["taxo_updated_at"] = datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S"
    )
    return None


# Roman 11.12: Actionable step for firms kept with Enrich (stage Reviewed). call / mail = stage
# Actionable plus the channel; deeper = stays Reviewed, act_note holds what to find out (no paid call).
ACT_DECISIONS: tuple[str, ...] = ("call", "mail", "deeper")
ACT_FIELDS: frozenset[str] = frozenset({"act_decision", "act_note"})


def apply_act_rules(
    updates: dict, current: dict, set_by: str = SET_BY_ROMAN
) -> Optional[str]:
    """Validate the Actionable fields in place against the stored row.

    act_decision needs outcome Enrich (stored or in this PATCH); '' / null clears it. Leaving Enrich
    (long list / out) clears act_decision. Any act change stamps act_set_by / act_set_at.
    """
    if "act_decision" in updates:
        v = updates["act_decision"]
        if v is None or (isinstance(v, str) and not v.strip()):
            updates["act_decision"] = None
        elif not isinstance(v, str) or v.strip().lower() not in ACT_DECISIONS:
            return f"act_decision must be one of {', '.join(ACT_DECISIONS)} or empty (got {v!r})"
        else:
            updates["act_decision"] = v.strip().lower()
    if "act_note" in updates:
        v = updates["act_note"]
        if v is not None and not isinstance(v, str):
            return "act_note must be text"
        updates["act_note"] = (v or "").strip() or None
    for f in ACT_FIELDS & updates.keys():  # an unchanged value (undo, stale page) is no decision
        if (updates[f] or None) == (current.get(f) or None):
            del updates[f]
    if updates.get("act_decision") and (
        updates.get("review_decision", current.get("review_decision")) != "enrich"
    ):
        return "act_decision needs outcome Enrich (the firm is not Reviewed and kept)"
    if (
        "review_decision" in updates
        and updates["review_decision"] != "enrich"  # long list, out or cleared (as the batch path)
        and current.get("act_decision")
        and "act_decision" not in updates
    ):
        updates["act_decision"] = (
            None  # a firm that leaves Enrich leaves the Actionable step
        )
    if ACT_FIELDS & updates.keys():
        updates["act_set_by"] = set_by
        updates["act_set_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return None


def apply_v2_rules(
    updates: dict, current: dict, set_by: str = SET_BY_ROMAN
) -> Optional[str]:
    """Server-side v2 rules for a PATCH against the stored row (current = full row).

    Any code or an outcome marks the row taxo2_set_by=set_by, the deciding person's login
    (a decision confirms the pre-fill).
    prio_v2 by hand -> prio_v2_hand=1; prio_v2 empty -> back to the matrix. Otherwise prio_v2 and taxo_cell
    are recomputed from the matrix unless the prio was set by hand; an outcome Out still means 4 Out.
    """
    touched = TAXO2_FIELDS & updates.keys()
    if not touched and "review_decision" not in updates and "out_reason" not in updates:
        return None
    if updates.get("klass_role2") and updates.get("klass_role2") == updates.get(
        "klass_role", current.get("klass_role")
    ):
        updates["klass_role2"] = None  # Role 2 is a second line, never the same role
    flags = flag_list(updates.get("taxo_flags", current.get("taxo_flags")))
    unclear_now = False
    for fld, flag in UNCLEAR_FLAG.items():
        if fld not in updates:
            continue
        flags = [f for f in flags if f != flag]
        if updates[fld] == UNCLEAR:
            updates[fld] = None
            flags.append(flag)
            unclear_now = True
        if fld == "klass_role" and updates[fld] is None:
            updates["klass_role2"] = None  # no second line without a first
    if any(f in UNCLEAR_FLAG for f in updates):
        updates["taxo_flags"] = "; ".join(flags) or None
    if unclear_now and "prio_v2" not in updates:
        updates["prio_v2"] = None  # unclear forces 3 Review: drop a hand prio
    axis_changed = bool({"klass_segment", "klass_role", "taxo_flags"} & updates.keys())
    merged = {**current, **updates}
    sent = letter_sent(current)
    hand = bool(current.get("prio_v2_hand"))
    if "prio_v2" in updates:
        if updates["prio_v2"] is None:
            hand = False
        else:
            if updates["prio_v2"] == "4 Out" and sent:
                return "letter sent in 2025: never Prio 4 (use outcome Out; the reason goes to Notes)"
            hand = True
    cell, prio = prio_for_row(merged)
    updates["taxo_cell"] = cell
    updates["prio_v2_hand"] = 1 if hand else 0
    if hand and "prio_v2" in updates:
        prio = updates["prio_v2"]
        # keep outcome and prio consistent, as M41 does for prio_taxo
        if prio == "4 Out" and "review_decision" not in updates:
            updates["review_decision"] = "out"
        elif (
            prio != "4 Out"
            and current.get("review_decision") == "out"
            and "review_decision" not in updates
        ):
            # the page may not know yet that someone set the firm Out (14.12): never reopen it by a priority
            return "this firm is Out: change the outcome first, then the priority"
    elif hand or (not axis_changed and "prio_v2" not in updates):
        # outcome-only edit: the stored prio stands (hand, matrix or imported), only Out / back from Out moves it
        prio = current.get("prio_v2") or prio
        dec = updates.get("review_decision")
        if dec == "out" and not sent:
            prio = "4 Out"
        elif dec in ("long list", "enrich") and prio == "4 Out":
            prio = "3 Review"
    updates["prio_v2"] = prio
    if touched - {"prio_v2"} or "review_decision" in updates:  # a priority alone confirms no code
        updates["taxo2_set_by"] = set_by
        updates["taxo2_set_at"] = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S"
        )
    return None


def client_config() -> dict:
    """What the review page needs: codes with labels and keys, customers, prios."""
    c = config()
    return {
        "version": c["version"],
        "segments": c["segments"],
        "roles": c["roles"],
        "customers": customers(),
        "prios": c["prios"],
        "categories": categories(),
    }


# ---------------------------------------------------------------------------
# ingest-vmaster: the shared Target funnel vMaster (RD rows) as review set vMaster
# ---------------------------------------------------------------------------

VMASTER_REQUIRED_COLUMNS: tuple[str, ...] = (
    "domain",
    "name",
    "segment",
    "role",
    "role2",
    "customer",
    "prio",
)


@dataclass
class IngestVmasterResult:
    csv_rows: int = 0
    matched: int = 0
    created: int = 0
    moved_from: dict[str, int] = field(default_factory=dict)  # old review_set -> count
    kept_roman: int = 0
    v2_set: int = 0
    unchanged: int = 0
    decisions_kept: int = 0
    prio_from_matrix: int = 0  # CSV prio empty
    bad: list[str] = field(default_factory=list)
    unknown_values: dict[str, int] = field(default_factory=dict)


def norm_prio(v: Optional[str]) -> Optional[str]:
    """'2 Add-on', '2', 'add-on' -> '2 Add-on'; None when empty or unknown."""
    s = (v or "").strip().lower()
    if not s:
        return None
    for i, label in enumerate(prios(), 1):
        if (
            s == label.lower()
            or s == str(i)
            or s.startswith(f"{i} ")
            or s == label.split(" ", 1)[1].lower()
        ):
            return label
    return None


def ingest_vmaster(
    csv_path: Path,
    review_set: str = "vMaster",
    dry_run: bool = False,
    db_path: Optional[Path] = None,
) -> IngestVmasterResult:
    """Tag the vMaster domains with review_set, create missing rows minimally, take the v2 values from the CSV.

    review_set is one value per firm: matched firms move into the set (counts per old set reported); their
    review decisions, comments and out reasons stay. v2 values: CSV segment / role / role2 / customer / prio
    (prio empty -> matrix), taxo2_set_by='vmaster'; rows a person decided keep their v2 values. A CSV
    'Unclear' on an axis stores NULL plus the unclear flag, as the view does. Idempotent.
    """
    db_path = db_path or settings.PIPELINE_DB_PATH
    pipeline_db.ensure_schema(db_path)
    with csv_path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [
            c for c in VMASTER_REQUIRED_COLUMNS if c not in (reader.fieldnames or [])
        ]
        if missing:
            raise ValueError(f"{csv_path.name}: missing columns {missing}")
        csv_rows = [{k: (v or "").strip() for k, v in r.items()} for r in reader]
    res = IngestVmasterResult(csv_rows=len(csv_rows))
    segs, rls = segments(), roles()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")

    def unknown(kind: str, val: str) -> None:
        key = f"{kind}: {val}"
        res.unknown_values[key] = res.unknown_values.get(key, 0) + 1

    with pipeline_db.get_connection(db_path) as conn:
        by_norm: dict[str, dict] = {}
        for r in conn.execute("SELECT * FROM company_records").fetchall():
            n = normalize_domain(r["domain"])
            if n and n not in by_norm:
                by_norm[n] = dict(r)
        seen: set[str] = set()
        for row in csv_rows:
            dom = normalize_domain(row.get("domain"))
            if not dom:
                res.bad.append(row.get("domain") or "<empty>")
                continue
            if dom in seen:
                continue
            seen.add(dom)
            cur = by_norm.get(dom)
            if cur is None:
                res.created += 1
                cur = {
                    "domain": dom,
                    "full_name": row.get("name") or dom,
                    "review_set": review_set,
                }
                if not dry_run:
                    conn.execute(
                        """INSERT INTO company_records (id, domain, full_name, profile_id, source, pipeline_stage,
                           ingested_at, review_set) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            hashlib.md5(dom.encode()).hexdigest()[:12],
                            dom,
                            cur["full_name"],
                            "mti_germany",
                            review_set,
                            pipeline_db.STAGE_INGESTED,
                            now,
                            review_set,
                        ),
                    )
                by_norm[dom] = cur
            else:
                res.matched += 1
                old = cur.get("review_set") or ""
                if old != review_set:
                    res.moved_from[old or "(none)"] = (
                        res.moved_from.get(old or "(none)", 0) + 1
                    )
                    if not dry_run:
                        conn.execute(
                            "UPDATE company_records SET review_set = ? WHERE domain = ?",
                            (review_set, cur["domain"]),
                        )
                if cur.get("review_decision"):
                    res.decisions_kept += 1
            if is_human_set(cur.get("taxo2_set_by")):
                res.kept_roman += 1
                continue
            flags = [
                f
                for f in flag_list(cur.get("taxo_flags"))
                if f not in UNCLEAR_FLAG.values()
            ]
            vals: dict[str, object] = {}
            for fld, raw, allowed in (
                ("klass_segment", row.get("segment"), segs),
                ("klass_role", row.get("role"), rls),
            ):
                if (raw or "").strip().lower() == "unclear":
                    vals[fld] = None
                    flags.append(UNCLEAR_FLAG[fld])
                else:
                    vals[fld] = norm_code(raw, allowed)
                    if raw and vals[fld] is None:
                        unknown(fld, raw)
            r2 = norm_code(row.get("role2"), rls)
            if (
                row.get("role2")
                and r2 is None
                and row["role2"].lower() not in ("none", "-")
            ):
                unknown("klass_role2", row["role2"])
            vals["klass_role2"] = (
                r2 if r2 and r2 != vals["klass_role"] and vals["klass_role"] else None
            )
            for u in unknown_customers(row.get("customer")):
                unknown("customer", u)
            vals["customer"] = norm_customer(row.get("customer"))
            vals["taxo_flags"] = "; ".join(flags) or None
            merged = {**cur, **vals}
            cell, matrix_prio = prio_for_row(merged)
            prio = norm_prio(row.get("prio"))
            if row.get("prio") and prio is None:
                unknown("prio", row["prio"])
            if prio is None:
                prio = matrix_prio
                res.prio_from_matrix += 1
            vals.update(
                {
                    "taxo_cell": cell,
                    "prio_v2": prio,
                    "prio_v2_hand": 0,
                    "taxo2_set_by": SET_BY_VMASTER,
                }
            )
            if all(cur.get(k) == v for k, v in vals.items()):
                res.unchanged += 1
                continue
            res.v2_set += 1
            if not dry_run:
                conn.execute(
                    f"UPDATE company_records SET {', '.join(f'{k} = ?' for k in vals)}, taxo2_set_at = ?"
                    f" WHERE domain = ? AND {SQL_NOT_HUMAN_SET}",
                    [*vals.values(), now, cur["domain"]],
                )
        if dry_run:
            conn.rollback()
    logger.info(
        "ingest-vmaster %s%s: %d rows, %d matched, %d created, %d roman kept, %d v2 set, %d unchanged",
        review_set,
        " (DRY RUN)" if dry_run else "",
        res.csv_rows,
        res.matched,
        res.created,
        res.kept_roman,
        res.v2_set,
        res.unchanged,
    )
    return res

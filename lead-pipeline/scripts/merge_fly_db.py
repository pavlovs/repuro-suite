"""Merge Fly's /data/pipeline.db (Roman's live review) into the local Phase 1 master.

    fly sftp get -a repuro-suite /data/pipeline.db data/fly_pull.db      # PowerShell (Git Bash mangles /data)
    python scripts/merge_fly_db.py --fly data/fly_pull.db                # report only
    python scripts/merge_fly_db.py --fly data/fly_pull.db --apply        # merge into data/pipeline.db

Rules (PLAN-M41 "Fly live patch", handoff 09.12.2026):
- Fly-newer review edits win: a Fly row whose taxo_updated_at is newer than the local one brings its M41
  review fields (klass_taxo, prio_taxo, review_decision, out_reason, review_comment, taxo_set_by,
  taxo_updated_at) verbatim; the same for taxonomy v2 fields when Fly's taxo2_set_at is newer, and for the
  Actionable step (act_decision, act_note, act_set_by, act_set_at) when Fly's act_set_at is newer.
- review_set travels with the review fields (a firm moved into another set on Fly moves locally too).
- Fly-only activity_log rows are copied; the newest Fly-only row per (domain, field) sets that field
  locally to Fly's current value (Roman's Phase I hand edits on Fly), unless a local log row for the
  same field is newer.
- Local review decisions and local-newer hand edits are never replaced; nothing else is touched.
- Report mode opens the local DB read-only and never creates a file.
- Fly-only firms (created on Fly) are inserted with every column Fly has.
--apply copies data/pipeline.db to data/pipeline-backup-<stamp>-preFlyMerge.db first (skip with --no-backup).
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

REVIEW_FIELDS = (
    "review_set",
    "klass_taxo",
    "prio_taxo",
    "review_decision",
    "out_reason",
    "review_comment",
    "taxo_set_by",
    "taxo_updated_at",
    "category",  # Roman 10.12: set in review, stamps taxo_updated_at
)
V2_FIELDS = (
    "klass_segment",
    "klass_role",
    "klass_role2",
    "customer",
    "prio_v2",
    "prio_v2_hand",
    "taxo_cell",
    "taxo_flags",
    "taxo2_set_by",
    "taxo2_set_at",
)
# Roman 11.12: Actionable step, travels when Fly's act_set_at is newer
ACT_FIELDS = ("act_decision", "act_note", "act_set_by", "act_set_at")
LOG_KEY = ("domain", "actor", "field", "old_value", "new_value", "changed_at")


def _rows(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict]:
    conn.row_factory = sqlite3.Row
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def _cols(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def summary(conn: sqlite3.Connection) -> dict:
    return {
        "rows": conn.execute("SELECT COUNT(*) FROM company_records").fetchone()[0],
        "sets": dict(
            conn.execute(
                "SELECT review_set, COUNT(*) FROM company_records WHERE review_set IS NOT NULL GROUP BY 1"
            ).fetchall()
        ),
        "decisions": {
            f"{s}/{d}": n
            for s, d, n in conn.execute(
                "SELECT review_set, review_decision, COUNT(*) FROM company_records"
                " WHERE COALESCE(review_decision,'') != '' GROUP BY 1, 2"
            ).fetchall()
        },
        # rows a person decided; keep in step with taxonomy_v2.SQL_NOT_HUMAN_SET (script stays standalone)
        "roman_v2": conn.execute(
            "SELECT COUNT(*) FROM company_records WHERE NOT ("
            "COALESCE(taxo2_set_by, '') IN ('', 'm40-v2', 'v1-mapping', 'vmaster'))"
        ).fetchone()[0],
        "log": conn.execute("SELECT COUNT(*) FROM activity_log").fetchone()[0],
    }


def merge(fly_path: Path, local_path: Path, apply: bool = False) -> dict:
    """Merge fly into local; returns the report. Nothing is written unless apply=True."""
    for p in (fly_path, local_path):
        if not Path(p).is_file():
            raise FileNotFoundError(f"not a file: {p}")
    fly = sqlite3.connect(f"file:{Path(fly_path).as_posix()}?mode=ro", uri=True)
    local = sqlite3.connect(
        str(local_path) if apply else f"file:{Path(local_path).as_posix()}?mode=ro",
        uri=not apply,
    )
    rep: dict = {
        "before_local": summary(local),
        "fly": summary(fly),
        "changes": Counter(),
        "examples": [],
    }
    lcols = _cols(local, "company_records")
    fcols = _cols(fly, "company_records")
    common = [c for c in fcols if c in lcols]
    missing = [c for c in fcols if c not in lcols]
    if missing:
        rep["warning"] = (
            f"Fly has columns local lacks (run ensure_schema first): {missing}"
        )
    fly_rows = {r["domain"]: r for r in _rows(fly, "SELECT * FROM company_records")}
    local_rows = {r["domain"]: r for r in _rows(local, "SELECT * FROM company_records")}
    updates: list[tuple[str, dict]] = []
    inserts: list[dict] = []
    for dom, f in fly_rows.items():
        cur = local_rows.get(dom)
        if cur is None:
            inserts.append({c: f[c] for c in common})
            rep["changes"]["rows inserted (Fly-only firm)"] += 1
            continue
        upd: dict = {}
        if (f.get("taxo_updated_at") or "") > (cur.get("taxo_updated_at") or ""):
            upd.update({c: f[c] for c in REVIEW_FIELDS if c in common})
            rep["changes"]["review edits (Fly newer)"] += 1
            if len(rep["examples"]) < 10:
                rep["examples"].append(
                    (
                        dom,
                        cur.get("review_decision"),
                        f.get("review_decision"),
                        f.get("taxo_updated_at"),
                    )
                )
        if "taxo2_set_at" in common and (f.get("taxo2_set_at") or "") > (
            cur.get("taxo2_set_at") or ""
        ):
            upd.update({c: f[c] for c in V2_FIELDS if c in common})
            rep["changes"]["v2 edits (Fly newer)"] += 1
        if "act_set_at" in common and (f.get("act_set_at") or "") > (
            cur.get("act_set_at") or ""
        ):
            upd.update({c: f[c] for c in ACT_FIELDS if c in common})
            rep["changes"]["Actionable steps (Fly newer)"] += 1
        if upd:
            updates.append((dom, upd))
    # activity_log: Fly-only rows, newest per (domain, field) applied
    local_log = _rows(local, "SELECT * FROM activity_log")
    lkeys = {tuple(r[k] for k in LOG_KEY) for r in local_log}
    local_latest: dict[tuple[str, str], str] = {}
    for r in local_log:
        key = (r["domain"], r["field"])
        local_latest[key] = max(local_latest.get(key, ""), r["changed_at"] or "")
    fly_log = _rows(fly, "SELECT * FROM activity_log ORDER BY changed_at, id")
    fly_only = [r for r in fly_log if tuple(r[k] for k in LOG_KEY) not in lkeys]
    rep["changes"]["activity_log rows copied (Fly-only)"] = len(fly_only)
    latest: dict[tuple[str, str], dict] = {}
    for r in fly_only:
        latest[(r["domain"], r["field"])] = r
    field_sets: list[tuple[str, str, object]] = []
    for (dom, fld), r in latest.items():
        if (
            fld not in lcols
            or dom not in local_rows
            or fld in REVIEW_FIELDS
            or fld in V2_FIELDS
            or fld in ACT_FIELDS
        ):
            continue
        if local_latest.get((dom, fld), "") >= (r["changed_at"] or ""):
            rep["changes"]["hand edits kept (local newer)"] += 1
            continue
        field_sets.append(
            (dom, fld, fly_rows[dom][fld] if fld in fly_rows[dom] else r["new_value"])
        )
    rep["changes"]["hand edits applied from Fly-only log rows"] = len(field_sets)
    rep["changes"]["rows with review or v2 updates"] = len(updates)
    if apply:
        with local:
            for row in inserts:
                local.execute(
                    f"INSERT INTO company_records ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                    list(row.values()),
                )
            for dom, upd in updates:
                local.execute(
                    f"UPDATE company_records SET {', '.join(f'{k} = ?' for k in upd)} WHERE domain = ?",
                    [*upd.values(), dom],
                )
            for dom, fld, val in field_sets:
                local.execute(
                    f"UPDATE company_records SET {fld} = ? WHERE domain = ?", (val, dom)
                )
            for r in fly_only:
                local.execute(
                    "INSERT INTO activity_log (domain, actor, field, old_value, new_value, changed_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    tuple(r[k] for k in LOG_KEY),
                )
        rep["integrity"] = local.execute("PRAGMA integrity_check").fetchone()[0]
    rep["after_local"] = summary(local)
    fly.close()
    local.close()
    return rep


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--fly", type=Path, required=True, help="pulled copy of Fly's /data/pipeline.db"
    )
    ap.add_argument("--local", type=Path, default=HERE / "data" / "pipeline.db")
    ap.add_argument(
        "--apply", action="store_true", help="write the merge (default: report only)"
    )
    ap.add_argument(
        "--no-backup", action="store_true", help="skip the automatic local backup"
    )
    a = ap.parse_args()
    if a.apply and not a.no_backup:
        stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
        bak = a.local.with_name(f"{a.local.stem}-backup-{stamp}-preFlyMerge.db")
        shutil.copy2(a.local, bak)
        print(f"backup: {bak}")
    rep = merge(a.fly, a.local, apply=a.apply)
    print(f"\nFly -> local merge {'APPLIED' if a.apply else '(report only)'}")
    print("-" * 60)
    for k in ("fly", "before_local", "after_local"):
        print(f"  {k:12s} {rep[k]}")
    for k, v in sorted(rep["changes"].items()):
        print(f"  {v:5d}  {k}")
    if rep["examples"]:
        print("  examples (domain, local decision, Fly decision, Fly stamp):")
        for e in rep["examples"]:
            print(f"    {e}")
    if rep.get("warning"):
        print(f"  WARNING: {rep['warning']}")
    if "integrity" in rep:
        print(f"  integrity: {rep['integrity']}")
    print("-" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())

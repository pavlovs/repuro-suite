"""Relabel the live owner_phone_kind='direct' rows with the rebuilt contact job (Roman 15.12.2026).

On 15.12.2026 41 of the 48 live "direct" numbers were wrong (dates, tax and customs ids, colleagues,
switchboards, a Czech sister firm, two numbers run together). This script re-researches those firms
with ``contact_job.research`` (no mail server check, no profile search) and prints the diff list:
domain, person, old number, new number and kind, the change, and the page.

DRY RUN by default: the DB is opened read-only and nothing is written. ``--apply`` writes the diff
(fill-only: a number a person typed is never touched; activity_log actor ``contact-research``) and
runs only on Roman's go, on a DB that has a fresh backup (``--backup`` must name it) and after a
fresh read of activity_log (another session wrote live rows on 14.12).

    python scripts/relabel_contact_phones.py --db PATH [--from-json RUN.json] [--out diff.json]
    python scripts/relabel_contact_phones.py --db PATH --from-json RUN.json --apply --backup BACKUP.db
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.pipeline import contact_job as cj  # noqa: E402
from src.pipeline import db as pipeline_db  # noqa: E402

JOB_ACTORS = ("contact-research", "register-rematch", "imprint")
# values the register rematch wrote on 14.12 (3,931 writes on 310 firms) are never overwritten here
PROTECTED_ACTORS = ("register-rematch",)


def _last_actor(conn: sqlite3.Connection, domain: str) -> Optional[str]:
    """Who last wrote owner_phone or owner_phone_kind of this firm."""
    r = conn.execute(
        "SELECT actor FROM activity_log WHERE domain = ? AND field IN ('owner_phone', 'owner_phone_kind')"
        " ORDER BY id DESC LIMIT 1",
        (domain,),
    ).fetchone()
    return r[0] if r else None


def _typed_by_a_person(conn: sqlite3.Connection, domain: str) -> bool:
    """The latest owner_phone write came from a login, not a job."""
    r = conn.execute(
        "SELECT actor FROM activity_log WHERE domain = ? AND field = 'owner_phone' ORDER BY id DESC LIMIT 1",
        (domain,),
    ).fetchone()
    return bool(r) and r[0] not in JOB_ACTORS


def diff(conn: sqlite3.Connection, results: dict[str, dict]) -> list[dict]:
    rows = conn.execute(
        "SELECT domain, contact_name, owner_phone, owner_phone_kind, contact_url, red_flags FROM company_records"
        " WHERE owner_phone_kind = 'direct' ORDER BY domain"
    ).fetchall()
    out = []
    for r in rows:
        res = results.get(r["domain"]) or {}
        new_phone, new_kind = res.get("phone"), res.get("phone_kind")
        if cj.wrong_website(r):
            change = "keep (wrong website, not researched)"
        elif _typed_by_a_person(conn, r["domain"]):
            change = "keep (typed by a person)"
        elif _last_actor(conn, r["domain"]) in PROTECTED_ACTORS:
            change = "keep (written by register-rematch, check by hand)"
        elif (
            res.get("status") in (None, "failed", "not in the DB")
            or res.get("pages", 1) == 0
        ):
            change = "keep (site not readable now, check by hand)"
        elif new_kind == "direct" and new_phone == r["owner_phone"]:
            change = "keep direct"
        elif new_kind == "direct":
            change = "new direct number"
        elif new_phone:
            change = (
                "to switchboard"
                if new_phone == r["owner_phone"]
                else "replace with switchboard"
            )
        else:
            change = "drop (no valid number)"
        out.append(
            {
                "domain": r["domain"],
                "person": r["contact_name"],
                "old_phone": r["owner_phone"],
                "new_phone": new_phone
                if not change.startswith("keep (")
                else r["owner_phone"],
                "new_kind": new_kind if not change.startswith("keep (") else "direct",
                "change": change,
                "page": res.get("phone_url") or r["contact_url"],
                "route": res.get("route"),
            }
        )
    return out


def apply(conn: sqlite3.Connection, rows: list[dict]) -> int:
    """Writes the diff, but only where the row still holds the number the diff was made from and no
    person has typed a number since (a stale diff or a newer value is left alone)."""
    n = 0
    for d in rows:
        if (
            d["change"].startswith("keep")
            or _typed_by_a_person(conn, d["domain"])
            or _last_actor(conn, d["domain"]) in PROTECTED_ACTORS
        ):
            continue
        cur = conn.execute(
            "SELECT owner_phone, owner_phone_kind FROM company_records WHERE domain = ?", (d["domain"],)
        ).fetchone()
        if cur is None or cur[0] != d["old_phone"] or cur[1] != "direct":
            continue
        phone = d["new_phone"] if d["change"] != "drop (no valid number)" else None
        kind = d["new_kind"] if phone else None
        for col, old, new in (("owner_phone", cur[0], phone), ("owner_phone_kind", cur[1], kind)):
            if old != new:
                upd = conn.execute(
                    f"UPDATE company_records SET {col} = ? WHERE domain = ? AND owner_phone IS ?",
                    (new, d["domain"], cur[0] if col == "owner_phone" else phone),
                )
                if upd.rowcount:  # changed meanwhile: nothing written, nothing logged
                    pipeline_db.log_activity(conn, d["domain"], cj.ACTOR, col, old, new)
        n += 1
    return n


def main(argv: Optional[list[str]] = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument(
        "--from-json",
        type=Path,
        help="results of contact_job --dry-run --domains (skips the re-research)",
    )
    ap.add_argument("--out", type=Path, help="write the diff list as JSON")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument(
        "--apply", action="store_true", help="write the diff (Roman's go only)"
    )
    ap.add_argument(
        "--backup", type=Path, help="with --apply: the fresh backup of --db"
    )
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    if a.apply and not (a.backup and a.backup.exists() and a.backup.stat().st_size > 0):
        ap.error("--apply needs --backup naming an existing backup of the DB")
    ro = sqlite3.connect(cj.ro_uri(a.db), uri=True)
    ro.row_factory = sqlite3.Row
    if a.from_json:
        results = {
            r["domain"]: r for r in json.loads(a.from_json.read_text(encoding="utf-8"))
        }
    else:
        domains = [
            r[0]
            for r in ro.execute(
                "SELECT domain FROM company_records WHERE owner_phone_kind = 'direct'"
            )
        ]
        results = {
            r["domain"]: r for r in cj.dry_run_domains(a.db, domains, workers=a.workers)
        }
    rows = diff(ro, results)
    ro.close()
    for d in rows:
        print(
            f"{d['domain']:28} {d['old_phone'] or '':18} -> {d['new_phone'] or '':18} {d['new_kind'] or '':11} {d['change']}"
        )
    counts: dict[str, int] = {}
    for d in rows:
        counts[d["change"]] = counts.get(d["change"], 0) + 1
    print(json.dumps(counts, ensure_ascii=False))
    if a.out:
        a.out.write_text(
            json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    if a.apply:
        with sqlite3.connect(a.db, timeout=10) as conn:
            print("applied", apply(conn, rows))
    else:
        print("dry run: nothing written")


if __name__ == "__main__":
    main()

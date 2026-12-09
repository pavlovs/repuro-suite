"""M39: tag Roman's MTI review list as batch BA12. Dry run by default; --apply writes.

Input: record ids (company_records.id), as arguments and / or one per line in --ids-file.
Sets briefaktion = 'BA12' and nothing else. Skips (and prints) every record whose briefaktion is
BA1..BA10 or testbatch (already sent). Prints ids not found, records already BA12, and records
re-tagged from another value (e.g. BA11). Plan and write run inside one BEGIN IMMEDIATE.

Usage:
  python scripts/m39_tag_review.py --ids-file ids.txt            # dry run
  python scripts/m39_tag_review.py --ids-file ids.txt --apply
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import settings  # noqa: E402
from src.pipeline.db import MTI_SENT_BATCHES  # noqa: E402

TAG = "BA12"


def plan(conn: sqlite3.Connection, ids: list[str]) -> dict[str, list[tuple]]:
    out: dict[str, list[tuple]] = {
        "tag": [],
        "retag": [],
        "skip_sent": [],
        "already": [],
        "missing": [],
    }
    for rid in ids:
        row = conn.execute(
            "SELECT id, domain, full_name, briefaktion FROM company_records WHERE id = ?",
            (rid,),
        ).fetchone()
        if row is None:
            out["missing"].append((rid,))
            continue
        ba = row[3] or ""
        if ba in MTI_SENT_BATCHES:
            out["skip_sent"].append(tuple(row))
        elif ba == TAG:
            out["already"].append(tuple(row))
        elif ba:
            out["retag"].append(tuple(row))
        else:
            out["tag"].append(tuple(row))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Tag the MTI review list as BA12 (dry run default)"
    )
    ap.add_argument("ids", nargs="*", help="record ids")
    ap.add_argument("--ids-file", type=Path, default=None)
    ap.add_argument("--db", type=Path, default=settings.PIPELINE_DB_PATH)
    ap.add_argument("--apply", action="store_true", help="write briefaktion='BA12'")
    args = ap.parse_args()

    ids = list(args.ids)
    if args.ids_file:
        ids += [
            x.strip()
            for x in args.ids_file.read_text(encoding="utf-8").splitlines()
            if x.strip()
        ]
    ids = list(dict.fromkeys(ids))
    if not ids:
        print("no ids given")
        return 2

    conn = sqlite3.connect(args.db, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE" if args.apply else "BEGIN")  # dry run takes no write lock
        p = plan(conn, ids)
        for k, rows in p.items():
            print(f"{k:10s} {len(rows):5d}")
            if k != "tag":
                for r in rows:
                    print("   ", " | ".join(str(x) for x in r))
        todo = [r[0] for r in p["tag"] + p["retag"]]
        if args.apply and todo:
            conn.executemany(
                "UPDATE company_records SET briefaktion = ? WHERE id = ?",
                [(TAG, rid) for rid in todo],
            )
            conn.execute("COMMIT")
            print(f"APPLIED: {len(todo)} records set to {TAG}")
        else:
            conn.execute("ROLLBACK")
            print(f"DRY RUN: would set {len(todo)} records to {TAG} (--apply to write)")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

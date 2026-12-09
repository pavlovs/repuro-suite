"""Ingest a new Briefaktion batch from a JSON payload into pipeline.db (idempotent).

Usage: python ingest_batch_payload.py <db> <payload.json> [--apply]

Payload: {"briefaktion": "BA10", "records": [{"domain": ..., "fields": {...}}, ...]}

- Domain not in DB           -> INSERT (source MANUAL, stage classified, filter_pass 1, briefaktion set).
- Domain in DB, briefaktion NULL (never assigned) -> UPDATE: briefaktion + payload fields.
- Domain in DB with another briefaktion -> SKIP (never re-tags a record from an earlier batch).
- Domain already in this batch -> UPDATE only fields whose value differs (re-run = 0 changes).
Every write is logged to activity_log (actor=roman). Standalone: runs on Fly with python3 only.
"""

import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone

DB, PAYLOAD = sys.argv[1], sys.argv[2]
APPLY = "--apply" in sys.argv
ACTOR = "roman"

payload = json.load(open(PAYLOAD, encoding="utf-8"))
BA = payload["briefaktion"]
con = sqlite3.connect(DB)
con.row_factory = sqlite3.Row
cols = {r[1] for r in con.execute("PRAGMA table_info(company_records)")}


def log(dom, field, old, new):
    con.execute(
        "INSERT INTO activity_log (domain, actor, field, old_value, new_value) VALUES (?,?,?,?,?)",
        (
            dom,
            ACTOR,
            field,
            None if old is None else str(old),
            None if new is None else str(new),
        ),
    )


stats = {
    "insert": 0,
    "update_fields": 0,
    "retag": 0,
    "skip_other_batch": [],
    "unchanged": 0,
}
now = datetime.now(timezone.utc).isoformat()
for rec in payload["records"]:
    dom = rec["domain"]
    fields = {k: v for k, v in rec["fields"].items() if k in cols}
    unknown = set(rec["fields"]) - cols
    if unknown:
        sys.exit(f"unknown columns for {dom}: {unknown}")
    cur = con.execute(
        "SELECT * FROM company_records WHERE domain = ?", (dom,)
    ).fetchone()
    if cur is None:
        row = {
            "id": hashlib.md5(dom.encode()).hexdigest()[:12],
            "domain": dom,
            "source": "MANUAL",
            "pipeline_stage": "classified",
            "profile_id": "medtech_germany",
            "ingested_at": now,
            "filter_pass": 1,
            "briefaktion": BA,
            **fields,
        }
        stats["insert"] += 1
        if APPLY:
            con.execute(
                f"INSERT INTO company_records ({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                list(row.values()),
            )
            log(dom, "briefaktion", None, BA)
        continue
    cur = dict(cur)
    if cur["briefaktion"] not in (None, "", BA):
        stats["skip_other_batch"].append((dom, cur["briefaktion"]))
        continue
    # never blank an existing value with an empty payload value
    changes = {
        k: v for k, v in fields.items() if cur.get(k) != v and v not in (None, "")
    }
    if cur["briefaktion"] != BA:
        changes.update(
            {
                "briefaktion": BA,
                "source": "MANUAL",
                "pipeline_stage": "classified",
                "filter_pass": 1,
            }
        )
        stats["retag"] += 1
    if not changes:
        stats["unchanged"] += 1
        continue
    stats["update_fields"] += len(changes)
    if APPLY:
        con.execute(
            f"UPDATE company_records SET {','.join(f'{k} = ?' for k in changes)} WHERE domain = ?",
            [*changes.values(), dom],
        )
        for k, v in changes.items():
            log(dom, k, cur.get(k), v)

if APPLY:
    con.commit()
n = con.execute(
    "SELECT COUNT(*) FROM company_records WHERE briefaktion = ?", (BA,)
).fetchone()[0]
print(
    ("APPLIED " if APPLY else "DRY-RUN ") + json.dumps(stats, ensure_ascii=False),
    f"| {BA} rows in DB: {n}",
)
con.close()

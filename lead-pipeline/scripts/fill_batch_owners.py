"""Fetch Gesellschafter via OpenRegister for batch records that have no owner data yet (24.09.2026, BA10).

Usage: python scripts/fill_batch_owners.py <targets.json> [--cap 600]
targets.json: [{"domain", "name", "plz", "register", "cid" (optional, already verified)}]
- cid known  -> owners (10 cr, cached responses are free)
- cid unknown -> autocomplete (1 cr) on name variants; a hit counts ONLY if its PLZ or HRB number matches the
  Impressum (score-based picks were wrong 3x on 23.09), then owners.
Writes openregister_owners (local pipeline.db) and data/exports/<stamp>_owners_log.json.
"""

import datetime as dt
import json
import re
import sqlite3
import sys
from pathlib import Path

LP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LP / "tools" / "openregister_screen_2026_09"))
import orclient as oc  # noqa: E402

TARGETS = json.load(open(sys.argv[1], encoding="utf-8"))
CAP = int(sys.argv[sys.argv.index("--cap") + 1]) if "--cap" in sys.argv else 600
LEGAL = r"\b(gmbh\s*&\s*co\.?\s*kg|gmbh|ag|kg|mbh|e\.?k\.?|ug)\b"
con = sqlite3.connect(LP / "data" / "pipeline.db")
start = oc.credits_used()


def verified(r, plz, hrb):
    cid = r.get("company_id") or ""
    zp = (r.get("address") or {}).get("postal_code")
    return (plz and zp == plz) or (hrb and re.search(rf"-{hrb}(\b|_|-|$)", cid))


log = []
for t in TARGETS:
    if oc.credits_used() - start > CAP:
        log.append({**t, "status": "cap reached"})
        continue
    plz = (t.get("plz") or "")[:5]
    m = re.search(r"HR[AB]\s*(\d+)", t.get("register") or "")
    hrb = m.group(1) if m else None
    cid, how = t.get("cid"), "known"
    if not cid:
        base = re.sub(r"\(.*?\)", "", t["name"] or "")
        short = " ".join(re.sub(LEGAL, " ", base, flags=re.I).split())
        for q in dict.fromkeys([base.strip(), short, " ".join(short.split()[:2])]):
            if not q:
                continue
            hit = next(
                (
                    r
                    for r in oc.autocomplete(q).get("results") or []
                    if verified(r, plz, hrb)
                ),
                None,
            )
            if hit:
                cid, how = (
                    hit["company_id"],
                    f"ac:{q} -> {hit['name']} ({(hit.get('address') or {}).get('formatted_value')})",
                )
                break
    if not cid:
        log.append({**t, "status": "no verified register match"})
        continue
    o = oc.owners(cid)
    if "_status" in o:
        log.append({**t, "cid": cid, "status": f"owners error {str(o)[:80]}"})
        continue
    owners = []
    for w in o.get("owners") or []:
        np_, lp = w.get("natural_person") or {}, w.get("legal_person") or {}
        row = (
            cid,
            w.get("name"),
            w.get("type"),
            w.get("relation_type"),
            np_.get("date_of_birth"),
            w.get("percentage_share"),
            w.get("nominal_share"),
            lp.get("city"),
        )
        con.execute(
            "INSERT OR REPLACE INTO openregister_owners VALUES (?,?,?,?,?,?,?,?)", row
        )
        owners.append(
            {
                "name": row[1],
                "type": row[2],
                "relation": row[3],
                "dob": row[4],
                "share": row[5],
                "city": row[7],
            }
        )
    con.execute(
        "INSERT OR IGNORE INTO openregister_screen (company_id, name, cls_verdict, pipeline_contact, screened_at) VALUES (?,?,?,?,?)",
        (cid, t["name"], "BA10", t["domain"], dt.date.today().isoformat()),
    )
    con.commit()
    log.append({**t, "cid": cid, "how": how, "status": "ok", "owners": owners})
    print(f"  {t['domain']:30} {cid:30} {len(owners)} owners | {how[:70]}")

out = LP / "data" / "exports" / f"{dt.date.today():%y%m%d}_owners_log.json"
json.dump(log, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(
    f"done {sum(1 for x in log if x['status'] == 'ok')}/{len(log)} | credits this run {oc.credits_used() - start} | log {out}"
)
for x in log:
    if x["status"] != "ok":
        print("  NOT DONE", x["domain"], "|", x["status"])

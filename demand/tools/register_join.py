"""Join the 30.11.2026 register pull to TED winner keys: reference/register_301126.json.

python tools/register_join.py <register_pull_301126.csv>

Per matched firm: staff, revenue and EBITDA with their basis (published in the register filing,
or estimate: net income proxy or the register's model value), financial year, owner class where
the 30.11 check closed it. Where the check corrected the EBITDA (short year, one-off), the
corrected run-rate range from the check replaces the register value. No owner names are copied.
"""

import csv
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.dm.pools import winner_key  # noqa: E402

# EBITDA run-rate ranges from the 30.11 checks (README "Checks closed 30.11.2026"), M EUR
CHECKED = {"hestomed": (0.9, 1.1), "berlinux solutions": (0.9, 1.4)}


def num(x):
    try:
        return round(float(x), 3)
    except (TypeError, ValueError):
        return None


def main(path):
    out = {}
    with open(path, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        if r["status"] != "matched":
            continue
        keys = [k for k in (winner_key(r["label"]), winner_key(r["name"])) if k]
        if not keys:
            continue
        rev, rev_pub = num(r["revenue_meur"]), True
        if rev is None:
            rev, rev_pub = num(r["est_revenue_meur"]), False
        eb, eb_pub = num(r["ebitda_meur"]), True
        if eb is None:
            eb, eb_pub = num(r["ebitda_proxy_meur"]), False
            if eb is None:
                eb = num(r["est_ebitda_meur"])
        rec = {
            "staff": int(r["employees"]) if (r["employees"] or "").isdigit() else None,
            "rev": rev,
            "rev_pub": rev_pub and rev is not None,
            "ebitda": eb,
            "ebitda_pub": eb_pub and eb is not None,
            "fy": (r["fy"] or "")[:4] or None,
            "own": r.get("own_class") or None,
        }
        for k in keys:
            if k in CHECKED:
                rec["ebitda"], rec["ebitda_pub"] = list(CHECKED[k]), False
            out[k] = rec
    dst = ROOT / "reference" / "register_301126.json"
    tmp = dst.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(
            {
                "source": "Register pull 30.11.2026 (OpenRegister), finding phase",
                "firms": out,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    os.replace(tmp, dst)  # write to temp, then replace: OneDrive has no backup
    print(len(out), "firms ->", dst)


if __name__ == "__main__":
    main(sys.argv[1])

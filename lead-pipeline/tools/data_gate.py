"""Release gate over a pipeline.db: is the firm data complete where a person has to judge it (Roman 14.12.2026)?

Counts, per funnel stage, the review-set firms whose panel would show a hole or a wrong fact, and fails when a
share passes its limit. Read only, no network. Run it on a fresh copy of the live database before and after
every ALLEX release and every data run:

    python tools/data_gate.py --db PATH [--list CHECK]

Why it exists: 108 of 309 enriched firms were "not found" in the register, 820 of 1,850 firms had a page title or
a web domain as their name and 158 of 170 matched firms had no street, while every unit test passed.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.pipeline import imprint  # noqa: E402
from src.pipeline.dashboard import register_info, site_phone  # noqa: E402


def _reg(r: sqlite3.Row) -> dict:
    return register_info(r) or {}


# (key, what it means, stage, limit as a share of the stage's firms, test of a firm with a hole)
CHECKS = (
    ("title", "a page title as the firm name", "all", 0.0, lambda r: imprint.is_page_title(r["full_name"], r["domain"])),
    ("domain", "the web domain as the firm name", "enriched", 0.02, lambda r: (r["full_name"] or "").lower().replace("www.", "") == r["domain"].lower().replace("www.", "")),
    ("search", "register not searched under the right name", "enriched", 0.05, lambda r: bool(_reg(r).get("due")) or not r["register_status"]),
    ("match", "searched, no register match (German firms)", "enriched", 0.15,
     lambda r: r["register_status"] == "not found" and not _reg(r).get("due") and not _reg(r).get("foreign") and not r["gesellschafter_name"]),
    ("owner", "no owner", "enriched", 0.20, lambda r: not r["gesellschafter_name"]),
    ("address", "no street or no town", "enriched", 0.10, lambda r: not r["street"] or not r["plz_ort"]),
    ("director", "no managing director and no person as owner", "enriched", 0.10, lambda r: not r["gf_name"] and not r["gesellschafter_name"]),
    ("staff", "no staff number from any source", "enriched", 0.15, lambda r: not (r["ma_count"] or r["taxo_staff"] or (_reg(r).get("estimates") or {}).get("staff"))),
    ("figures", "matched, but revenue and EBITDA never pulled", "enriched", 0.05, lambda r: bool(_reg(r).get("pending"))),
    ("contact", "no phone and no mail", "enriched", 0.05,
     lambda r: not (r["gf_phone"] or r["owner_phone"] or r["gf_email"] or site_phone(r["scraped_text"]))),
    ("responsible", "nobody responsible", "enriched", 0.0, lambda r: not r["target_owner"]),
)


def gate(db: Path) -> list[dict]:
    conn = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM company_records WHERE COALESCE(review_set, '') != ''").fetchall()
    conn.close()
    stages = {"all": rows, "enriched": [r for r in rows if r["review_decision"] == "enrich"]}
    out = []
    for key, text, stage, limit, test in CHECKS:
        hit = [r["domain"] for r in stages[stage] if test(r)]
        n = len(stages[stage])
        out.append({"key": key, "text": text, "stage": stage, "n": len(hit), "of": n, "limit": limit, "ok": not n or len(hit) / n <= limit, "firms": hit})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--list", default=None, help="print the firms of one check")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    res = gate(a.db)
    if a.json:
        print(json.dumps(res, ensure_ascii=False))
    for c in res if not a.json else []:
        print(f"{'ok  ' if c['ok'] else 'FAIL'} {c['stage']:<9} {c['n']:>5} of {c['of']:<5} limit {c['limit']:>4.0%}  {c['text']} [{c['key']}]")
    if a.list:
        print("\n".join(next(c for c in res if c["key"] == a.list)["firms"]))
    return 0 if all(c["ok"] for c in res) else 1


if __name__ == "__main__":
    raise SystemExit(main())

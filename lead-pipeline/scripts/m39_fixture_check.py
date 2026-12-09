"""M39 acceptance check: classify the labelled MTI fixture names live (no DB writes, no scrape).

Reads each fixture domain's scraped_text from pipeline.db (read-only), classifies with the MTI
profile, leave-one-out few-shot and the keyword hint (as in the rescan) through the Claude CLI,
prints name / label / result / sector / keyword hits / reason.

Rework 23.11.2026 (letters A light, B heavy, C unclear, D out, E plain trader):
Hard misses (exit 1): A or B label scored D or E; E label scored A or B; a labelled name with no
usable text or a CLI error. Soft misses (reported): A scored B, B scored A, anything scored C.
Label "watch": reported only. The keyword set is a hint, not a gate, so a no-hit is info only.

Usage:
  python scripts/m39_fixture_check.py [--model haiku] [--workers 8] [--db PATH]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import settings  # noqa: E402
from src.config.profile import load_profile, resolve_profile_path  # noqa: E402
from src.pipeline.classify import (  # noqa: E402
    classify_mti_one,
    compile_prefilter,
    prefilter_sectors,
)

FIXTURE = ROOT / "tests" / "fixtures" / "mti_fixture.json"
_HARD = {"A": {"D", "E"}, "B": {"D", "E"}, "E": {"A", "B"}}
_SOFT = {"A": {"B", "C"}, "B": {"A", "C"}, "E": {"C"}}


def main() -> int:
    ap = argparse.ArgumentParser(description="M39 MTI fixture check (live)")
    ap.add_argument(
        "--model", default="haiku", help="Claude CLI model alias (default haiku)"
    )
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--profile", default="mti")
    ap.add_argument("--db", type=Path, default=settings.PIPELINE_DB_PATH)
    args = ap.parse_args()

    profile = load_profile(resolve_profile_path(args.profile))
    compiled = compile_prefilter(profile.classification.prefilter)
    companies = json.loads(FIXTURE.read_text(encoding="utf-8"))["companies"]
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    texts: dict[str, str] = {}
    for c in companies:
        if c["domain"]:
            row = conn.execute(
                "SELECT scraped_text FROM company_records WHERE domain = ?",
                (c["domain"],),
            ).fetchone()
            texts[c["domain"]] = (row[0] if row else "") or ""
    conn.close()

    def _classify(c: dict) -> tuple[dict, dict, list[str], float]:
        t0 = time.time()
        text = texts.get(c["domain"] or "", "")
        hits = prefilter_sectors(text, compiled)
        if len(text) < 200:
            res = {
                "klass_mti": "-",
                "mti_sector": "",
                "klass_mti_reason": "no usable text in DB",
            }
            return c, res, hits, 0.0
        try:
            res = classify_mti_one(
                profile,
                c["name"],
                c["domain"],
                c.get("city"),
                text,
                args.model,
                keyword_hits=hits,
            )
        except Exception as e:  # noqa: BLE001
            res = {
                "klass_mti": "ERR",
                "mti_sector": "",
                "klass_mti_reason": repr(e)[:120],
            }
        return c, res, hits, time.time() - t0

    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(_classify, companies))

    hard = soft = 0
    print(
        f"{'Name':40s} {'Label':6s} {'Result':6s} {'Sector':14s} {'KW':12s} {'Sec':>5s}  Reason"
    )
    for c, res, hits, secs in results:
        label, got = c["label"], res["klass_mti"]
        flag = ""
        if label != "watch":
            if got in _HARD.get(label, set()) or got in ("-", "ERR"):
                hard += 1
                flag = " <-- MISS"
            elif got in _SOFT.get(label, set()):
                soft += 1
                flag = " <-- soft"
        print(
            f"{c['name'][:40]:40s} {label:6s} {got:6s} {res.get('mti_sector', '')[:14]:14s} "
            f"{(','.join(hits) or 'none')[:12]:12s} {secs:5.1f}  {res['klass_mti_reason'][:150]}{flag}"
        )
    for lab in ("A", "B", "E"):
        rows = [r for c, r, _, _ in results if c["label"] == lab]
        ok = sum(1 for r in rows if r["klass_mti"] not in _HARD[lab] | {"-", "ERR"})
        print(f"{lab}: {ok}/{len(rows)} without hard miss")
    print(
        f"hard misses: {hard}   soft misses: {soft}   model={args.model}   "
        f"examples in profile={len(profile.classification.examples)} (leave-one-out)"
    )
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())

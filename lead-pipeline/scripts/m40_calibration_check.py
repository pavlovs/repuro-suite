"""M40 calibration check: grade research.db avenues against the desk-research labels (read-only).

Primary hit: the assigned primary avenue is one of the label's primary values.
Any-avenue hit: one of the label's primary values is among the assigned avenues (or OUT when the
domain has no avenue). Misses are listed with the main/secondary activities and evidence quotes.

--save PATH writes a snapshot (primary, avenues, activities per domain) for a later stability
comparison; --compare PATH compares the current state with such a snapshot.

Usage:
  python scripts/m40_calibration_check.py [--db PATH] [--save snap.json] [--compare snap.json]
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import settings  # noqa: E402
from src.research.avenues import load_mapping  # noqa: E402

AVENUES = set(load_mapping().order)

FIXTURE = ROOT / "tests" / "fixtures" / "m40_calibration.json"
log = logging.getLogger("m40_calibration")


def load_state(
    db: Path, mapping_version: str, prompt_version: str, domains: list[str]
) -> dict[str, dict]:
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    state: dict[str, dict] = {}
    try:
        for d in domains:
            crawl = conn.execute(
                "SELECT status, error, pages_saved, chars_saved FROM crawl_runs WHERE domain = ? ORDER BY id DESC LIMIT 1",
                (d,),
            ).fetchone()
            prof = conn.execute(
                "SELECT error, raw_json FROM profiles WHERE domain = ? AND prompt_version = ?",
                (d, prompt_version),
            ).fetchone()
            avs = conn.execute(
                "SELECT avenue, level, primary_flag, main_flag, itris_like FROM avenues WHERE domain = ? AND mapping_version = ?",
                (d, mapping_version),
            ).fetchall()
            acts = conn.execute(
                "SELECT activity, level, evidence_quote, evidence_url, quote_verified FROM activities"
                " WHERE domain = ? AND prompt_version = ? ORDER BY CASE level WHEN 'main' THEN 0 WHEN 'secondary' THEN 1 ELSE 2 END",
                (d, prompt_version),
            ).fetchall()
            data = (
                json.loads(prof["raw_json"])
                if prof and prof["raw_json"] and not prof["error"]
                else {}
            )
            state[d] = {
                "crawl": dict(crawl) if crawl else None,
                "profile_error": prof["error"] if prof else "no profile",
                "text_quality": data.get("text_quality"),
                "summary_en": data.get("summary_en"),
                "primary": next((a["avenue"] for a in avs if a["primary_flag"]), None),
                "avenues": sorted(a["avenue"] for a in avs if a["avenue"] in AVENUES),
                "main_avenues": sorted(a["avenue"] for a in avs if a["main_flag"]),
                "tags": sorted(a["avenue"] for a in avs if a["avenue"] not in AVENUES and a["avenue"] != "OUT"),
                "itris_like": bool(avs and avs[0]["itris_like"]),
                "activities": [dict(a) for a in acts],
                "segments": data.get("customer_segments") or [],
            }
    finally:
        conn.close()
    return state


def grade(labels: list[dict], state: dict[str, dict]) -> tuple[int, int, list[dict]]:
    p_hit = a_hit = 0
    rows = []
    for lab in labels:
        s = state[lab["domain"]]
        prim = s["primary"]
        assigned = set(s["avenues"]) | (
            {"OUT"} if not s["avenues"] or prim == "OUT" else set()
        )
        ph = prim in lab["primary"]
        ah = bool(set(lab["primary"]) & assigned)
        also_hit = [x for x in lab.get("also", []) if x in assigned]
        p_hit += ph
        a_hit += ah
        rows.append(
            {
                **lab,
                "got_primary": prim,
                "got_avenues": sorted(assigned),
                "primary_hit": ph,
                "any_hit": ah,
                "also_hit": also_hit,
                "state": s,
            }
        )
    return p_hit, a_hit, rows


def compare(prev: dict[str, dict], cur: dict[str, dict]) -> dict[str, object]:
    same_primary = same_avenues = 0
    jacc: list[float] = []
    diffs = []
    for d, c in cur.items():
        p = prev.get(d)
        if not p:
            continue
        same_primary += p["primary"] == c["primary"]
        same_avenues += p["avenues"] == c["avenues"]
        pa = {
            (a["activity"], a["level"])
            for a in p["activities"]
            if a["level"] in ("main", "secondary")
        }
        ca = {
            (a["activity"], a["level"])
            for a in c["activities"]
            if a["level"] in ("main", "secondary")
        }
        jacc.append(len(pa & ca) / len(pa | ca) if pa | ca else 1.0)
        if p["primary"] != c["primary"] or p["avenues"] != c["avenues"]:
            diffs.append(
                {
                    "domain": d,
                    "run1": [p["primary"], p["avenues"]],
                    "run2": [c["primary"], c["avenues"]],
                    "only_run1": sorted(pa - ca),
                    "only_run2": sorted(ca - pa),
                }
            )
    n = len([d for d in cur if d in prev])
    return {
        "compared": n,
        "same_primary": same_primary,
        "same_avenue_set": same_avenues,
        "mean_activity_jaccard": round(sum(jacc) / len(jacc), 3) if jacc else None,
        "diffs": diffs,
    }


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--db", type=Path, default=settings.RESEARCH_DB_PATH)
    ap.add_argument("--fixture", type=Path, default=FIXTURE)
    ap.add_argument("--prompt-version", default=settings.RESEARCH_PROMPT_VERSION)
    ap.add_argument(
        "--save",
        type=Path,
        default=None,
        help="write a snapshot JSON for a later --compare",
    )
    ap.add_argument(
        "--compare", type=Path, default=None, help="compare with a saved snapshot"
    )
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    fx = json.loads(args.fixture.read_text(encoding="utf-8"))
    labels = fx["labels"]
    state = load_state(
        args.db,
        fx["mapping_version"],
        args.prompt_version,
        [x["domain"] for x in labels],
    )
    p_hit, a_hit, rows = grade(labels, state)
    n = len(labels)
    log.info(
        "%-24s %-22s %-14s %-24s %-40s %s", "domain", "label", "primary", "main avenues", "avenues [tags]", "hit"
    )
    for r in rows:
        lab = "|".join(r["primary"]) + ("/" + ",".join(r["also"]) if r["also"] else "")
        hit = "P" if r["primary_hit"] else ("A" if r["any_hit"] else "MISS")
        log.info(
            "%-24s %-22s %-14s %-24s %-40s %s",
            r["domain"],
            lab,
            r["got_primary"],
            ",".join(r["state"]["main_avenues"]) or "-",
            ",".join(r["got_avenues"]) + (f" [{','.join(r['state']['tags'])}]" if r["state"]["tags"] else ""),
            hit,
        )
    log.info("")
    log.info(
        "primary hits %d/%d, any-avenue hits %d/%d, also-avenues found %d/%d",
        p_hit,
        n,
        a_hit,
        n,
        sum(len(r["also_hit"]) for r in rows),
        sum(len(r["also"]) for r in rows),
    )
    main_hit = sum(bool(set(r["primary"]) & set(r["state"]["main_avenues"] or ["OUT"])) for r in rows)
    log.info("label primary among the main avenues (OUT when none) %d/%d", main_hit, n)
    log.info("")
    for r in rows:
        if r["primary_hit"]:
            continue
        s = r["state"]
        log.info(
            "MISS %s: label %s, got %s %s; crawl %s; text_quality %s; profile error %s",
            r["domain"],
            "|".join(r["primary"]),
            r["got_primary"],
            r["got_avenues"],
            s["crawl"],
            s["text_quality"],
            s["profile_error"],
        )
        if s["summary_en"]:
            log.info("    summary: %s", s["summary_en"])
        for a in s["activities"]:
            log.info(
                '    %-34s %-9s %s "%s" %s',
                a["activity"],
                a["level"],
                "v" if a["quote_verified"] else "?",
                a["evidence_quote"],
                a["evidence_url"] or "",
            )
    # review 11: read --compare before --save (same path allowed), write atomically
    prev = json.loads(args.compare.read_text(encoding="utf-8")) if args.compare else None
    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        tmp = args.save.with_suffix(args.save.suffix + ".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, args.save)
        log.info("snapshot saved: %s", args.save)
    if prev is not None:
        cmp = compare(prev, state)
        log.info("")
        log.info(
            "stability vs %s: primary same %d/%d, avenue set same %d/%d, mean main/secondary activity Jaccard %s",
            args.compare.name, cmp["same_primary"], cmp["compared"], cmp["same_avenue_set"],
            cmp["compared"], cmp["mean_activity_jaccard"],
        )
        for d in cmp["diffs"]:  # type: ignore[union-attr]
            log.info("    %s", d)
    return 0


if __name__ == "__main__":
    sys.exit(main())

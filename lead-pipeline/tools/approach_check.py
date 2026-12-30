"""Was this firm already approached? The one check for every session and list (Roman 15.12.2026).

Answers only from the approach master (data/approach_master.csv, all Phase 1 and Phase 2 proof
sources) plus, with --db or --pull, the firm's live ALLEX fields. Matches on domain, company name,
register number, address and owners, so a firm under a new domain or a sister firm is caught.

  python tools/approach_check.py mesamed.de endomed.de "Mefina Medical GmbH"
  python tools/approach_check.py --file call_list.xlsx          # column domain (or Domain, Website)
  python tools/approach_check.py --pull --sweep                 # every firm in active work on Fly

Verdicts: APPROACHED (proof on the firm), RELATED (linked firm approached: same address, owning
company or manual link), CHECK (tag without proof, same owner person, same name under another
top-level domain: a person must look), NO RECORD FOUND (in the sources listed at the end; never
"not approached" as a fact). APPROACHED and RELATED firms are not moved to Enrich, Call or Mail
unless Roman marked them for recontact.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import subprocess
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

LP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LP))

from src.pipeline.approach import (  # noqa: E402
    PHASE2_START,
    assess,
    blocks,
    broker_hits,
    broker_path,
    load_broker,
    load_master,
    reg_domain,
)

DEFAULT_MASTER = Path(
    r"C:\OneDrive\OneDrive - Repuro GmbH\Dokumente - Kamu Kapital\CLAUDE_REPURO\lead-pipeline\data\approach_master.csv"
)
LABEL = {
    "approached": "APPROACHED",
    "related": "RELATED",
    "check": "CHECK",
    "": "NO RECORD FOUND",
}


def pull_live(dest: Path) -> Path:
    """Copy of the live ALLEX database (read only on Fly: sftp get)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    env = dict(__import__("os").environ, MSYS_NO_PATHCONV="1")
    subprocess.run(
        [
            "flyctl",
            "sftp",
            "get",
            "--app",
            "repuro-suite",
            "/data/pipeline.db",
            str(dest),
        ],
        check=True,
        env=env,
        capture_output=True,
        timeout=600,
    )
    return dest


def load_db(db: Path):
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    recs = {r["domain"]: dict(r) for r in c.execute("SELECT * FROM company_records")}
    logs = defaultdict(list)
    try:
        for r in c.execute("SELECT domain, at, channel, result FROM contact_log"):
            logs[r["domain"]].append(dict(r))
    except sqlite3.Error:
        pass
    c.close()
    by_reg = defaultdict(list)
    for d, r in recs.items():
        by_reg[reg_domain(d)].append(r)
    return recs, logs, by_reg


def read_list(p: Path, sheet: str = "") -> list:
    """Domains or names from a .txt, .csv or .xlsx file (column domain/Domain/Website/Name)."""
    out = []
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        import openpyxl

        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        for ws in [wb[sheet]] if sheet else wb.worksheets:
            rows = ws.iter_rows(values_only=True)
            for hdr in rows:
                if hdr and any(
                    str(h or "").strip().lower() in ("domain", "website", "domain name")
                    for h in hdr
                ):
                    break
            else:
                continue
            cols = [str(h or "").strip().lower() for h in hdr]
            di = next(
                i
                for i, h in enumerate(cols)
                if h in ("domain", "website", "domain name")
            )
            ni = next(
                (
                    i
                    for i, h in enumerate(cols)
                    if h in ("name", "company", "firm", "company name")
                ),
                None,
            )
            for r in rows:
                if r and di < len(r) and r[di]:
                    out.append(
                        {
                            "domain": str(r[di]),
                            "name": str(r[ni])
                            if ni is not None and ni < len(r) and r[ni]
                            else "",
                        }
                    )
        wb.close()
    elif p.suffix.lower() == ".csv":
        with open(p, encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                low = {k.lower(): v for k, v in row.items() if k}
                out.append(
                    {
                        "domain": low.get("domain") or low.get("website") or "",
                        "name": low.get("name") or low.get("company") or "",
                    }
                )
    else:
        for ln in p.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                out.append(_query(ln.strip()))
    return out


def _query(q: str) -> dict:
    """A bare domain, a listing URL (matched against the broker listings only) or a name, a
    listing title, a listing number or a project name ("Projekt Med-Tec")."""
    if re.match(r"^(https?://)?[^/\s]+\.[a-z]{2,}/\S+", q.strip(), re.I):
        return {"raw": q}
    if reg_domain(q) and " " not in q:
        return {"domain": q, "raw": q}
    return {"name": q, "raw": q}


def apply_broker(a, q: dict, listings: list) -> list:
    """Broker listings the query names (URL, number, project, title, firm). An enquiry on the
    listing is proof (APPROACHED), a listing on a Repuro broker list or a title-only match is
    CHECK. Returns the hit lines."""
    hits, seen = [], set()
    raw = q.get("raw") or ""
    for text in {raw, q.get("domain") or "", q.get("name") or ""}:
        if not text:
            continue
        # titles only for a listing title typed as a query, never for a firm name from a list
        # or a sweep (15.12: "optimIT Medical Care" matched Projekt CARE on two words)
        for b, how, strength in broker_hits(
            text, listings, q.get("name") or "", by_title=bool(raw) and text == raw
        ):
            if id(b) in seen:
                continue
            seen.add(id(b))
            hits.append((b, how, strength))
    for b, how, strength in sorted(
        hits, key=lambda h: (h[2] != "direct", not h[0].enquired)
    ):
        line = f"{b.text()} (matched by {how})"
        if strength == "direct" and b.approached:
            if line not in a.proof:
                a.proof.insert(0, line)
            # phase "2" when any proof is dated in Phase 2 (same rule as assess)
            if b.date and b.date >= PHASE2_START:
                a.phase = "2"
            elif a.state != "approached":
                a.phase = "1"
            a.state = "approached"
        else:
            a.links.append(("check " if strength == "check" else "") + line)
            if not a.state:
                a.state = "check"
    return hits


def check_one(q: dict, reg, recs, logs, by_reg, listings=()) -> dict:
    """Assessment for one query; uses the ALLEX record when the domain is in the live copy."""
    rec = None
    d = reg_domain(q.get("domain"))
    if recs is not None and d:
        hits = by_reg.get(d) or []
        rec = hits[0] if hits else None
    target = (
        dict(rec)
        if rec
        else {"domain": q.get("domain") or "", "full_name": q.get("name") or ""}
    )
    if q.get("name") and not target.get("full_name"):
        target["full_name"] = q["name"]
    if target.get("domain") or target.get("full_name"):
        a = assess(target, reg, logs.get(rec["domain"], ()) if rec else ())
    else:  # a listing URL: only the broker listings can name it
        a = assess({}, None)
    apply_broker(a, q, list(listings))
    return {
        "query": q.get("domain") or q.get("name") or q.get("raw"),
        "allex": bool(rec),
        "name": (rec or {}).get("full_name") or q.get("name") or "",
        "state": a.state,
        "verdict": LABEL[a.state],
        "blocks": blocks(a),
        "recontact": a.recontact,
        "proof": a.proof,
        "links": a.links,
        "review": (rec or {}).get("review_decision") or "",
        "act": (rec or {}).get("act_decision") or "",
        "who": (rec or {}).get("target_owner") or "",
    }


def footer(reg, live: str) -> list:
    m = reg.meta
    lines = [
        "",
        f"Master: {m.get('path')} built {m.get('built_at', '?')}, {m.get('rows')} firms ({m.get('approached', '?')} with proof).",
        "Sources: " + ", ".join(sorted((m.get("sources") or {}).keys())) + ".",
        f"ALLEX live fields: {live}.",
    ]
    if m.get("broker_listings") is not None:
        lines.append(
            f"Broker listings: {m['broker_listings']} ({m.get('broker_enquired', '?')} enquired), matched by listing URL, number, project name, title and firm."
        )
    for x in m.get("not_covered") or []:
        lines.append(f"Not covered: {x}.")
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Already-approached check against the approach master"
    )
    ap.add_argument("firms", nargs="*", help="domains or company names")
    ap.add_argument("--sheet", help="only this sheet of the --file workbook")
    ap.add_argument(
        "--file", type=Path, help=".txt / .csv / .xlsx list with a domain column"
    )
    ap.add_argument("--master", type=Path, default=DEFAULT_MASTER)
    ap.add_argument("--db", type=Path, help="copy of the live ALLEX pipeline.db")
    ap.add_argument(
        "--pull",
        action="store_true",
        help="pull a fresh copy of the live ALLEX db from Fly first",
    )
    ap.add_argument(
        "--sweep",
        action="store_true",
        help="check every ALLEX firm in active work (Enrich, Call, Mail, Dig deeper, contact research)",
    )
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    reg = load_master(a.master)
    if reg is None:
        print(
            f"ERROR: approach master missing: {a.master}. Build it: python tools/approach_master_build.py --db <live copy>",
            file=sys.stderr,
        )
        return 2
    db = a.db
    if a.pull:
        db = pull_live(
            Path(__import__("tempfile").gettempdir())
            / f"allex_live_{datetime.now():%Y%m%d_%H%M}.db"
        )
    recs = logs = by_reg = None
    live = "not read (master snapshot only; add --pull for the live fields)"
    if db:
        recs, logs, by_reg = load_db(db)
        live = f"read from {db} ({datetime.fromtimestamp(db.stat().st_mtime):%d.%m.%Y %H:%M})"
    else:
        logs = {}
        side = a.master.with_name("approach_allex_keys.json")
        if (
            side.exists()
        ):  # names, addresses and owners of every ALLEX firm at build time
            snap = json.loads(side.read_text(encoding="utf-8"))
            recs = snap.get("records") or {}
            by_reg = defaultdict(list)
            for d, r in recs.items():
                by_reg[reg_domain(d)].append(r)
            live = f"names, addresses and owners from the ALLEX snapshot of {snap.get('built_at', '?')}; status fields after that not read (add --pull)"

    queries = [_query(x) for x in a.firms]
    if a.file:
        queries += read_list(a.file, a.sheet or "")
    if a.sweep:
        if not db:
            print("ERROR: --sweep needs --db or --pull", file=sys.stderr)
            return 2
        for r in recs.values():
            if (
                (r.get("review_decision") or "") == "enrich"
                or (r.get("act_decision") or "") in ("call", "mail", "deeper")
                or r.get("contact_research_at")
            ):
                queries.append(
                    {"domain": r["domain"], "name": r.get("full_name") or ""}
                )
    if not queries:
        ap.print_help()
        return 2

    bpath = broker_path(a.master)
    listings = load_broker(bpath)
    if not listings:
        print(
            f"ERROR: broker listings missing: {bpath}. Rebuild: python tools/approach_master_build.py --db <live copy>",
            file=sys.stderr,
        )
        return 2
    results = [check_one(q, reg, recs, logs, by_reg, listings) for q in queries]
    if a.json:
        print(
            json.dumps(
                {"results": results, "meta": reg.meta, "live": live},
                ensure_ascii=False,
                indent=1,
                default=str,
            )
        )
        return 0
    order = {"approached": 0, "related": 1, "check": 2, "": 3}
    results.sort(key=lambda r: (order[r["state"]], r["query"]))
    if a.sweep:
        bad = [r for r in results if r["blocks"]]
        print(
            f"Sweep: {len(results)} firms in active work; {len(bad)} approached or related without a recontact mark."
        )
    for r in results:
        head = f"{r['verdict']:<16} {r['query']}" + (
            f" ({r['name']})" if r["name"] and r["name"] != r["query"] else ""
        )
        tail = []
        if r["recontact"]:
            tail.append(f"recontact allowed: {r['recontact']}")
        elif r["blocks"]:
            tail.append("BLOCK: not to Enrich, Call or Mail")
        if r["review"] or r["act"]:
            tail.append(
                f"ALLEX now: review {r['review'] or '-'}, action {r['act'] or '-'}"
            )
        if not r["allex"] and recs is not None:
            tail.append("not in ALLEX")
        print(head + ("  [" + "; ".join(tail) + "]" if tail else ""))
        for t in r["proof"][:6]:
            print(f"    proof  {t}")
        if len(r["proof"]) > 6:
            print(f"    (+{len(r['proof']) - 6} more proof lines)")
        for t in r["links"][:4]:
            print(f"    link   {t}")
    for ln in footer(reg, live):
        print(ln)
    return 0


if __name__ == "__main__":
    sys.exit(main())

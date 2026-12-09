"""Thesis-fit scorer (08.12.2026, overnight sourcing run).

Scores crawled domains in research.db against the extended MTI thesis (taxonomy of 08.12.2026)
with one Claude CLI call per domain (OAuth, no API key), using the M40 crawl text.
Writes an additive table `thesis_fit` in research.db; never touches pipeline.db or M40 tables.

Usage (from lead-pipeline/):
  python tools/fit_score.py --domains-file <file> [--model sonnet] [--workers 6] [--limit N] [--refresh] [--dry-run]
"""

from __future__ import annotations
import argparse, json, sqlite3, sys, time, datetime, concurrent.futures as cf
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import settings
from src.research import extract as ex

PROMPT_VERSION = "fit-v3"
THESIS = """You are screening German and Austrian companies for Repuro, a buy-and-build platform in medical technical infrastructure (MTI).
Repuro buys owner-led, independent firms with roughly 5 to 150 staff that sell to hospitals, MVZ, practices and care homes, and prefers recurring revenue (service contracts, safety checks, managed services).

Avenues (one code per firm):
- SER: service and safety checks. Multi-vendor repair and maintenance of medical devices, STK/MTK/DGUV V3/IEC 62353 checks, validation of reprocessing, installation and rollout. Also OEM-authorised service firms if independent.
- DST: medtech distribution. B2B resale of medical devices and equipment to practices, MVZ or hospitals, with or without own technical service. A dealer whose core is consumables, hygiene or Praxisbedarf only is OUT.
- POC: point-of-care systems. Carts, Visitenwagen, Gerätewagen, mounting and carrier systems, device and IT carts.
- ITH: medical IT hardware. Medical PCs, panel PCs, medical displays, device connectivity, isolation transformers, medical power.
- MSP: managed IT for healthcare. IT operated as a service for hospitals, MVZ or practices (KIS/PVS operation, networks, security, NIS2). Software-only vendors are OUT; generic IT houses with no visible healthcare customer base are OUT. Score MSP 3 or 4 only when healthcare is the main customer group, not one vertical among several.
- INF: clinic infrastructure and fit-out. Nurse call systems, medical gas supply, supply units, OP and examination lights, medical furniture, practice and ward planning and installation.
- DEV: maker of own-brand clinical devices (pumps, monitoring, ventilation, endoscopy, instruments). Listed, not an avenue.
- OTH: everything else.

Hard rules before scoring:
- Geography: the firm must be based in Germany or Austria (Impressum). A firm based anywhere else is score 1.
- Customers: the firm must sell or serve healthcare providers (hospitals, MVZ, practices, care homes, rescue services, labs in healthcare). A firm whose customers are device manufacturers or industry (test labs for OEMs, contract manufacturing, industrial PCs, industrial gases) is score 1 even if the word Medizintechnik appears.
- A dealer whose visible range is mostly consumables, Praxisbedarf or hygiene is score 2 at most, even with a small device line.
- Own-brand makers of INF goods (nurse call, furniture, supply units, lights) are INF; own-brand makers of clinical devices are DEV.

OUT regardless of code (score 1): hospital or practice operators, pharma, consumables or hygiene only, implants, dental-only, homecare and Sanitätshaus, big imaging makers, software-only, non-medical business, pure contract manufacturing, and firms that are a subsidiary of a group, PE-owned or listed.

Score:
4 = clear fit in an avenue, independent SME, service or recurring element visible, healthcare customers named.
3 = fits an avenue, one open doubt (business model partly unclear, size unclear, service share unclear). A firm that looks like one or two people is 2, not 3.
2 = weak: avenue activity is a side line next to an out-of-scope core, or the firm looks like one or two people, or looks larger than 150 staff.
1 = out.

Return ONLY a JSON object:
{"fit": 1-4, "code": "SER|DST|POC|ITH|MSP|INF|DEV|OTH", "staff_estimate": integer or null, "staff_basis": "short phrase on where the number comes from, or 'none'", "group_signal": "independent|subsidiary|group|listed|unknown", "itris_like": true|false (true when two or more of SER, DST, MSP, ITH are real lines), "reason": "one sentence", "red_flags": ["..."], "evidence": "one verbatim quote of at most 25 words from the text"}
"""


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute("""create table if not exists thesis_fit (
        domain text, prompt_version text, model text, scored_at text, fit integer, code text,
        staff_estimate integer, staff_basis text, group_signal text, itris_like integer,
        reason text, red_flags text, evidence text, error text, raw text, seconds real,
        primary key (domain, prompt_version))""")
    conn.commit()


def score_one(domain: str, model: str, db_path: str) -> dict:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        pages = ex.load_pages(conn, domain)
    finally:
        conn.close()
    if not pages:
        return dict(domain=domain, error="no pages")
    text = ex.build_input(pages)
    if isinstance(text, tuple):
        text = text[0]
    prompt = THESIS + "\nCompany domain: " + domain + "\n\nWebsite text:\n" + text
    t0 = time.time()
    try:
        raw = ex.call_cli(prompt, model)
        obj = ex.parse_json_answer(raw)
    except Exception as e:  # noqa: BLE001
        return dict(
            domain=domain,
            error=f"{type(e).__name__}: {e}"[:300],
            seconds=time.time() - t0,
        )
    try:
        fit = int(obj.get("fit"))
    except Exception:  # noqa: BLE001
        return dict(
            domain=domain, error="bad fit", raw=raw[:2000], seconds=time.time() - t0
        )
    se = obj.get("staff_estimate")
    try:
        se = int(se) if se is not None else None
    except Exception:  # noqa: BLE001
        se = None
    return dict(
        domain=domain,
        fit=max(1, min(4, fit)),
        code=str(obj.get("code") or "OTH")[:4],
        staff_estimate=se,
        staff_basis=str(obj.get("staff_basis") or "")[:200],
        group_signal=str(obj.get("group_signal") or "unknown")[:12],
        itris_like=1 if obj.get("itris_like") else 0,
        reason=str(obj.get("reason") or "")[:400],
        red_flags=json.dumps(obj.get("red_flags") or [], ensure_ascii=False)[:600],
        evidence=str(obj.get("evidence") or "")[:300],
        raw=raw[:4000],
        seconds=time.time() - t0,
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--domains-file", required=True)
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    db = str(settings.RESEARCH_DB_PATH)
    doms = [
        d.strip().lower() for d in open(a.domains_file, encoding="utf-8") if d.strip()
    ]
    conn = sqlite3.connect(db)
    ensure_table(conn)
    done = {
        r[0]
        for r in conn.execute(
            "select domain from thesis_fit where prompt_version=? and error is null",
            (PROMPT_VERSION,),
        )
    }
    crawled = {r[0] for r in conn.execute("select distinct domain from pages")}
    todo = [d for d in doms if (a.refresh or d not in done) and d in crawled]
    if a.limit:
        todo = todo[: a.limit]
    print(
        f"fit_score: requested {len(doms)}, crawled {sum(1 for d in doms if d in crawled)}, already scored {sum(1 for d in doms if d in done)}, to score {len(todo)}, model {a.model}"
    )
    if a.dry_run or not todo:
        return 0
    n_ok = n_err = 0
    with cf.ThreadPoolExecutor(max_workers=a.workers) as pool:
        for r in pool.map(lambda d: score_one(d, a.model, db), todo):
            now = datetime.datetime.now().isoformat(timespec="seconds")
            conn.execute(
                "insert or replace into thesis_fit values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    r["domain"],
                    PROMPT_VERSION,
                    a.model,
                    now,
                    r.get("fit"),
                    r.get("code"),
                    r.get("staff_estimate"),
                    r.get("staff_basis"),
                    r.get("group_signal"),
                    r.get("itris_like"),
                    r.get("reason"),
                    r.get("red_flags"),
                    r.get("evidence"),
                    r.get("error"),
                    r.get("raw"),
                    r.get("seconds"),
                ),
            )
            conn.commit()
            if r.get("error"):
                n_err += 1
                print(f"  {r['domain']:40s} ERROR {r['error'][:80]}")
            else:
                n_ok += 1
                print(
                    f"  {r['domain']:40s} fit {r['fit']} {r['code']} staff {r.get('staff_estimate')} {r.get('group_signal')} {r.get('seconds', 0):.0f}s"
                )
    print(f"fit_score done: ok {n_ok}, errors {n_err}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

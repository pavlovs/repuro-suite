"""demand.db: one build from raw TED pages, read-only afterwards. Journal mode DELETE (OneDrive)."""

import collections
import json
import os
import sqlite3
from datetime import datetime, timezone

from .dm import classify, load, model

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REF = os.path.join(HERE, "reference")
SCHEMA = """
CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE buyers (idx INTEGER PRIMARY KEY, bkey TEXT UNIQUE NOT NULL, j TEXT NOT NULL);
CREATE TABLE notices (id TEXT PRIMARY KEY, bidx INTEGER NOT NULL, date TEXT NOT NULL, kind TEXT, cls INTEGER, j TEXT NOT NULL);
CREATE TABLE signals (nid TEXT NOT NULL, bidx INTEGER NOT NULL, type TEXT NOT NULL);
CREATE INDEX ix_notices_b ON notices (bidx);
"""


def default_db_path():
    return os.environ.get("DEMAND_DB", os.path.join(HERE, "data", "demand.db"))


def connect(path=None, write=False):
    """Readers open read-only (a missing db raises instead of creating an empty file); build writes."""
    path = path or default_db_path()
    if not write:
        if not os.path.exists(path):
            raise SystemExit(
                f"{path} not built; run: python demand.py build --raw <dir>"
            )
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=DELETE")
    return conn


def compute(raw_dir):
    """Run the model on raw TED pages. Returns everything the db and the tests need."""
    rows = load.load(raw_dir, os.path.join(REF, "xml_supplement.json"))
    if not rows:
        raise SystemExit(f"no TED pages in {raw_dir}")
    cut = max(model.d(r["date"]) for r in rows.values() if r["date"])
    model.configure(cut)
    geo = json.load(open(os.path.join(REF, "geo_cities.json"), encoding="utf-8"))
    buyers, awards, signals, dropped = model.prepare(rows, geo)
    stats = model.value_table(awards)
    opened = model.open_signals(buyers, signals, awards, stats)
    A = model.project(buyers, awards, stats)
    B = model.run_rate(awards, stats)
    notice = {n["id"]: n for b in buyers.values() for n in b["notices"]}
    return {
        "notice": notice,
        "rows": rows,
        "buyers": buyers,
        "awards": awards,
        "signals": signals,
        "open": opened,
        "stats": stats,
        "A": A,
        "B": B,
        "dropped": dropped,
        "cut": cut,
    }


def notice_record(n, stats):
    """Compact per-notice record: value low/high and its basis, framework end, fit."""
    if n["kind"] == "A":
        lo, hi, obs = model.values(n, stats)
        basis = "published" if obs else "class estimate"
    else:
        c, _ = model.cell(stats, n["cls"], n["fw"], n.get("cpv_key"))
        if n["est"]:
            lo = hi = n["est"]
            basis = "buyer estimate"
        else:
            lo, hi, basis = c["median"], c["wmean"], "class estimate"
    fw_end = fw_term = fw_basis = None
    if n["kind"] == "A" and n["fw"]:
        e, t, fw_basis = model.fw_end(n)
        fw_end, fw_term = e.isoformat(), t
    w = n["winners"][0] if n["winners"] else ""
    return {
        "id": n["id"],
        "date": n["date"],
        "kind": n["kind"],
        "cls": n["cls"],
        "fw": bool(n["fw"]),
        "veat": bool(n["veat"]),
        "title": n["title"][:160],
        "lots": n["lots"][:240],
        "winner": w[:80],
        "lo": round(lo, 2),
        "hi": round(hi, 2),
        "basis": basis,
        "obs": basis == "published",
        "fw_end": fw_end,
        "fw_term": fw_term,
        "fw_basis": fw_basis,
        "fit": {k: list(v) for k, v in n["fit"].items()},
        "cpv": n["cpv"][:8],
        "seg": n.get("seg"),
        "med": bool(n.get("med", True)),
        "wk": n.get("wkeys", []),
        "wn": [w[:90] for w in n.get("wnames", [])],  # aligned with wk, cut after the key was taken
    }


def build(raw_dir, path=None):
    """Build demand.db into a temp file, verify, then replace (never half-written)."""
    path = path or default_db_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    res = compute(raw_dir)
    tmp = path + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    conn = connect(tmp, write=True)
    try:
        facts, n_exp, n_keys = _fill(conn, res, raw_dir)
        n_b = conn.execute("SELECT COUNT(*) FROM buyers").fetchone()[0]
        n_n = conn.execute("SELECT COUNT(*) FROM notices").fetchone()[0]
        n_s = conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
    finally:
        conn.close()
    if (n_b, n_n, n_s) != (n_keys, n_exp, len(res["open"])) or n_n == 0:
        os.remove(tmp)
        raise SystemExit(
            f"verification failed: buyers {n_b}/{n_keys}, notices {n_n}/{n_exp}, signals {n_s}/{len(res['open'])}"
        )
    os.replace(tmp, path)
    return facts, res


def _fill(conn, res, raw_dir):
    """Write all tables. Returns facts, the number of notices written and the number of buyers."""
    conn.executescript(SCHEMA)
    n_exp = 0
    keys = sorted(res["buyers"], key=lambda k: res["buyers"][k]["name"].lower())
    bidx = {k: i for i, k in enumerate(keys)}
    for k in keys:
        b = res["buyers"][k]
        conn.execute(
            "INSERT INTO buyers VALUES (?,?,?)",
            (
                bidx[k],
                k,
                json.dumps(
                    {
                        "name": b["name"],
                        "city": b["city"],
                        "land": b["land"],
                        "type": b["type"],
                        "lat": b["lat"],
                        "lon": b["lon"],
                    },
                    ensure_ascii=False,
                ),
            ),
        )
        for n in b["notices"]:
            if n.get("dup"):
                continue
            rec = notice_record(n, res["stats"])
            n_exp += 1
            conn.execute(
                "INSERT INTO notices VALUES (?,?,?,?,?,?)",
                (
                    n["id"],
                    bidx[k],
                    n["date"],
                    n["kind"],
                    n["cls"],
                    json.dumps(rec, ensure_ascii=False),
                ),
            )
    for s in res["open"]:
        conn.execute(
            "INSERT INTO signals VALUES (?,?,?)", (s["nid"], bidx[s["b"]], s["type"])
        )
    tot = {
        p: {
            y: [v["low"], v["high"]]
            for y, v in model.agg(
                [e for e in res[p] if res["notice"][e["nid"]]["med"]],
                lambda e: e["year"],
            ).items()
        }
        for p in ("A", "B")
    }
    pool_tot = {}
    for pool in ("A", "B"):
        segs = model.pool_segments(pool)
        pool_tot[pool] = {
            p: {
                y: [v["low"], v["high"]]
                for y, v in model.agg(
                    [e for e in res[p] if res["notice"][e["nid"]].get("seg") in segs],
                    lambda e: e["year"],
                ).items()
            }
            for p in ("A", "B")
        }
    win_tables = {
        pool: model.winner_table(
            res["awards"], res["stats"], pool, res["buyers"], classify.HOSPITAL_TYPES
        )
        for pool in ("A", "B")
    }
    win = [n for n in res["awards"] if model.d(n["date"]) >= model.WIN_START]
    facts = {
        "built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "raw_dir": raw_dir,
        "cut": res["cut"].isoformat(),
        "win_start": model.WIN_START.isoformat(),
        "win_years": model.WIN_YEARS,
        "buyers": len(keys),
        "buyers_no_geocode": res["dropped"],
        "notices": len(res["rows"]),
        "awards": len(res["awards"]),
        "awards_usable_value": sum(1 for n in res["awards"] if n["value"]),
        "window_awards": len(win),
        "window_awards_usable_value": sum(1 for n in win if n["value"]),
        "open_tenders": sum(1 for s in res["open"] if s["type"] == "open tender"),
        "announced": sum(1 for s in res["open"] if s["type"] == "announced purchase"),
        "pulls": sorted({p for r in res["rows"].values() for p in r["pulls"]}),
        "awards_dropped_as_repeat": sum(
            1 for b in res["buyers"].values() for n in b["notices"] if n.get("dup")
        ),
        "fw_term_basis": dict(
            collections.Counter(
                model.fw_end(n)[2]
                for n in res["awards"]
                if n["fw"] and model.fw_end(n)[0] >= res["cut"]
            )
        ),
        "fw_term_median": dict(model.TERM_MEDIAN),
        "pools": {
            pool: {
                "notices": sum(1 for n in res["notice"].values() if n.get("seg") in model.pool_segments(pool, all_segs=True)),
                "window_awards": sum(1 for n in win if n.get("seg") in model.pool_segments(pool, all_segs=True)),
                "window_awards_named_winner": sum(1 for n in win if n.get("seg") in model.pool_segments(pool, all_segs=True) and n["wkeys"]),
                "winners": len(win_tables[pool]),
            }
            for pool in ("A", "B")
        },
    }
    stats = {f"{k[0]}|{k[1]}": v for k, v in res["stats"].items()}
    for k, v in (
        ("facts", facts),
        ("totals_default_cycles", tot),
        ("pool_totals_default_cycles", pool_tot),
        ("winners", win_tables),
        ("value_stats", stats),
        ("cycles", model.CYCLES),
    ):
        conn.execute(
            "INSERT INTO meta VALUES (?,?)", (k, json.dumps(v, ensure_ascii=False))
        )
    conn.commit()
    return facts, n_exp, len(keys)


def meta(conn, k):
    r = conn.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return json.loads(r[0]) if r else None


def classes():
    return classify.CLASSES

"""JSON payload for the page: buyers with compact notice rows; the page (static/model.js) sums.

Notice row: [nid, date, kind, cls, fw, title, winner, lo, hi, basis, fw_end, fw_term, fit, lots,
             seg, med, winners, block]
  seg     index into segments (pool A or B), -1 for none
  block   index into blocks (MTI thesis builder, src/dm/blocks.py), -1 for none
  med     1 if the notice comes from the medical-equipment pulls (CPV 331, 504)
  winners indices into the payload's winners list (normalised winner keys)
  kind  A award, T competition, P prior information
  basis 0 published award value, 1 buyer estimate, 2 class estimate
  fit   {target_index: tier_index}
"""

import json
from pathlib import Path

from . import db
from .dm import classify
from .dm.fit import TIERS
from .dm import blocks, pools
from .dm.targets import TARGETS
from .dm.winners import WINNER_INFO, WINNER_TYPES

BASIS = ["published", "buyer estimate", "class estimate"]
_RULES = {t["id"]: [r["why"] for r in t["rules"]] for t in TARGETS}


def rule_index(tid, why):
    """Index of the fired rule in the target's rule list (the fit stores the rule's 'why')."""
    try:
        return _RULES[tid].index(why)
    except ValueError:
        return -1


TYPES = ["open tender", "announced purchase"]


def build_payload(conn):
    facts = db.meta(conn, "facts")
    cycles = db.meta(conn, "cycles")
    stats = db.meta(conn, "value_stats")
    buyers = []
    for idx, j in conn.execute("SELECT idx, j FROM buyers ORDER BY idx"):
        b = json.loads(j)
        buyers.append(
            {
                "n": b["name"],
                "c": b["city"],
                "l": b["land"],
                "t": b["type"],
                "la": b["lat"],
                "lo": b["lon"],
                "N": [],
                "S": [],
            }
        )
    pos, widx, wnames = {}, {}, []
    seg_idx = {c: i for i, (c, *_rest) in enumerate(pools.SEGMENTS)}
    for bidx, j in conn.execute("SELECT bidx, j FROM notices ORDER BY bidx, date, id"):
        r = json.loads(j)
        wl = []
        for k, raw in zip(r.get("wk", []), r.get("wn", [])):
            if k not in widx:
                widx[k] = len(wnames)
                wnames.append({})
            nm = wnames[widx[k]]
            nm[raw] = nm.get(raw, 0) + 1
            wl.append(widx[k])
        fit = {}  # spec v2: target fit stays in demand.db, not in the page payload
        pos[r["id"]] = (bidx, len(buyers[bidx]["N"]))
        buyers[bidx]["N"].append(
            [
                r["id"],
                r["date"],
                r["kind"],
                r["cls"],
                1 if r["fw"] else 0,
                r["title"],
                r["winner"],
                round(r["lo"]),
                round(r["hi"]),
                BASIS.index(r["basis"]),
                r["fw_end"],
                r["fw_term"],
                fit,
                r["lots"],
                seg_idx.get(r.get("seg"), -1),
                1 if r.get("med", True) else 0,
                wl,
                _block(r),
            ]
        )
    for nid, bidx, typ in conn.execute("SELECT nid, bidx, type FROM signals"):
        if nid in pos:
            buyers[bidx]["S"].append([pos[nid][1], TYPES.index(typ)])
    value_basis = {}
    for k, v in stats.items():
        c, fw = k.split("|")
        if fw == "None" and c.isdigit():
            value_basis[classify.CLASSES[int(c)]] = {
                "n": v["n"],
                "median": round(v["median"]),
                "wmean": round(v["wmean"]),
                "p99": round(v["p99"]),
            }
    return {
        "facts": facts,
        "years": [2027, 2028, 2029, 2030],
        "classes": classify.CLASSES,
        "cycles": {classify.CLASSES[int(k)]: v for k, v in cycles.items()},
        "tiers": TIERS,
        "basis": BASIS,
        "signal_types": TYPES,
        # spec v2: target names, rules and per-notice fit stay in demand.db, not on the wire
        # (the page shows no target; deal codenames must not reach a co-founder or investor screen)
        "targets": [],
        "value_basis": value_basis,
        "totals_default_cycles": db.meta(conn, "totals_default_cycles"),
        "pool_totals_default_cycles": db.meta(conn, "pool_totals_default_cycles"),
        "segments": [
            {"code": c, "pool": p, "name": n, "short": sh, "on": on}
            for c, p, n, sh, on in pools.SEGMENTS
        ],
        "pools": pools.POOLS,
        "hospital_types": classify.HOSPITAL_TYPES,
        "buyer_types": classify.BUYER_TYPES,
        "winner_types": WINNER_TYPES,
        "sectors": [{"code": c, "name": n} for c, n in blocks.SECTORS],
        "blocks": [{"code": c, "sector": s, "name": n, "rule": blocks.RULES[c]} for c, s, n in blocks.BLOCKS],
        "presets": [{"name": n, "blocks": [blocks.IDX[c] for c in cs]} for n, cs in blocks.PRESETS],
        "register_source": REGISTER.get("source", ""),
        "winners": [_winner(k, nm) for k, nm in zip(widx, wnames)],
        "buyers": buyers,
    }


def _block(r):
    b = blocks.block(r.get("seg"), r["cls"], r.get("med", True), r["title"] + " " + r["lots"])
    return blocks.IDX[b] if b else -1


def _register():
    p = Path(__file__).resolve().parent.parent / "reference" / "register_301126.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


REGISTER = _register()


def _winner(key, names):
    """{k, n, t, ...}: key, most frequent raw spelling, and the curated type and source if any."""
    disp = max(names.items(), key=lambda kv: (kv[1], -len(kv[0])))[0]
    info = WINNER_INFO.get(key, {})
    return {
        "k": key,
        "n": disp,
        **{x: info[x] for x in ("t", "own", "parent", "hq", "staff", "focus", "src") if info.get(x)},
        **({"reg": REGISTER["firms"][key]} if key in REGISTER.get("firms", {}) else {}),
    }

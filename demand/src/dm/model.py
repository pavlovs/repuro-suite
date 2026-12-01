"""Demand model, two paths. All values EUR, nominal, contract value at award ("contestable value").

Path A (buyer-level events, timed):
  - durable classes: each non-framework award is replaced once at award date + cycle (class
    assumption), valued at the original award value;
  - frameworks still running at the data cut re-tender at their end (BT-537, else start or award +
    BT-36 duration, else the term on a linked notice of the same procedure, else the median published
    term of the segment or class, the § 21 Abs. 6 VgV 4-year cap last) and every term after that to 2030;
  - recurring classes (consumables, other, service): "recurring purchases" at the buyer's own window rate, flat.
Path B, run-rate (class level): every award in the window / window length, flat 2027-2030.
Missing values: low = class median, high = class mean winsorised at p95 (cells class x framework,
from usable awards 2019 to the cut). Observed values above the class p99 are capped at it.
"""

import collections
import re
import math
from datetime import date, timedelta

from . import classify, pools
from .fit import fit_notice
from .load import MED_PULLS

YEARS = [2027, 2028, 2029, 2030]
CUT = date(2026, 11, 25)  # last publication date in the pull
WIN_START = date(2022, 1, 1)
WIN_YEARS = (CUT - WIN_START).days / 365.25
IMPUTE_FROM = date(2019, 1, 1)
FW_TERM_DEFAULT = 4.0  # years, § 21 Abs. 6 VgV maximum; last resort only (spec v2)
TERM_MIN_N = 30  # published terms needed for a segment's own median
TERM_MEDIAN = {}  # filled by prepare(): segment code, "c<class>" or family -> median published term
CYCLES = {  # years; Repuro assumption = the 25.11 map defaults (editable there)
    0: 10,
    1: 7,
    2: 8,
    3: 8,
    4: 7,
    5: 10,
    6: 10,
    7: 6,
    8: 8,
    9: None,
    10: None,
    11: None,  # recurring: run-rate
    # hospital IT (Repuro assumption 27.11.2026): workplace hardware replaced after 5 years,
    # services, software and network run at the buyer's own rate
    12: None,
    13: None,
    14: None,
    15: None,
    16: None,
    17: 5,
    18: None,
}
MIN_CELL = 15


def configure(cut):
    """Set the data cut (last publication date in the pull) and the derived window length."""
    global CUT, WIN_YEARS
    CUT = cut
    WIN_YEARS = (CUT - WIN_START).days / 365.25


def d(s):
    return date.fromisoformat(s[:10])


def add_years(dt, y):
    """Half-up day rounding, identical to Math.round in static/model.js (Python round() is half-even)."""
    return dt + timedelta(days=math.floor(y * 365.25 + 0.5))


def pct(vals, p):
    if not vals:
        return None
    vals = sorted(vals)
    k = (len(vals) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)


def dur_years(n):
    """BT-36 like ['MONTH','24'] or ['YEAR','2'] or ['DAY','365']; max over lots."""
    best = None
    toks = n["dur"]
    for i in range(0, len(toks) - 1):
        unit, val = toks[i], toks[i + 1]
        try:
            v = float(val)
        except ValueError:
            continue
        y = {"YEAR": v, "MONTH": v / 12, "DAY": v / 365.25, "WEEK": v / 52}.get(unit)
        if (
            y and 1 / 12 <= y <= 10
        ):  # under a month is a data error and would stall the re-tender chain
            best = max(best or 0, y)
    return best


def prepare(rows, geo):
    buyers, dropped = classify.build_buyers(rows, geo)
    awards, signals = [], []
    seen_proc_val = set()
    for b in buyers.values():
        kept = []
        for n in b["notices"]:
            cls, csrc, code = classify.class_of(n["cpv"], n["title"] + " " + n["lots"])
            n["med"] = bool(MED_PULLS & set(n["pulls"]))
            if n["med"] and cls == classify.EXCLUDED:
                continue
            seg = pools.segment(n, cls if cls != classify.EXCLUDED else 10)
            if not n["med"]:
                # IT and point-of-care pulls: only notices that land in a pool segment are kept
                if seg is None:
                    continue
                if seg in classify.IT_CLASS:
                    cls, csrc, code = classify.IT_CLASS[seg], "pool B segment", None
                elif cls == classify.EXCLUDED or cls >= classify.N_MED_CLASSES:
                    cls, csrc, code = 10, "pool A segment", None
            n["seg"] = seg
            kept.append(n)
            n["cls"], n["cls_src"] = cls, csrc
            n["cpv_key"] = code[:5] if code else None
            n["fit"] = fit_notice(n, cls) if cls < classify.N_MED_CLASSES else {}
            pairs = {}
            for w in n["winners"]:
                k = pools.winner_key(w)
                if k and k not in pairs:
                    pairs[k] = w.strip()
            n["wkeys"], n["wnames"] = list(pairs), list(pairs.values())
            n["bkey"] = b["key"]
            if n["kind"] == "A":
                if n["proc"] and n["value"]:
                    k = (n["proc"], round(n["value"]))
                    if k in seen_proc_val:
                        n["dup"] = True
                        continue
                    seen_proc_val.add(k)
                awards.append(n)
            elif n["kind"] in ("T", "P"):
                signals.append(n)
        b["notices"] = kept
    for k in [k for k, b in buyers.items() if not b["notices"]]:
        if buyers[k]["lat"] is None:
            dropped -= 1
        del buyers[k]
    _link_terms(rows, awards)
    awards = dedupe(awards)
    term_medians(awards)
    return buyers, awards, signals, dropped


def _nt(s):
    return re.sub(r"\W+", " ", (s or "").lower()).strip()[:160]


def dedupe(awards):
    """Drop repeat publications of one award (spec v2): same buyer, pool segment or class, title,
    lots and framework flag within 365 days, either both without a published value or both with
    the same value. A repeat without a value would add a second class estimate for one purchase."""
    seen = collections.defaultdict(list)
    for n in sorted(awards, key=lambda n: (n["date"], n["id"])):
        k = (
            n["bkey"],
            n.get("seg") or n["cls"],
            _nt(n["title"]),
            _nt(n["lots"]),
            bool(n["fw"]),
        )
        dn = d(n["date"])
        v = round(n["value"]) if n["value"] else None
        if any(
            (dn - d(m["date"])).days <= 365
            and (round(m["value"]) if m["value"] else None) == v
            for m in seen[k]
        ):
            n["dup"] = True
            continue
        seen[k].append(n)
    return [n for n in awards if not n.get("dup")]


def _link_terms(rows, awards):
    """Framework awards without an end date or duration take them from another notice of the same
    procedure (usually the contract notice), stored as link_end or link_dur."""
    byproc = collections.defaultdict(list)
    for r in rows.values():
        if r.get("proc"):
            byproc[r["proc"]].append(r)
    for n in awards:
        if not n["fw"] or n["end"] or dur_years(n) or not n["proc"]:
            continue
        for r in byproc.get(n["proc"], []):
            if r["id"] == n["id"]:
                continue
            if r.get("end"):
                n["link_end"] = max(r["end"])
                break
            dy = dur_years(r)
            if dy:
                n["link_dur"] = dy
                break


def _term_key(n):
    return n.get("seg") or f"c{n['cls']}"


def _family(n):
    return "it" if n["cls"] >= classify.N_MED_CLASSES else "med"


def published_term(n):
    """Framework term in years from the notice itself (BT-537 end or BT-36 duration), else None."""
    start = d(n["start"][0]) if n["start"] else d(n["date"])
    if n["end"]:
        return max((d(max(n["end"])) - start).days / 365.25, 1.0)
    return dur_years(n)


def term_medians(awards):
    """Median published framework term per pool segment or class (30+ terms), else per family
    (IT or medical). Fallback for frameworks that publish no term (spec v2)."""
    terms = collections.defaultdict(list)
    for n in awards:
        if n["fw"]:
            t = published_term(n)
            if t:
                terms[_term_key(n)].append(t)
                terms[_family(n)].append(t)
    TERM_MEDIAN.clear()
    for k, v in terms.items():
        if len(v) >= TERM_MIN_N:
            TERM_MEDIAN[k] = round(pct(v, 0.5), 2)


def value_table(awards):
    cells = collections.defaultdict(list)
    for n in awards:
        med = n.get("med", True)
        if not med and n["cls"] < classify.N_MED_CLASSES:
            continue  # pool A notices from the IT and keyword pulls never move the device estimates
        if n["value"] and d(n["date"]) >= IMPUTE_FROM:
            if n.get("cpv_key") and not n["fw"]:
                cells[("sub", n["cpv_key"])].append(n["value"])
            cells[(n["cls"], n["fw"])].append(n["value"])
            cells[(n["cls"], None)].append(n["value"])
            # the all-awards fallback is split: device awards and IT awards never share one
            cells[(None, None) if med else ("it", None)].append(n["value"])
    stats = {}
    for k, v in cells.items():
        p95, p99 = pct(v, 0.95), pct(v, 0.99)
        w = [min(x, p95) for x in v]
        stats[k] = {
            "n": len(v),
            "median": pct(v, 0.5),
            "p95": p95,
            "p99": p99,
            "wmean": sum(w) / len(w),
        }
    return stats


def fallback_key(stats, cls):
    """All-awards cell of the class's family: IT awards for the IT classes, device awards otherwise."""
    if cls is not None and cls >= classify.N_MED_CLASSES and ("it", None) in stats:
        return ("it", None)
    return (None, None)


def cell(stats, cls, fw, cpv_key=None):
    """Value cell for an estimate: CPV group (5 digits, one-off awards) if it has MIN_CELL usable
    values, else class x framework, class, all (device awards, or IT awards for the IT classes)."""
    last = fallback_key(stats, cls)
    keys = ([("sub", cpv_key)] if cpv_key and not fw else []) + [
        (cls, fw),
        (cls, None),
        last,
    ]
    for k in keys:
        if k in stats and stats[k]["n"] >= MIN_CELL:
            return stats[k], k
    return stats[last], last


def values(n, stats):
    c, _ = cell(stats, n["cls"], n["fw"], n.get("cpv_key"))
    cap = stats.get((n["cls"], None), stats[fallback_key(stats, n["cls"])])["p99"]
    if n["value"]:
        v = min(n["value"], cap)
        return v, v, True
    return c["median"], c["wmean"], False


def fw_end(n):
    """(end date, term in years, basis) of a framework award."""
    start = d(n["start"][0]) if n["start"] else d(n["date"])
    if n["end"]:
        end = d(max(n["end"]))
        return end, max((end - start).days / 365.25, 1.0), "BT-537 end date"
    dy = dur_years(n)
    if dy:
        return add_years(start, dy), dy, "BT-36 duration"
    if n.get("link_end") and d(n["link_end"]) > start:
        end = d(n["link_end"])
        return end, max((end - start).days / 365.25, 1.0), "linked tender notice"
    if n.get("link_dur"):
        return add_years(start, n["link_dur"]), n["link_dur"], "linked tender notice"
    t = TERM_MEDIAN.get(_term_key(n)) or TERM_MEDIAN.get(_family(n))
    if t:
        return add_years(start, t), t, "median published term"
    return (
        add_years(start, FW_TERM_DEFAULT),
        FW_TERM_DEFAULT,
        "4-year cap (§ 21 Abs. 6 VgV)",
    )


def project(buyers, awards, stats, cycles=None):
    """Path A events: list of dicts (buyer, cls, year, low, high, observed, type, src notice)."""
    cycles = cycles or CYCLES
    ev = []
    for n in awards:
        lo, hi, obs = values(n, stats)
        base = {
            "b": n["bkey"],
            "cls": n["cls"],
            "low": lo,
            "high": hi,
            "obs": obs,
            "nid": n["id"],
            "fit": n["fit"],
        }
        if n["fw"]:
            end, term, _ = fw_end(n)
            if end < CUT:
                continue  # successor should already be in the data
            t = end
            while t.year <= YEARS[-1]:
                if t.year in YEARS:
                    ev.append(
                        {
                            **base,
                            "year": t.year,
                            "type": "framework re-tender",
                            "when": t.isoformat(),
                        }
                    )
                t = add_years(t, term)
            continue
        L = cycles.get(n["cls"])
        if L:
            t = add_years(d(n["date"]), L)
            if t.year in YEARS:
                ev.append(
                    {
                        **base,
                        "year": t.year,
                        "type": "replacement due",
                        "when": t.isoformat(),
                    }
                )
        else:
            if d(n["date"]) >= WIN_START:
                for y in YEARS:
                    ev.append(
                        {
                            **base,
                            "low": lo / WIN_YEARS,
                            "high": hi / WIN_YEARS,
                            "year": y,
                            "type": "recurring purchases",
                            "when": str(y),
                        }
                    )
    return ev


def run_rate(awards, stats):
    """Path B: per award in the window, value / window length per year."""
    out = []
    for n in awards:
        if d(n["date"]) < WIN_START:
            continue
        lo, hi, obs = values(n, stats)
        for y in YEARS:
            out.append(
                {
                    "b": n["bkey"],
                    "cls": n["cls"],
                    "year": y,
                    "low": lo / WIN_YEARS,
                    "high": hi / WIN_YEARS,
                    "obs": obs,
                    "nid": n["id"],
                    "fit": n["fit"],
                }
            )
    return out


def mid(lo, hi):
    """Arithmetic midpoint, so mids add up across rows (a geometric mid of sums does not)."""
    return (lo + hi) / 2


def agg(items, key):
    acc = collections.defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])  # low, high, obs_low, n
    for e in items:
        k = key(e)
        if k is None:
            continue
        a = acc[k]
        a[0] += e["low"]
        a[1] += e["high"]
        a[2] += e["low"] if e["obs"] else 0.0
        a[3] += 1
    return {
        k: {
            "low": v[0],
            "high": v[1],
            "mid": mid(v[0], v[1]),
            "obs_share": (v[2] / v[0] if v[0] else 0.0),
            "n": int(v[3]),
        }
        for k, v in acc.items()
    }


def open_signals(buyers, signals, awards, stats):
    """Open tenders (last 120 days, no award on the same procedure) and PINs (last 365 days, no later
    competition or award on the same procedure). Dated, valued at the estimate or the class median."""
    awarded = {n["proc"] for n in awards if n["proc"]}
    competed = {n["proc"] for n in signals if n["proc"] and n["kind"] == "T"}
    out, seen = [], set()
    for n in sorted(
        signals, key=lambda n: n["date"], reverse=True
    ):  # newest notice per procedure or title wins
        age = (CUT - d(n["date"])).days
        if n["kind"] == "T" and age <= 120 and not (n["proc"] and n["proc"] in awarded):
            typ = "open tender"
        elif (
            n["kind"] == "P"
            and age <= 365
            and not (n["proc"] and (n["proc"] in awarded or n["proc"] in competed))
        ):
            typ = "announced purchase"
        else:
            continue
        keys = {
            ("p", n["proc"]) if n["proc"] else None,
            ("t", n["bkey"], n["cls"], typ, n["title"].strip().lower()),
        } - {None}
        if keys & seen:
            continue  # re-publication or corrigendum of a signal already counted
        seen |= keys
        c, _ = cell(stats, n["cls"], n["fw"], n.get("cpv_key"))
        out.append(
            {
                "b": n["bkey"],
                "cls": n["cls"],
                "type": typ,
                "when": n["date"],
                "nid": n["id"],
                "value": n["est"],
                "value_basis": "buyer estimate" if n["est"] else "class median",
                "low": n["est"] or c["median"],
                "high": n["est"] or c["wmean"],
                "fit": n["fit"],
                "title": n["title"],
            }
        )
    return out


def pool_segments(pool, all_segs=False):
    """Segment codes of a pool that count by default (A4 device systems is shown, not counted)."""
    return {c for c, p, _, _, on in pools.SEGMENTS if p == pool and (on or all_segs)}


def winner_table(awards, stats, pool, buyers=None, btypes=None):
    """Who wins the pool today: per winner key, awards in the window (2022 to the cut) in the
    pool's default segments, optionally only from buyers of the given types. Values are lot
    values split evenly across the notice's named winners (TED does not tie lot values to
    winners in the pulled fields). Returns {key: {n, low, high, obs_low, buyers}} by mid value."""
    segs = pool_segments(pool)
    acc = {}
    for n in awards:
        if n.get("seg") not in segs or d(n["date"]) < WIN_START or not n["wkeys"]:
            continue
        if btypes is not None and buyers[n["bkey"]]["type"] not in btypes:
            continue
        lo, hi, obs = values(n, stats)
        k = len(n["wkeys"])
        for w in n["wkeys"]:
            a = acc.setdefault(
                w, {"n": 0, "low": 0.0, "high": 0.0, "obs_low": 0.0, "buyers": set()}
            )
            a["n"] += 1
            a["low"] += lo / k
            a["high"] += hi / k
            a["obs_low"] += lo / k if obs else 0.0
            a["buyers"].add(n["bkey"])
    out = {
        w: {**a, "buyers": len(a["buyers"])}
        for w, a in sorted(acc.items(), key=lambda kv: -(kv[1]["low"] + kv[1]["high"]))
    }
    return out

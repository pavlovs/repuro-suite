"""Load raw TED Search API pages into one normalised record per notice (stdlib only)."""

import glob
import json
import os
import re

PULLS = ("equip", "maint", "it", "itk", "poc")  # ted_pull.QUERIES; equip and maint are the medical-equipment view
MED_PULLS = {"equip", "maint"}
MIN_VALUE = 20000.0  # EUR; below = placeholder (1, 0.01, 1000 ...) or a fragment, treated as missing


def first_text(v):
    """TED multilingual: {"deu": [..]} or {"deu": ".."} or list or str. Prefer deu, then eng, then any."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return " | ".join(t for t in (first_text(x) for x in v) if t)
    if isinstance(v, dict):
        for k in ("deu", "eng", "mul"):
            if k in v:
                return first_text(v[k])
        for k in v:
            return first_text(v[k])
    return str(v)


def all_texts(v):
    out = []
    if v is None:
        return out
    if isinstance(v, (str, int, float)):
        return [str(v)]
    if isinstance(v, list):
        for x in v:
            out += all_texts(x)
    elif isinstance(v, dict):
        for x in v.values():
            out += all_texts(x)
    seen, res = set(), []
    for t in out:
        if t not in seen:
            seen.add(t)
            res.append(t)
    return res


def lang_texts(v):
    """German texts if present, else all; deduplicated."""
    if isinstance(v, dict) and "deu" in v:
        return all_texts(v["deu"])
    return all_texts(v)


def nums(v):
    out = []
    for t in all_texts(v):
        try:
            out.append(float(t))
        except ValueError:
            pass
    return out


def usable(x):
    return x is not None and x >= MIN_VALUE


def award_value(n):
    """Notice-level awarded value in EUR, or None. Order: notice total, sum of lot results, legacy TVH/TVL."""
    cur = " ".join(
        all_texts(n.get("total-value-cur")) + all_texts(n.get("tender-value-cur"))
    )
    if cur and "EUR" not in cur:
        return None, "non-EUR"
    for f in ("total-value", "result-value-notice", "BT-161-NoticeResult"):
        v = nums(n.get(f))
        if v and usable(max(v)):
            return max(v), f
    for f in ("result-value-lot", "BT-709-LotResult", "tender-value"):
        v = [x for x in nums(n.get(f)) if x > 1]
        if v and usable(sum(v)):
            return sum(v), f + " (sum of lots)"
    lo, hi = nums(n.get("TVL")), nums(n.get("TVH"))
    if hi and usable(hi[0]):
        return ((lo[0] + hi[0]) / 2 if lo else hi[0]), "TVL/TVH"
    return None, ""


def estimate_value(n):
    v = nums(n.get("estimated-value-proc"))
    if v and usable(max(v)):
        return max(v), "estimated-value-proc"
    v = [x for x in nums(n.get("BT-27-Lot")) if x > 1]
    if v and usable(sum(v)):
        return sum(v), "BT-27-Lot (sum of lots)"
    v = nums(n.get("BT-271-Lot")) + nums(n.get("BT-271-Procedure"))
    if v and usable(max(v)):
        return max(v), "BT-271 framework maximum"
    return None, ""


def kind_of(ft, nt, td):
    """A award, T open competition, P planning (PIN), None for changes and modifications."""
    if ft in ("change", "cont-modif", "consultation") or nt in ("corr", "can-modif"):
        return None
    if (
        ft == "result"
        or nt.startswith("can")
        or nt == "veat"
        or ft == "dir-awa-pre"
        or td in ("7",)
    ):
        return "A"
    if (
        ft == "planning"
        or nt.startswith("pin-only")
        or nt in ("pin-rtl", "pin-buyer")
        or td in ("0",)
    ):
        return "P"
    if (
        ft == "competition"
        or nt.startswith("cn")
        or nt.startswith("pin-cfc")
        or td in ("3",)
    ):
        return "T"
    return None


FW_TITLE = re.compile(r"rahmen(vertr|verein|ver)|rahmen-|framework", re.I)


def dates(v):
    return sorted({t[:10] for t in all_texts(v) if re.match(r"\d{4}-\d{2}-\d{2}", t)})


def load(raw_dir, xml_supplement=None):
    rows = {}
    for pull in PULLS:
        for fn in sorted(glob.glob(os.path.join(raw_dir, f"{pull}_p*.json"))):
            d = json.load(open(fn, encoding="utf-8"))
            for n in d.get("notices", []):
                pn = n.get("publication-number")
                if pn in rows:
                    rows[pn]["pulls"].add(pull)
                    continue
                ft = n.get("form-type") or ""
                nt = n.get("notice-type") or ""
                td = str(n.get("TD") or "")
                title = first_text(n.get("title-proc")) or first_text(
                    n.get("notice-title")
                )
                title = re.sub(
                    r"^Deutschland-[^:]+:\s*", "", title.replace("\n", " ")
                ).strip()
                lots = " | ".join(lang_texts(n.get("title-lot")))
                desc = " ".join(
                    lang_texts(n.get("description-proc"))
                    + lang_texts(n.get("description-lot"))
                )
                winners = all_texts(n.get("winner-name")) or all_texts(
                    n.get("organisation-name-tenderer")
                )
                val, vsrc = award_value(n)
                est, esrc = estimate_value(n)
                fa = [x for x in all_texts(n.get("BT-765-Lot"))]
                fw_flag = (
                    any(x != "none" for x in fa)
                    if fa
                    else bool(FW_TITLE.search(title + " " + lots))
                )
                rows[pn] = {
                    "id": pn,
                    "date": (n.get("publication-date") or "")[:10],
                    "ft": ft,
                    "nt": nt,
                    "td": td,
                    "kind": kind_of(ft, nt, td),
                    "veat": ft == "dir-awa-pre" or nt == "veat",
                    "buyer": first_text(n.get("buyer-name")),
                    "city": first_text(n.get("buyer-city")).strip(),
                    "activity": ";".join(all_texts(n.get("main-activity"))),
                    "cpv": sorted(set(all_texts(n.get("classification-cpv")))),
                    "title": title,
                    "lots": lots,
                    "desc": desc,
                    "winners": winners,
                    "winner_src": "api" if winners else "",
                    "value": val,
                    "value_src": vsrc,
                    "est": est,
                    "est_src": esrc,
                    "fw": fw_flag,
                    "fw_src": "BT-765" if fa else "title",
                    "start": dates(n.get("BT-536-Lot")),
                    "end": dates(n.get("BT-537-Lot")),
                    "dur": all_texts(n.get("BT-36-Lot")),
                    "proc": first_text(n.get("BT-04-notice")),
                    "pulls": {pull},
                }
    if xml_supplement and os.path.exists(xml_supplement):
        sup = json.load(open(xml_supplement, encoding="utf-8"))
        for nid, v in sup.items():
            r = rows.get(nid)
            if not r:
                continue
            if v.get("winners") and not r["winners"]:
                r["winners"] = list(v["winners"])
                r["winner_src"] = "xml"
            if v.get("value") and not r["value"] and usable(float(v["value"])):
                r["value"], r["value_src"] = float(v["value"]), "legacy XML V.2.4"
    for r in rows.values():
        r["pulls"] = sorted(r["pulls"])
    return rows

"""Target fit per notice: {target_id: (tier, why, src)} from the sourced rules in targets.py.
Strongest tier wins per target: direct > component > channel > thesis."""

import re

from .classify import GENERIC
from .targets import NO_SERVICE, TARGETS

TIER_RANK = {"direct": 4, "component": 3, "channel": 2, "thesis": 1}
TIERS = ["direct", "component", "channel", "thesis"]

_COMPILED = []
for t in TARGETS:
    rules = []
    for r in t["rules"]:
        rules.append(
            {
                **r,
                "_re": re.compile(r["re"], re.I) if "re" in r else None,
                "_win": re.compile(r["winner"], re.I) if "winner" in r else None,
                "_ex": re.compile(r["exclude"], re.I) if "exclude" in r else None,
                "_wnot": re.compile(r["winner_not"], re.I)
                if "winner_not" in r
                else None,
            }
        )
    _COMPILED.append((t["id"], rules))


CATCH_ALL = re.compile(
    r"verschiedene|diverse|sonstige|medizinische ger(ä|ae)te\s*(\||$)", re.I
)


def cpv_hit(cpvs, prefixes, tl):
    """A CPV rule fits only a focused notice: one of its codes is in the rule's family, no other
    specific device code (CPV 331, not generic, not a parent of the family) sits next to it, and
    the title is not a catch-all. Multi-code notices like 'Medizinische Geräte' fit no target."""
    if not any(c.startswith(p) for c in cpvs for p in prefixes) or CATCH_ALL.search(tl):
        return False
    for c in cpvs:
        if not c.startswith("331") or c in GENERIC:
            continue
        if any(c.startswith(p) for p in prefixes) or any(
            p.startswith(c.rstrip("0")) for p in prefixes
        ):
            continue
        return False
    return True


def fit_notice(n, cls):
    if cls in NO_SERVICE:
        return {}
    tl = (n["title"] + " | " + n["lots"]).lower()
    tld = tl + " | " + n["desc"][:4000].lower()
    winners = " ".join(n["winners"])
    out = {}
    for tid, rules in _COMPILED:
        best = None
        for r in rules:
            if "cls" in r and cls not in r["cls"]:
                continue
            if "cls_not" in r and cls in r["cls_not"]:
                continue
            if r["_ex"] is not None and r["_ex"].search(tl):
                continue
            if r["_wnot"] is not None and winners and r["_wnot"].search(winners):
                continue  # e.g. RZ: a lot won by a surgical robot maker is not RZ's product
            if "cpv" in r:
                hit = cpv_hit(n["cpv"], r["cpv"], tl)
            elif r["_re"] is not None:
                hit = bool(r["_re"].search(tld if r.get("desc") else tl))
            elif r["_win"] is not None:
                hit = bool(winners) and bool(r["_win"].search(winners))
            else:
                hit = False
            if hit and (best is None or TIER_RANK[r["tier"]] > TIER_RANK[best["tier"]]):
                best = r
        if best:
            out[tid] = (best["tier"], best["why"], best["src"])
    return out

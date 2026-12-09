"""M40 T4: deterministic avenue mapping (no LLM) from research.db activities -> `avenues`.

The mapping lives in a profile JSON (default profiles/mti_avenues_v2.json) so it can change
without code edits; every row carries mapping_version, so a re-run with a new mapping never needs
new LLM calls.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from src.config import settings
from src.research import db as rdb

logger = logging.getLogger(__name__)

OUT = "OUT"
CONDITIONAL_MODES = ("healthcare_customers_only", "always", "never")


@dataclass(frozen=True)
class AvenueRule:
    activities: tuple[str, ...]
    secondary_only: tuple[str, ...] = ()
    with_segment: tuple[
        tuple[str, str], ...
    ] = ()  # (activity, required customer segment)


@dataclass(frozen=True)
class ConditionalRule:
    """An activity that maps to an avenue only under a switch (m40-map-v2: it_services_general).

    mode: always = always the avenue; never = only the tag; healthcare_customers_only = the
    avenue when customer_segments holds one of `segments` at a counted level, else the tag.
    """

    activity: str
    avenue: str
    mode: str
    segments: tuple[str, ...]
    else_tag: str


@dataclass(frozen=True)
class Mapping:
    version: str
    levels: tuple[str, ...]
    order: tuple[str, ...]
    rules: dict[str, AvenueRule]
    combo: tuple[str, ...]
    itris_min: int
    out_activities: tuple[str, ...] = ()
    conditional: tuple[ConditionalRule, ...] = ()


def load_mapping(path: Path = settings.RESEARCH_AVENUE_MAPPING_PATH) -> Mapping:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return mapping_from_dict(raw, str(path))


def mapping_from_dict(raw: dict, source: str = "<dict>") -> Mapping:
    rules = {
        name: AvenueRule(
            activities=tuple(spec.get("activities", [])),
            secondary_only=tuple(spec.get("secondary_only_activities", [])),
            with_segment=tuple(
                (x["activity"], x["segment"])
                for x in spec.get("activities_with_segment", [])
            ),
        )
        for name, spec in raw["avenues"].items()
    }
    order = tuple(raw["order"])
    missing = set(order) ^ set(rules)
    if missing:
        raise ValueError(f"{source}: order and avenues differ: {sorted(missing)}")
    conds = []
    for c in raw.get("conditional_activities", []):
        if c["mode"] not in CONDITIONAL_MODES:
            raise ValueError(
                f"{source}: conditional mode {c['mode']!r} not in {CONDITIONAL_MODES}"
            )
        if c["avenue"] not in rules:
            raise ValueError(f"{source}: conditional avenue {c['avenue']!r} unknown")
        conds.append(
            ConditionalRule(
                c["activity"],
                c["avenue"],
                c["mode"],
                tuple(c.get("segments", [])),
                c["else_tag"],
            )
        )
    return Mapping(
        version=raw["mapping_version"],
        levels=tuple(raw.get("levels_counted", ["main", "secondary"])),
        order=order,
        rules=rules,
        combo=tuple(raw["combo_avenues"]),
        itris_min=int(raw.get("itris_like_min_combo", 2)),
        out_activities=tuple(raw.get("primary_out_activities", [])),
        conditional=tuple(conds),
    )


@dataclass
class AvenueResult:
    avenues: dict[str, str] = field(
        default_factory=dict
    )  # avenue -> strongest carrier level
    tags: dict[str, str] = field(
        default_factory=dict
    )  # non-avenue tags (IT_GENERAL) -> level
    primary: str = OUT
    mains: list[str] = field(
        default_factory=list
    )  # every avenue carried by a main activity
    combo_count: int = 0
    itris_like: bool = False


def map_activities(
    activities: list[dict], segments: list[dict], mapping: Mapping
) -> AvenueResult:
    """activities: [{activity, level, evidence_impressum?}]; segments: [{segment, level}].

    Activities whose evidence comes from the impressum are ignored (impressum feeds legal facts only).
    """
    counted = [
        a
        for a in activities
        if a.get("level") in mapping.levels and not a.get("evidence_impressum")
    ]
    seg_set = {s.get("segment") for s in segments if s.get("level") in mapping.levels}
    strength = {lv: i for i, lv in enumerate(mapping.levels)}  # main=0 is strongest
    res = AvenueResult()

    def carry(target: dict[str, str], key: str, level: str) -> None:
        cur = target.get(key)
        if cur is None or strength[level] < strength[cur]:
            target[key] = level

    for a in counted:
        name, level = a["activity"], a["level"]
        for avenue in mapping.order:
            rule = mapping.rules[avenue]
            if name in rule.activities:
                carry(res.avenues, avenue, level)
            elif name in rule.secondary_only:
                carry(
                    res.avenues,
                    avenue,
                    mapping.levels[-1] if len(mapping.levels) > 1 else level,
                )
            elif any(name == act and seg in seg_set for act, seg in rule.with_segment):
                carry(res.avenues, avenue, level)
        for c in mapping.conditional:
            if name != c.activity:
                continue
            hit = c.mode == "always" or (
                c.mode == "healthcare_customers_only"
                and bool(seg_set & set(c.segments))
            )
            carry(
                res.avenues if hit else res.tags, c.avenue if hit else c.else_tag, level
            )

    main_level = mapping.levels[0]
    res.mains = [av for av in mapping.order if res.avenues.get(av) == main_level]
    if res.mains:
        res.primary = res.mains[0]  # tie: mapping order
    elif any(
        a["level"] == main_level and a["activity"] in mapping.out_activities
        for a in counted
    ):
        res.primary = OUT  # core business outside the avenues (own-brand maker, consumables, non-medical, general IT)
    else:
        seconds = [av for av in mapping.order if av in res.avenues]
        res.primary = seconds[0] if seconds else OUT
    res.combo_count = sum(1 for av in mapping.combo if av in res.avenues)
    res.itris_like = res.combo_count >= mapping.itris_min
    return res


def avenue_rows(
    domain: str, prompt_version: str, r: AvenueResult, mapping: Mapping
) -> list[tuple]:
    """(domain, mapping_version, prompt_version, avenue, level, primary_flag, main_flag, combo_count, itris_like)."""
    base = (r.combo_count, int(r.itris_like))
    rows = [
        (
            domain,
            mapping.version,
            prompt_version,
            av,
            r.avenues[av],
            int(av == r.primary),
            int(av in r.mains),
            *base,
        )
        for av in mapping.order
        if av in r.avenues
    ]
    rows += [
        (domain, mapping.version, prompt_version, tag, lv, 0, 0, *base)
        for tag, lv in sorted(r.tags.items())
    ]
    if r.primary == OUT:
        rows.append((domain, mapping.version, prompt_version, OUT, None, 1, 0, *base))
    return rows


def avenues_cmd(
    prompt_version: str = settings.RESEARCH_PROMPT_VERSION,
    mapping_path: Path = settings.RESEARCH_AVENUE_MAPPING_PATH,
    domains: Optional[list[str]] = None,
    dry_run: bool = False,
    research_db: Path = settings.RESEARCH_DB_PATH,
) -> dict[str, object]:
    """Map every good profile of prompt_version; replaces that domain's rows for this
    mapping_version and removes rows of domains that no longer have a good profile."""
    mapping = load_mapping(mapping_path)
    if not research_db.exists():  # review 10: never create the DB here (dry run or not)
        logger.error(
            "avenues: %s does not exist; run crawl and extract first", research_db
        )
        return {
            "mapping_version": mapping.version,
            "domains": 0,
            "error": "no research.db",
        }
    wanted = {
        rdb.normalize_domain(p)
        for d in (domains or [])
        for p in d.split(",")
        if rdb.normalize_domain(p)
    }
    primaries: Counter[str] = Counter()
    any_avenue: Counter[str] = Counter()
    tags: Counter[str] = Counter()
    itris = 0
    with rdb.research_conn(research_db) as conn:
        profs = conn.execute(
            "SELECT domain, raw_json FROM profiles WHERE prompt_version = ? AND error IS NULL ORDER BY domain",
            (prompt_version,),
        ).fetchall()
        good = {p["domain"] for p in profs}
        n = 0
        for p in profs:
            d = p["domain"]
            if wanted and d not in wanted:
                continue
            try:
                segs = json.loads(p["raw_json"] or "{}").get("customer_segments") or []
            except json.JSONDecodeError:
                logger.warning("%s: raw_json unreadable, segments ignored", d)
                segs = []
            acts = [
                dict(r)
                for r in conn.execute(
                    "SELECT activity, level, evidence_impressum FROM activities WHERE domain = ? AND prompt_version = ?",
                    (d, prompt_version),
                ).fetchall()
            ]
            r = map_activities(acts, segs, mapping)
            n += 1
            primaries[r.primary] += 1
            any_avenue.update(r.avenues.keys())
            tags.update(r.tags.keys())
            itris += int(r.itris_like)
            if not dry_run:
                conn.execute(
                    "DELETE FROM avenues WHERE domain = ? AND mapping_version = ?",
                    (d, mapping.version),
                )
                conn.executemany(
                    "INSERT INTO avenues (domain, mapping_version, prompt_version, avenue, level, primary_flag, main_flag, combo_count, itris_like)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    avenue_rows(d, prompt_version, r, mapping),
                )
        stale = [
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT domain FROM avenues WHERE mapping_version = ?",
                (mapping.version,),
            ).fetchall()
            if row[0] not in good and (not wanted or row[0] in wanted)
        ]
        if stale and not dry_run:
            # review 3: a domain without a good profile must not keep avenue rows
            conn.executemany(
                "DELETE FROM avenues WHERE domain = ? AND mapping_version = ?",
                [(d, mapping.version) for d in stale],
            )
    stats: dict[str, object] = {
        "mapping_version": mapping.version,
        "prompt_version": prompt_version,
        "domains": n,
        "primary": dict(primaries.most_common()),
        "any_avenue": dict(any_avenue.most_common()),
        "tags": dict(tags.most_common()),
        "itris_like": itris,
        "stale_removed": len(stale) if not dry_run else 0,
        "dry_run": dry_run,
    }
    logger.info(
        "avenues %s: %s", "DRY RUN (no writes)" if dry_run else "written", stats
    )
    return stats

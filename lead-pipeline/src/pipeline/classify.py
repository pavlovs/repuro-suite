"""AI classifier (M6). Classifies company website text via Claude CLI."""

from __future__ import annotations

import json
import logging
import os
import random
import re
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass
from typing import Callable, Optional

from src.config import settings
from src.config.profile import (
    ClassificationConfig,
    ClassificationExample,
    IndustryProfile,
)
from src.pipeline import db as pipeline_db

logger = logging.getLogger(__name__)

_RETRY_DELAY_S = 2.0
_MAX_RETRIES = 3


# Keyword pre-filter — obvious non-medtech sectors that should auto-D without a Claude call.
# Keep this list narrow: only add terms where false-positive risk is essentially zero.
_AUTO_D_KEYWORDS = [
    "solar",
    "photovoltaik",
    "maler",
    "malerbetrieb",
    "lackier",
    "dachdecker",
    "dachdeckerei",
    "sanitär",
    "klempner",
    "heizungsbau",
    "elektroinstallation",
    "elektriker",
    "schlüsseldienst",
    "reinigung",
    "gebäudereinigung",
    "gartenbau",
    "landschaft",
    "autowerkstatt",
    "kfz-werkstatt",
    "fahrzeug",
    "möbel",
    "küchen",
    "inneneinrichtung",
    "coaching",
    "personal training",
    "fitness",
    "yoga",
    "immobilien",
    "versicherung",
    "steuerberater",
    "rechtsanwalt",
    "anwaltskanzlei",
    "werbeagentur",
    "webdesign",
    "druckerei",
    "reisebüro",
]

# Predefined reason codes for D/E classifications — short, structured, token-efficient.
_REASON_CODES = [
    "Unpassende_Branche",  # completely wrong sector
    "Handwerk",  # tradesperson / installer
    "Dental",  # dental-only
    "Apotheke",  # pharmacy
    "Krankenhaus",  # hospital / inpatient only
    "OEM_Hersteller",  # manufacturer, not distributor/service
    "Zu_Gross",  # >100 employees
    "Zu_Klein",  # <5 employees
    "Ausland",  # outside DACH
    "Tochtergesellschaft",  # confirmed subsidiary
    "Kein_Service",  # pure distribution, no service component
    "PE_backed",  # PE-owned
    "Unklares_Profil",  # can't determine from available text
    "Passt",  # used for A/B/C — fits criteria
]


# ---------------------------------------------------------------------------
# Pre-filter
# ---------------------------------------------------------------------------


def _is_obvious_d(scraped_text: str, full_name: str) -> tuple[bool, str]:
    """Return (True, reason_code) if company is obviously non-medtech. Fast, free."""
    combined = (scraped_text + " " + full_name).lower()
    for kw in _AUTO_D_KEYWORDS:
        if kw in combined:
            return True, "Handwerk" if kw in (
                "maler",
                "dachdecker",
                "sanitär",
                "klempner",
                "heizungsbau",
                "elektroinstallation",
                "elektriker",
            ) else "Unpassende_Branche"
    return False, ""


# ---------------------------------------------------------------------------
# Name-based duplicate detection
# ---------------------------------------------------------------------------

_LEGAL_FORMS = re.compile(
    r"\b(gmbh\s*&\s*co\.?\s*kg|gmbh\s*&\s*co|gmbh|ag|se|kg|gbr|ohg|e\.k\.|e\.v\.|ug|inc|ltd|bv|nv|sa|sas|srl|plc|corp|group|holding|gesellschaft|mbh)\b",
    re.IGNORECASE,
)


def _normalize_company_name(name: str) -> str:
    """Normalize company name for duplicate detection.

    Lowercases, strips legal form suffixes, punctuation, and extra whitespace.
    Returns empty string for empty input.
    """
    if not name:
        return ""
    s = name.lower()
    s = _LEGAL_FORMS.sub("", s)
    s = re.sub(r"[^a-z0-9äöüß]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _build_name_index(db_path: Path) -> dict[str, tuple[str, str]]:
    """Return {normalized_name: (klass, domain)} for all already-classified records."""
    index: dict[str, tuple[str, str]] = {}
    with pipeline_db.get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT domain, full_name, klass FROM company_records WHERE klass IS NOT NULL"
        ).fetchall()
    for row in rows:
        key = _normalize_company_name(row["full_name"])
        if key and len(key) >= 4:  # ignore very short keys (noise)
            index[key] = (row["klass"], row["domain"])
    return index


# ---------------------------------------------------------------------------
# Prompt building
# ---------------------------------------------------------------------------


def _select_examples(
    examples: list[ClassificationExample],
    n_per_class: dict[str, int] | None = None,
) -> list[ClassificationExample]:
    """Select few-shot examples: 2×A, 1×B, 1×D by default."""
    if n_per_class is None:
        n_per_class = {"A": 2, "B": 1, "D": 1}
    selected: list[ClassificationExample] = []
    by_klass: dict[str, list[ClassificationExample]] = {}
    for ex in examples:
        by_klass.setdefault(ex.klass, []).append(ex)
    for klass, n in n_per_class.items():
        pool = by_klass.get(klass, [])
        if pool:
            selected.extend(random.sample(pool, min(n, len(pool))))
    return selected


def _format_example(ex: ClassificationExample) -> str:
    text_part = (
        f"\nWebsite: {ex.scraped_text_excerpt[:300]}" if ex.scraped_text_excerpt else ""
    )
    return (
        f"Company: {ex.full_name} ({ex.domain}){text_part}\n"
        f'Output: {{"klass": "{ex.klass}", "services_score": {ex.services_score}, '
        f'"service_flag": {str(ex.service_flag).lower()}, '
        f'"distributor_flag": {str(ex.distributor_flag).lower()}, '
        f'"ssb_flag": {str(ex.ssb_flag).lower()}, '
        f'"leistung_text": "{ex.leistung_text}", '
        f'"reason_code": "Passt", '
        f'"reasoning": "{ex.reasoning[:100]}"}}'
    )


def _build_prompt(
    profile: IndustryProfile,
    full_name: str,
    domain: str,
    city: Optional[str],
    region: Optional[str],
    ma_count: Optional[int],
    scraped_text: Optional[str],
) -> str:
    class_defs = "\n".join(
        f"{k} = {v}" for k, v in profile.classification.class_definitions.items()
    )
    examples_selected = _select_examples(profile.classification.examples)
    examples_text = "\n\n".join(_format_example(e) for e in examples_selected)
    text_block = (scraped_text or "")[:2000]
    location = ", ".join(filter(None, [city, region])) or "unbekannt"
    ma_str = str(ma_count) if ma_count is not None else "unbekannt"
    reason_codes = " | ".join(_REASON_CODES)

    return f"""Classify this German company as an M&A target for ambulatory medtech buy-and-build.

Target: {profile.classification.target_description}

Classes:
{class_defs}

Reason codes (pick exactly one): {reason_codes}

Examples:
{examples_text}

---
Company: {full_name} ({domain})
Location: {location} | Employees: {ma_str}
Website:
{text_block}
---

Return JSON only:
{{
  "klass": "A|B|C|D|E",
  "services_score": 0-100,
  "service_flag": true|false,
  "distributor_flag": true|false,
  "ssb_flag": true|false,
  "leistung_category": "one of: medizintechnik-service | medizinprodukt-handler | praxisausstatter | sprechstundenbedarf | medizintechnik-experten",
  "mehrwerte": "German dative noun phrase (NO full sentences) that completes: 'Wir unterstuetzen insbesondere bei ___'. Example: 'der Optimierung von Einkaufsprozessen und der Erschliessung neuer Vertriebswege'. Max 120 chars.",
  "reason_code": "one of the reason codes above",
  "reasoning": "max 1 sentence explaining the classification"
}}"""


# ---------------------------------------------------------------------------
# API / CLI calls
# ---------------------------------------------------------------------------


def _cli_argv(
    model: Optional[str] = None, extra_args: Optional[list[str]] = None
) -> list[str]:
    """Claude CLI argv. No model and no extra args = the pre-M37 argv, byte for byte."""
    argv = [settings.CLAUDE_CMD, "-p", "--output-format", "text"]
    if model:
        argv += ["--model", model]
    if extra_args:
        argv += list(extra_args)
    return argv


def _call_claude_cli(
    prompt: str,
    model: Optional[str] = None,
    extra_args: Optional[list[str]] = None,
    cwd: Optional[str] = None,
    lenient_json: bool = False,
) -> dict:
    """Call Claude via CLI subprocess (OAuth auth, no API key needed).

    M37: model / extra_args / cwd are optional and only change the call when given.
    """
    env = os.environ.copy()
    env.pop("ANTHROPIC_API_KEY", None)

    for attempt in range(_MAX_RETRIES):
        try:
            result = subprocess.run(
                _cli_argv(model, extra_args),
                cwd=cwd,
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=90,
                env=env,
            )
            if result.returncode != 0:
                raise RuntimeError(
                    # M39: the CLI prints auth failures to stdout, so fall back to it
                    f"claude CLI exited {result.returncode}: {(result.stderr or result.stdout or '')[:200]}"
                )
            raw = result.stdout.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            if lenient_json:
                # M37 (OEM only): model put prose around the JSON object
                start, end = raw.find("{"), raw.rfind("}")
                if start >= 0 and end > start:
                    raw = raw[start : end + 1]
            return json.loads(raw)
        except json.JSONDecodeError as e:
            logger.warning(
                "CLI JSON parse error (attempt %d/%d): %s", attempt + 1, _MAX_RETRIES, e
            )
            if attempt < _MAX_RETRIES - 1:
                time.sleep(_RETRY_DELAY_S)
        except subprocess.TimeoutExpired:
            logger.warning("CLI timeout (attempt %d/%d)", attempt + 1, _MAX_RETRIES)
            if attempt < _MAX_RETRIES - 1:
                time.sleep(_RETRY_DELAY_S)
        except Exception as e:
            logger.warning(
                "CLI error (attempt %d/%d): %s", attempt + 1, _MAX_RETRIES, e
            )
            if attempt < _MAX_RETRIES - 1:
                time.sleep(_RETRY_DELAY_S)
    raise RuntimeError(f"claude CLI failed after {_MAX_RETRIES} attempts")


def _parse_result(raw: dict) -> dict:
    """Normalize and validate classifier JSON output."""
    klass = str(raw.get("klass", "C")).upper()
    if klass not in ("A", "B", "C", "D", "E"):
        klass = "C"
    reason_code = str(raw.get("reason_code", "Unklares_Profil"))
    if reason_code not in _REASON_CODES:
        reason_code = "Unklares_Profil"
    # Resolve leistung_category to dative noun phrases for letter merge fields
    cat = str(raw.get("leistung_category", "")).strip().lower()
    mapping = settings.LEISTUNG_CATEGORIES.get(
        cat, settings.LEISTUNG_CATEGORIES[settings.LEISTUNG_DEFAULT_CATEGORY]
    )

    return {
        "klass": klass,
        "services_score": int(raw.get("services_score", 0)),
        "service_flag": bool(raw.get("service_flag", False)),
        "distributor_flag": bool(raw.get("distributor_flag", False)),
        "ssb_flag": bool(raw.get("ssb_flag", False)),
        "leistung_text": mapping["leistung_text"],
        "leistung_absatz_2": mapping["leistung_absatz_2"],
        "mehrwerte": str(raw.get("mehrwerte", ""))[:400],
        "reason_code": reason_code,
        "reasoning": str(raw.get("reasoning", ""))[:200],
    }


# ---------------------------------------------------------------------------
# Main classify command
# ---------------------------------------------------------------------------


def classify_cmd(
    profile: IndustryProfile,
    dry_run: bool = False,
    limit: int = 0,
    db_path: Path | None = None,
    model: Optional[str] = None,
    workers: int = 1,
    rescan: bool = False,
    keyword_gate: bool = False,
) -> int:
    """Classify all scraped records. Returns count of successfully classified records.

    Pre-filters obvious non-medtech companies (free, no Claude call).
    Remaining companies sent to Claude CLI.

    M37: a profile with classification.mode == "oem" runs classify_oem_cmd instead (writes
    klass_oem only). model is passed to the CLI only when given; workers / rescan apply to OEM.
    """
    if profile.classification.mode in PROFILE_MODES:  # M37 oem, M39 mti
        return classify_profile_cmd(
            profile,
            dry_run=dry_run,
            limit=limit,
            db_path=db_path,
            model=model,
            workers=workers,
            rescan=rescan,
            keyword_gate=keyword_gate,
        )
    if db_path is None:
        db_path = settings.PIPELINE_DB_PATH

    records = pipeline_db.get_records_for_classify(db_path)
    if limit > 0:
        records = records[:limit]

    total = len(records)
    logger.info("Classify: %d scraped records to process (limit=%d)", total, limit)

    if dry_run:
        logger.info("DRY RUN — would classify %d records (no API calls)", total)
        return 0

    if not records:
        logger.info("Classify: nothing to do (no scraped records)")
        return 0

    if not profile.classification.examples:
        logger.warning(
            "Profile has no few-shot examples — classification quality will be lower"
        )

    logger.info("Using claude CLI at: %s", settings.CLAUDE_CMD)

    classified = 0
    pre_filtered = 0
    name_dupes = 0
    errors = 0

    # Build name index from already-classified records for duplicate detection
    name_index = _build_name_index(db_path)
    logger.debug(
        "Name index: %d classified companies for duplicate check", len(name_index)
    )

    for i, rec in enumerate(records, 1):
        now = datetime.now(timezone.utc).isoformat()
        try:
            # --- Pre-filter: obvious non-medtech → auto-D, no Claude call ---
            is_d, auto_reason = _is_obvious_d(rec.scraped_text or "", rec.full_name)
            if is_d:
                result = {
                    "klass": "D",
                    "services_score": 0,
                    "service_flag": False,
                    "distributor_flag": False,
                    "ssb_flag": False,
                    "leistung_text": "",
                    "leistung_absatz_2": "",
                    "mehrwerte": "",
                    "reason_code": auto_reason,
                    "reasoning": "Auto-D: keyword match, clearly non-medtech.",
                }
                pre_filtered += 1
                logger.debug(
                    "[%d/%d] AUTO-D: %s (%s)", i, total, rec.domain, auto_reason
                )
            else:
                # --- Name-based duplicate check → copy klass, no Claude call ---
                name_key = _normalize_company_name(rec.full_name)
                dupe_match = name_index.get(name_key) if name_key else None
                if dupe_match:
                    dupe_klass, dupe_domain = dupe_match
                    result = {
                        "klass": dupe_klass,
                        "services_score": 0,
                        "service_flag": False,
                        "distributor_flag": False,
                        "ssb_flag": False,
                        "leistung_text": "",
                        "leistung_absatz_2": "",
                        "mehrwerte": "",
                        "reason_code": "Passt"
                        if dupe_klass in ("A", "B", "C", "E")
                        else "Unklares_Profil",
                        "reasoning": f"Duplicate name: same company as {dupe_domain} (klass {dupe_klass}).",
                    }
                    name_dupes += 1
                    logger.debug(
                        "[%d/%d] NAME-DUPE: %s -> %s (same as %s)",
                        i,
                        total,
                        rec.domain,
                        dupe_klass,
                        dupe_domain,
                    )
                else:
                    # --- Claude classification ---
                    prompt = _build_prompt(
                        profile=profile,
                        full_name=rec.full_name,
                        domain=rec.domain,
                        city=rec.city,
                        region=rec.region,
                        ma_count=rec.ma_count,
                        scraped_text=rec.scraped_text,
                    )
                    raw = _call_claude_cli(prompt, model=model)
                    result = _parse_result(raw)

            with pipeline_db.get_connection(db_path) as conn:
                rows_updated = pipeline_db.update_classify_result(
                    conn,
                    domain=rec.domain,
                    klass=result["klass"],
                    services_score=result["services_score"],
                    service_flag=result["service_flag"],
                    distributor_flag=result["distributor_flag"],
                    ssb_flag=result["ssb_flag"],
                    leistung_text=result["leistung_text"],
                    leistung_absatz_2=result["leistung_absatz_2"],
                    mehrwerte=result["mehrwerte"],
                    reason_code=result["reason_code"],
                    reasoning=result["reasoning"],
                    classified_at=now,
                )
            if rows_updated == 0:
                logger.error(
                    "DB WRITE MISS: domain '%s' not found in company_records",
                    rec.domain,
                )
                errors += 1
            else:
                classified += 1
                logger.debug(
                    "[%d/%d] %s → %s (%s)",
                    i,
                    total,
                    rec.domain,
                    result["klass"],
                    result["reason_code"],
                )

        except Exception as e:
            errors += 1
            logger.error("[%d/%d] FAILED: %s — %s", i, total, rec.domain, e)

        if i % 50 == 0:
            logger.info(
                "Classify progress: %d/%d — %d classified (%d auto-D, %d name-dupe), %d errors",
                i,
                total,
                classified,
                pre_filtered,
                name_dupes,
                errors,
            )

    claude_calls = classified - pre_filtered - name_dupes
    logger.info(
        "Classify complete: %d classified (%d auto-D, %d name-dupe, %d Claude calls), %d errors",
        classified,
        pre_filtered,
        name_dupes,
        claude_calls,
        errors,
    )
    return classified


# ---------------------------------------------------------------------------
# M37 / M39: second classification profiles (OEM: klass_oem; MTI: klass_mti + mti_sector).
# One code path; the mode-specific values (classes, output columns, reason codes, sectors,
# keyword stage, examples) come from the profile's classification block.
# ---------------------------------------------------------------------------

_OEM_DEFAULT_REASON_CODES = [
    "Eigenmarke_Zukauf",
    "Private_Label",
    "Montage_Konfektion",
    "Eigene_Fertigung",
    "Werk_Reinraum",
    "Produktionsmodell_unklar",
    "Unpassende_Branche",
    "Dental",
    "Apotheke",
    "Krankenhaus",
    "Kein_Hersteller",
    "Pharma",
    "Software",
    "Ausland",
    "Tochtergesellschaft",
]
_OEM_DEFAULT_PER_CLASS = {"D1": 2, "D2": 2, "C": 1, "D": 1}
_OEM_FALLBACK_KLASS = "C"  # bias rule: unknown or missing class -> C, never D2
_OEM_FALLBACK_REASON = "Produktionsmodell_unklar"
_OEM_EXAMPLE_EXCERPT_CHARS = 400

# CLI overhead flags for second-profile mode only (measured 10.11.2026 with --model haiku, see
# DESIGN.md): no MCP servers, no tools, no session file, no user/project settings, neutral cwd (no
# CLAUDE.md auto-discovery). 16.5-18.7 s per call vs 23.4-40.4 s without. Never --bare (needs an API key).
_OEM_CLI_EXTRA_ARGS: list[str] = [
    "--strict-mcp-config",
    "--tools",
    "",
    "--no-session-persistence",
    "--setting-sources",
    "",
]
_OEM_CLI_CWD: str = tempfile.gettempdir()

PROFILE_MODES = ("oem", "mti")


@dataclass(frozen=True)
class OutputSpec:
    """M39: what a second-profile classifier returns and where it writes."""

    classes: tuple[str, ...]
    class_column: str
    reason_column: str
    reason_codes: tuple[str, ...]
    fallback_class: str
    fallback_reason: str
    reasoning_hint: str
    sector_column: str = ""
    sectors: tuple[str, ...] = ()
    sector_hint: str = ""
    keyword_column: str = ""  # M39b: where the keyword-hint result is stored (MTI: mti_keyword_hit)
    reason_groups: tuple[tuple[str, tuple[str, ...]], ...] = ()  # M39b: class -> allowed codes


# Legacy default for _parse_oem_result(raw) without a profile; equals oem_germany.json.
_OEM_SPEC = OutputSpec(
    classes=("D1", "D2", "C", "D"),
    class_column="klass_oem",
    reason_column="klass_oem_reason",
    reason_codes=tuple(_OEM_DEFAULT_REASON_CODES),
    fallback_class=_OEM_FALLBACK_KLASS,
    fallback_reason=_OEM_FALLBACK_REASON,
    reasoning_hint="one sentence citing the production evidence from the text",
)


def output_spec(cls: ClassificationConfig) -> OutputSpec:
    """Build the OutputSpec from a profile's classification block."""
    out = cls.output or {}
    return OutputSpec(
        classes=tuple(cls.class_definitions),
        class_column=out.get("class_column", "klass_oem"),
        reason_column=out.get("reason_column", "klass_oem_reason"),
        reason_codes=tuple(cls.reason_codes or _OEM_DEFAULT_REASON_CODES),
        fallback_class=out.get("fallback_class", _OEM_FALLBACK_KLASS),
        fallback_reason=out.get("fallback_reason", _OEM_FALLBACK_REASON),
        reasoning_hint=out.get("reasoning_hint", _OEM_SPEC.reasoning_hint),
        sector_column=out.get("sector_column", ""),
        sectors=tuple(cls.sectors),
        sector_hint=out.get("sector_hint", ""),
        keyword_column=out.get("keyword_column", ""),
        reason_groups=tuple((k, tuple(v)) for k, v in cls.reason_groups.items()),
    )


def _norm_domain(domain: Optional[str]) -> str:
    d = (domain or "").strip().lower()
    for prefix in ("https://", "http://"):
        if d.startswith(prefix):
            d = d[len(prefix) :]
    if d.startswith("www."):
        d = d[4:]
    return d.split("/")[0]


def _select_oem_examples(
    examples: list[ClassificationExample],
    exclude_domain: Optional[str],
    per_class: Optional[dict[str, int]] = None,
    seed: Optional[str] = None,
) -> list[ClassificationExample]:
    """Few-shot set per class with leave-one-out: never the record's own example.

    Deterministic per seed (the record's domain), so a re-run shows the same examples.
    Used by every second profile (OEM, MTI).
    """
    per_class = per_class or _OEM_DEFAULT_PER_CLASS
    own = _norm_domain(exclude_domain)
    rng = random.Random(seed or own or "oem")
    selected: list[ClassificationExample] = []
    for klass, n in per_class.items():
        pool = [
            e for e in examples if e.klass == klass and _norm_domain(e.domain) != own
        ]
        if pool:
            selected.extend(rng.sample(pool, min(n, len(pool))))
    return selected


def _format_profile_example(ex: ClassificationExample, spec: OutputSpec) -> str:
    excerpt = (ex.scraped_text_excerpt or "")[:_OEM_EXAMPLE_EXCERPT_CHARS]
    text_part = f"\nWebsite: {excerpt}" if excerpt else ""
    out: dict[str, str] = {spec.class_column: ex.klass}
    if spec.sector_column:
        out[spec.sector_column] = ex.sector
    out["reason_code"] = ex.reason_code or spec.fallback_reason
    out["reasoning"] = ex.reasoning[:160]
    return (
        f"Company: {ex.full_name} ({ex.domain}){text_part}\n"
        f"Output: {json.dumps(out, ensure_ascii=False)}"
    )


def _format_oem_example(ex: ClassificationExample) -> str:
    return _format_profile_example(ex, _OEM_SPEC)


def _build_profile_prompt(
    profile: IndustryProfile,
    full_name: str,
    domain: str,
    city: Optional[str],
    scraped_text: Optional[str],
    keyword_hits: Optional[list[str]] = None,
) -> str:
    """Second-profile prompt: task line, class (and sector) definitions, rule, reason codes,
    leave-one-out few-shot, text cap. The OEM prompt is byte-identical to M37.

    M39b: a profile with a prefilter gets a keyword-hint line (sectors whose terms appear in the
    text, or 'none'); computed from the text when keyword_hits is None. A hint, never a verdict.
    """
    cls = profile.classification
    spec = output_spec(cls)
    class_defs = "\n".join(f"{k} = {v}" for k, v in cls.class_definitions.items())
    sector_block = ""
    if cls.sectors:
        sector_defs = "\n".join(f"{k} = {v}" for k, v in cls.sectors.items())
        sector_block = f"\n\nSectors ({spec.sector_hint}):\n{sector_defs}"
    reason_codes = " | ".join(spec.reason_codes)
    if spec.reason_groups:  # M39b: codes per class, so the model sees which code fits which letter
        reason_codes = "; ".join(f"{k}: {' | '.join(v)}" for k, v in spec.reason_groups)
    examples = _select_oem_examples(
        cls.examples,
        exclude_domain=domain,
        per_class=cls.examples_per_class or None,
        seed=domain,
    )
    examples_text = "\n\n".join(_format_profile_example(e, spec) for e in examples)
    text_block = (scraped_text or "")[: cls.max_text_chars]
    location = city or "unbekannt"
    hint_line = ""
    if cls.prefilter:
        if keyword_hits is None:
            keyword_hits = prefilter_sectors(scraped_text, _compiled_prefilter(cls))
        hint_line = (
            "\nKeyword hints (sectors whose terms appear in the text; a hint, never a verdict): "
            + (", ".join(keyword_hits) or "none")
        )
    task = (
        cls.task
        or "Classify this German company by its production model (OEM-light vs OEM-heavy)."
    )
    fields = [f'"{spec.class_column}": "{"|".join(spec.classes)}"']
    if spec.sector_column:
        fields.append(f'"{spec.sector_column}": "{spec.sector_hint}"')
    fields.append('"reason_code": "one of the reason codes above"')
    fields.append(f'"reasoning": "{spec.reasoning_hint}"')
    return f"""{task}

Target: {cls.target_description}

Classes:
{class_defs}{sector_block}

Rule: {cls.rule}

Reason codes (pick exactly one): {reason_codes}

Examples:
{examples_text}

---
Company: {full_name} ({domain})
Location: {location}{hint_line}
Website:
{text_block}
---

Return JSON only, no prose:
{{{", ".join(fields)}}}"""


_build_oem_prompt = _build_profile_prompt  # M37 name, kept for callers and tests


def _parse_sectors(value: object, allowed: tuple[str, ...]) -> str:
    """Comma list of known sector codes, order kept, duplicates and unknown codes dropped."""
    items = (
        value
        if isinstance(value, (list, tuple))
        else re.split(r"[,;/\s]+", str(value or ""))
    )
    seen: list[str] = []
    for item in items:
        code = str(item).strip().upper()
        if code in allowed and code not in seen:
            seen.append(code)
    return ",".join(seen)


def _parse_profile_result(raw: dict, spec: OutputSpec) -> dict[str, str]:
    """Normalize second-profile output. Unknown or missing class -> fallback (C, bias rule);
    unknown reason -> fallback reason; unknown sector codes dropped; D has no sector."""
    klass = str(raw.get(spec.class_column) or raw.get("klass") or "").strip().upper()
    if klass not in spec.classes:
        klass = spec.fallback_class
    reason_code = str(raw.get("reason_code") or "").strip()
    if reason_code not in spec.reason_codes:
        reason_code = spec.fallback_reason
    groups = dict(spec.reason_groups)
    if groups and reason_code not in groups.get(klass, ()):
        reason_code = spec.fallback_reason  # M39b: code of another letter (e.g. A + Verbrauch_Hygiene)
    reasoning = " ".join(str(raw.get("reasoning") or "").split())[:240]
    reason = f"{reason_code}: {reasoning}" if reasoning else reason_code
    result = {
        "klass": klass,
        "reason_code": reason_code,
        "reason": reason,
        spec.class_column: klass,
        spec.reason_column: reason,
    }
    if spec.sector_column:
        sector = (
            ""
            if klass == "D"
            else _parse_sectors(raw.get(spec.sector_column), spec.sectors)
        )
        result["sector"] = sector
        result[spec.sector_column] = sector
    return result


def _parse_oem_result(raw: dict) -> dict[str, str]:
    """M37 OEM parser (klass_oem / klass_oem_reason keys)."""
    return _parse_profile_result(raw, _OEM_SPEC)


def classify_profile_one(
    profile: IndustryProfile,
    full_name: str,
    domain: str,
    city: Optional[str],
    scraped_text: Optional[str],
    model: Optional[str] = None,
    keyword_hits: Optional[list[str]] = None,
) -> dict[str, str]:
    """Classify one company under a second profile (one CLI call). No DB access."""
    prompt = _build_profile_prompt(
        profile, full_name, domain, city, scraped_text, keyword_hits
    )
    raw = _call_claude_cli(
        prompt,
        model=model,
        extra_args=_OEM_CLI_EXTRA_ARGS or None,
        cwd=_OEM_CLI_CWD,
        lenient_json=True,
    )
    return _parse_profile_result(raw, output_spec(profile.classification))


def classify_oem_one(
    profile: IndustryProfile,
    full_name: str,
    domain: str,
    city: Optional[str],
    scraped_text: Optional[str],
    model: Optional[str] = None,
) -> dict[str, str]:
    """M37 name: classify one company under the OEM profile."""
    return classify_profile_one(profile, full_name, domain, city, scraped_text, model)


def classify_mti_one(
    profile: IndustryProfile,
    full_name: str,
    domain: str,
    city: Optional[str],
    scraped_text: Optional[str],
    model: Optional[str] = None,
    keyword_hits: Optional[list[str]] = None,
) -> dict[str, str]:
    """M39: classify one company under the MTI profile."""
    return classify_profile_one(
        profile, full_name, domain, city, scraped_text, model, keyword_hits
    )


def _one_fn(mode: str) -> Callable[..., dict[str, str]]:
    # resolved at call time so tests can patch classify_oem_one / classify_mti_one
    return classify_mti_one if mode == "mti" else classify_oem_one


# ---------------------------------------------------------------------------
# M39 keyword stage (deterministic, before the LLM)
# ---------------------------------------------------------------------------


_PREFILTER_CACHE: dict[int, dict[str, list[re.Pattern[str]]]] = {}


def _compiled_prefilter(cls: ClassificationConfig) -> dict[str, list[re.Pattern[str]]]:
    key = id(cls.prefilter)
    if key not in _PREFILTER_CACHE:
        _PREFILTER_CACHE[key] = compile_prefilter(cls.prefilter)
    return _PREFILTER_CACHE[key]


def compile_prefilter(
    prefilter: dict[str, list[str]],
) -> dict[str, list[re.Pattern[str]]]:
    return {
        s: [re.compile(p, re.IGNORECASE) for p in pats] for s, pats in prefilter.items()
    }


def prefilter_sectors(
    text: Optional[str], compiled: dict[str, list[re.Pattern[str]]]
) -> list[str]:
    """Sectors with at least one pattern hit in the text (empty list = no LLM call)."""
    t = text or ""
    return [s for s, pats in compiled.items() if any(p.search(t) for p in pats)]


def _select_profile_records(mode: str, db_path: Path, rescan: bool) -> list[dict]:
    if mode == "mti":
        return pipeline_db.get_records_for_mti_classify(db_path)
    return pipeline_db.get_records_for_oem_classify(db_path, rescan=rescan)


def classify_profile_cmd(
    profile: IndustryProfile,
    dry_run: bool = False,
    limit: int = 0,
    db_path: Path | None = None,
    model: Optional[str] = None,
    workers: int = 1,
    rescan: bool = False,
    keyword_gate: bool = False,
) -> int:
    """M37 / M39: classify under a second profile (OEM or MTI). Writes only the profile's output
    columns, only where the class column is NULL.

    No ambulatory keyword auto-D, no name-dupe copy (both copy the ambulatory klass). klass,
    prio, classified_at, pipeline_stage are never written. MTI adds a deterministic keyword
    hint (M39b): the matched sectors go into the prompt and into mti_keyword_hit ('none' when
    nothing matched); every selected record goes to the CLI unless keyword_gate=True, which
    drops no-hit records (no write). --limit applies after the gate. CLI calls run in a pool of
    `workers`; DB writes happen on the main thread. Returns count classified.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    cls = profile.classification
    mode = cls.mode
    spec = output_spec(cls)
    if db_path is None:
        db_path = settings.PIPELINE_DB_PATH
    if not dry_run:
        pipeline_db.ensure_schema(db_path)

    records = _select_profile_records(mode, db_path, rescan)
    n_selected = len(records)
    sector_hits: dict[str, int] = {}
    no_hit = 0
    hits_by_domain: dict[str, list[str]] = {}
    if cls.prefilter:
        compiled = _compiled_prefilter(cls)
        kept: list[dict] = []
        for rec in records:
            hits = prefilter_sectors(rec.get("scraped_text"), compiled)
            hits_by_domain[rec["domain"]] = hits
            for sec in hits:
                sector_hits[sec] = sector_hits.get(sec, 0) + 1
            if hits:
                kept.append(rec)
            else:
                no_hit += 1
                if not keyword_gate:
                    kept.append(rec)  # hint, not a gate: still classified
        records = kept
    n_keyword = len(records)
    if limit > 0:
        records = records[:limit]
    total = len(records)
    logger.info(
        "%s classify: %d selected, %d after keyword stage (%d no hit, sector hits %s), %d to classify"
        " (keyword_gate=%s, rescan=%s, limit=%d, model=%s, workers=%d)",
        mode.upper(),
        n_selected,
        n_keyword,
        no_hit,
        sector_hits,
        total,
        keyword_gate,
        rescan,
        limit,
        model or "CLI default",
        workers,
    )
    if dry_run:
        if mode == "mti":
            for rule, n in pipeline_db.mti_selection_breakdown(db_path).items():
                print(f"  {rule:48s} {n:6d}")
            print(f"  {'keyword hit':48s} {n_selected - no_hit:6d}")
            print(
                f"  {'no keyword hit (' + ('dropped, gate on' if keyword_gate else 'still classified') + ')':48s} {no_hit:6d}"
            )
            print(f"  {'to classify (after gate and --limit)':48s} {total:6d}")
            for s, n in sector_hits.items():
                print(f"    sector hit {s:36s} {n:6d}")
        logger.info(
            "DRY RUN - would classify %d records (no CLI calls, no writes)", total
        )
        return 0
    if not records:
        return 0
    if not cls.examples:
        logger.warning("%s profile has no few-shot examples", mode)

    counts: dict[str, int] = {k: 0 for k in spec.classes}
    classified = 0
    errors = 0
    one = _one_fn(mode)

    def _job(rec: dict) -> dict[str, str]:
        if cls.prefilter:
            return one(
                profile,
                rec["full_name"],
                rec["domain"],
                rec.get("city"),
                rec["scraped_text"],
                model,
                keyword_hits=hits_by_domain.get(rec["domain"], []),
            )
        return one(
            profile,
            rec["full_name"],
            rec["domain"],
            rec.get("city"),
            rec["scraped_text"],
            model,
        )

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_job, rec): rec["domain"] for rec in records}
        for i, fut in enumerate(as_completed(futures), 1):
            domain = futures[fut]
            try:
                result = fut.result()
                values = {
                    spec.class_column: result[spec.class_column],
                    spec.reason_column: result[spec.reason_column],
                }
                if spec.sector_column:
                    values[spec.sector_column] = result.get(spec.sector_column, "")
                if cls.prefilter and spec.keyword_column:
                    values[spec.keyword_column] = (
                        ",".join(hits_by_domain.get(domain, [])) or "none"
                    )
                with pipeline_db.get_connection(db_path) as conn:
                    n = pipeline_db.update_profile_classify_result(
                        conn, domain, values, spec.class_column
                    )
                if n == 0:
                    errors += 1
                    logger.error(
                        "DB WRITE MISS: domain '%s' not found or %s already set",
                        domain,
                        spec.class_column,
                    )
                else:
                    classified += 1
                    counts[result[spec.class_column]] += 1
                    logger.debug(
                        "[%d/%d] %s -> %s", i, total, domain, result[spec.reason_column]
                    )
            except Exception as e:  # noqa: BLE001 - one failed record never stops the batch
                errors += 1
                logger.error("[%d/%d] FAILED: %s - %s", i, total, domain, e)
            if i % 25 == 0:
                logger.info(
                    "%s classify progress: %d/%d - %s, %d errors",
                    mode.upper(),
                    i,
                    total,
                    counts,
                    errors,
                )

    logger.info(
        "%s classify complete: %d classified %s, %d errors",
        mode.upper(),
        classified,
        counts,
        errors,
    )
    return classified


def classify_oem_cmd(
    profile: IndustryProfile,
    dry_run: bool = False,
    limit: int = 0,
    db_path: Path | None = None,
    model: Optional[str] = None,
    workers: int = 1,
    rescan: bool = False,
) -> int:
    """M37 name: classify under the OEM profile (writes klass_oem + klass_oem_reason only)."""
    return classify_profile_cmd(
        profile, dry_run, limit, db_path, model, workers, rescan
    )

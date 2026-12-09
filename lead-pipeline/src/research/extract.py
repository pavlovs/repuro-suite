"""M40 T3: Haiku fact extraction per domain -> research.db `profiles` and `activities`.

One `claude -p` call per domain (OAuth CLI, neutral cwd and flags as the M37/M39 profile path),
JSON-only answer, validated against a fixed vocabulary. Bad JSON or a CLI error is retried once,
then stored as an error row. No API key, no SDK.
"""

from __future__ import annotations

import json
import logging
import os
import re
import statistics
import subprocess
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from src.config import settings
from src.pipeline.classify import _OEM_CLI_CWD, _OEM_CLI_EXTRA_ARGS
from src.research import db as rdb

logger = logging.getLogger(__name__)

PROMPT_VERSION = settings.RESEARCH_PROMPT_VERSION

ACTIVITIES: dict[str, str] = {
    "own_brand_medical_devices": "makes and sells own-brand medical devices or instruments",
    "medical_it_hardware": "medical PCs, panel PCs, medical displays, isolation transformers, medical power supplies",
    "poc_carts_mounting": "device carts, mobile workstations, mounting arms, rail and wall systems",
    "contract_manufacturing_for_oems": "CDMO / CMO / EMS / Lohnfertigung / Auftragsfertigung for makers of medical devices, medical components or diagnostics only (contract manufacturing of food supplements, cosmetics, pharma or non-medical goods is non_medical_business)",
    "oem_odm_supply": "supplies medtech OEMs under their brand or as system components",
    "distribution_third_party_devices": "sells devices of other manufacturers (capture the brands)",
    "distribution_consumables": "sells consumables (Sprechstundenbedarf, disposables, supplies)",
    "multi_vendor_device_service": "repair and maintenance of medical devices across manufacturers (maintenance of IT hardware or IT infrastructure is NOT this, it is it_services_general or hospital_it_services)",
    "oem_authorised_service": "authorised service for named manufacturers of medical devices only (authorised service for IT hardware, office or industrial equipment makers is it_services_general)",
    "safety_checks": "STK, MTK, DGUV V3, VDE 0751 / 0701-0702 tests",
    "reprocessing_sterilizer_validation": "RDG, sterilizer, AEMP validation",
    "hospital_it_services": "managed IT, network, security, workplace, data centre for healthcare",
    "it_services_general": "IT services, network, security, workplace, data centre, IT hardware maintenance that is not specific to healthcare",
    "healthcare_software": "KIS, PACS, practice software, clinical software",
    "device_integration_connectivity": "device connectivity, IEC 80001, MDR system integration",
    "clinic_infrastructure": "nurse call, supply units, OR and exam lights, medical gases, medical furniture and fit-out",
    "installation_rollout": "on-site installation and rollout",
    "lab_equipment_or_services": "laboratory equipment, lab supplies or lab services",
    "rental_leasing": "rental or leasing of devices",
    "non_medical_business": "business outside healthcare / medtech",
}
LEVELS = ("main", "secondary", "minor")
TEXT_QUALITY = ("ok", "thin", "garbled", "not_a_company_site", "parked")
CONFIDENCE = ("high", "medium", "low")
SEGMENTS = (
    "hospital",
    "mvz_practice",
    "care_home",
    "rehab",
    "lab",
    "medtech_oem",
    "pharma",
    "industry_non_medical",
    "consumer",
    "public_sector",
)
CDMO_TECH = (
    "electronics_ems",
    "plastics_moulding",
    "metal_machining",
    "textiles",
    "full_device_assembly",
    "sterile_packaging",
    "development_services",
)
OWNERSHIP_KEYS = (
    "family_or_owner_managed",
    "group_or_parent_name",
    "pe_or_investor_name",
    "succession_hint",
)
QUOTE_MAX_WORDS = 25

# Input order: overview pages first, legal last (impressum feeds legal facts only, LEARNINGS).
EXTRACT_ORDER: tuple[str, ...] = (
    "home",
    "about",
    "products",
    "services",
    "device_service",
    "references",
    "partners",
    "manufacturing",
    "certifications",
    "locations",
    "industries",
    "other",
    "jobs",
    "news",
    "impressum",
)


# ---------------------------------------------------------------------------
# Input assembly
# ---------------------------------------------------------------------------


@dataclass
class PageText:
    url: str
    page_kind: str
    text: str


def order_pages(pages: list[PageText]) -> list[PageText]:
    rank = {k: i for i, k in enumerate(EXTRACT_ORDER)}
    usable = [p for p in pages if p.text and p.page_kind != "datenschutz"]
    return sorted(
        usable,
        key=lambda p: (
            rank.get(p.page_kind, len(EXTRACT_ORDER) - 1),
            len(p.url),
            p.url,
        ),
    )


def build_input(
    pages: list[PageText],
    max_chars: int = settings.RESEARCH_EXTRACT_MAX_CHARS,
    impressum_max: int = settings.RESEARCH_EXTRACT_IMPRESSUM_MAX_CHARS,
) -> tuple[str, int]:
    """Assemble the model input: '### <page_kind> <url>' blocks in bucket order, total <= max_chars.

    Budget is shared by water-filling (short pages keep their full text, long pages share the
    rest equally), so a long homepage cannot crowd out references or certifications. Impressum is
    capped at impressum_max. Returns (text, pages used).
    """
    ordered = order_pages(pages)
    sep = "\n\n"
    headers = [f"### {p.page_kind} {p.url}\n" for p in ordered]
    # drop pages from the end until the headers alone fit with some room
    while ordered and sum(len(h) + len(sep) for h in headers) > max_chars // 2:
        ordered, headers = ordered[:-1], headers[:-1]
    if not ordered:
        return "", 0
    budget = max_chars - sum(len(h) for h in headers) - len(sep) * (len(ordered) - 1)
    wants = [
        min(len(p.text), impressum_max) if p.page_kind == "impressum" else len(p.text)
        for p in ordered
    ]
    alloc = [0] * len(ordered)
    remaining = budget
    open_idx = sorted(range(len(ordered)), key=lambda i: wants[i])
    while open_idx:
        share = remaining // len(open_idx)
        i = open_idx[0]
        if wants[i] <= share:
            alloc[i] = wants[i]
            remaining -= wants[i]
            open_idx.pop(0)
        else:
            for j in open_idx:
                alloc[j] = share
            remaining -= share * len(open_idx)
            break
    blocks = [
        h + p.text[:a].rstrip() for h, p, a in zip(headers, ordered, alloc) if a > 0
    ]
    text = sep.join(blocks)
    return text[:max_chars], len(blocks)


# ---------------------------------------------------------------------------
# Prompt
# ---------------------------------------------------------------------------


def build_prompt(domain: str, input_text: str) -> str:
    vocab = "\n".join(f"- {k}: {v}" for k, v in ACTIVITIES.items())
    return f"""You extract business facts about one company from the text of its own website. You answer with ONE JSON object and nothing else (no prose, no markdown fence).

Website: {domain}
The text below consists of pages, each starting with a line "### <page_kind> <url>".

Rules
- Use only facts stated in the text. Never use outside knowledge. If something is not in the text, use null or an empty list.
- Every evidence_quote is copied VERBATIM from the text, in the site's language (do not translate), max {QUOTE_MAX_WORDS} words. evidence_url is the URL of the page the quote comes from.
- Pages of kind "impressum" are legal boilerplate: use them only for company_name, founded_year, locations and ownership_hints, never for activities.
- activities: list only activities from the vocabulary below that the text supports with a quote. One entry per activity.
  level: "main" = core business, what the company mainly does and earns from (homepage headline, about page); "secondary" = clearly offered as a real business line but not the core; "minor" = mentioned in passing.
  A company can have more than one main activity. A manufacturer of its own products is own_brand_medical_devices; it is contract_manufacturing_for_oems only if it manufactures for other companies AND those customers make medical devices, medical components or diagnostics. Contract manufacturing of food supplements, cosmetics, pharma or other non-medical goods is non_medical_business.
  Maintenance, repair or support of IT hardware or IT infrastructure (servers, PCs, networks, data centres) is NEVER multi_vendor_device_service: it is hospital_it_services when the text says it is for hospitals or healthcare, else it_services_general. Name the customers in customer_segments (hospital, mvz_practice, ...) only when the text names them.
  The product-category activities (medical_it_hardware, poc_carts_mounting, clinic_infrastructure, lab_equipment_or_services, healthcare_software) say WHAT is offered, whether the company makes it or sells it. An own-brand maker gets the category activity too, at the same level as own_brand_medical_devices (a maker of OR lights is also clinic_infrastructure; a maker of lab devices or lab glassware is lab_equipment_or_services, not non_medical_business).
  If the main business is outside healthcare / medtech and laboratories, add non_medical_business as main.
  customer_segments: add medtech_oem when the text names medical device manufacturers as customers (OEM, ODM, private label, supply to other medtech companies).
- text_quality: "ok"; "thin" (too little text to judge); "garbled" (unreadable); "not_a_company_site" (directory, marketplace, news portal, unrelated); "parked" (domain parking / for sale / placeholder).
- summary_en: max 2 sentences in English, facts only, no praise.
- confidence: how sure you are about the activities overall: "high", "medium" or "low".

Activity vocabulary
{vocab}

JSON schema (all keys required)
{{
  "text_quality": "ok|thin|garbled|not_a_company_site|parked",
  "company_name": "string or null",
  "summary_en": "string",
  "activities": [{{"activity": "<vocabulary key>", "level": "main|secondary|minor", "evidence_quote": "verbatim", "evidence_url": "url"}}],
  "cdmo_detail": null or {{"technologies": [subset of {list(CDMO_TECH)}], "iso13485": true|false, "evidence_quote": "verbatim or null"}},
  "customer_segments": [{{"segment": "one of {list(SEGMENTS)}", "level": "main|secondary|minor", "evidence_quote": "verbatim"}}],
  "brands_distributed": ["names of other manufacturers' brands the company sells or services"],
  "oem_customers_named": ["OEM customers named"],
  "references_named": ["hospitals or clients named as references"],
  "certifications": ["e.g. ISO 13485, ISO 9001, MDR, IEC 60601"],
  "employees_stated": null or {{"value": "as stated", "evidence_quote": "verbatim"}},
  "founded_year": null or integer,
  "locations": ["cities"],
  "regions_served": ["countries or regions"],
  "ownership_hints": {{"family_or_owner_managed": null or {{"value": true|false, "evidence_quote": "verbatim"}}, "group_or_parent_name": null or {{"value": "name", "evidence_quote": "verbatim"}}, "pe_or_investor_name": null or {{"value": "name", "evidence_quote": "verbatim"}}, "succession_hint": null or {{"value": "short", "evidence_quote": "verbatim"}}}},
  "confidence": "high|medium|low"
}}

Website text
{input_text}
"""


# ---------------------------------------------------------------------------
# CLI call and parsing
# ---------------------------------------------------------------------------


class CliAuthError(RuntimeError):
    """The claude CLI cannot serve calls (not logged in, usage / rate limit); the run must stop."""


class ExtractParseError(ValueError):
    pass


_AUTH_HINTS = (
    "oauth",
    "failed to authenticate",
    "not logged in",
    "please run /login",
    "invalid api key",
    "authentication_error",
    "usage limit",
    "rate limit",
    "limit reached",
    "overloaded",
)
MAX_CONSECUTIVE_CLI_FAILURES = (
    20  # review: stop the run instead of burning through the list
)


def _kill_tree(proc: subprocess.Popen) -> None:
    """Kill the CLI and its children. On Windows `claude` is claude.CMD: killing cmd.exe alone
    leaves node.exe holding the pipes, so communicate() would wait forever."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=15,
                check=False,
            )
        else:
            os.killpg(proc.pid, 9)
    except Exception as e:  # logged; proc.kill() below is the fallback
        logger.warning("kill tree of pid %s failed: %s", proc.pid, e)
    try:
        proc.kill()
    except OSError:
        pass


def call_cli(
    prompt: str, model: str, timeout: int = settings.RESEARCH_EXTRACT_TIMEOUT_SEC
) -> str:
    """One `claude -p` call: OAuth only (ANTHROPIC_API_KEY removed), neutral cwd, no tools/MCP/session."""
    env = os.environ.copy()
    env.pop("ANTHROPIC_API_KEY", None)
    argv = [
        settings.CLAUDE_CMD,
        "-p",
        "--output-format",
        "text",
        "--model",
        model,
        *_OEM_CLI_EXTRA_ARGS,
    ]
    popen_kw: dict = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        if os.name == "nt"
        else {"start_new_session": True}
    )
    proc = subprocess.Popen(
        argv,
        cwd=_OEM_CLI_CWD,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=env,
        **popen_kw,
    )
    try:
        stdout, stderr = proc.communicate(prompt, timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        try:
            proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            logger.error("claude CLI pid %s still holds its pipes after kill", proc.pid)
        raise
    combined = f"{stderr or ''} {stdout or ''}"
    hint = next((h for h in _AUTH_HINTS if h in combined.lower()), None)
    if proc.returncode != 0:
        msg = combined.strip()[:300]
        if hint:
            raise CliAuthError(msg)
        raise RuntimeError(f"claude CLI exited {proc.returncode}: {msg}")
    if hint and "{" not in (stdout or ""):
        # exit 0 but no answer, only a limit / auth notice
        raise CliAuthError((stdout or "").strip()[:300])
    return stdout or ""


def parse_json_answer(raw: str) -> dict:
    """JSON object from the model answer: tolerates a ``` fence and prose around the object."""
    s = (raw or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", s, re.DOTALL | re.IGNORECASE)
    if fence:
        s = fence.group(1).strip()
    start, end = s.find("{"), s.rfind("}")
    if start < 0 or end <= start:
        raise ExtractParseError("no JSON object in answer")
    try:
        obj = json.loads(s[start : end + 1])
    except json.JSONDecodeError as e:
        raise ExtractParseError(f"bad JSON: {e}") from e
    if not isinstance(obj, dict):
        raise ExtractParseError("answer is not an object")
    return obj


def _norm_ws(s: str) -> str:
    s = s.lower().replace(" ", " ")
    s = re.sub(r"[\"'„“”‚‘’«»]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def quote_in_text(quote: Optional[str], text: str) -> bool:
    """True if the quote occurs in the input (whitespace, case and quote marks ignored; '...' splits)."""
    if not quote:
        return False
    hay = _norm_ws(text)
    parts = [p for p in re.split(r"\.\.\.|…", _norm_ws(quote)) if len(p.strip()) >= 8]
    return bool(parts) and all(p.strip() in hay for p in parts)


_BLOCK_RE = re.compile(r"^### (\S+) (\S+)$", re.MULTILINE)


def split_impressum(input_text: str) -> tuple[str, set[str]]:
    """(input text without impressum blocks, impressum URLs). Quotes for activities are checked
    against the non-impressum text only (review 12; impressum feeds legal facts only)."""
    heads = list(_BLOCK_RE.finditer(input_text))
    if not heads:
        return input_text, set()
    keep: list[str] = [input_text[: heads[0].start()]]
    imp_urls: set[str] = set()
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(input_text)
        if m.group(1) == "impressum":
            imp_urls.add(m.group(2).rstrip("/").lower())
        else:
            keep.append(input_text[m.start() : end])
    return "".join(keep), imp_urls


def _clip_words(s: Optional[str], n: int = QUOTE_MAX_WORDS) -> Optional[str]:
    if s is None:
        return None
    words = str(s).split()
    return " ".join(words[:n]) if words else None


def _str_list(v: object) -> list[str]:
    if not isinstance(v, list):
        return []
    return [str(x).strip() for x in v if x is not None and str(x).strip()]


def _level(v: object) -> str:
    s = str(v or "").strip().lower()
    return s if s in LEVELS else "minor"


@dataclass
class Extraction:
    data: dict
    activities: list[dict] = field(default_factory=list)
    dropped: list[str] = field(
        default_factory=list
    )  # invalid vocabulary entries, logged


def validate(obj: dict, input_text: str = "") -> Extraction:
    """Normalize the model JSON to the schema; drop unknown vocabulary, clip quotes, verify quotes."""
    dropped: list[str] = []
    out: dict = {}
    content_text, imp_urls = split_impressum(input_text)
    tq = str(obj.get("text_quality") or "").strip().lower()
    out["text_quality"] = tq if tq in TEXT_QUALITY else "ok"
    out["company_name"] = (
        (str(obj["company_name"]).strip() or None) if obj.get("company_name") else None
    )
    out["summary_en"] = str(obj.get("summary_en") or "").strip()
    acts: list[dict] = []
    seen: dict[str, int] = {}
    rank = {lv: i for i, lv in enumerate(LEVELS)}
    for a in obj.get("activities") or []:
        if not isinstance(a, dict):
            continue
        name = str(a.get("activity") or "").strip().lower()
        if name not in ACTIVITIES:
            dropped.append(name or "<empty>")
            continue
        row = {
            "activity": name,
            "level": _level(a.get("level")),
            "evidence_quote": _clip_words(a.get("evidence_quote")),
            "evidence_url": (str(a.get("evidence_url")).strip() or None)
            if a.get("evidence_url")
            else None,
        }
        row["evidence_impressum"] = (
            1 if (row["evidence_url"] or "").rstrip("/").lower() in imp_urls else 0
        )
        row["quote_verified"] = (
            1
            if not row["evidence_impressum"]
            and quote_in_text(row["evidence_quote"], content_text)
            else 0
        )
        if name in seen:  # duplicate activity: keep the strongest level
            if rank[row["level"]] < rank[acts[seen[name]]["level"]]:
                acts[seen[name]] = row
            continue
        seen[name] = len(acts)
        acts.append(row)
    out["activities"] = acts
    cd = obj.get("cdmo_detail")
    if isinstance(cd, dict):
        techs = [t for t in _str_list(cd.get("technologies")) if t in CDMO_TECH]
        out["cdmo_detail"] = {
            "technologies": techs,
            "iso13485": bool(cd.get("iso13485")),
            "evidence_quote": _clip_words(cd.get("evidence_quote")),
        }
    else:
        out["cdmo_detail"] = None
    segs: list[dict] = []
    for s in obj.get("customer_segments") or []:
        if not isinstance(s, dict):
            continue
        seg = str(s.get("segment") or "").strip().lower()
        if seg not in SEGMENTS:
            dropped.append(f"segment:{seg}")
            continue
        segs.append(
            {
                "segment": seg,
                "level": _level(s.get("level")),
                "evidence_quote": _clip_words(s.get("evidence_quote")),
            }
        )
    out["customer_segments"] = segs
    for k in (
        "brands_distributed",
        "oem_customers_named",
        "references_named",
        "certifications",
        "locations",
        "regions_served",
    ):
        out[k] = _str_list(obj.get(k))
    emp = obj.get("employees_stated")
    out["employees_stated"] = (
        {
            "value": emp.get("value"),
            "evidence_quote": _clip_words(emp.get("evidence_quote")),
        }
        if isinstance(emp, dict) and emp.get("value") not in (None, "")
        else None
    )
    fy = obj.get("founded_year")
    try:
        fy_int = int(str(fy)[:4]) if fy not in (None, "") else None
    except ValueError:
        fy_int = None
    out["founded_year"] = (
        fy_int if fy_int and 1700 <= fy_int <= datetime.now().year else None
    )
    oh = (
        obj.get("ownership_hints")
        if isinstance(obj.get("ownership_hints"), dict)
        else {}
    )
    hints: dict[str, Optional[dict]] = {}
    for k in OWNERSHIP_KEYS:
        v = oh.get(k)
        # False is a real answer only for family_or_owner_managed
        keep_false = k == "family_or_owner_managed"
        if isinstance(v, dict) and (
            v.get("value") not in (None, "", False)
            or (keep_false and v.get("value") is False)
        ):
            hints[k] = {
                "value": v.get("value"),
                "evidence_quote": _clip_words(v.get("evidence_quote")),
            }
        else:
            hints[k] = None
    out["ownership_hints"] = hints
    conf = str(obj.get("confidence") or "").strip().lower()
    out["confidence"] = conf if conf in CONFIDENCE else "low"
    return Extraction(data=out, activities=acts, dropped=dropped)


# ---------------------------------------------------------------------------
# One domain
# ---------------------------------------------------------------------------


@dataclass
class ExtractResult:
    domain: str
    model: str
    prompt_version: str
    input_chars: int
    pages_used: int
    seconds: float
    extraction: Optional[Extraction] = None
    raw: str = ""
    error: str = ""
    attempts: int = 0
    first_error: str = ""  # cause of the failed first attempt when attempts == 2


CliFn = Callable[[str, str], str]


def extract_domain(
    domain: str,
    pages: list[PageText],
    model: str,
    cli: CliFn = call_cli,
    prompt_version: str = PROMPT_VERSION,
) -> ExtractResult:
    """Assemble input, call the CLI, parse and validate; one retry on bad JSON or CLI error.

    CliAuthError is never swallowed (the caller stops the run).
    """
    text, used = build_input(pages)
    res = ExtractResult(domain, model, prompt_version, len(text), used, 0.0)
    if not text:
        res.error = "no_text"
        return res
    prompt = build_prompt(domain, text)
    t0 = time.monotonic()
    for attempt in (1, 2):
        res.attempts = attempt
        try:
            res.raw = cli(prompt, model)
            obj = parse_json_answer(res.raw)
            res.extraction = validate(obj, text)
            res.error = ""
            if res.extraction.dropped:
                logger.warning(
                    "%s: dropped unknown vocabulary %s", domain, res.extraction.dropped
                )
            break
        except CliAuthError:
            raise
        except ExtractParseError as e:
            res.error = f"json: {e}"
            logger.warning("%s: %s (attempt %d/2)", domain, res.error, attempt)
        except subprocess.TimeoutExpired:
            res.error = "cli_timeout"
            logger.warning("%s: CLI timeout (attempt %d/2)", domain, attempt)
        except Exception as e:  # logged, stored as error row, never silent
            res.error = f"cli: {e}"[:300]
            logger.warning("%s: %s (attempt %d/2)", domain, res.error, attempt)
        if attempt == 1:
            res.first_error = res.error
    res.seconds = round(time.monotonic() - t0, 2)
    return res


def load_pages(conn, domain: str) -> list[PageText]:
    rows = conn.execute(
        "SELECT url, page_kind, text FROM pages WHERE domain = ? AND text IS NOT NULL AND text <> ''",
        (domain,),
    ).fetchall()
    return [PageText(r["url"], r["page_kind"], r["text"]) for r in rows]


def save_extraction(conn, r: ExtractResult) -> None:
    """Write one result. A failed attempt never replaces an earlier good profile of the same
    prompt_version (review 3): the failure goes to extract_errors, the good row and its
    activities stay. Without a good row the error row is written so resume retries it."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if r.error:
        conn.execute(
            "INSERT INTO extract_errors (domain, prompt_version, model, attempted_at, error, raw)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                r.domain,
                r.prompt_version,
                r.model,
                now,
                r.error,
                (r.raw or "")[:20000] or None,
            ),
        )
        good = conn.execute(
            "SELECT 1 FROM profiles WHERE domain = ? AND prompt_version = ? AND error IS NULL",
            (r.domain, r.prompt_version),
        ).fetchone()
        if good:
            logger.warning(
                "%s: new attempt failed (%s); earlier good profile kept",
                r.domain,
                r.error,
            )
            return
    raw_json = (
        json.dumps(r.extraction.data, ensure_ascii=False)
        if r.extraction
        else (r.raw[:20000] or None)
    )
    conn.execute(
        "INSERT OR REPLACE INTO profiles (domain, model, prompt_version, extracted_at, input_chars, pages_used, raw_json, error, seconds)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            r.domain,
            r.model,
            r.prompt_version,
            now,
            r.input_chars,
            r.pages_used,
            raw_json,
            r.error or None,
            r.seconds,
        ),
    )
    conn.execute(
        "DELETE FROM activities WHERE domain = ? AND prompt_version = ?",
        (r.domain, r.prompt_version),
    )
    if r.extraction:
        conn.executemany(
            "INSERT INTO activities (domain, prompt_version, activity, level, evidence_quote, evidence_url, quote_verified, evidence_impressum)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    r.domain,
                    r.prompt_version,
                    a["activity"],
                    a["level"],
                    a["evidence_quote"],
                    a["evidence_url"],
                    a["quote_verified"],
                    a.get("evidence_impressum", 0),
                )
                for a in r.extraction.activities
            ],
        )


# ---------------------------------------------------------------------------
# Command
# ---------------------------------------------------------------------------


def extract_cmd(
    model: str = "haiku",
    domains: Optional[list[str]] = None,
    domains_file: Optional[Path] = None,
    limit: int = 0,
    workers: int = settings.RESEARCH_WORKERS,
    refresh: bool = False,
    dry_run: bool = False,
    research_db: Path = settings.RESEARCH_DB_PATH,
    cli: CliFn = call_cli,
    prompt_version: str = PROMPT_VERSION,
) -> dict[str, object]:
    """Extract profiles for crawled domains. Selection = domains with page text in research.db
    (intersected with --domains / --domains-file), minus domains already extracted with this
    prompt_version (no error) unless refresh."""
    if model not in settings.RESEARCH_EXTRACT_MODELS:
        raise ValueError(
            f"extract --model must be one of {settings.RESEARCH_EXTRACT_MODELS}, got {model!r}"
        )
    if not research_db.exists():
        logger.error(
            "extract: %s does not exist; run `pipeline.py crawl` first", research_db
        )
        return {"to_extract": 0, "error": "no research.db"}
    wanted: Optional[set[str]] = None
    if domains or domains_file:
        wanted = set()
        for d in domains or []:
            wanted.update(
                x for x in (rdb.normalize_domain(p) for p in d.split(",")) if x
            )
        if domains_file:
            wanted.update(rdb.read_domains_file(domains_file))
    with rdb.research_conn(research_db) as conn:
        have = [
            r[0]
            for r in conn.execute(
                "SELECT domain FROM pages WHERE text IS NOT NULL AND text <> '' GROUP BY domain ORDER BY domain"
            ).fetchall()
        ]
        done = (
            set()
            if refresh
            else {
                r[0]
                for r in conn.execute(
                    "SELECT domain FROM profiles WHERE prompt_version = ? AND error IS NULL",
                    (prompt_version,),
                ).fetchall()
            }
        )
        selected = [d for d in have if wanted is None or d in wanted]
        missing = sorted(wanted - set(have)) if wanted is not None else []
        todo = [d for d in selected if d not in done]
        if limit:
            todo = todo[:limit]
        # dry-run statistic only; pages are loaded one domain at a time and dropped again
        sizes = (
            [len(build_input(load_pages(conn, d))[0]) for d in todo] if dry_run else []
        )
    stats: dict[str, object] = {
        "with_pages": len(selected),
        "no_pages": len(missing),
        "resumed_skip": len(selected) - len([d for d in selected if d not in done]),
        "to_extract": len(todo),
        "prompt_version": prompt_version,
        "model": model,
    }
    if missing:
        logger.info(
            "extract: %d requested domains have no crawled text: %s",
            len(missing),
            ", ".join(missing),
        )
    logger.info(
        "extract selection: %d with pages, %d to extract, %d skipped (already extracted with %s); median input %s chars",
        len(selected),
        len(todo),
        stats["resumed_skip"],
        prompt_version,
        int(statistics.median(sizes)) if sizes else "n/a (dry run only)",
    )
    if dry_run:
        logger.info("DRY RUN: no CLI calls, no writes")
        return stats

    results: list[ExtractResult] = []
    t0 = time.monotonic()
    auth_error = ""

    def work(d: str) -> ExtractResult:
        # review 6: pages are read inside the worker, so only `workers` inputs are in memory
        with rdb.research_conn(research_db) as wconn:
            pages = load_pages(wconn, d)
        return extract_domain(d, pages, model, cli, prompt_version)

    consecutive_cli_failures = 0
    stop_reason = ""
    ex = ThreadPoolExecutor(max_workers=max(1, workers))
    try:
        futs = {ex.submit(work, d): d for d in todo}
        for fut in as_completed(futs):
            d = futs[fut]
            if fut.cancelled():
                continue  # review 2: cancelled after an auth failure
            try:
                r = fut.result()
            except CliAuthError as e:
                if not auth_error:
                    auth_error = str(e)
                    logger.error(
                        "claude CLI not authenticated, stopping the run: %s", e
                    )
                    for f in futs:
                        f.cancel()
                continue
            results.append(r)
            with rdb.research_conn(research_db) as conn:
                save_extraction(conn, r)
            r.raw = ""  # review 6: keep only the small validated data in memory
            if r.error.startswith("cli"):
                consecutive_cli_failures += 1
            else:
                consecutive_cli_failures = 0
            if (
                consecutive_cli_failures >= MAX_CONSECUTIVE_CLI_FAILURES
                and not stop_reason
            ):
                stop_reason = f"{consecutive_cli_failures} consecutive CLI failures, last: {r.error}"
                logger.error("STOPPING extract run: %s", stop_reason)
                for f in futs:
                    f.cancel()
            acts = ", ".join(
                f"{a['activity']}:{a['level'][0]}"
                for a in (r.extraction.activities if r.extraction else [])
            )
            logger.info(
                "%-28s %5.1fs in=%5d %s %s",
                d,
                r.seconds,
                r.input_chars,
                r.error or "ok",
                acts,
            )
    finally:
        ex.shutdown(wait=True, cancel_futures=True)
    ok = [r for r in results if not r.error]
    stats.update(
        extracted_ok=len(ok),
        errors=len(results) - len(ok),
        retried=sum(1 for r in results if r.attempts == 2),
        retried_by_cause=dict(
            Counter(r.first_error.split(":")[0] for r in results if r.attempts == 2)
        ),
        error_list={r.domain: r.error for r in results if r.error},
        median_seconds_per_call=statistics.median([r.seconds for r in ok]) if ok else 0,
        wall_seconds=round(time.monotonic() - t0, 1),
        quotes_verified=sum(
            a["quote_verified"] for r in ok for a in r.extraction.activities
        ),  # type: ignore[union-attr]
        quotes_total=sum(len(r.extraction.activities) for r in ok),  # type: ignore[union-attr]
        auth_error=auth_error,
        stop_reason=stop_reason,
    )
    logger.info("extract done: %s", stats)
    return stats

"""research.db schema and helpers (M40). Separate from pipeline.db by design."""

from __future__ import annotations

import logging
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (
    domain        TEXT NOT NULL,
    url           TEXT NOT NULL,
    page_kind     TEXT NOT NULL,
    http_status   INTEGER,
    fetched_at    TEXT,
    text          TEXT,
    text_chars    INTEGER,
    content_hash  TEXT,
    PRIMARY KEY (domain, url)
);

CREATE TABLE IF NOT EXISTS crawl_runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    domain        TEXT NOT NULL,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    pages_found   INTEGER,
    pages_saved   INTEGER,
    chars_saved   INTEGER,
    status        TEXT,
    error         TEXT,
    final_domain  TEXT
);
CREATE INDEX IF NOT EXISTS idx_crawl_runs_domain ON crawl_runs(domain, started_at);

CREATE TABLE IF NOT EXISTS profiles (
    domain          TEXT NOT NULL,
    model           TEXT,
    prompt_version  TEXT NOT NULL,
    extracted_at    TEXT,
    input_chars     INTEGER,
    pages_used      INTEGER,
    raw_json        TEXT,
    error           TEXT,
    seconds         REAL,
    PRIMARY KEY (domain, prompt_version)
);

CREATE TABLE IF NOT EXISTS activities (
    domain          TEXT NOT NULL,
    prompt_version  TEXT NOT NULL,
    activity        TEXT NOT NULL,
    level           TEXT NOT NULL,
    evidence_quote  TEXT,
    evidence_url    TEXT,
    quote_verified  INTEGER,
    evidence_impressum INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS extract_errors (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    domain          TEXT NOT NULL,
    prompt_version  TEXT NOT NULL,
    model           TEXT,
    attempted_at    TEXT NOT NULL,
    error           TEXT NOT NULL,
    raw             TEXT
);
CREATE INDEX IF NOT EXISTS idx_activities_domain ON activities(domain, prompt_version);

CREATE TABLE IF NOT EXISTS avenues (
    domain           TEXT NOT NULL,
    mapping_version  TEXT NOT NULL,
    prompt_version   TEXT,
    avenue           TEXT NOT NULL,
    level            TEXT,
    primary_flag     INTEGER NOT NULL DEFAULT 0,
    main_flag        INTEGER NOT NULL DEFAULT 0,
    combo_count      INTEGER NOT NULL DEFAULT 0,
    itris_like       INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_avenues_domain ON avenues(domain, mapping_version);
"""


def connect(path: Path) -> sqlite3.Connection:
    """Open (and create) research.db with the M40 schema."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


# columns added after the first pilot DB was created (review 03.12.2026)
_ADDED_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "activities": [("evidence_impressum", "INTEGER NOT NULL DEFAULT 0")],
    "avenues": [("main_flag", "INTEGER NOT NULL DEFAULT 0")],
}


def _migrate(conn: sqlite3.Connection) -> None:
    for table, cols in _ADDED_COLUMNS.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for name, decl in cols:
            if name not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
                logger.info("research.db: added %s.%s", table, name)


@contextmanager
def research_conn(path: Path) -> Iterator[sqlite3.Connection]:
    """Context-managed connection; commits on success, rolls back on error."""
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)


def normalize_domain(raw: Optional[str]) -> str:
    """'https://www.Foo.de/x' -> 'foo.de'. Empty string for unusable input."""
    if not raw:
        return ""
    d = _SCHEME_RE.sub("", raw.strip().lower())
    if "@" in d.split("/")[0]:  # an e-mail address stored as domain: keep the host
        d = d.split("@", 1)[1]
    d = d.split("/")[0].split("?")[0].split("#")[0].split(":")[0].strip(". ")
    if d.startswith("www."):
        d = d[4:]
    return d


def is_real_website(domain: str) -> bool:
    """False for WLW pseudo-domains (*.wlw) and strings that are not host names."""
    if not domain or domain.endswith(".wlw"):
        return False
    return bool(re.fullmatch(r"[a-z0-9äöüß-]+(\.[a-z0-9äöüß-]+)+", domain))


def select_pipeline_domains(pipeline_db: Path) -> tuple[list[str], int]:
    """Read-only: distinct normalized domains from pipeline.db company_records.

    Returns (real website domains, count of skipped *.wlw / unusable domains).
    """
    uri = f"file:{pipeline_db.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        rows = conn.execute(
            "SELECT domain FROM company_records WHERE domain IS NOT NULL AND trim(domain) <> ''"
        ).fetchall()
    finally:
        conn.close()
    seen: dict[str, None] = {}
    skipped = 0
    for (raw,) in rows:
        d = normalize_domain(raw)
        if not is_real_website(d):
            skipped += 1
            continue
        seen.setdefault(d, None)
    return list(seen), skipped


def read_domains_file(path: Path) -> list[str]:
    """One domain per line (or comma separated); '#' comments allowed."""
    out: dict[str, None] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0]
        for part in line.split(","):
            d = normalize_domain(part)
            if d:
                out.setdefault(d, None)
    return list(out)

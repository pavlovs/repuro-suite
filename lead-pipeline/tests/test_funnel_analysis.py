"""Funnel analysis (Roman 11.12.2026): master mirror import (db.import_master) and the page's counts.

The counts follow the master's KPI summary: a firm counts at stage n when Stage no. >= n, it is not
approached in Phase 1 and not Prio 4 Out; All firms counts every master row; Enriched = Stage no. >= 2
with register data in ALLEX, or Stage no. >= 3. The real-data test runs on the local demo copy of the
Fly DB and a copy of the master when both exist (scratch paths), else it is skipped.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import openpyxl
import pytest

from src.pipeline import db as pipeline_db
from src.pipeline import records as repuro_records
from src.pipeline.dashboard import _build_html

HEAD = [
    "No.",
    "Source",
    "Domain",
    "Name",
    "Segment",
    "Role",
    "Prio",
    "Funnel stage",
    "Who",
    "Stage no.",
    "Approached",
    "City",
]


def _master(path: Path, rows: list[list[object]]) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Targets"
    ws.append(["KPI"])
    ws.append([])
    ws.append([])
    ws.append([None, *HEAD])  # header row 4, column A empty as in the master
    for r in rows:
        ws.append([None, *r])
    wb.save(path)
    return path


def _insert(db: Path, domain: str, **cols: object) -> None:
    base = {
        "id": domain[:12],
        "domain": domain,
        "full_name": domain.upper(),
        "profile_id": "mti_germany",
        "source": "WLW",
        "ingested_at": "2026-12-09T00:00:00",
    }
    base.update(cols)
    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            f"INSERT INTO company_records ({', '.join(base)}) VALUES ({', '.join('?' * len(base))})",
            list(base.values()),
        )


def _rows(db: Path) -> dict[str, dict]:
    with pipeline_db.get_connection(db) as conn:
        return {
            r["domain"]: dict(r) for r in conn.execute("SELECT * FROM company_records")
        }


@pytest.fixture()
def setup(tmp_path: Path) -> tuple[Path, Path]:
    db = tmp_path / "pipeline.db"
    pipeline_db.ensure_schema(db)
    _insert(
        db, "www.alpha.de", review_set="vMaster"
    )  # master has alpha.de: www. matched
    _insert(
        db,
        "beta.de",
        review_set="vMaster-CS",
        target_owner="roman",
        target_owner_src="chris",
    )  # owner picked in ALLEX
    _insert(
        db, "gamma.de", review_set="vMaster", klass_segment="POC"
    )  # trailing slash in the master
    _insert(db, "extra.de", review_set="vMaster")  # not in the master
    _insert(db, "phase1.de")  # no review set, not in the master: not counted anywhere
    xlsx = _master(
        tmp_path / "master.xlsx",
        [
            [
                1,
                "ALLEX",
                "alpha.de",
                "Alpha GmbH",
                "MIT",
                "DST",
                "2 Add-on",
                "Long list",
                "RD",
                1,
                None,
                "Berlin",
            ],
            [
                2,
                "ALLEX",
                "https://beta.de",
                "Beta GmbH",
                "DEV",
                "SER",
                "1 Platform",
                "Reviewed",
                "CS",
                2,
                None,
                None,
            ],
            [
                3,
                "Research",
                "gamma.de/",
                "Gamma GmbH",
                "FIT",
                "OEM",
                "4 Out",
                "Reviewed",
                "CS",
                2,
                None,
                None,
            ],
            [
                4,
                "HubSpot",
                "n/a",
                "Delta Müller GmbH",
                "OTH",
                None,
                "4 Out",
                "Reviewed",
                "CS",
                2,
                None,
                None,
            ],
            [
                5,
                "TED",
                None,
                "Epsilon GmbH",
                "DEV",
                "OEM",
                "4 Out",
                None,
                "RD",
                1,
                None,
                None,
            ],
            [
                6,
                "Research",
                "gamma.de",
                "Gamma GmbH",
                "FIT",
                "DST",
                "2 Add-on",
                "Reviewed",
                "CS",
                2,
                "Phase 1",
                None,
            ],
            [
                7,
                "TED",
                "zeta.de",
                "Zeta GmbH",
                "POC",
                "DST",
                "3 Review",
                "Hold",
                "RD",
                1,
                None,
                None,
            ],
        ],
    )
    return db, xlsx


def test_import_master_reconciles_and_is_idempotent(setup: tuple[Path, Path]) -> None:
    db, xlsx = setup
    first = pipeline_db.import_master(xlsx, db)
    assert (
        first["rows"] == 7
        and first["matched"] == 3
        and first["created"] == 4
        and first["duplicates"] == 1
    )
    assert first["in_master"] == 7 and first["not_in_master"] == 1  # extra.de
    rows = _rows(db)
    assert (
        rows["www.alpha.de"]["in_master"] == 1
        and rows["www.alpha.de"]["master_stage_no"] == 1
    )
    assert (
        rows["www.alpha.de"]["target_owner"] == "roman"
        and rows["www.alpha.de"]["target_owner_src"] == "master"
    )
    # an owner picked in ALLEX is kept; the mirror is still written
    assert (
        rows["beta.de"]["target_owner"] == "roman"
        and rows["beta.de"]["master_prio"] == "1 Platform"
    )
    # klass_segment set in ALLEX is never overwritten by the master's segment
    assert (
        rows["gamma.de"]["klass_segment"] == "POC"
        and rows["gamma.de"]["master_segment"] == "FIT"
    )
    # the master's second gamma row, the n/a row and the empty-domain row become records
    dup = rows["master-dup6-gamma.de"]
    assert (
        dup["master_approached"] == "Phase 1"
        and dup["source"] == pipeline_db.MASTER_IMPORT_SOURCE
    )
    nd = rows["nodomain-delta-muller-gmbh"]
    assert (
        nd["review_set"] == pipeline_db.MASTER_IMPORT_SET
        and nd["review_decision"] == "out"
        and nd["full_name"] == "Delta Müller GmbH"
    )
    assert (
        rows["nodomain-epsilon-gmbh"]["review_decision"] is None
    )  # 4 Out at stage 1: not reviewed on the master
    assert (
        rows["zeta.de"]["prio_v2"] == "3 Review"
        and rows["zeta.de"]["master_stage"] == "Hold"
    )
    assert rows["extra.de"]["in_master"] == 0 and rows["phase1.de"]["in_master"] is None
    before = _rows(db)
    second = pipeline_db.import_master(xlsx, db)
    assert (
        second["created"] == 0
        and second["mirror_changed"] == 0
        and second["owner_set"] == 0
        and second["matched"] == 7
    )
    after = _rows(db)
    assert {
        k: {c: v for c, v in r.items() if c != "master_imported_at"}
        for k, r in after.items()
    } == {
        k: {c: v for c, v in r.items() if c != "master_imported_at"}
        for k, r in before.items()
    }


def test_import_master_leaves_the_stage_of_a_repuro_record_alone(setup: tuple[Path, Path]) -> None:
    """Roman 29.12.2026, one truth: a stage kept in the Repuro records beats the Excel; the other columns still come."""
    db, xlsx = setup
    conn = repuro_records.connect(str(db))
    repuro_records.add_entry(conn, "beta.de", "stage", "LOI", "21.12.2026", "signed LOI", "Roman")
    conn.close()
    pipeline_db.import_master(xlsx, db)
    rows = _rows(db)
    assert (rows["beta.de"]["master_stage"], rows["beta.de"]["master_stage_no"]) == ("LOI", 12)
    assert rows["beta.de"]["master_segment"] == "DEV" and rows["www.alpha.de"]["master_stage"] == "Long list"
    assert pipeline_db.import_master(xlsx, db)["mirror_changed"] == 0


def test_import_master_dry_run_writes_nothing(setup: tuple[Path, Path]) -> None:
    db, xlsx = setup
    before = _rows(db)
    n = pipeline_db.import_master(xlsx, db, dry_run=True)
    assert n["created"] == 4 and _rows(db) == before


def _fa_table(records: list[dict]) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    html = _build_html({"records": []}, serve_mode=False)
    # the analysis counts the funnel's stages (Roman 12.12): the funnel's data layer runs too
    f = html.index("// ===== PHASE 2 FUNNEL")
    funnel = html[f : html.index("// --- render: the whole funnel view", f)]
    a = html.index("// ===== FUNNEL ANALYSIS (Roman")
    block = html[a : html.index("// ===== END FUNNEL ANALYSIS", a)]
    prelude = (
        "var DATA = { records: [], review_research: {}, review_register: {}, contact_log: {} };"
        "function escapeHtml(s) { return String(s == null ? '' : s); }"
        "var location = { search: '' }; var localStorage = { getItem: function() { return null; }, setItem: function() {} };"
        "function URLSearchParams() { return { get: function() { return null; } }; }"
        "var mode = 'funnel', activeIdx = 0; function getActor() { return 'roman'; } function persistViewState() {}"
    )
    src = (
        prelude
        + "var window = globalThis;"
        + funnel
        + block
        + "console.log(JSON.stringify(faTable("
        + json.dumps(records, ensure_ascii=False, default=str)
        + ")));"
    )
    out = subprocess.run(
        [node], input=src, capture_output=True, text=True, encoding="utf-8", timeout=60  # stdin: the script is too long for a command line
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_page_counts_follow_the_funnel_rules(setup: tuple[Path, Path]) -> None:
    """Roman 12.12: the analysis reads ALLEX decisions through the funnel's rules; the master import of
    11.12 stays as the snapshot line."""
    db, xlsx = setup
    pipeline_db.import_master(xlsx, db)
    with pipeline_db.get_connection(db) as conn:
        conn.execute("UPDATE company_records SET review_decision = 'enrich' WHERE domain = 'www.alpha.de'")
        conn.execute(
            "UPDATE company_records SET review_decision = 'enrich', act_decision = 'call', gesellschafter_name = 'X' WHERE domain = 'beta.de'"
        )
        conn.execute("UPDATE company_records SET review_decision = 'out' WHERE domain = 'zeta.de'")
    recs = [r for r in _rows(db).values() if r["review_set"]]
    k = _fa_table(recs)
    # every review-set firm (Roman 14.12: the analysis is the tabs): the 7 master rows and extra.de; phase1.de has no set
    assert len(recs) == 8 and k[""]["out"] == 2 and k[""]["p1"] == 1
    # Long list = every firm in the funnel, Out included, as the tab counts it (25.12); alpha and beta are Enrich, beta is Call
    assert [k[""][c] for c in ("longlist", "enriched", "actionable", "crm")] == [7, 2, 1, 0]
    assert k["chris"]["longlist"] + k["chris"]["p1"] == 3  # beta keeps the owner picked in ALLEX (roman)


SCRATCH = Path(
    r"C:\Users\RomanDobriakov\AppData\Local\Temp\claude\s\225954314975\scratchpad"
)


def test_counts_on_the_demo_copy_match_the_master_kpi_summary(tmp_path: Path) -> None:
    """Demo copy of the Fly DB + copy of the master: the page shows the master's KPI summary exactly."""
    src = next(
        (
            p
            for p in (
                SCRATCH / "demo" / "pipeline.pre-master-import.db",
                SCRATCH / "demo" / "pipeline.db",
            )
            if p.exists()
        ),
        None,
    )
    xlsx = SCRATCH / "vmaster_copy.xlsx"
    if src is None or not xlsx.exists():
        pytest.skip("demo DB or master copy not on this machine")
    db = tmp_path / "pipeline.db"
    shutil.copyfile(src, db)
    pipeline_db.ensure_schema(db)
    n = pipeline_db.import_master(xlsx, db)
    # 1,755 master rows = 1,741 matched + 13 created (12 without a domain, 1 'n/a') + 1 duplicate row
    # (werth-systems.com twice); 95 review-set firms of ALLEX are not in the master
    assert n["rows"] == 1755 and n["in_master"] == 1755 and n["not_in_master"] == 95
    assert n["matched"] + n["created"] == 1755 and n["duplicates"] == 1
    assert pipeline_db.import_master(xlsx, db)["mirror_changed"] == 0
    with pipeline_db.get_connection(db) as conn:
        recs = [
            dict(r)
            for r in conn.execute(
                "SELECT domain, review_set, in_master, master_segment, master_role, master_prio, master_stage_no, master_stage,"
                " master_approached, gesellschafter_name, enriched_at, target_owner FROM company_records"
                " WHERE COALESCE(review_set, '') != '' OR in_master = 1"
            )
        ]
    k = _fa_table([r for r in recs if r["review_set"]])[""]
    assert k["longlist"] + k["p1"] == 1850  # 1,755 master rows and 95 review firms outside the master

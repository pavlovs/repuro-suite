"""M42 taxonomy v2 (Segment x Role): config, prio matrix, ingest-taxo-v2, PATCH rules over HTTP, export.
Temp DBs only; never touches data/pipeline.db."""

from __future__ import annotations

import csv
import http.server
import json
import threading
import io
import urllib.error
import urllib.request
from pathlib import Path

import openpyxl
import pytest

from src.pipeline import db as pipeline_db
from src.pipeline import review as rv
from src.pipeline import taxonomy_v2 as t2
from src.pipeline.dashboard import _DashboardHandler, _WRITEBACK_FIELDS, _build_html

CSV_COLS = [
    "domain",
    "segment",
    "segment2",
    "role",
    "role2",
    "customer",
    "cell",
    "prio_v2",
    "flags_v2",
    "segment_quote",
    "role_quote",
    "staff_stated",
]


def _write_csv(path: Path, rows: list[dict]) -> Path:
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLS)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in CSV_COLS})
    return path


def _insert(db: Path, domain: str, **cols: object) -> None:
    base = {
        "id": domain[:12],
        "domain": domain,
        "full_name": domain,
        "profile_id": "mti_germany",
        "source": "WLW",
        "ingested_at": "2026-12-09T00:00:00",
        "review_set": "DISCOVERY-2",
    }
    base.update(cols)
    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            f"INSERT INTO company_records ({', '.join(base)}) VALUES ({', '.join('?' * len(base))})",
            list(base.values()),
        )


def _row(db: Path, domain: str) -> dict:
    with pipeline_db.get_connection(db) as conn:
        r = conn.execute(
            "SELECT * FROM company_records WHERE domain = ?", (domain,)
        ).fetchone()
    return dict(r) if r else {}


@pytest.fixture()
def db(tmp_path: Path) -> Path:
    p = tmp_path / "pipeline.db"
    pipeline_db.ensure_schema(p)
    _insert(p, "www.service.de", klass_taxo="SER", ma_count=35)
    _insert(p, "dealer.de", klass_taxo="DST")
    _insert(p, "v1only.de", klass_taxo="INF")
    _insert(p, "other.de", klass_taxo="OTH")
    _insert(p, "noset.de", review_set=None, klass_taxo="SER")
    _insert(p, "rejected.de", review_set="REJECTED-fit1-2", klass_taxo="DST")
    return p


@pytest.fixture()
def csv_file(tmp_path: Path) -> Path:
    return _write_csv(
        tmp_path / "taxo.csv",
        [
            {
                "domain": "https://service.de/",
                "segment": "DEV",
                "role": "SER",
                "role2": "DST",
                "customer": "Hospital; Practice; consumer",
                "prio_v2": "2 Add-on",
                "segment_quote": "Wartung von Geräten",
                "role_quote": "STK und MTK",
                "staff_stated": "rund 12",
            },
            {
                "domain": "dealer.de",
                "segment": "MIT",
                "role": "DST",
                "flags_v2": "consumables trade",
                "prio_v2": "2 Add-on",
                "staff_stated": "über 100 Mitarbeitende",
            },
            {"domain": "noset.de", "segment": "POC", "role": "ASM"},
            {"domain": "rejected.de", "segment": "DEV", "role": "DST"},
            {"domain": "nothing.de"},  # no axis: never used
        ],
    )


def test_config_matches_doc_section_1_and_2() -> None:
    assert t2.segments() == ["POC", "MIT", "FIT", "DEV", "OTH"]
    assert t2.roles() == ["DST", "SER", "ASM", "OEM", "CDM"]  # Roman 10.12: role order everywhere
    m = t2.config()["matrix"]
    assert [m["SER"][s] for s in t2.segments()] == [1, 1, 2, 1, 3]
    assert [m["OEM"][s] for s in t2.segments()] == [3, 2, 3, 4, 4]
    assert t2.v1_map("OTH") == ("OTH", None) and t2.v1_map("ITH") == ("MIT", "DST")


@pytest.mark.parametrize(
    "args, expected",
    [
        (("DEV", "SER", None, 25), ("1 Platform", "1 Platform")),
        (("DEV", "SER", None, 19), ("1 Platform", "2 Add-on")),  # under 20 staff
        (("DEV", "SER", None, None), ("1 Platform", "2 Add-on")),  # staff unknown
        (
            ("POC", "DST", "consumables trade", 50),
            ("1 Platform", "3 Review"),
        ),  # soft flag caps
        (("DEV", "OEM", None, 50), ("4 Out", "4 Out")),
        (("OTH", None, None, None), ("3 Review", "3 Review")),  # one axis missing
        ((None, None, None, None), (None, None)),
    ],
)
def test_compute_prio(args: tuple, expected: tuple) -> None:
    assert t2.compute_prio(*args) == expected


def test_oem_vs_asm_soft_only_without_segment_quote() -> None:
    assert (
        t2.compute_prio("POC", "ASM", "OEM vs ASM unconfirmed", 50, "Medizinwagen")[1]
        == "1 Platform"
    )
    assert (
        t2.compute_prio("POC", "ASM", "OEM vs ASM unconfirmed", 50, "")[1] == "3 Review"
    )
    assert (
        t2.compute_prio("DEV", "OEM", None, 5, "x", letter_sent=True)[1] == "3 Review"
    )  # 2025 letter: never 4


def test_ingest_fills_v2_and_is_idempotent(db: Path, csv_file: Path) -> None:
    dry = t2.ingest_taxo_v2(csv_file, dry_run=True, db_path=db)
    assert dry.changed == 5 and _row(db, "dealer.de")["klass_segment"] is None
    res = t2.ingest_taxo_v2(csv_file, db_path=db)
    assert (res.rows_in_scope, res.from_csv, res.from_v1, res.changed) == (5, 3, 2, 5)
    s = _row(db, "www.service.de")
    assert (s["klass_segment"], s["klass_role"], s["klass_role2"]) == (
        "DEV",
        "SER",
        "DST",
    )
    assert (
        s["customer"] == "Hospital, Practice, Consumer"
        and s["taxo2_set_by"] == "m40-v2"
    )
    assert (
        s["prio_v2"] == "1 Platform" and s["taxo_staff"] == 12
    )  # register 35 staff beats site 12
    assert (
        s["segment_quote"] == "Wartung von Geräten" and s["klass_taxo"] == "SER"
    )  # v1 kept
    d = _row(db, "dealer.de")
    assert (d["taxo_cell"], d["prio_v2"]) == ("1 Platform", "3 Review")
    assert _row(db, "noset.de")["klass_segment"] is None  # not in a review set
    again = t2.ingest_taxo_v2(csv_file, db_path=db)
    assert (again.changed, again.unchanged) == (0, 5)
    only = t2.ingest_taxo_v2(csv_file, review_set="REJECTED-fit1-2", db_path=db)
    assert only.rows_in_scope == 1


def test_v1_mapping_fallback(db: Path, csv_file: Path) -> None:
    t2.ingest_taxo_v2(csv_file, db_path=db)
    v = _row(db, "v1only.de")
    assert (v["klass_segment"], v["klass_role"], v["taxo2_set_by"]) == (
        "FIT",
        "DST",
        "v1-mapping",
    )
    assert v["prio_v2"] == "2 Add-on"
    o = _row(db, "other.de")
    assert (o["klass_segment"], o["klass_role"], o["prio_v2"]) == (
        "OTH",
        None,
        "3 Review",
    )


def test_roman_rows_never_overwritten(db: Path, csv_file: Path) -> None:
    t2.ingest_taxo_v2(csv_file, db_path=db)
    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            "UPDATE company_records SET klass_segment='FIT', klass_role='OEM', taxo2_set_by='roman'"
            " WHERE domain='dealer.de'"
        )
    res = t2.ingest_taxo_v2(csv_file, db_path=db)
    d = _row(db, "dealer.de")
    assert res.kept_roman == 1 and (d["klass_segment"], d["klass_role"]) == (
        "FIT",
        "OEM",
    )


# --- PATCH over HTTP: rules, protection, optional Role 2 ----------------------------------------------------


@pytest.fixture()
def server(db: Path, csv_file: Path):
    t2.ingest_taxo_v2(csv_file, db_path=db)

    class H(_DashboardHandler):
        _db_path = db

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _patch(base: str, domain: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{base}/api/company/{domain}",
        data=json.dumps(body).encode(),
        method="PATCH",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def test_patch_human_change_marks_roman_and_recomputes(server: str, db: Path) -> None:
    assert {
        "klass_segment",
        "klass_role",
        "klass_role2",
        "customer",
        "prio_v2",
    } <= _WRITEBACK_FIELDS
    st, body = _patch(server, "www.service.de", {"klass_role": "oem"})
    rec = body["record"]
    assert st == 200 and rec["klass_role"] == "OEM" and rec["taxo2_set_by"] == "roman"
    assert (rec["taxo_cell"], rec["prio_v2"]) == ("4 Out", "4 Out")  # DEV x OEM
    st, body = _patch(server, "www.service.de", {"prio_v2": "2 Add-on"})  # by hand
    assert (
        body["record"]["prio_v2"] == "2 Add-on" and body["record"]["prio_v2_hand"] == 1
    )
    _patch(
        server, "www.service.de", {"klass_role": "SER"}
    )  # hand prio survives an axis change
    assert _row(db, "www.service.de")["prio_v2"] == "2 Add-on"
    _patch(server, "www.service.de", {"prio_v2": ""})  # back to the matrix
    r = _row(db, "www.service.de")
    assert (r["prio_v2"], r["prio_v2_hand"]) == ("1 Platform", 0)
    st, body = _patch(server, "www.service.de", {"klass_segment": "XYZ"})
    assert st == 400


def test_patch_outcome_out_sets_prio_v2_and_back(server: str, db: Path) -> None:
    _patch(server, "dealer.de", {"review_decision": "out"})
    r = _row(db, "dealer.de")
    assert (r["prio_v2"], r["prio_taxo"], r["taxo2_set_by"]) == (
        "4 Out",
        "4 Out",
        "roman",
    )
    _patch(server, "dealer.de", {"review_decision": "long list"})
    assert (
        _row(db, "dealer.de")["prio_v2"] == "3 Review"
    )  # matrix value again (soft flag)


def test_role2_optional_null_round_trip(
    server: str, db: Path, csv_file: Path, tmp_path: Path
) -> None:
    st, body = _patch(server, "www.service.de", {"klass_role2": ""})
    assert st == 200 and body["record"]["klass_role2"] is None
    _patch(
        server, "www.service.de", {"klass_role2": "SER"}
    )  # same as Role: not a second line
    assert _row(db, "www.service.de")["klass_role2"] is None
    _patch(server, "www.service.de", {"review_decision": "long list"})
    assert t2.ingest_taxo_v2(csv_file, db_path=db).kept_roman >= 1
    assert (
        _row(db, "www.service.de")["klass_role2"] is None
    )  # re-ingest never refills Roman's empty Role 2
    out = tmp_path / "x.xlsx"
    rv.export_review("DISCOVERY-2", out, db_path=db)
    ws = openpyxl.load_workbook(out)["Taxonomy v2"]
    row = {ws.cell(2, j).value: ws.cell(3, j).value for j in range(2, 12)}
    assert (
        row["Domain"] == "www.service.de"
        and row["Role 2"] is None
        and row["Set by"] == "roman"
    )


def test_patch_customer_chips(server: str, db: Path) -> None:
    st, body = _patch(server, "dealer.de", {"customer": "practice, Hospital"})
    assert st == 200 and body["record"]["customer"] == "Hospital, Practice"
    st, _ = _patch(server, "dealer.de", {"customer": "Martians"})
    assert st == 400


def test_export_v2_column_order(db: Path, csv_file: Path, tmp_path: Path) -> None:
    t2.ingest_taxo_v2(csv_file, db_path=db)
    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            "UPDATE company_records SET review_decision='enrich', review_comment='call' WHERE domain='dealer.de'"
        )
    out = tmp_path / "e.xlsx"
    rv.export_review("DISCOVERY-2", out, db_path=db)
    wb = openpyxl.load_workbook(out)
    assert [c.value for c in wb.active[2][1:]] == list(
        rv.EXPORT_COLUMNS
    )  # M41 sheet unchanged
    ws = wb["Taxonomy v2"]
    header = [ws.cell(2, j).value for j in range(2, 12)]
    assert header == [
        "Domain",
        "Name",
        "Segment",
        "Role",
        "Role 2",
        "Customer",
        "Prio",
        "Review",
        "Review comment",
        "Set by",
    ]
    vals = [ws.cell(3, j).value for j in range(2, 12)]
    assert vals == [
        "dealer.de",
        "dealer.de",
        "MIT",
        "DST",
        None,
        None,
        "3 Review",
        "Enrich",
        "call",
        "m40-v2",
    ]


def test_batch_patch_refuses_v2_fields(server: str) -> None:
    req = urllib.request.Request(
        f"{server}/api/batch",
        method="PATCH",
        data=json.dumps(
            {"domains": ["dealer.de"], "updates": {"klass_role": "SER"}}
        ).encode(),
    )
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 400


def test_page_carries_v2_config() -> None:
    html = _build_html({"records": []}, serve_mode=False)
    assert "__TAXO2_JSON__" not in html and '"Point-of-care systems"' in html


# --- Roman's feedback 09.12: Unclear on both axes and as customer; Role 2 as its own row ----------------------


def test_unclear_axes_round_trip(server: str, db: Path, csv_file: Path, tmp_path: Path) -> None:
    st, body = _patch(server, "www.service.de", {"prio_v2": "1 Platform"})  # a hand prio first
    st, body = _patch(server, "www.service.de", {"klass_segment": "unclear"})
    rec = body["record"]
    assert st == 200 and rec["klass_segment"] is None and rec["klass_role"] == "SER"
    assert "unclear segment" in rec["taxo_flags"] and rec["prio_v2"] == "3 Review" and rec["prio_v2_hand"] == 0
    st, body = _patch(server, "www.service.de", {"klass_role": "UNCLEAR"})
    rec = body["record"]
    assert (rec["klass_segment"], rec["klass_role"], rec["klass_role2"]) == (None, None, None)
    assert "unclear role" in rec["taxo_flags"] and rec["prio_v2"] == "3 Review"
    # re-ingest never overwrites Roman's unclear
    assert t2.ingest_taxo_v2(csv_file, db_path=db).kept_roman >= 1
    r = _row(db, "www.service.de")
    assert r["klass_segment"] is None and "unclear segment" in r["taxo_flags"]
    # export: codes empty, flag next to the provenance
    _patch(server, "www.service.de", {"review_decision": "enrich"})
    out = tmp_path / "u.xlsx"
    rv.export_review("DISCOVERY-2", out, db_path=db)
    ws = openpyxl.load_workbook(out)["Taxonomy v2"]
    row = {ws.cell(2, j).value: ws.cell(3, j).value for j in range(2, 12)}
    assert row["Segment"] is None and row["Role"] is None
    assert row["Set by"] == "roman; unclear segment; unclear role" and row["Prio"] == "3 Review"
    # a real code clears the axis's flag again; the matrix is back
    st, body = _patch(server, "www.service.de", {"klass_segment": "DEV", "klass_role": "SER"})
    rec = body["record"]
    assert "unclear" not in (rec["taxo_flags"] or "") and rec["prio_v2"] == "1 Platform"


def test_unclear_customer_is_exclusive(server: str, db: Path) -> None:
    st, body = _patch(server, "dealer.de", {"customer": "unclear"})
    assert st == 200 and body["record"]["customer"] == "Unclear"
    st, body = _patch(server, "dealer.de", {"customer": "Unclear, Hospital"})
    assert st == 400 and _row(db, "dealer.de")["customer"] == "Unclear"
    st, body = _patch(server, "dealer.de", {"customer": "Hospital"})
    assert body["record"]["customer"] == "Hospital"
    assert t2.norm_customer("Hospital, unclear") == "Unclear"


def test_view_unclear_and_role2_row() -> None:
    tpl = (Path(__file__).resolve().parents[1] / "src" / "pipeline" / "templates" / "dashboard_v2.html").read_text(encoding="utf-8")
    assert 'data-v="UNCLEAR" title="Not clear from the site">Unclear</button>' in tpl  # Segment / Role Unclear
    assert "else if (c === 'Unclear') cs = ['Unclear'];" in tpl  # chip exclusive both ways
    assert "x !== 'Unclear'" in tpl
    assert "line('Role 2', codeRow(T2.roles, 'klass_role2', false))" in tpl and 'data-v="">None</button>' not in tpl  # a second click clears role 2 (16.12)
    assert "u[f] = (f === 'klass_role2' && r.klass_role2 === v) ? '' : v;" in tpl
    assert 'id="p2-role2"' not in tpl  # the small dropdown is gone


# --- vMaster: the shared Target funnel vMaster as review set -------------------------------------------------

VM_COLS = ["domain", "name", "source", "batch", "segment", "role", "role2", "customer", "prio", "funnel_stage", "basis", "notes"]


def _vm_csv(path: Path, rows: list[dict]) -> Path:
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=VM_COLS)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in VM_COLS})
    return path


def test_ingest_vmaster(db: Path, csv_file: Path, tmp_path: Path) -> None:
    t2.ingest_taxo_v2(csv_file, db_path=db)
    with pipeline_db.get_connection(db) as conn:
        conn.execute("UPDATE company_records SET review_decision='enrich', review_comment='call' WHERE domain='dealer.de'")
        conn.execute("UPDATE company_records SET klass_segment='FIT', taxo2_set_by='roman' WHERE domain='v1only.de'")
    vm = _vm_csv(tmp_path / "vm.csv", [
        {"domain": "dealer.de", "name": "Dealer", "segment": "POC", "role": "DST", "customer": "Hospital", "prio": "2 Add-on"},
        {"domain": "https://www.v1only.de/", "name": "V1", "segment": "DEV", "role": "SER", "prio": "1"},
        {"domain": "brand-new.de", "name": "Brand New GmbH", "segment": "Unclear", "role": "SER", "role2": "DST", "prio": ""},
        {"domain": "noset.de", "name": "No Set", "segment": "MIT", "role": "SER", "prio": "Platform"},
    ])
    dry = t2.ingest_vmaster(vm, db_path=db, dry_run=True)
    assert dry.created == 1 and _row(db, "brand-new.de") == {}
    res = t2.ingest_vmaster(vm, db_path=db)
    assert (res.matched, res.created, res.kept_roman) == (3, 1, 1)
    assert res.moved_from == {"DISCOVERY-2": 2, "(none)": 1}
    d = _row(db, "dealer.de")
    assert d["review_set"] == "vMaster" and d["review_decision"] == "enrich" and d["review_comment"] == "call"
    assert (d["klass_segment"], d["klass_role"], d["customer"], d["prio_v2"], d["taxo2_set_by"]) == ("POC", "DST", "Hospital", "2 Add-on", "vmaster")
    assert _row(db, "v1only.de")["klass_segment"] == "FIT"  # roman kept
    n = _row(db, "brand-new.de")
    assert n["full_name"] == "Brand New GmbH" and n["review_set"] == "vMaster"
    assert n["klass_segment"] is None and "unclear segment" in n["taxo_flags"] and n["prio_v2"] == "3 Review"
    assert n["klass_role2"] == "DST" and _row(db, "noset.de")["prio_v2"] == "1 Platform"
    again = t2.ingest_vmaster(vm, db_path=db)
    assert (again.v2_set, again.created, again.moved_from) == (0, 0, {})


def test_outcome_keeps_imported_prio(server: str, db: Path, tmp_path: Path) -> None:
    vm = _vm_csv(tmp_path / "vm.csv", [{"domain": "dealer.de", "name": "D", "segment": "MIT", "role": "DST", "prio": "2 Add-on"}])
    t2.ingest_vmaster(vm, db_path=db)  # matrix would say 3 Review (consumables flag)
    _patch(server, "dealer.de", {"review_decision": "long list"})
    assert _row(db, "dealer.de")["prio_v2"] == "2 Add-on"  # l never swaps the imported prio for the matrix
    _patch(server, "dealer.de", {"klass_role": "SER"})
    assert _row(db, "dealer.de")["prio_v2"] == "3 Review"  # an axis change applies the matrix


def test_view_opens_on_every_batch() -> None:
    """25.12: one default for every page, so the Funnel, the analysis and the Activity page open on the same firms."""
    tpl = (Path(__file__).resolve().parents[1] / "src" / "pipeline" / "templates" / "dashboard_v2.html").read_text(encoding="utf-8")
    assert "return picked.length ? picked : P2_ALL;" in tpl


def test_ingests_never_touch_roman_decisions(db: Path, csv_file: Path, tmp_path: Path) -> None:
    """Fly carries Roman's M41 decisions (09.12): both v2 ingests leave them alone."""
    keep = ("review_decision", "out_reason", "review_comment", "klass_taxo", "prio_taxo", "taxo_set_by")
    with pipeline_db.get_connection(db) as conn:
        conn.execute("UPDATE company_records SET review_decision='out', out_reason='Lab', review_comment='no',"
                     " prio_taxo='4 Out', taxo_set_by='manual' WHERE domain IN ('dealer.de', 'www.service.de')")
    before = {d: {k: _row(db, d)[k] for k in keep} for d in ("dealer.de", "www.service.de")}
    t2.ingest_taxo_v2(csv_file, db_path=db)
    vm = _vm_csv(tmp_path / "vm.csv", [{"domain": "dealer.de", "name": "D", "segment": "DEV", "role": "SER", "prio": "1"}])
    t2.ingest_vmaster(vm, db_path=db)
    assert {d: {k: _row(db, d)[k] for k in keep} for d in before} == before
    assert _row(db, "www.service.de")["prio_v2"] == "4 Out"  # outcome Out still rules the v2 prio


# Phase 2 master export (export-vmaster), 09.12.2026


def test_export_vmaster_columns_csv_xlsx_and_scope(db: Path, csv_file: Path, tmp_path: Path) -> None:
    t2.ingest_taxo_v2(csv_file, db_path=db)
    vm = _vm_csv(tmp_path / "vm.csv", [
        {"domain": "dealer.de", "name": "Dealer", "segment": "POC", "role": "DST", "role2": "SER",
         "customer": "Hospital", "prio": "2 Add-on"},
        {"domain": "www.service.de", "name": "Service", "segment": "DEV", "role": "SER", "prio": "1"},
        {"domain": "other.de", "name": "Other", "segment": "OTH", "role": "SER", "prio": ""},
    ])
    t2.ingest_vmaster(vm, db_path=db)
    with pipeline_db.get_connection(db) as conn:
        conn.execute("UPDATE company_records SET review_decision='enrich', review_comment=' call ',"
                     " taxo_set_by='manual', taxo_updated_at='2099-12-10T09:30:00' WHERE domain='dealer.de'")
        conn.execute("UPDATE company_records SET review_decision='out', out_reason='Lab',"
                     " taxo_set_by='manual', taxo_updated_at='2099-12-10T09:31:00' WHERE domain='www.service.de'")
    rows = rv.vmaster_rows("vMaster", db_path=db)
    assert [r["Domain"] for r in rows] == ["dealer.de", "www.service.de"]  # enrich first, unreviewed left out
    assert list(rows[0]) == list(rv.VMASTER_EXPORT_COLUMNS) == [
        "Domain", "Name", "Segment", "Role", "Role 2", "Customer", "Prio", "Funnel stage",
        "Review decision", "Out reason", "Comment", "Set by", "Set at", "Category",
        "Staff", "Revenue (M EUR)", "Owner", "Channel", "Next step",
    ]
    d = rows[0]
    assert (d["Segment"], d["Role"], d["Role 2"], d["Customer"], d["Prio"]) == ("POC", "DST", "SER", "Hospital", "2 Add-on")
    assert (d["Funnel stage"], d["Review decision"], d["Comment"], d["Set by"]) == ("Reviewed", "Enrich", "call", "vmaster")
    assert d["Set at"] == rv._local_hhmm("2099-12-10T09:30:00")  # review stamp (UTC) newer than the v2 stamp (ingest = now), shown local
    s = rows[1]
    # master convention (Roman 11.12): Out = stage Reviewed, Prio 4 Out, Out reason
    assert (s["Funnel stage"], s["Review decision"], s["Out reason"]) == ("Reviewed", "Out", "Wrong business (not medtech, pharma, lab)")  # prio_v2 as stored (rules run in PATCH); older reason -> its group
    assert len(rv.vmaster_rows("vMaster", db_path=db, reviewed_only=False)) == 3
    # csv by suffix
    out_csv = tmp_path / "vm_out.csv"
    assert rv.export_vmaster("vMaster", out_csv, db_path=db) == 2
    lines = out_csv.read_text(encoding="utf-8-sig").splitlines()
    assert lines[0] == ";".join(rv.VMASTER_EXPORT_COLUMNS) and lines[1].startswith("dealer.de;dealer.de;POC;DST;SER;Hospital;2 Add-on;Reviewed;Enrich;;call;vmaster;" + rv._local_hhmm("2099-12-10T09:30:00"))  # existing rows keep their name
    # xlsx by suffix: header at B2, same style as the M41 export
    out_x = tmp_path / "vm_out.xlsx"
    assert rv.export_vmaster("vMaster", out_x, db_path=db, reviewed_only=False) == 3
    ws = openpyxl.load_workbook(out_x).active
    assert [ws.cell(2, j).value for j in range(2, 2 + len(rv.VMASTER_EXPORT_COLUMNS))] == list(rv.VMASTER_EXPORT_COLUMNS)
    assert ws.cell(3, 2).value == "dealer.de" and ws.cell(3, 2).hyperlink.target == "https://dealer.de"
    assert ws.cell(5, 10).value is None  # unreviewed row: decision empty, not ""
    assert ws.cell(2, 2).font.name == rv.EXPORT_FONT and ws.freeze_panes == "D3"


def test_export_vmaster_endpoint(server: str, db: Path, tmp_path: Path) -> None:
    vm = _vm_csv(tmp_path / "vm.csv", [{"domain": "dealer.de", "name": "D", "segment": "MIT", "role": "DST", "prio": "2"}])
    t2.ingest_vmaster(vm, db_path=db)
    with pytest.raises(urllib.error.HTTPError) as ei:
        urllib.request.urlopen(f"{server}/api/export-vmaster?set=vMaster")  # nothing reviewed yet
    assert ei.value.code == 404
    with pytest.raises(urllib.error.HTTPError) as ei:
        urllib.request.urlopen(f"{server}/api/export-vmaster?set=../x")
    assert ei.value.code == 400
    with urllib.request.urlopen(f"{server}/api/export-vmaster?set=vMaster&all=1") as r:
        assert r.status == 200 and "vMaster_all.xlsx" in r.headers["Content-Disposition"]
        body = r.read()
    ws = openpyxl.load_workbook(io.BytesIO(body)).active
    assert ws.cell(3, 2).value == "dealer.de" and ws.cell(2, 9).value == "Funnel stage"
    _patch(server, "dealer.de", {"review_decision": "long list"})
    with urllib.request.urlopen(f"{server}/api/export-vmaster?set=vMaster") as r:
        ws = openpyxl.load_workbook(io.BytesIO(r.read())).active
    assert (ws.cell(3, 2).value, ws.cell(3, 10).value, ws.cell(3, 13).value) == ("dealer.de", "Long list", "roman")


def test_view_has_no_export_link() -> None:
    """Roman 11.12: no "Export to vMaster / all" on the funnel; the endpoint stays (test above)."""
    tpl = (Path(__file__).resolve().parents[1] / "src" / "pipeline" / "templates" / "dashboard_v2.html").read_text(encoding="utf-8")
    assert "api/export-vmaster" not in tpl and "Export to vMaster" not in tpl


# Roman 10.12: Category (MTI / Hygiene / Other) picked in review, else derived from the segment


def test_effective_category_derivation() -> None:
    assert t2.categories() == ["MTI", "Hygiene", "Other"]
    assert {s: t2.segment_category(s) for s in t2.segments()} == {
        "POC": "MTI", "MIT": "MTI", "FIT": "MTI", "DEV": "MTI", "OTH": "Other",
    }
    assert t2.effective_category({"klass_segment": "DEV"}) == "MTI"
    assert t2.effective_category({"klass_segment": "OTH"}) == "Other"
    assert t2.effective_category({"klass_segment": None}) is None
    assert t2.effective_category({"klass_segment": "DEV", "category": "Hygiene"}) == "Hygiene"  # stored wins
    assert t2.effective_category({"klass_segment": None, "category": "Other"}) == "Other"
    assert t2.effective_category({"klass_segment": "POC", "category": "bogus"}) == "MTI"  # invalid stored value ignored
    assert t2.client_config()["categories"] == ["MTI", "Hygiene", "Other"]


def test_patch_category_validation(server: str, db: Path) -> None:
    assert "category" in _WRITEBACK_FIELDS
    before = _row(db, "dealer.de")
    st, body = _patch(server, "dealer.de", {"category": "hygiene"})
    assert st == 200 and body["record"]["category"] == "Hygiene"
    row = _row(db, "dealer.de")
    assert row["category"] == "Hygiene" and row["taxo_set_by"] == "manual" and row["taxo_updated_at"]
    # Category never touches the v2 axes, prio or their provenance
    for f in ("klass_segment", "klass_role", "prio_v2", "taxo_cell", "taxo2_set_by"):
        assert row[f] == before[f], f
    assert _patch(server, "dealer.de", {"category": "Dental"})[0] == 400
    assert _patch(server, "dealer.de", {"category": 3})[0] == 400
    st, body = _patch(server, "dealer.de", {"category": ""})
    assert st == 200 and body["record"]["category"] is None  # back to the segment


def test_batch_patch_refuses_category(server: str) -> None:
    req = urllib.request.Request(
        f"{server}/api/batch",
        data=json.dumps({"domains": ["dealer.de"], "updates": {"category": "MTI"}}).encode(),
        method="PATCH",
        headers={"Content-Type": "application/json"},
    )
    with pytest.raises(urllib.error.HTTPError) as ei:
        urllib.request.urlopen(req)
    assert ei.value.code == 400


def test_export_vmaster_category_is_effective(db: Path, tmp_path: Path) -> None:
    vm = _vm_csv(tmp_path / "vm.csv", [
        {"domain": "dealer.de", "name": "Dealer", "segment": "POC", "role": "DST", "prio": "2"},
        {"domain": "other.de", "name": "Other", "segment": "OTH", "role": "SER", "prio": ""},
        {"domain": "www.service.de", "name": "Service", "segment": "DEV", "role": "SER", "prio": "1"},
    ])
    t2.ingest_vmaster(vm, db_path=db)
    with pipeline_db.get_connection(db) as conn:
        conn.execute("UPDATE company_records SET category='Hygiene' WHERE domain='www.service.de'")
    cats = {r["Domain"]: r["Category"] for r in rv.vmaster_rows("vMaster", db_path=db, reviewed_only=False)}
    assert cats == {"dealer.de": "MTI", "other.de": "Other", "www.service.de": "Hygiene"}


def test_category_migrates_old_schema(tmp_path: Path) -> None:
    import sqlite3

    p = tmp_path / "old.db"
    pipeline_db.ensure_schema(p)
    _insert(p, "old.de", full_name="Old GmbH")
    con = sqlite3.connect(p)  # the schema as deployed before 10.12: no category column
    con.execute("ALTER TABLE company_records DROP COLUMN category")
    con.commit()
    assert "category" not in {r[1] for r in con.execute("PRAGMA table_info(company_records)")}
    con.close()
    pipeline_db.ensure_schema(p)
    with pipeline_db.get_connection(p) as conn:
        cols = {r[1]: r[2] for r in conn.execute("PRAGMA table_info(company_records)")}
        row = conn.execute("SELECT category, full_name FROM company_records WHERE domain='old.de'").fetchone()
    assert cols["category"] == "TEXT"
    assert tuple(row) == (None, "Old GmbH")  # existing rows keep their data, the new field is NULL


def test_view_category_on_segment_line() -> None:
    tpl = (Path(__file__).resolve().parents[1] / "src" / "pipeline" / "templates" / "dashboard_v2.html").read_text(encoding="utf-8")
    for marker in (
        "line('Category', cat)",  # its own line, first (Roman 11.12)
        "p2SetFields(r, { category: r.category === b.dataset.cat ? '' : b.dataset.cat })",  # picking it again clears it
        "'prio_v2', 'category', ",  # undo covers it
    ):
        assert marker in tpl, marker
    assert 'data-f="fit_manual"' not in tpl and "p2ChipGroup(" not in tpl  # the rejected 09.12 build stays gone


def test_export_review_category_precedence(db: Path) -> None:
    with pipeline_db.get_connection(db) as conn:
        conn.execute("UPDATE company_records SET review_decision='enrich' WHERE review_set='DISCOVERY-2'")
        conn.execute("UPDATE company_records SET category='Hygiene', klass_segment='DEV' WHERE domain='www.service.de'")
        conn.execute("UPDATE company_records SET klass_segment='OTH' WHERE domain='dealer.de'")  # v1 DST would say MTI
    cats = {r["Domain"]: r["Category"] for r in rv.review_rows("DISCOVERY-2", db_path=db)}
    assert cats["www.service.de"] == "Hygiene"  # stored pick wins over segment and v1 code
    assert cats["dealer.de"] == "Other"  # v2 segment beats the v1 code
    assert cats["other.de"] == "Other" and cats["v1only.de"] == "MTI"  # no segment: v1 rule as before


# --- Suite login as actor (10.12.2026: Chris on ALLEX) ------------------------------------------------------


def _patch_as(base: str, domain: str, body: dict, user: str, client_actor: str = "roman") -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{base}/api/company/{domain}?actor={client_actor}",
        data=json.dumps(body).encode(),
        method="PATCH",
        headers={"Content-Type": "application/json", "X-Remote-User": user},
    )
    with urllib.request.urlopen(req) as r:
        return r.status, json.loads(r.read())


def test_suite_login_is_actor_and_set_by(server: str, db: Path) -> None:
    """Caddy's X-Remote-User beats the browser's stored actor ('roman' default) for the log and set-by."""
    st, body = _patch_as(server, "www.service.de", {"klass_role": "oem"}, user="chris")
    assert st == 200 and body["record"]["taxo2_set_by"] == "chris"
    with pipeline_db.get_connection(db) as conn:
        actors = {r[0] for r in conn.execute("SELECT actor FROM activity_log WHERE domain='www.service.de'")}
    assert actors == {"chris"}
    with urllib.request.urlopen(urllib.request.Request(f"{server}/api/me", headers={"X-Remote-User": "chris"})) as r:
        assert json.loads(r.read()) == {"user": "chris", "scope": "phase2"}
    with urllib.request.urlopen(f"{server}/api/me") as r:
        assert json.loads(r.read()) == {"user": None, "scope": "full"}


def test_without_login_or_actor_falls_back_to_roman(server: str, db: Path) -> None:
    _patch(server, "dealer.de", {"review_decision": "out"})  # local run: no Caddy, no actor param
    assert _row(db, "dealer.de")["taxo2_set_by"] == "roman"  # fallback stays Roman


def test_without_login_client_actor_kept(server: str, db: Path) -> None:
    req = urllib.request.Request(
        f"{server}/api/company/dealer.de?actor=flo",
        data=json.dumps({"klass_role": "oem"}).encode(),
        method="PATCH",
        headers={"Content-Type": "application/json"},
    )
    urllib.request.urlopen(req).read()
    assert _row(db, "dealer.de")["taxo2_set_by"] == "flo"
    with pipeline_db.get_connection(db) as conn:
        assert {r[0] for r in conn.execute("SELECT actor FROM activity_log WHERE domain='dealer.de'")} == {"flo"}


def test_batch_send_actor_from_login(server: str, db: Path) -> None:
    def post(body: dict, user: str | None = None) -> None:
        hdr = {"Content-Type": "application/json", **({"X-Remote-User": user} if user else {})}
        req = urllib.request.Request(f"{server}/api/batch-send", data=json.dumps(body).encode(), method="POST", headers=hdr)
        urllib.request.urlopen(req).read()

    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            "UPDATE company_records SET briefaktion='B1', approved_for_sendout=1 WHERE domain IN ('dealer.de','other.de')"
        )
        conn.execute("UPDATE company_records SET briefaktion='B2', approved_for_sendout=1 WHERE domain='v1only.de'")
    post({"batch": "B1", "actor": "roman"}, user="team")  # a full-scope login (Chris is Phase 2 only)
    post({"batch": "B2", "actor": "flo"})
    with pipeline_db.get_connection(db) as conn:
        rows = dict(conn.execute("SELECT domain, actor FROM activity_log WHERE field='outreach_sent_at'").fetchall())
    assert rows == {"dealer.de": "team", "other.de": "team", "v1only.de": "flo"}


def test_vmaster_ingest_keeps_any_persons_rows(db: Path, csv_file: Path, tmp_path: Path) -> None:
    t2.ingest_taxo_v2(csv_file, db_path=db)
    with pipeline_db.get_connection(db) as conn:
        conn.execute("UPDATE company_records SET klass_segment='FIT', taxo2_set_by='chris' WHERE domain='v1only.de'")
        conn.execute("UPDATE company_records SET klass_segment='FIT', taxo2_set_by='roman' WHERE domain='dealer.de'")
    vm = _vm_csv(
        tmp_path / "vm.csv",
        [
            {"domain": "v1only.de", "name": "V1", "segment": "DEV", "role": "SER", "prio": "1"},
            {"domain": "dealer.de", "name": "D", "segment": "DEV", "role": "SER", "prio": "1"},
            {"domain": "other.de", "name": "O", "segment": "DEV", "role": "SER", "prio": "1"},
        ],
    )
    res = t2.ingest_vmaster(vm, db_path=db)
    assert res.kept_roman == 2
    assert (_row(db, "v1only.de")["klass_segment"], _row(db, "v1only.de")["taxo2_set_by"]) == ("FIT", "chris")
    assert _row(db, "dealer.de")["klass_segment"] == "FIT"
    assert _row(db, "other.de")["taxo2_set_by"] == "vmaster"


def test_person_rows_never_overwritten_by_ingests(db: Path, csv_file: Path) -> None:
    t2.ingest_taxo_v2(csv_file, db_path=db)
    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            "UPDATE company_records SET klass_segment='FIT', klass_role='OEM', taxo2_set_by='chris'"
            " WHERE domain='dealer.de'"
        )
    res = t2.ingest_taxo_v2(csv_file, db_path=db)
    d = _row(db, "dealer.de")
    assert res.kept_roman == 1 and (d["klass_segment"], d["klass_role"], d["taxo2_set_by"]) == ("FIT", "OEM", "chris")


def test_set_by_helpers() -> None:
    assert t2.human_set_by("chris") == "chris"
    for bad in (None, "", "unknown", "vmaster", "m40-v2", "Robert'); DROP", "x" * 40):
        assert t2.human_set_by(bad) == "roman", bad
    assert t2.is_human_set("chris") and t2.is_human_set("roman") and t2.is_human_set("flo")
    for sys_val in (None, "", "m40-v2", "v1-mapping", "vmaster"):
        assert not t2.is_human_set(sys_val), sys_val


def test_undo_restores_another_persons_set_by(server: str, db: Path) -> None:
    _patch_as(server, "www.service.de", {"klass_role": "oem"}, user="roman")
    st, body = _patch_as(
        server, "www.service.de", {"klass_role": "asm", "restore_taxo2_set_by": "roman"}, user="chris"
    )
    assert st == 200 and body["record"]["taxo2_set_by"] == "roman"
    st, body = _patch_as(
        server, "www.service.de", {"klass_role": "oem", "restore_taxo2_set_by": "x');--"}, user="chris"
    )
    assert body["record"]["taxo2_set_by"] == "chris"  # invalid restore ignored, the editor stamps
    for bad in ("unknown", "Roman", 5):
        st, body = _patch_as(server, "www.service.de", {"klass_role": "asm", "restore_taxo2_set_by": bad}, user="chris")
        assert body["record"]["taxo2_set_by"] == "chris", bad
    st, body = _patch_as(server, "www.service.de", {"klass_role": "oem", "restore_taxo2_set_by": "vmaster"}, user="chris")
    assert body["record"]["taxo2_set_by"] == "vmaster"

"""M41 taxonomy review (DISCOVERY): schema, ingest-discovery, PATCH validation, funnel stage / matrix,
research lookup, long-list export. Temp DBs only; never touches data/pipeline.db or research.db."""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

import openpyxl
import pytest

from src.pipeline import db as pipeline_db
from src.pipeline import review as rv
from src.pipeline.dashboard import (
    _WRITEBACK_FIELDS,
    _build_html,
    _check_taxo_value,
    _ci_tokens_style,
)

CSV_COLS = [
    "domain",
    "name",
    "city",
    "source",
    "klass_taxo",
    "prio_taxo",
    "m40_primary",
    "evidence",
    "in_pipeline_db",
]


def _write_csv(path: Path, rows: list[dict]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as fh:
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
        "profile_id": "medtech_germany",
        "source": "WLW",
        "ingested_at": "2026-12-08T00:00:00",
    }
    base.update(cols)
    keys = ", ".join(base)
    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            f"INSERT INTO company_records ({keys}) VALUES ({', '.join('?' * len(base))})",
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
    _insert(
        p, "www.sent-firm.de", briefaktion="BA9"
    )  # stored with www: matched after normalization
    _insert(p, "untagged.de")
    return p


@pytest.fixture()
def csv_file(tmp_path: Path) -> Path:
    return _write_csv(
        tmp_path / "set.csv",
        [
            {
                "domain": "sent-firm.de",
                "name": "Sent Firm",
                "klass_taxo": "SER",
                "prio_taxo": "2 Add-on",
            },
            {
                "domain": "Untagged.de",
                "name": "Untagged",
                "klass_taxo": "dst",
                "prio_taxo": "3 Review",
            },
            {
                "domain": "https://www.new-firm.de/",
                "name": "New Firm GmbH",
                "city": "Berlin",
                "klass_taxo": "INF",
                "prio_taxo": "3 Review",
            },
            {
                "domain": "bad.de",
                "name": "Bad",
                "klass_taxo": "XYZ",
                "prio_taxo": "3 Review",
            },
        ],
    )


def test_schema_has_m41_columns(db: Path) -> None:
    with sqlite3.connect(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(company_records)")}
    for c in (
        "klass_taxo",
        "prio_taxo",
        "review_decision",
        "review_comment",
        "out_reason",
        "taxo_set_by",
        "taxo_updated_at",
        "review_set",
    ):
        assert c in cols


def test_ingest_dry_run_writes_nothing(db: Path, csv_file: Path) -> None:
    res = rv.ingest_review_set(csv_file, dry_run=True, db_path=db)
    assert (res.existing_matched, res.new_created, len(res.skipped_bad)) == (2, 1, 1)
    assert _row(db, "new-firm.de") == {}
    assert _row(db, "untagged.de")["review_set"] is None


def test_ingest_tags_and_creates(db: Path, csv_file: Path) -> None:
    res = rv.ingest_review_set(csv_file, db_path=db)
    assert (
        res.existing_matched,
        res.new_created,
        res.briefaktion_set,
        res.briefaktion_kept,
    ) == (2, 1, 1, 1)
    sent = _row(db, "www.sent-firm.de")
    assert sent["briefaktion"] == "BA9"  # never overwrite a BA tag
    assert (
        sent["review_set"],
        sent["klass_taxo"],
        sent["prio_taxo"],
        sent["taxo_set_by"],
    ) == ("DISCOVERY", "SER", "2 Add-on", "auto")
    assert _row(db, "untagged.de")["briefaktion"] == "DISCOVERY"
    assert _row(db, "untagged.de")["klass_taxo"] == "DST"
    new = _row(db, "new-firm.de")
    assert (
        new["source"],
        new["briefaktion"],
        new["review_set"],
        new["full_name"],
        new["city"],
    ) == ("DISCOVERY", "DISCOVERY", "DISCOVERY", "New Firm GmbH", "Berlin")
    assert new["pipeline_stage"] == pipeline_db.STAGE_INGESTED
    assert _row(db, "bad.de") == {}


def test_rerun_keeps_manual_and_is_idempotent(db: Path, csv_file: Path) -> None:
    rv.ingest_review_set(csv_file, db_path=db)
    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            "UPDATE company_records SET klass_taxo='POC', taxo_set_by='manual' WHERE domain='untagged.de'"
        )
    res = rv.ingest_review_set(csv_file, db_path=db)
    assert (res.new_created, res.taxo_kept_manual) == (0, 1)
    assert _row(db, "untagged.de")["klass_taxo"] == "POC"
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM company_records").fetchone()[0] == 3


def test_patch_validation_normalizes_and_marks_manual() -> None:
    for f in (
        "klass_taxo",
        "prio_taxo",
        "review_decision",
        "review_comment",
        "out_reason",
    ):
        assert f in _WRITEBACK_FIELDS
    assert "taxo_set_by" not in _WRITEBACK_FIELDS  # server-owned
    u = {
        "klass_taxo": "ser",
        "prio_taxo": "2 add-on",
        "review_decision": "Long List",
        "out_reason": "not medtech",
    }
    assert _check_taxo_value(u) is None
    assert (u["klass_taxo"], u["prio_taxo"], u["review_decision"], u["out_reason"]) == (
        "SER",
        "2 Add-on",
        "long list",
        "Not medtech",
    )
    assert u["taxo_set_by"] == "manual" and u["taxo_updated_at"]
    assert _check_taxo_value({"klass_taxo": "XYZ"})
    assert _check_taxo_value({"review_decision": "keep"})  # old vocabulary is rejected
    assert _check_taxo_value({"out_reason": "Because"})
    cleared = {"review_decision": "", "out_reason": None}
    assert _check_taxo_value(cleared) is None and cleared["review_decision"] is None
    untouched = {"klass": "A"}
    assert _check_taxo_value(untouched) is None and "taxo_set_by" not in untouched


@pytest.mark.parametrize(
    "rec,expected",
    [
        ({"prio_taxo": "3 Review"}, (1, "Long list")),
        (
            {"prio_taxo": "2 Add-on", "gesellschafter_name": "A", "ma_count": 5},
            (2, "Actionable"),
        ),
        (
            {"prio_taxo": "2 Add-on", "gesellschafter_name": "A", "ma_count": 4},
            (1, "Long list"),
        ),
        (
            {"prio_taxo": "3 Review", "gesellschafter_name": "A", "ma_count": 50},
            (1, "Long list"),
        ),
        ({"prio_taxo": "4 Out"}, (None, "")),
        (
            {"prio_taxo": "4 Out", "briefaktion": "BA9"},
            (3, "Letter Sent"),
        ),  # approached: never out of the funnel
        (
            {
                "prio_taxo": "3 Review",
                "briefaktion": "BA2",
                "followup2_at": "2025-01-01",
            },
            (5, "Follow-Up 2 Sent"),
        ),
        (
            {
                "prio_taxo": "3 Review",
                "briefaktion": "BA2",
                "outreach_status": "meeting",
            },
            (8, "Initial meeting done"),
        ),
        ({"prio_taxo": "3 Review", "outreach_status": "declined"}, (None, "Lost")),
        ({"prio_taxo": "3 Review", "outreach_status": "hold"}, (None, "Hold")),
        ({"prio_taxo": "3 Review", "briefaktion": "DISCOVERY"}, (1, "Long list")),
    ],
)
def test_funnel_stage(rec: dict, expected: tuple) -> None:
    assert rv.funnel_stage(rec) == expected


def test_funnel_matrix_cumulative() -> None:
    recs = [
        {"klass_taxo": "SER", "prio_taxo": "3 Review"},
        {"klass_taxo": "SER", "prio_taxo": "2 Add-on", "briefaktion": "BA1"},
        {"klass_taxo": "OTH", "prio_taxo": "4 Out"},
        {"klass_taxo": "DST", "prio_taxo": "3 Review", "outreach_status": "declined"},
    ]
    m = rv.funnel_matrix(recs)
    assert m["Long list"]["SER"] == 2 and m["Long list"]["Total"] == 2
    assert m["Actionable"]["SER"] == 1 and m["Letter Sent"]["SER"] == 1
    assert m["Out (Prio)"]["OTH"] == 1 and m["Lost"]["DST"] == 1
    assert m["Follow-Up Sent"]["Total"] == 0


def test_export_layout_and_routing(db: Path, csv_file: Path, tmp_path: Path) -> None:
    rv.ingest_review_set(csv_file, db_path=db)
    with pipeline_db.get_connection(db) as conn:
        conn.execute(
            "UPDATE company_records SET review_decision='out', out_reason='Not medtech' WHERE domain='www.sent-firm.de'"
        )
        conn.execute(
            "UPDATE company_records SET review_decision='out', out_reason='Lab', prio_taxo='4 Out', klass_taxo='OTH' WHERE domain='new-firm.de'"
        )
        conn.execute(
            "UPDATE company_records SET review_decision='enrich', review_comment='check owner' WHERE domain='untagged.de'"
        )
    out = tmp_path / "out.xlsx"
    assert rv.export_review("DISCOVERY", out, db_path=db) == 3
    ws = openpyxl.load_workbook(out).active
    header = [c.value for c in ws[2]][1:]
    assert header == list(rv.EXPORT_COLUMNS)
    assert ws["A2"].value is None and ws["B1"].value is None
    assert ws["B2"].font.name == "Aptos Narrow" and ws["B2"].fill.fgColor.rgb.endswith(
        "0891B2"
    )
    rows = {
        r[3]: dict(zip(rv.EXPORT_COLUMNS, r[1:]))
        for r in ws.iter_rows(min_row=3, values_only=True)
    }
    sent = rows["www.sent-firm.de"]
    assert (
        sent["Out reason"] is None
        and "Out: Not medtech" in sent["Notes"]
        and sent["Funnel stage"] == "Letter Sent"
    )
    new = rows["new-firm.de"]
    assert (
        new["Out reason"],
        new["Prio"],
        new["Category"],
        new["Funnel stage"],
        new["Stage no."],
    ) == ("Lab", "4 Out", "Other", None, None)
    assert new["Source"] == rv.SOURCE_LABEL_WEB
    enr = rows["untagged.de"]
    assert (
        enr["Notes"].startswith("check owner | Next: enrich") and enr["Stage no."] == 1
    )
    assert ws.cell(row=3, column=4).hyperlink is not None


def test_research_lookup_read_only(tmp_path: Path) -> None:
    from src.research import db as rdb

    p = tmp_path / "research.db"
    with rdb.research_conn(p) as conn:
        conn.execute(
            "INSERT INTO activities (domain, prompt_version, activity, level, evidence_quote, evidence_url, quote_verified) VALUES ('a.de','m40-v4','safety_checks','main','Wir prüfen','https://a.de',1)"
        )
        conn.execute(
            "INSERT INTO activities (domain, prompt_version, activity, level, evidence_quote, evidence_url, quote_verified) VALUES ('a.de','m40-v4','lab_equipment_or_services','minor','x','',1)"
        )
        conn.execute(
            "INSERT INTO avenues (domain, mapping_version, prompt_version, avenue, level, primary_flag, main_flag) VALUES ('a.de','m40-map-v2','m40-v4','DEV_SERVICE','main',1,1)"
        )
        conn.execute(
            "INSERT INTO profiles (domain, prompt_version, raw_json) VALUES ('a.de','m40-v4','{\"summary_en\": \"Does checks.\"}')"
        )
    out = rv.load_review_research(
        ["www.a.de", "b.de"], research_db=p, prompt_version="m40-v4"
    )
    assert set(out) == {"www.a.de"}
    a = out["www.a.de"]
    assert a["primary"] == "DEV_SERVICE" and a["summary"] == "Does checks."
    assert [x["level"] for x in a["activities"]] == ["main", "minor"] and a[
        "activities"
    ][0]["quote"] == "Wir prüfen"
    assert rv.load_review_research(["a.de"], research_db=tmp_path / "missing.db") == {}


def test_page_placeholders_filled() -> None:
    html = _build_html({"records": []}, serve_mode=False)
    assert "__OUT_REASONS_JSON__" not in html and "__CI_TOKENS__" not in html
    assert '"Consumables / hygiene"' in html
    assert "id: 'taxo'" in html and "#taxonomy" in html
    css = _ci_tokens_style()
    assert css == "" or (
        "--ci-brand" in css and ".btn" not in css
    )  # tokens only, never components


def test_research_lookup_thesis_fit_newest_version(tmp_path: Path) -> None:
    from src.research import db as rdb

    p = tmp_path / "research.db"
    with rdb.research_conn(p) as conn:
        conn.execute(
            "CREATE TABLE thesis_fit (domain text, prompt_version text, model text, scored_at text, fit integer, code text,"
            " staff_estimate integer, staff_basis text, group_signal text, itris_like integer, reason text, red_flags text,"
            " evidence text, error text, raw text, seconds real, primary key (domain, prompt_version))"
        )
        rows = [
            ("a.de", "fit-v2", 2, "old", None),
            ("a.de", "fit-v10", 4, "newest", None),
            ("a.de", "fit-v3", 3, "mid", None),
            ("a.de", "fit-v11", 1, "failed", "timeout"),  # errors never win
        ]
        for d, v, f, reason, err in rows:
            conn.execute(
                "INSERT INTO thesis_fit (domain, prompt_version, fit, reason, red_flags, group_signal, staff_estimate,"
                " staff_basis, itris_like, error) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    d,
                    v,
                    f,
                    reason,
                    '["owner 70+"]',
                    "independent",
                    25,
                    "team page",
                    1,
                    err,
                ),
            )
    out = rv.load_review_research(["a.de"], research_db=p)
    fit = out["a.de"]["fit"]
    assert (
        fit["fit"],
        fit["version"],
        fit["reason"],
        fit["red_flags"],
        fit["itris_like"],
    ) == (4, "fit-v10", "newest", ["owner 70+"], True)


def test_ingest_never_steals_from_other_set_unless_move(
    db: Path, csv_file: Path, tmp_path: Path
) -> None:
    rv.ingest_review_set(csv_file, db_path=db)  # 3 firms into DISCOVERY
    second = _write_csv(
        tmp_path / "set2.csv",
        [
            {
                "domain": "new-firm.de",
                "name": "New Firm GmbH",
                "klass_taxo": "SER",
                "prio_taxo": "2 Add-on",
            }
        ],
    )
    res = rv.ingest_review_set(second, review_set="DISCOVERY-2", db_path=db)
    assert (
        res.in_other_set == ["new-firm.de"]
        and _row(db, "new-firm.de")["review_set"] == "DISCOVERY"
    )
    res = rv.ingest_review_set(second, review_set="DISCOVERY-2", db_path=db, move=True)
    row = _row(db, "new-firm.de")
    assert res.moved == 1 and (
        row["review_set"],
        row["briefaktion"],
        row["klass_taxo"],
    ) == ("DISCOVERY-2", "DISCOVERY-2", "SER")
    res = rv.ingest_review_set(
        csv_file, db_path=db
    )  # re-running the older CSV keeps the move
    assert (
        "new-firm.de" in res.in_other_set
        and _row(db, "new-firm.de")["review_set"] == "DISCOVERY-2"
    )


# Regression guard for the Taxonomy view: every feature Roman accepted or asked for on 08.12.2026 stays in
# the template. A rework that drops one fails here before it reaches him (see PLAN-M41 regression list).
ACCEPTED_TAXONOMY_FEATURES = {
    "website open by default (his main source)": "function p2SiteOn() { return p2.site !== false; }",
    "website full height, card narrow on the right": ".p2-stage.with-site .p2-record { width: 420px; flex-shrink: 0; border-left",
    "card rendered after the website (right side)": '\'<div id="record-preview" class="record-right"></div>\' : \'\') + \'<div class="p2-record" id="record"></div>',
    "sites that block framing shown as static copy": "ifr.src = 'api/site-proxy?domain='",
    "left nav pane closed on the Taxonomy view": "if (sub.review !== 'taxo') appEl.classList.add('panel-open');",
    # M42 (Roman 09.12): the v1 code keys 1-8 became Segment 1-5 and Role 6-0
    "segment and role keys 1-5 / 6-0": "else if (dm && T2_KEY_SEG[dm[1]])",
    # Roman 10.12: prio is not set in review (thesis fit now, prio after Enrich); red flags readable on demand
    "red flag count on the card opens the flags": 'id="p2-flaglink"',
    "outcome keys l / e / o": "else if (k === 'o') { e.preventDefault(); p2Decide('out'); }",
    "j / arrows navigation": "if (k === 'j' || k === 'ArrowDown' || k === 'ArrowRight')",
    "out reason with own type-ahead and Enter": "p2.typeBuf",
    "counter reviewed n of N, once": "Reviewed <strong>' + done + '</strong> of <strong>' + all.length",
    "Phase I class incl. MTI class on the card": "'MTI ' + r.klass_mti",
    "owner and staff on the card": "owner ? 'Owner ' + owner : ''",
    "fit line on the card": "p2FitHtml(fit)",
    # Roman 10.12: filters are multi-select dropdowns (one button each, checkboxes inside)
    "filters segment / role / thesis fit / flag / outcome / source / research fit, multi-select": "ms('fit', 'All research fits'",
    "staff up top from any source": "function p2StaffText(r, f)",
    "research behind r, off by default": "if (p2.research) {",
    "funnel table behind f, off by default": "if (!p2.funnelOpen) {",
    "Taxonomy in the side nav, no switch in the queue": "{ id: 'taxo',     label: 'Taxonomy'",
    "funnel table styled": ".p2-ftable th, .p2-ftable td {",
    "outcome buttons and reason picker move to the next firm": "var next = (cur >= 0 && cur < rows.length - 1) ? rows[cur + 1] : null;",
    "keys work after clicking into the website": "card.focus({ preventScroll: true })",
    "undo (u / Ctrl+Z / button)": "function p2Undo()",
    "live sites sandboxed without top navigation, full permission set": "'allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox allow-modals",
    "site loads only into its own firm's frame": "if (!ifr.isConnected || panel.getAttribute('data-domain') !== dom) return;",
    "deep link #taxonomy": "location.hash || '').toLowerCase() === '#taxonomy'",
}


@pytest.mark.parametrize("feature", sorted(ACCEPTED_TAXONOMY_FEATURES))
def test_taxonomy_view_keeps_accepted_feature(feature: str) -> None:
    tpl = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "pipeline"
        / "templates"
        / "dashboard_v2.html"
    ).read_text(encoding="utf-8")
    assert ACCEPTED_TAXONOMY_FEATURES[feature] in tpl, f"regression: {feature}"
    assert (
        "p2SwitchHtml" not in tpl
    )  # the Phase I / Phase 2 switch Roman rejected stays gone
    assert "<span>Prio</span>" not in tpl  # the Prio picker Roman removed (10.12) stays gone


def test_site_frame_detects_blocking_and_sanitizes() -> None:
    import httpx

    from src.pipeline import site_frame as sf

    assert sf._blocks_framing(httpx.Headers({"X-Frame-Options": "SAMEORIGIN"}))
    assert sf._blocks_framing(
        httpx.Headers(
            {"Content-Security-Policy": "default-src 'self'; frame-ancestors 'self'"}
        )
    )
    assert (
        sf._blocks_framing(
            httpx.Headers({"Content-Security-Policy": "frame-ancestors *"})
        )
        is None
    )
    assert sf._blocks_framing(httpx.Headers({})) is None
    page = sf.SiteFetch(
        "proxy",
        "https://x.de/start",
        "x-frame-options deny",
        html=(
            '<html><head><meta http-equiv="Content-Security-Policy" content="x"><base href="/old/">'
            "<script>top.location='evil'</script></head><body onload=\"go()\">"
            '<img src="ph.gif" data-src="real.jpg"><a href="/k" onclick=\'x()\'>K</a></body></html>'
        ),
    )
    out = sf.proxy_html(page)
    assert "<script" not in out and "onload" not in out and "onclick" not in out
    assert "Content-Security-Policy" not in out and "/old/" not in out
    assert '<base href="https://x.de/start">' in out
    routed = sf.proxy_html(
        sf.SiteFetch("proxy", "https://x.de/start", "", html='<a href="/leistungen">L</a><a href="https://other.com/">O</a>'),
        "x.de",
        "http://localhost:8080/api/site-proxy",
    )
    assert '<a target="_self" href="http://localhost:8080/api/site-proxy?domain=x.de&amp;url=https%3A%2F%2Fx.de%2Fleistungen"' in routed
    assert '<a target="_blank" rel="noopener" href="https://other.com/"' in routed
    assert sf.fetch_page("x.de", "https://other.com/").mode == "error"  # never a page of another site
    assert out.index('src="real.jpg"') < out.index('src="ph.gif"')


def test_site_frame_only_known_domains(db: Path) -> None:
    from src.pipeline import site_frame as sf

    assert (
        sf.known_domain(db, "https://www.sent-firm.de/x") == "sent-firm.de"
    )  # stored as www.
    assert sf.known_domain(db, "untagged.de") == "untagged.de"
    assert sf.known_domain(db, "169.254.169.254") is None
    assert sf.known_domain(db, "evil.example") is None
    assert sf._is_public_host("localhost") is False


@pytest.mark.parametrize(
    "updates,current,expected,err",
    [
        ({"review_decision": "out"}, {"prio_taxo": "2 Add-on"}, {"review_decision": "out", "prio_taxo": "4 Out"}, None),
        ({"review_decision": "out"}, {"prio_taxo": "2 Add-on", "briefaktion": "BA9"}, {"review_decision": "out"}, None),
        # stale page thought the firm was never contacted: the letter wins, Prio stays
        ({"review_decision": "out", "prio_taxo": "4 Out"}, {"prio_taxo": "2 Add-on", "briefaktion": "BA3"}, {"review_decision": "out"}, None),
        ({"review_decision": "enrich"}, {"prio_taxo": "4 Out"}, {"review_decision": "enrich", "out_reason": None, "prio_taxo": "3 Review"}, None),
        ({"review_decision": "long list"}, {"prio_taxo": "2 Add-on"}, {"review_decision": "long list", "out_reason": None}, None),
        ({"prio_taxo": "4 Out"}, {"briefaktion": "DISCOVERY"}, {"prio_taxo": "4 Out", "review_decision": "out"}, None),
        ({"prio_taxo": "4 Out"}, {"outreach_sent_at": "2025-03-01"}, None, "never Prio 4"),
        ({"prio_taxo": "2 Add-on"}, {"review_decision": "out"}, {"prio_taxo": "2 Add-on", "review_decision": "long list", "out_reason": None}, None),
        ({"out_reason": "Lab"}, {"prio_taxo": "3 Review"}, {"out_reason": "Lab", "review_decision": "out", "prio_taxo": "4 Out"}, None),
    ],
)
def test_outcome_rules(updates: dict, current: dict, expected: dict, err: str) -> None:
    from src.pipeline.dashboard import _apply_outcome_rules

    u = dict(updates)
    out = _apply_outcome_rules(u, current)
    if err:
        assert out and err in out
    else:
        assert out is None and u == expected


def test_ingest_duplicate_new_domain_in_csv(db: Path, tmp_path: Path) -> None:
    f = _write_csv(
        tmp_path / "dup.csv",
        [
            {"domain": "dup-firm.de", "name": "Dup", "klass_taxo": "SER", "prio_taxo": "3 Review"},
            {"domain": "https://www.dup-firm.de/", "name": "Dup again", "klass_taxo": "POC", "prio_taxo": "2 Add-on"},
        ],
    )
    dry = rv.ingest_review_set(f, dry_run=True, db_path=db)
    assert (dry.new_created, dry.existing_matched) == (1, 1)
    res = rv.ingest_review_set(f, db_path=db)  # used to fail on the UNIQUE domain constraint
    assert res.new_created == 1 and _row(db, "dup-firm.de")["klass_taxo"] == "POC"


def test_public_host_check() -> None:
    from src.pipeline import site_frame as sf

    for host in ("localhost", "127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "100.64.0.1", "fd00::1"):
        assert sf._is_public_host(host) is False, host
    import httpx

    with pytest.raises(httpx.HTTPError):
        sf._check_request(httpx.Request("GET", "http://127.0.0.1/"))


def test_site_proxy_web_ports_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """DNS rebinding defence: a public-looking host on a suite module port is never fetched."""
    import httpx

    from src.pipeline import site_frame as sf

    monkeypatch.setattr(sf, "_is_public_host", lambda host: True)
    monkeypatch.setattr(sf, "_host_ok", lambda host: True)
    for url in ("http://x.de:8084/", "https://x.de:8081/", "http://x.de:8080/api", "http://x.de:0/"):
        assert sf._port_ok(url) is False, url
        assert sf.fetch_page("x.de", url).mode == "error", url
        with pytest.raises(httpx.HTTPError):
            sf._check_request(httpx.Request("GET", url))
    for url in ("http://x.de/", "https://x.de:443/a", "http://x.de:80/b"):
        assert sf._port_ok(url) is True, url
    assert sf._port_ok("ftp://x.de/") is False


def test_site_proxy_redirect_to_module_port_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """Chromium follows 3xx without page.route seeing the hop: the final URL is checked."""
    from src.pipeline import site_frame as sf

    monkeypatch.setattr(sf, "_is_public_host", lambda host: True)
    monkeypatch.setattr(sf, "_host_ok", lambda host: True)
    monkeypatch.setattr(sf._renderer, "render", lambda url, priority=0: ("http://x.de:8084/", "<html>draft</html>"))
    sf._page_cache.clear()
    assert sf.fetch_page("x.de", "https://x.de/start").mode == "error"


def test_export_header_matches_funnel_workbook() -> None:
    wb_path = Path("C:/OneDrive/OneDrive - Repuro GmbH/Sanovello x Repuro/1_Targets/261208_Repuro_Target funnel_v3.xlsx")
    if not wb_path.exists():
        pytest.skip("funnel workbook not on this machine")
    try:
        ws = openpyxl.load_workbook(wb_path, read_only=True)["Targets"]
    except PermissionError:
        pytest.skip("funnel workbook is open in Excel (locked)")
    header = list(next(ws.iter_rows(min_row=4, max_row=4, min_col=2, max_col=23, values_only=True)))
    assert header == list(rv.EXPORT_COLUMNS)


def test_research_snapshot_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from src.config import settings as st

    monkeypatch.setattr(st, "PIPELINE_DB_PATH", tmp_path / "pipeline.db")
    (tmp_path / "review_research.json").write_text(json.dumps({"a.de": {"fit": {"fit": 4}, "activities": [], "avenues": []}}), encoding="utf-8")
    out = rv.load_review_research(["www.a.de", "b.de"], research_db=tmp_path / "missing.db")
    assert out == {"www.a.de": {"fit": {"fit": 4}, "activities": [], "avenues": []}}

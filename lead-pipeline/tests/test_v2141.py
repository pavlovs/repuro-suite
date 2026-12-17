"""v2.1.41 (Roman 14.12.2026): the Enriched stage is where he verifies a firm: is the name right, who and what type
of owner, how large. One test per root cause he hit on system-helden.de:

* the page title ("... - bundesweit") was the firm's name, in the list and in the paid register search;
* a firm the register knew was stored as "not found", its address and number thrown away;
* a namesake's owner was written to a firm (SMP GmbH Dresden on SMP GmbH Tübingen);
* the panel hid every row of a firm without a match;
* text marked on the website could not be copied;
* the funnel analysis counted other stages than the tabs.
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import pytest

from src.pipeline import db as pipeline_db
from src.pipeline import imprint as im
from src.pipeline import register_job as rj
from src.pipeline.dashboard import _build_html, _check_funnel_value, register_info
from src.pipeline.openregister_client import OpenRegisterClient
from src.pipeline.site_frame import SiteFetch, proxy_html
from tests.test_funnel_v2138 import _node
from tests.test_register_contact_jobs import _add, _cache, _db, _owners, no_http  # noqa: F401

TPL = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "pipeline"
    / "templates"
    / "dashboard_v2.html"
)


def _row(p: Path, domain: str) -> sqlite3.Row:
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    return c.execute(
        "SELECT * FROM company_records WHERE domain = ?", (domain,)
    ).fetchone()


def _imprints(tmp_path: Path, pages: dict[str, str]) -> sqlite3.Connection:
    c = im.open_cache(tmp_path / "imprints.db")
    for d, text in pages.items():
        html = (
            "<html><body>"
            + "".join(f"<p>{ln}</p>" for ln in text.split("\n"))
            + "</body></html>"
        )
        c.execute(
            "INSERT INTO page VALUES (?,?,?,?,?,?,0)",
            (d, f"https://{d}/", "<p>Start</p>", f"https://{d}/impressum", html, None),
        )
    c.commit()
    return c


SYSTEM_HELDEN = (
    "Impressum\nAnbieterkennzeichnung, Kontaktangaben und rechtliche Hinweise der system-helden Systemhaus GmbH.\n"
    "Unternehmensangaben\nsystem-helden Systemhaus GmbH\nWolfstr. 26\n53111 Bonn\nE-Mail: info@system-helden.de\n"
    "Tel: 0228 299 711 70\nGeschäftsführer: Max Beispiel\nHandelsregister Eintrag: HRB 31011, Amtsgericht Bonn"
)


# --- the firm's name ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "name, domain, stand_in",
    [
        ("bundesweit", "system-helden.de", True),
        ("tekno-medical.com", "tekno-medical.com", True),
        ("home", "wagnereinrichtungen.de", True),
        ("Medical Panel PC", "medical-computer.de", True),
        ("Gerätewagen - dengg Medizintechnik GmbH", "dengg-med.at", True),
        ("Löwe Medizintechnik", "loewe-med.de", False),
        ("REO AG", "reo-ag.com", False),
        (
            "Medconcept - medizinische Dienstleistungsgesellschaft mbH",
            "medconcept.net",
            False,
        ),
        ("Dr. Mach GmbH & Co. KG", "dr-mach.de", False),
    ],
)
def test_page_titles_and_domains_are_no_names(
    name: str, domain: str, stand_in: bool
) -> None:
    assert im.is_stand_in(name, domain) is stand_in


def test_imprint_gives_name_address_number_and_director() -> None:
    f = im.parse(SYSTEM_HELDEN, "system-helden.de", "bundesweit")
    assert f["name"] == "system-helden Systemhaus GmbH"
    assert (f["street"], f["plz"], f["town"]) == ("Wolfstr. 26", "53111", "Bonn")
    assert f["hr"] == "HRB 31011" and f["managing_director"] == "Max Beispiel"


def test_imprint_ignores_the_agency_the_host_and_the_general_partner() -> None:
    agency = im.parse(
        "Impressum\nMuster Medizintechnik\nInhaber: Anna Muster\nHauptstraße 1\n10115 Berlin\nWebdesign\nPixel Agentur GmbH\nAllee 5\n20095 Hamburg",
        "muster-medizintechnik.de",
    )
    assert (
        agency["name"] == "Muster Medizintechnik"
        and agency["owner"] == "Anna Muster"
        and agency["plz"] == "10115"
    )
    parked = im.parse(
        "Impressum\nIONOS SE\nElgendorfer Str. 57\n56410 Montabaur",
        "bruecher-kellereitechnik.de",
    )
    assert "name" not in parked
    kg = im.parse(
        "Impressum\nSCALTEL GmbH & Co. KG\nBuchenberger Str. 18\n87448 Waltenhofen\nRegister: HRA 11291\n"
        "Komplementärin: SCALTEL Verwaltungs-GmbH\nHRB 16859\nGeschäftsführer: Anna Muster\nEva Beispiel",
        "scaltel.de",
    )
    assert kg["name"] == "SCALTEL GmbH & Co. KG" and kg["hr"] == "HRA 11291"
    assert (
        kg["managing_director"] == "Anna Muster"
    )  # the next line is another person, not a second surname


def test_imprint_towns_and_people_carry_no_next_words() -> None:
    f = im.parse(
        "Impressum\nMED-Systeme Ltd.\nBahnhofstr. 2\n75056 Sulzfeld Deutschland Tel. 07269 1\nRegister: District Court Mannheim",
        "med-systeme.com",
    )
    assert f["town"] == "Sulzfeld" and "managing_director" not in f
    assert "plz" not in im.parse(
        "Impressum\nTenacore GmbH\n© 2026 Tenacore GmbH. Alle Rechte vorbehalten",
        "tenacore.eu",
    )


def test_backfill_corrects_titles_and_keeps_what_a_person_typed(tmp_path: Path) -> None:
    p = _db(tmp_path)
    _add(p, "system-helden.de", full_name="bundesweit", review_set="S")
    _add(
        p,
        "typed.de",
        full_name="Unser Name",
        review_set="S",
        field_edits=json.dumps({"full_name": {"by": "roman"}}),
    )
    _add(
        p, "mp-med.com", full_name="Service für medizinische Geräte", review_set="S"
    )  # no imprint to read
    c = _imprints(
        tmp_path,
        {
            "system-helden.de": SYSTEM_HELDEN,
            "typed.de": SYSTEM_HELDEN.replace("system-helden", "typed"),
        },
    )
    dry = im.backfill(p, c, write=False)
    assert (
        dry["stat"]["full_name"] == 2
        and _row(p, "system-helden.de")["full_name"] == "bundesweit"
    )  # a dry run writes nothing
    im.backfill(p, c, write=True)
    r = _row(p, "system-helden.de")
    assert r["full_name"] == r[
        "impressum_name"
    ] == "system-helden Systemhaus GmbH" and r["impressum_url"].endswith("/impressum")
    assert (r["street"], r["plz_ort"], r["hrb_number"], r["gf_name"]) == (
        "Wolfstr. 26",
        "53111 Bonn",
        "HRB 31011",
        "Max Beispiel",
    )
    assert _row(p, "typed.de")["full_name"] == "Unser Name"
    assert (
        _row(p, "mp-med.com")["full_name"] == "mp-med.com"
    )  # the domain, never the title
    log = (
        sqlite3.connect(p)
        .execute(
            "SELECT old_value, new_value FROM activity_log WHERE actor='imprint' AND field='full_name' AND domain='system-helden.de'"
        )
        .fetchone()
    )
    assert log == ("bundesweit", "system-helden Systemhaus GmbH")
    again = im.backfill(p, c, write=False)["stat"]
    assert not {
        k for k in again if k not in ("no page", "firms read")
    }  # the second run changes nothing


# --- the register match ---------------------------------------------------------------------------
def _entry(
    name: str, no: str, zip_: str, city: str, typ: str = "HRB", active: bool = True
) -> dict:
    return {
        "company_id": f"DE-{typ}-X1-{no}",
        "name": name,
        "register_number": no,
        "register_type": typ,
        "register_court": city,
        "legal_form": "gmbh",
        "active": active,
        "address": {"street": "Weg 1", "postal_code": zip_, "city": city},
    }


def test_a_namesake_in_another_town_is_not_the_firm() -> None:
    dresden = _entry("SMP GmbH", "23640", "01067", "Dresden")
    tuebingen = _entry("SMP GmbH", "382116", "72072", "Tübingen")
    args = (["SMP GmbH"], ["HRB 382116"], "72072", "Tübingen")
    assert rj.match_company([dresden], *args) is None
    assert rj.match_company([dresden, tuebingen], *args) is tuebingen
    # nothing to compare with and two of them: no guess
    assert rj.match_company([dresden, tuebingen], ["SMP GmbH"], [], "", "") is None


def test_the_kg_is_not_its_general_partner_and_spelling_does_not_matter() -> None:
    gp = _entry("SCALTEL Verwaltungs GmbH", "16859", "87448", "Waltenhofen")
    kg = _entry("SCALTEL GmbH & Co. KG", "11291", "87448", "Waltenhofen", "HRA")
    assert (
        rj.match_company(
            [gp, kg], ["SCALTEL GmbH & Co. KG"], ["HRB 16859"], "87448", "Waltenhofen"
        )
        is kg
    )
    long = _entry(
        "PLASTIMED Gesellschaft mit beschränkter Haftung",
        "7977",
        "66113",
        "Saarbrücken",
    )
    assert rj.match_company([long], ["Plastimed Gmbh"], [], "", "Saarbrücken") is long


def test_a_page_title_is_never_searched_and_a_corrected_name_is_due_again(
    tmp_path: Path,
) -> None:
    p = _db(tmp_path)
    _add(
        p,
        "system-helden.de",
        full_name="bundesweit",
        register_status="not found",
        enriched_at="2026-12-11",
        register_json=json.dumps({"company_id": None, "owner_class": "None"}),
    )
    assert (
        rj._queries(_row(p, "system-helden.de")) == []
        and im.retry_due(_row(p, "system-helden.de")) is False
    )
    with sqlite3.connect(p) as c:
        c.execute(
            "UPDATE company_records SET impressum_name='system-helden Systemhaus GmbH', hrb_number='HRB 31011'"
        )
    r = _row(p, "system-helden.de")
    assert (
        rj._queries(r)[0] == "system-helden Systemhaus GmbH" and im.retry_due(r) is True
    )
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    assert [x["domain"] for x in rj.waiting(c)] == ["system-helden.de"]


CID = "DE-HRB-X1-31011"
HOLDING = "DE-HRB-X1-500"
COMPANY = {
    "name": {"name": "system-helden Systemhaus GmbH"},
    "legal_form": "gmbh",
    "incorporated_at": "2014-01-01",
    "register": {
        "register_court": "Bonn",
        "register_number": "31011",
        "register_type": "HRB",
    },
    "address": {"street": "Wolfstr. 26", "postal_code": "53111", "city": "Bonn"},
    "contact": {"phone": "+49228299"},
    "representation": [
        {
            "type": "natural_person",
            "name": "Max Beispiel",
            "role": "DIRECTOR",
            "start_date": "2014-01-01",
            "end_date": None,
            "natural_person": {"date_of_birth": "1970-01-01"},
        },
        {
            "type": "natural_person",
            "name": "Alt Direktor",
            "role": "DIRECTOR",
            "start_date": "2001-01-01",
            "end_date": "2010-01-01",
        },
    ],
    "indicators": [
        {"date": "2024-12-31", "employees": 25, "revenue": None, "equity": 100_000_00}
    ],
    "estimates": {
        "revenue": {
            "value": 510_000_000,
            "min": 330_000_000,
            "max": 710_000_000,
            "confidence": "high",
            "date": "2024-12-31",
        },
        "ebitda": {
            "value": 75_000_000,
            "min": 56_000_000,
            "max": 81_000_000,
            "confidence": "high",
            "date": "2024-12-31",
        },
        "employees": None,
    },
}


def _ready(tmp_path: Path, owners: dict | None, **extra) -> tuple[Path, Path]:
    p = _db(tmp_path)
    _add(
        p,
        "system-helden.de",
        full_name="system-helden Systemhaus GmbH",
        impressum_name="system-helden Systemhaus GmbH",
        hrb_number="HRB 31011",
        plz_ort="53111 Bonn",
    )
    entries = {
        "ac:system-helden Systemhaus GmbH": {
            "results": [
                _entry("system-helden Systemhaus GmbH", "31011", "53111", "Bonn")
            ]
        },
        f"company:{CID}": COMPANY,
        **extra,
    }
    if owners is not None:
        entries[f"owners:{CID}"] = owners
    return p, _cache(tmp_path, entries)


def test_a_matched_firm_without_an_owner_list_keeps_address_number_and_figures(
    tmp_path: Path, no_http
) -> None:  # noqa: F811
    """SCALTEL, REO AG, PROFI AG: the owners call brought nothing and the whole match was thrown away."""
    p, cache = _ready(tmp_path, {"owners": []})
    rj.run(p, dry_run=False, cap=0, cache_path=cache)
    r = _row(p, "system-helden.de")
    assert (
        r["register_status"] == "no owner listed"
        and r["street"] == "Wolfstr. 26"
        and r["ma_count"] == 25
        and r["gf_name"] == "Max Beispiel"
    )
    i = register_info(r)
    assert (i["id"], i["number"], i["court"]) == (CID, "31011", "Bonn")
    assert [d["name"] for d in i["directors"]] == [
        "Max Beispiel"
    ]  # directors in office only
    assert i["estimates"]["revenue"] == {
        "value": 5_100_000.0,
        "min": 3_300_000.0,
        "max": 7_100_000.0,
        "confidence": "high",
        "fy": "2024",
    }


def test_every_owner_with_age_and_the_person_behind_a_renamed_holding(
    tmp_path: Path, no_http
) -> None:  # noqa: F811
    holder = "system-helden Verwaltungs GmbH (künftig: Helden Holding GmbH)"
    assert rj.holder_names(holder) == [
        "system-helden Verwaltungs GmbH",
        "Helden Holding GmbH",
    ]
    assert rj.holder_names("Nova GmbH mit Sitz in Köln") == ["Nova GmbH"]
    owners = {
        "owners": [
            {"name": holder, "type": "legal_person", "percentage_share": 60},
            _owners("Eva Muster", "1960-01-01", 40)["owners"][0],
        ]
    }
    p, cache = _ready(
        tmp_path,
        owners,
        **{
            "ac:system-helden Verwaltungs GmbH": {
                "results": [
                    {
                        **_entry(
                            "system-helden Verwaltungs GmbH", "500", "53111", "Bonn"
                        ),
                        "company_id": HOLDING,
                    }
                ]
            },
            f"owners:{HOLDING}": _owners("Max Beispiel", "1970-01-01"),
        },
    )
    rj.run(p, dry_run=False, cap=0, cache_path=cache)
    r = _row(p, "system-helden.de")
    assert r["gesellschafter_name"] == "Max Beispiel"
    tree = register_info(r)["owners"]
    assert [(o["name"], o["pct"], o["type"]) for o in tree] == [
        (holder, 60, "company"),
        ("Eva Muster", 40, "person"),
    ]
    assert (
        tree[0]["owners"][0]["name"] == "Max Beispiel"
        and tree[0]["owners"][0]["age"] >= 56
        and tree[1]["age"] >= 66
    )


def test_austrian_firms_cost_no_german_search(tmp_path: Path, no_http) -> None:  # noqa: F811
    p = _db(tmp_path)
    _add(
        p,
        "dengg-med.at",
        full_name="dengg Medizintechnik GmbH",
        plz_ort="6290 Mayrhofen",
    )
    s = rj.run(p, dry_run=False, cap=0, cache_path=_cache(tmp_path, {}))
    assert (
        s["client"]["spent"] == 0
        and register_info(_row(p, "dengg-med.at"))["foreign"] is True
    )


def test_paid_answers_never_stored_are_stored_for_free(tmp_path: Path, no_http) -> None:  # noqa: F811
    p, cache = _ready(tmp_path, _owners("Max Beispiel", "1970-01-01"))
    with sqlite3.connect(p) as c:
        c.execute(
            "UPDATE company_records SET register_status='found', enriched_at='x', gf_name='Typed By Hand', plz_ort=NULL, register_json=?",
            (
                json.dumps(
                    {
                        "company_id": CID,
                        "owner_class": "Family",
                        "financials_pending": True,
                    }
                ),
            ),
        )
    assert (
        rj.fill_from_cache(p, cache, write=False)["filled"]["street"] == 1
        and _row(p, "system-helden.de")["street"] is None
    )
    rj.fill_from_cache(p, cache, write=True)
    r = _row(p, "system-helden.de")
    assert (r["street"], r["plz_ort"], r["ma_count"], r["gf_name"]) == (
        "Wolfstr. 26",
        "53111 Bonn",
        25,
        "Typed By Hand",
    )
    assert "financials_pending" not in json.loads(r["register_json"])


def test_audit_takes_back_a_namesakes_owner_but_no_typed_value(
    tmp_path: Path, no_http
) -> None:  # noqa: F811
    p = _db(tmp_path)
    dd = _entry("SMP GmbH", "23640", "01067", "Dresden")
    _add(
        p,
        "smpgmbh.com",
        full_name="SMP GmbH",
        register_status="found",
        gesellschafter_name="Falsche Person",
        gf_name="Typed",
        enriched_at="x",
        register_json=json.dumps(
            {"company_id": dd["company_id"], "owner_class": "Family"}
        ),
    )
    with sqlite3.connect(p) as c:
        pipeline_db.log_activity(
            c,
            "smpgmbh.com",
            "openregister",
            "gesellschafter_name",
            None,
            "Falsche Person",
        )
        pipeline_db.log_activity(c, "smpgmbh.com", "roman", "gf_name", None, "Typed")
    cache = _cache(tmp_path, {"ac:SMP GmbH": {"results": [dd]}})
    pages = _imprints(
        tmp_path,
        {
            "smpgmbh.com": "Impressum\nSMP GmbH\nHechinger Str. 262\n72072 Tübingen\nHRB 382116"
        },
    )
    assert [w["domain"] for w in rj.audit_matches(p, pages, cache)] == ["smpgmbh.com"]
    assert _row(p, "smpgmbh.com")["gesellschafter_name"] == "Falsche Person"  # dry run
    rj.audit_matches(p, pages, cache, write=True)
    r = _row(p, "smpgmbh.com")
    assert (
        r["gesellschafter_name"] is None
        and r["gf_name"] == "Typed"
        and im.retry_due(r) is True
    )
    # an imprint that could not be read proves nothing: the match stays
    _add(
        p,
        "other.de",
        full_name="SMP GmbH",
        register_status="found",
        gesellschafter_name="X",
        register_json=json.dumps({"company_id": dd["company_id"]}),
    )
    assert rj.audit_matches(p, pages, cache) == []


def test_direct_line_replaces_the_main_line_only(tmp_path: Path) -> None:
    from src.pipeline import contact_job as cj

    p = _db(tmp_path)
    _add(p, "a.de", owner_phone="030 1", owner_phone_kind="switchboard")
    _add(p, "b.de", owner_phone="030 2")  # typed: no kind
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    res = {
        "status": "done",
        "phone": "030 99",
        "phone_kind": "direct",
        "phone_source": "team page",
    }
    cj.write_contact(c, "a.de", res)
    cj.write_contact(c, "b.de", res)
    got = {
        r["domain"]: (r["owner_phone"], r["owner_phone_kind"])
        for r in c.execute("SELECT * FROM company_records")
    }
    assert got == {"a.de": ("030 99", "direct"), "b.de": ("030 2", None)}


# --- the panel ------------------------------------------------------------------------------------
def test_size_takes_the_filed_figure_then_the_register_then_the_proxy() -> None:
    est = {
        "value": 747_554,
        "min": 560_546,
        "max": 814_855,
        "confidence": "high",
        "fy": "2024",
    }
    got = _node(
        "function t(r) { var x = p2Ebitda(r, p2View(r)); return x && [x.src, +x.m.toFixed(2), p2Band(x.m)]; }"
        "var a = { domain: 'a.de', ma_count: 25, register_info: { years: [{ fy: '2025-04-30', ebitda_eur: 4210916 }], estimates: { ebitda: "
        + json.dumps(est)
        + " } } };"
        "var b = { domain: 'b.de', ma_count: 25, register_info: { estimates: { ebitda: "
        + json.dumps(est)
        + " } } };"
        "var c = { domain: 'c.de', ma_count: 25 }, d = { domain: 'd.de' };"
        "console.log(JSON.stringify({ a: t(a), b: t(b), c: t(c), d: t(d), bands: P2_BANDS.slice(1), line: p2EstLine(b.register_info.estimates.ebitda), src: [p2StaffSource({ ma_count: 25, register_info: { years: [{ fy: '2024-12-31', employees: 25 }] } }, { staff: 25 }), p2StaffSource({}, { staff: 60 })] }));"
    )
    assert got["a"] == ["filed", 4.21, "3 to 5 M€"] and got["b"] == [
        "register",
        0.75,
        "0.5 to 1 M€",
    ]
    assert got["c"] == ["assumed", 0.45, "Under 0.5 M€"] and got["d"] is None
    assert "0.56 to 0.81 M€, register estimate 2024, confidence high" in got[
        "line"
    ] and got["src"] == ["2024", "website"]
    # the menu offered "1-3 M€", the server only takes "1 to 3 M€": the pick could not be saved
    assert tuple(got["bands"]) == pipeline_db.EBITDA_BANDS
    for b in got["bands"]:
        assert _check_funnel_value({"ebitda_band": b}, "roman") is None


def test_owner_list_shows_everyone_with_share_and_age() -> None:
    owners = [
        {"name": "Erbengemeinschaft nach Anton Muster", "type": "company", "pct": 51},
        {"name": "Christian Muster", "type": "person", "pct": 39, "age": 62},
        {
            "name": "Muster Beteiligungs GmbH",
            "type": "company",
            "pct": 6,
            "owners": [{"name": "Eva Muster", "type": "person", "pct": 100, "age": 58}],
        },
    ]
    got = _node(
        "var r = { domain: 'a.de', gesellschafter_name: 'Erbengemeinschaft nach Anton Muster', gesellschafter_share_pct: 51, register_info: { id: 'x', owners: "
        + json.dumps(owners)
        + " } };"
        "var one = { domain: 'b.de', gesellschafter_name: 'Eva Muster', register_info: { id: 'x', owners: [{ name: 'Eva Muster', type: 'person', pct: 100, age: 58 }] } };"
        "function p2Ed(r, f, shown) { return shown; }"
        "console.log(JSON.stringify({ t: p2OwnerTree(r, p2View(r)).replace(/<[^>]+>/g, '|').replace(/\\|+/g, '|'), one: p2OwnerTree(one, p2View(one)) }));"
    )
    assert (
        "51%| Erbengemeinschaft nach Anton Muster|39%| Christian Muster, 62|6%| Muster Beteiligungs GmbH|100%| Eva Muster, 58"
        in got["t"]
    )
    assert "4%| |not listed" in got["t"] and "owner not known" not in got["t"]
    assert got["one"] == ""  # one person with everything: the Owner row says it


def test_same_firm_under_another_spelling() -> None:
    got = _node(
        "console.log(JSON.stringify([p2SameFirm('Hammerlit GmbH', 'Hammerlit Gesellschaft mit beschränkter Haftung'), p2SameFirm('Physikalisch-Technische Werkstätten GmbH', 'PTW - Freiburg Physikalisch-Technische Werkstätten GmbH'),"
        "p2SameFirm('bon Holding GmbH', 'BONDe UG (haftungsbeschränkt)'), p2SameFirm('', 'X GmbH')]));"
    )
    assert got == [True, True, False, False]


def test_every_row_shows_on_every_enriched_firm() -> None:
    tpl = TPL.read_text(encoding="utf-8")
    # v4 (16.12): the blocks in one order on every stage, facts first, research last
    body = tpl[tpl.index("function p2PanelBody(") :][:400]
    at = [body.index(x) for x in ("p2HistBlk(", "p2ContactBlk(", "p2CompanyBlk(", "p2FinBlk(", "p2CodesBlk(", "p2ResearchBlk(")]
    assert at == sorted(at)
    blocks = tpl[tpl.index("// Contact: who, the number") : tpl.index("// Codes (folded on every stage")]
    assert "p2RegNoMatch(r) ? ''" not in blocks  # no row is hidden because the register found nothing
    for dt in ("Impressum", "Ownership", "Owner", "Owner age", "Managing dir.", "Staff", "Revenue", "EBITDA", "EBITDA band", "Phone", "Mail"):
        assert f"<dt>{dt}</dt>" in blocks, dt
    assert "(id === 'enriched' ? p2RegisterRow(r, v)" in blocks and "p2AddressRow(r, v) : '')" in blocks  # the register entry and address: Enriched
    assert "https://openregister.de/company/' + encodeURIComponent(g.id)" in tpl


def test_names_are_shown_whole_and_can_be_corrected() -> None:
    long = "Krankenhaus-Service-Zentrum für Medizintechnik Beispiel Nord GmbH & Co. KG"
    got = _node(
        "console.log(JSON.stringify(p2PanelName({ domain: 'a.de', full_name: "
        + json.dumps(long)
        + " })));"
    )
    assert got == long
    assert (
        "full_name" in pipeline_db.FACT_FIELDS
    )  # a typed name is marked as typed: no later run touches it
    up = {"full_name": "  Neue   Firma GmbH "}
    assert (
        _check_funnel_value(up, "chris") is None
        and up["full_name"] == "Neue Firma GmbH"
    )
    assert _check_funnel_value({"full_name": " "}, "chris")


def test_website_text_can_be_marked_and_copied() -> None:
    html = proxy_html(
        SiteFetch("proxy", "https://a.de/", "", html="<head></head><p>A GmbH</p>"),
        "a.de",
        "http://x/api/site-proxy",
    )
    assert "user-select:text!important" in html
    tpl = TPL.read_text(encoding="utf-8")
    keys = tpl[tpl.index("// --- keys (Roman 16.12: one letter") :][:2500]
    copy_at = keys.index("if (p2CopySite()) e.preventDefault(); return;")
    assert copy_at < keys.index(
        "if (e.altKey || e.ctrlKey || e.metaKey) return;"
    )  # before the modifier guard, else Ctrl+C dies there
    assert (
        "if (a.id === 'pf-frame' && !p2SiteDoc()) return;" in tpl
    )  # a live site keeps the keyboard, its own Ctrl+C works


# --- the funnel analysis is the tabs ----------------------------------------------------------------
def _analysis(records: list[dict], js: str) -> object:
    html = _build_html({"records": []}, serve_mode=False)
    a = html.index("// ===== FUNNEL ANALYSIS (Roman")
    return _node(
        html[a : html.index("// ===== END FUNNEL ANALYSIS", a)]
        + "DATA.records = "
        + json.dumps(records)
        + "; pf.batch = P2_ALL;"
        + js
    )


ANALYSIS = [
    {"domain": "open.de", "review_set": "S", "target_owner": "roman"},
    {
        "domain": "kept.de",
        "review_set": "S",
        "target_owner": "roman",
        "review_decision": "long list",
    },
    {
        "domain": "wait.de",
        "review_set": "S",
        "target_owner": "chris",
        "review_decision": "enrich",
    },
    {
        "domain": "enr.de",
        "review_set": "S",
        "target_owner": "roman",
        "review_decision": "enrich",
        "enriched_at": "x",
    },
    {
        "domain": "call.de",
        "review_set": "S",
        "target_owner": "roman",
        "review_decision": "enrich",
        "enriched_at": "x",
        "act_decision": "call",
    },
    {
        "domain": "crm.de",
        "review_set": "S",
        "review_decision": "enrich",
        "act_decision": "mail",
        "outreach_status": "offer",
        "klass_segment": "MIT",
        "klass_role": "SER",
    },
    {
        "domain": "out.de",
        "review_set": "S",
        "target_owner": "chris",
        "review_decision": "out",
    },
    {
        "domain": "p1.de",
        "review_set": "S",
        "target_owner": "chris",
        "outreach_sent_at": "2025-05-01",
    },
    {"domain": "noset.de", "review_decision": "enrich"},
]


def test_analysis_stage_of_every_firm_is_its_tab() -> None:
    got = _analysis(
        ANALYSIS,
        "DATA.contact_log = { 'crm.de': [{ id: 1, at: '2026-12-01', result: 'Reached', channel: 'Call' }] };"
        "var k = faCounts(DATA.records, ''), rd = faCounts(DATA.records, 'roman'), no = faCounts(DATA.records, 'none');"
        "console.log(JSON.stringify({ same: k.rows.every(function(d) { return d.stage === p2StageOf(DATA.records.filter(function(r) { return r.domain === d.domain; })[0]); }), names: FA_STAGES.map(function(s) { return s[0]; }), tabs: P2_STAGE_DEFS.map(function(s) { return s.label; }),"
        "cnt: k.cnt, all: k.all, open: k.open, kept: k.kept, waiting: k.waiting, out: k.out, p1: k.p1, rd: rd.cnt['Long list'], no: no.all,"
        "tally: p2Tally('longlist').open, subs: [faSub(k, 'Long list'), faSub(k, 'Enriched')] }));",
    )
    assert got["same"] is True and [
        x.replace(" ", "").lower() for x in got["names"]
    ] == [x.replace(" ", "").lower() for x in got["tabs"]]
    c = got["cnt"]
    assert (c["Long list"], c["Enriched"], c["Actionable"], c["CRM"]) == (
        6,
        4,
        2,
        1,
    )  # nested
    assert (c["Reached"], c["Meeting held"], c["Offer sent"], c["Hold"], c["Lost"]) == (
        1,
        1,
        1,
        0,
        0,
    )
    assert (
        c["Long list"] + got["out"] + got["p1"] == got["all"] == 8
    )  # every firm once, none lost
    assert got["open"] == got["tally"] == 1 and got["kept"] == 1 and got["waiting"] == 1
    assert (
        got["subs"] == ["1 open, 1 kept", "1 waiting for the register"]
        and got["rd"] == 4
        and got["no"] == 1
    )


def test_data_gate_finds_the_holes_and_passes_a_complete_firm(tmp_path: Path) -> None:
    from tools.data_gate import gate

    p = _db(tmp_path)
    _add(p, "a.de", full_name="A Medizin GmbH", review_set="S", register_status="found", gesellschafter_name="Eva Muster", gf_name="Eva Muster", street="Weg 1",
         plz_ort="10115 Berlin", ma_count=12, owner_phone="030 1", target_owner="roman", register_json=json.dumps({"company_id": "DE-HRB-X1-1"}))
    assert all(c["ok"] for c in gate(p))
    _add(p, "system-helden.de", full_name="bundesweit", review_set="S", register_status="not found", impressum_name="system-helden Systemhaus GmbH", register_json="{}")
    bad = {c["key"] for c in gate(p) if not c["ok"]}
    assert {"title", "search", "owner", "address", "responsible", "contact"} <= bad and "match" not in bad


# --- findings of the code review of 14.12.2026: each one put a wrong or a lost fact on a firm -------------------
def test_no_answer_is_not_an_answer(tmp_path: Path, monkeypatch) -> None:
    """A timeout or a 500 was stored as "not found" or "no owner listed" and the firm never asked again."""
    p = _db(tmp_path)
    _add(p, "a.de", full_name="Alpha Medizin GmbH", plz_ort="10115 Berlin")
    monkeypatch.setattr(rj, "EMAILED_LIST", tmp_path / "none.json")

    class R:
        text = ""

        def __init__(self, code: int, data: dict | None = None) -> None:
            self.status_code, self._d = code, data

        def json(self) -> dict:
            return self._d or {}

    monkeypatch.setattr("src.pipeline.openregister_client.time.sleep", lambda s: None)
    monkeypatch.setattr(OpenRegisterClient, "_get", lambda self, path, params=None: R(500))
    cl = lambda: OpenRegisterClient(cache_path=tmp_path / "c.db", api_key="k", dry_run=False, cap=100, delay_s=0)  # noqa: E731
    assert rj.run(p, dry_run=False, cap=100, client=cl())["status"] == {"failed": 1}
    assert _row(p, "a.de")["register_status"] is None
    # the search answers, the owner list does not exist (404): that is an answer, it is kept and asked once
    calls: list[str] = []

    def get(self, path, params=None):  # noqa: ANN001, ANN202
        calls.append(path)
        return R(200, {"results": [_entry("Alpha Medizin GmbH", "7", "10115", "Berlin")]}) if "autocomplete" in path else R(404)

    monkeypatch.setattr(OpenRegisterClient, "_get", get)
    assert rj.run(p, dry_run=False, cap=100, client=cl())["status"] == {"no owner listed": 1}
    assert _row(p, "a.de")["street"] == "Weg 1" and sum("owners" in c for c in calls) == 1


@pytest.mark.parametrize(
    "entry, names, hrs, zip_, town",
    [
        (_entry("SMP GmbH", "1", "55543", "Bad Kreuznach"), ["SMP GmbH"], [], "61348", "Bad Homburg"),  # only the first word of the town was compared
        (_entry("Müller GmbH", "1", "10115", "Berlin"), ["Müller Medizintechnik GmbH"], [], "13158", "Berlin"),  # one surname in one city
        (_entry("Krankentransport Hinz Abwicklungsgesellschaft mbH", "59585", "12107", "Berlin"), ["HINZ Fabrik GmbH", "HINZ"], ["HRB 2532"], "12107", "Berlin"),
        (_entry("Nordsee Medizintechnik GmbH", "1234", "26603", "Aurich"), ["Alpen Medizintechnik GmbH"], ["HRB 1234"], "80331", "München"),  # HRB 1234 exists at every court
        (_entry("Meier Medizintechnik GmbH", "77", "80331", "München"), ["Meier Medizintechnik GmbH & Co. KG"], ["HRA 55", "HRB 77"], "80331", "München"),  # the general partner
    ],
)
def test_wrong_companies_are_refused(entry: dict, names: list, hrs: list, zip_: str, town: str) -> None:
    assert rj.match_company([entry], names, hrs, zip_, town) is None


def test_right_companies_are_still_found() -> None:
    ok = [
        (_entry("Delta Systemtechnik Horn GmbH", "231869", "76547", "Sinzheim"), ["Delta Systemtechnik Horn GmbH"], ["HRB 40857"], "92318", "Neumarkt"),  # moved its seat
        (_entry("KUNAT IT GmbH Informationstechnik & Service", "110065", "28816", "Stuhr"), ["Kunat IT GmbH"], [], "28816", "Stuhr"),
        ({**_entry("Medelo Michael Longen e.K.", "5", "50667", "Köln", "HRA"), "legal_form": "ek"}, ["MEDELO Michael Longen e.K."], [], "", "Köln"),
        (_entry("PTW GmbH", "1", "79115", "Freiburg im Breisgau"), ["PTW GmbH"], [], "", "Freiburg"),
    ]
    for entry, names, hrs, zip_, town in ok:
        assert rj.match_company([entry], names, hrs, zip_, town) is entry, names


def test_the_company_the_audit_took_back_is_not_matched_again(tmp_path: Path, no_http) -> None:  # noqa: F811
    p = _db(tmp_path)
    dd = {**_entry("SMP GmbH", "23640", "01067", "Dresden")}
    _add(p, "smpgmbh.com", full_name="SMP GmbH", review_set="S", register_status="found", enriched_at="x", gesellschafter_name="Falsche Person", street="Weg 1", plz_ort="01067 Dresden",
         register_json=json.dumps({"company_id": dd["company_id"], "owner_class": "Family"}))
    with sqlite3.connect(p) as c:
        for col, v in (("gesellschafter_name", "Falsche Person"), ("street", "Weg 1"), ("plz_ort", "01067 Dresden")):
            pipeline_db.log_activity(c, "smpgmbh.com", "openregister", col, None, v)
    cache = _cache(tmp_path, {"ac:SMP GmbH": {"results": [dd]}, "ac:SMP": {"results": [dd]}, "ac:HRB 382116": {"results": []}, f"owners:{dd['company_id']}": _owners()})
    pages = _imprints(tmp_path, {"smpgmbh.com": "Impressum\nSMP GmbH\nHechinger Str. 262\n72072 Tübingen\nHRB 382116"})
    rj.audit_matches(p, pages, cache, write=True)
    im.backfill(p, pages, write=True)
    r = _row(p, "smpgmbh.com")
    assert (r["street"], r["plz_ort"], r["hrb_number"]) == ("Hechinger Str. 262", "72072 Tübingen", "HRB 382116")  # the firm's own address now
    rj.run(p, dry_run=False, cap=0, cache_path=cache)
    r = _row(p, "smpgmbh.com")
    assert r["register_status"] == "not found" and r["gesellschafter_name"] is None


def test_street_and_town_come_from_one_place(tmp_path: Path) -> None:
    def up(**have: str) -> dict:
        row = {"street": None, "plz_ort": None, "city": None, **have}
        return im.address_updates(row, "Registerstr. 9", "20095 Hamburg", "Hamburg")  # type: ignore[arg-type]

    assert up() == {"plz_ort": "20095 Hamburg", "street": "Registerstr. 9", "city": "Hamburg"}
    assert up(plz_ort="Berlin") == {} and up(plz_ort="80331 München") == {} and up(street="Handstr. 1") == {}
    assert up(plz_ort="20095 Hamburg") == {"street": "Registerstr. 9", "city": "Hamburg"}
    assert up(street="Registerstraße 9") == {"plz_ort": "20095 Hamburg", "city": "Hamburg"}


def test_share_and_age_stay_with_their_owner(tmp_path: Path, no_http) -> None:  # noqa: F811
    p, cache = _ready(tmp_path, _owners("Anna Schmidt", "1960-01-01", 60))
    with sqlite3.connect(p) as c:
        c.execute("UPDATE company_records SET gesellschafter_name='Max Altmann'")
    rj.run(p, dry_run=False, cap=0, cache_path=cache)
    r = _row(p, "system-helden.de")
    assert (r["gesellschafter_name"], r["gesellschafter_share_pct"], r["gesellschafter_age"]) == ("Max Altmann", None, None)


def test_cached_answers_are_read_before_a_query_is_bought(tmp_path: Path, no_http) -> None:  # noqa: F811
    p, _ = _ready(tmp_path, None)
    cache = _cache(tmp_path / "b" if (tmp_path / "b").mkdir() is None else tmp_path, {
        "ac:system-helden Systemhaus": {"results": [_entry("system-helden Systemhaus GmbH", "31011", "53111", "Bonn")]}, f"owners:{CID}": {"owners": []}, f"company:{CID}": COMPANY})
    s = rj.run(p, dry_run=False, cap=0, cache_path=cache)  # cap 0: buying the first query would stop the run
    assert s["status"] == {"no owner listed": 1} and s["client"]["spent"] == 0


def test_person_behind_a_holding_is_asked_by_register_id(tmp_path: Path, no_http) -> None:  # noqa: F811
    """Demant A/S (listed, Denmark) became "Christian Demant": the first GmbH with that word in its name."""
    danish = {"owners": [{"name": "Demant A/S", "type": "legal_person", "percentage_share": 100, "id": None, "legal_person": {"name": "Demant A/S", "country": "DK", "city": "Smørum"}}]}
    p, cache = _ready(tmp_path, danish, **{"ac:Demant A/S": {"results": [_entry("Demant GmbH", "9", "10115", "Berlin")]}, "owners:DE-HRB-X1-9": _owners("Christian Demant")})
    rj.run(p, dry_run=False, cap=0, cache_path=cache)
    r = _row(p, "system-helden.de")
    assert r["gesellschafter_name"] == "Demant A/S" and r["gesellschafter_age"] is None
    # what an earlier run stored is corrected, a typed owner stays
    with sqlite3.connect(p) as c:
        c.execute("UPDATE company_records SET gesellschafter_name='Christian Demant', gesellschafter_age=66, is_subsidiary=0")
        pipeline_db.log_activity(c, "system-helden.de", "openregister", "gesellschafter_name", None, "Christian Demant")
    h = rj.recheck_owners(p, cache_path=cache, write=True)
    r = _row(p, "system-helden.de")
    assert h["changed"] == [("system-helden.de", "Christian Demant", "Demant A/S", "Demant A/S")] and r["gesellschafter_age"] is None
    with sqlite3.connect(p) as c:
        c.execute("UPDATE company_records SET gesellschafter_name='Typed Owner', field_edits=?", (json.dumps({"gesellschafter_name": {"by": "roman"}}),))
    assert rj.recheck_owners(p, cache_path=cache, write=True)["changed"] == []


def test_a_typed_name_is_searched_and_undo_gives_the_mark_back(tmp_path: Path) -> None:
    row = {"impressum_name": None, "full_name": "Huber Medizintechnik", "domain": "dewimed.de", "field_edits": json.dumps({"full_name": {"by": "roman"}})}
    assert im.search_names(row) == ["Huber Medizintechnik"]  # type: ignore[arg-type]
    assert im.search_names({**row, "field_edits": None}) == []  # type: ignore[arg-type]


def test_malformed_register_json_never_breaks_the_page(tmp_path: Path) -> None:
    p = _db(tmp_path)
    for i, bad in enumerate(('{"company_id":5}', '{"company_id":null,"queries":5}', '{"company_id":"DE-HRB-X-1","financials":5,"owners":[null,{"name":"A","owners":[null]}]}', "[]", "null", "3", "{", "")):
        _add(p, f"b{i}.de", full_name="B GmbH", register_json=bad, register_status="not found")
        r = _row(p, f"b{i}.de")
        register_info(r)
        im.retry_due(r)
    assert register_info(_row(p, "b2.de"))["owners"] == [{"name": "A", "owners": []}]


def test_large_pages_are_read_in_linear_time() -> None:
    import time

    t = time.time()
    im.page_text("<p>x" + " " * 400_000 + "</p>")
    im.page_text("<!-- " * 60_000)
    im.page_text("<script>" * 60_000)
    im._links("<a href='x'>" * 60_000)
    im.parse(im.page_text("<p>" + "A" * 300_000 + " GmbH</p>" + "<p>Lager 1 Muster GmbH</p>" * 5_000), "a.de")
    assert time.time() - t < 12


def test_austrian_numbers_and_junk_are_no_german_register_numbers(tmp_path: Path) -> None:
    p = _db(tmp_path)
    _add(p, "wien.de", full_name="Wien Med GmbH", plz_ort="1010 Wien", hrb_number="FN 123456a")
    _add(p, "crs.de", full_name="CRS medical GmbH", plz_ort="35614 Asslar", hrb_number="4969|null")
    assert rj.foreign(_row(p, "wien.de")) and not rj.foreign(_row(p, "crs.de"))
    assert rj._hrb(_row(p, "wien.de")) is None and rj._hrb(_row(p, "crs.de")) == "HRB 4969"


def test_the_owner_of_a_kg_is_who_holds_the_capital(tmp_path: Path, no_http) -> None:  # noqa: F811
    """winkgen.de: 100 of 350,100 euros was taken for the owner; simeonmedical.com: the general partner."""
    def person(name: str, capital: float, rel: str = "limited_partner") -> dict:
        return {"name": name, "type": "natural_person", "percentage_share": None, "nominal_share": capital, "relation_type": rel, "natural_person": {"date_of_birth": "1960-01-01"}}

    gp = {"name": "Winkgen Verwaltungsgesellschaft mbH", "type": "legal_person", "percentage_share": None, "nominal_share": 0, "relation_type": "general_partner", "id": None}
    kg = {"owners": [gp, person("Anette Klein", 100), person("Christoph Gross", 350_000)]}
    assert [(o["name"], o["percentage_share"]) for o in rj.shareholders(kg)] == [("Christoph Gross", 99.97), ("Anette Klein", 0.03), (gp["name"], None)]
    assert rj.shareholders({"owners": [person("Eva Allein", 0, "shareholder")]})[0]["percentage_share"] == 100  # a sole trader
    p, cache = _ready(tmp_path, kg)
    rj.run(p, dry_run=False, cap=0, cache_path=cache)
    r = _row(p, "system-helden.de")
    assert (r["gesellschafter_name"], r["gesellschafter_share_pct"]) == ("Christoph Gross", 99.97)
    assert [o.get("role") for o in register_info(r)["owners"]] == [None, None, "general partner"]
    with sqlite3.connect(p) as c:  # what the earlier rule stored is corrected
        c.execute("UPDATE company_records SET gesellschafter_name='Anette Klein', gesellschafter_share_pct=NULL")
        pipeline_db.log_activity(c, "system-helden.de", "openregister", "gesellschafter_name", None, "Anette Klein")
    assert rj.recheck_owners(p, cache_path=cache, write=True)["changed"][0][1:3] == ("Anette Klein", "Christoph Gross")
    assert _row(p, "system-helden.de")["gesellschafter_share_pct"] == 99.97


def test_a_city_has_more_than_one_postcode_region_and_a_number_can_lose_a_digit() -> None:
    """avodaq AG (80687 on the page, 81671 in the register) and GMS (HRB 2274 on the page, 22743 in the register)
    stood as "No match" though the name and the town were the same."""
    def entry(name: str, no: str, zip_: str, town: str) -> dict:
        return {"name": name, "register_type": "HRB", "register_number": no, "legal_form": "gmbh", "active": True, "address": {"postal_code": zip_, "city": town}, "company_id": no}

    two = [entry("avodaq AG", "136037", "81671", "München"), entry("avodaq AG", "82706", "20095", "Hamburg")]
    assert rj.match_company(two, ["avodaq AG"], [], "80687", "80687 München")["company_id"] == "136037"
    gms = entry("GMS GmbH German Medical Solutions", "22743", "04109", "Leipzig")
    assert rj.match_company([gms], ["GMS German Medical Solutions GmbH Leipzig"], ["HRB 2274"], "04109", "04109 Leipzig")["company_id"] == "22743"
    assert rj.match_company([gms], ["GMS German Medical Solutions GmbH Leipzig"], ["HRB 9999"], "04109", "04109 Leipzig") is None
    # two towns of one name far apart stay two towns
    far = [entry("Alpha Medizintechnik GmbH", "1", "01844", "Neustadt"), entry("Alpha Medizintechnik GmbH", "2", "23730", "Neustadt")]
    assert rj.match_company(far, ["Alpha Medizintechnik GmbH"], [], "67433", "67433 Neustadt") is None


def test_the_company_behind_a_brand_is_searched() -> None:
    row = {"impressum_name": "med|CREW – JaBa GmbH", "full_name": "med-crew.de", "domain": "med-crew.de", "field_edits": None, "hrb_number": None, "scraped_text": ""}
    assert "JaBa GmbH" in rj._queries(row)  # type: ignore[arg-type]
    row["impressum_name"] = "K-M-T Klima – Medizin – Technik GmbH"
    assert "Technik GmbH" not in rj._queries(row)  # type: ignore[arg-type]


def test_the_registered_address_replaces_a_town_without_a_street(tmp_path: Path, no_http) -> None:  # noqa: F811
    """raymedix.de stood at "Nio Color", pdv-sachsen.net at "1109 Dresden"; a typed or an Impressum town stays."""
    p, _ = _ready(tmp_path, {"owners": []})
    new = {"street": "Weyerhofstraße 68", "plz_ort": "47803 Krefeld", "city": "Krefeld"}
    with sqlite3.connect(p) as c:
        c.row_factory = sqlite3.Row
        sel = "SELECT * FROM company_records WHERE domain='system-helden.de'"
        c.execute("UPDATE company_records SET street=NULL, plz_ort='Nio Color', city='Nio Color'")
        rj._fill(c, c.execute(sel).fetchone(), new)
        r = c.execute(sel).fetchone()
        assert (r["street"], r["plz_ort"], r["city"]) == ("Weyerhofstraße 68", "47803 Krefeld", "Krefeld")
        for actor in ("roman", im.ACTOR):
            c.execute("UPDATE company_records SET street=NULL, plz_ort='Essen', city='Essen'")
            pipeline_db.log_activity(c, "system-helden.de", actor, "plz_ort", None, "Essen")
            rj._fill(c, c.execute(sel).fetchone(), new)
            assert c.execute(sel).fetchone()["plz_ort"] == "Essen"


def test_the_panel_carries_the_company_name_not_the_trade_name(tmp_path: Path, no_http) -> None:  # noqa: F811
    """Roman 14.12.2026: the title is the GmbH. "Medsolve" is run by Mendelson GmbH; a typed name stays."""
    p, _ = _ready(tmp_path, {"owners": []})
    sel = "SELECT * FROM company_records WHERE domain='system-helden.de'"
    with sqlite3.connect(p) as c:
        c.row_factory = sqlite3.Row
        for stored, want in (("Medsolve", "Mendelson GmbH"), ("MENDELSON GMBH", "Mendelson GmbH"), ("Anders GmbH", "Anders GmbH")):
            c.execute("UPDATE company_records SET full_name = ?, domain='system-helden.de'", (stored,))
            rj._company_name(c, c.execute(sel).fetchone(), {"name": "Mendelson GmbH"})
            assert c.execute(sel).fetchone()["full_name"] == want
        c.execute("UPDATE company_records SET full_name = 'Medsolve'")
        pipeline_db.log_activity(c, "system-helden.de", "roman", "full_name", None, "Medsolve")
        rj._company_name(c, c.execute(sel).fetchone(), {"name": "Mendelson GmbH"})
        assert c.execute(sel).fetchone()["full_name"] == "Medsolve"
        # Impressum and register agree against the stored name: a brand, not a company (distler.de)
        c.execute("DELETE FROM activity_log")
        c.execute("UPDATE company_records SET full_name = 'Distler Medizintechnik GmbH', impressum_name = 'KESSEL medintim GmbH', field_edits = NULL")
        rj._company_name(c, c.execute(sel).fetchone(), {"name": "KESSEL medintim GmbH"})
        assert c.execute(sel).fetchone()["full_name"] == "KESSEL medintim GmbH"
    assert im._legal_name_of("OMTEC", "OMTEC Vertriebs GmbH", "omtec.de")
    assert not im._legal_name_of("Medsolve", "Mendelson GmbH", "medsolve.de")  # the register has to confirm it


def test_undo_puts_the_ebitda_band_back() -> None:
    """The band changed and "u" said there was nothing to undo."""
    html = (Path(__file__).resolve().parents[1] / "src/pipeline/templates/dashboard_v2.html").read_text(encoding="utf-8")
    start = html.index("var P2_UNDO_FUNNEL")
    assert "'ebitda_band'" in html[start : html.index("];", start)]


def test_a_sole_trader_named_in_the_impressum_is_the_owner() -> None:
    """jonas-medizintechnik.de names "Carsten Jonas" and stood without an owner."""
    assert im._trader("Carsten Jonas", "Jonas Medizintechnik", "jonas-medizintechnik.de") == "Carsten Jonas"
    assert im._trader("Johann Roemischer", "MedizinTechnik Roemischer", "roemischer-medtech.com") == "Johann Roemischer"
    for piece in ("Smolders Medizinbedarf", "Hensler Medizintechnik", "Jonas Medizintechnik GmbH", "Max Fremd"):
        assert im._trader(piece, "Smolders Medizinbedarf", "smolders.de") is None


def test_the_company_behind_a_shared_brand_is_the_title(tmp_path: Path, no_http) -> None:  # noqa: F811
    """med-crew.de showed JaBa GmbH's owner and figures under the name of another firm of the same brand."""
    p, _ = _ready(tmp_path, {"owners": []})
    sel = "SELECT * FROM company_records WHERE domain='system-helden.de'"
    with sqlite3.connect(p) as c:
        c.row_factory = sqlite3.Row
        c.execute("UPDATE company_records SET full_name = 'Kunat IT GmbH', impressum_name = 'med|CREW – JaBa GmbH'")
        rj._company_name(c, c.execute(sel).fetchone(), {"name": "JaBa GmbH"})
        assert c.execute(sel).fetchone()["full_name"] == "JaBa GmbH"


# --- second review round, 14.12.2026
def test_a_contradicting_number_or_a_holding_next_door_is_no_match() -> None:
    def entry(name: str, no: str, zip_: str, town: str) -> dict:
        return {"name": name, "register_type": "HRB", "register_number": no, "legal_form": "gmbh", "active": True, "address": {"postal_code": zip_, "city": town}, "company_id": no}

    other = entry("Medical Service GmbH", "22222", "63450", "Hanau")
    assert rj.match_company([other], ["Medical Service GmbH"], ["HRB 11111"], "63065", "63065 Offenbach") is None
    assert rj.match_company([other], ["Medical Service GmbH"], [], "63065", "63065 Offenbach") is not None
    sister = entry("Müller Medizintechnik Holding GmbH", "3", "50667", "Köln")
    assert rj.match_company([sister], ["Müller Medizintechnik GmbH"], [], "50667", "50667 Köln") is None
    assert rj.match_company([sister], ["Müller Medizintechnik Holding GmbH"], [], "50667", "50667 Köln") is not None


def test_a_trade_name_is_no_owner() -> None:
    for n in ("Sanitätshaus Schmidt", "Medizingeräte Schmidt", "Praxisbedarf Schmidt"):
        assert im._trader(n, "Schmidt Reha", "schmidt-reha.de") is None


def test_an_undone_edit_does_not_lock_the_value(tmp_path: Path, no_http) -> None:  # noqa: F811
    p, _ = _ready(tmp_path, {"owners": []})
    sel = "SELECT * FROM company_records WHERE domain='system-helden.de'"
    with sqlite3.connect(p) as c:
        c.row_factory = sqlite3.Row
        c.execute("UPDATE company_records SET field_edits = '{}'")
        c.execute("DELETE FROM activity_log")
        pipeline_db.log_activity(c, "system-helden.de", "roman", "full_name", "bundesweit", "Foo")
        assert im.hand_edited(c.execute(sel).fetchone(), c, "full_name")
        pipeline_db.log_activity(c, "system-helden.de", "roman", "full_name", "Foo", "bundesweit")
        assert not im.hand_edited(c.execute(sel).fetchone(), c, "full_name")


def test_the_share_adds_the_direct_part_and_the_holding() -> None:
    """th-med.de: 90% through the holding and 10% directly is 100%; bursch.de: nobody has the majority."""
    from tests.test_funnel_v2138 import _block, _node

    js = _block() + """
    function rec(name, pct, owners) { return { domain: 'x.de', gesellschafter_name: name, gesellschafter_share_pct: pct, register_info: { owners: owners } }; }
    var P = function(n, p) { return { name: n, type: 'person', pct: p }; }, C = function(n, p, o) { return { name: n, type: 'company', pct: p, owners: o }; };
    var th = rec('Johann T', 90, [C('th Holding GmbH', 90, [P('Johann T', 100)]), P('Johann T', 10)]);
    var bu = rec('Johann M', 45, [C('U2 Holding GmbH', 45, [P('Johann M', 76), P('Birgit M', 24)]), C('AMEFA GmbH', 38), C('SMS AG', 17)]);
    var di = rec('Udo L', 50, [P('Udo L', 50), P('Nicole W', 50)]);
    console.log(JSON.stringify([p2OwnerTotal(th), p2NoMajority(th), p2OwnerTotal(bu), p2NoMajority(bu), p2OwnerTotal(di), p2NoMajority(di), p2View(bu).ownership, p2View(di).ownership,
      p2OnlyOwnerGap('Ownership not stated'), p2OnlyOwnerGap('Independence is inferred from founder management; shareholders are not stated'),
      p2OnlyOwnerGap('Succession and size unknown; ownership not stated'), p2OnlyOwnerGap('Ownership unclear, likely a US parent')]));
    """
    assert _node(js) == [100, False, 34.2, True, None, False, "Mixed", "Family", True, True, False, False]


def test_a_firm_is_not_its_own_owner() -> None:
    """EndoSave GmbH holds 50% of its own shares; the two partners hold 25% each."""
    own = [{"id": "DE-HRB-1", "name": "Endosave GmbH", "type": "legal_person", "percentage_share": 50}, {"id": "a", "name": "Heinz W", "type": "natural_person", "percentage_share": 25}]
    assert [o["name"] for o in rj._real_owners(own, "DE-HRB-1")] == ["Heinz W"]
    assert len(rj._real_owners(own)) == 2
    assert len(rj._real_owners(own[:1], "DE-HRB-1")) == 1


def test_a_group_behind_the_holding_is_named_and_suggests_out() -> None:
    """amtrion.de: United MedTec Holding GmbH belongs to GESCO SE (register look-through of 14.12.2026)."""
    row = {"register_status": "found", "register_json": json.dumps({"company_id": "DE-HRB-R2108-18585", "owner_reason": "group-owned: GESCO SE (listed)", "owners": [{"name": "United MedTec Holding GmbH", "type": "company", "pct": 100}]})}
    info = register_info(row)  # type: ignore[arg-type]
    assert info["group"] == "GESCO SE"
    js = (
        "var r = { domain: 'amtrion.de', gesellschafter_name: 'United MedTec Holding GmbH', register_info: " + json.dumps(info) + " }, v = p2View(r);"
        "var t = p2View(Object.assign({}, r, { gesellschafter_name: 'Anna Muster', field_edits: '{\"gesellschafter_name\": {\"by\": \"roman\"}}' }));"
        "console.log(JSON.stringify([v.ownership, v.group, v.suggestion.act, v.suggestion.why, t.ownership, p2NameKey('Demant A/S (group)') === p2NameKey('Demant A/S')]));"
    )
    assert _node(js) == ["Group", "GESCO SE", "Out", "owned by GESCO SE", "Family", True]


# --- the look-up button next to a corporate owner, 14.12.2026
def _person(name: str, pct: float, born: str = "1960-01-01") -> dict:
    return {"id": name, "name": name, "type": "natural_person", "percentage_share": pct, "natural_person": {"date_of_birth": born}}


def _sub(d: Path, name: str) -> Path:
    (d / name).mkdir()
    return d / name


def _firm_with(p: Path, owners: list[dict], **cols: object) -> None:
    with sqlite3.connect(p) as c:
        c.execute("UPDATE company_records SET register_status='found', register_json=?, is_subsidiary=NULL, gesellschafter_name='Frowein EZH GmbH'", (json.dumps({"company_id": "DE-HRA-1", "owners": owners}),))
        for k, v in cols.items():
            c.execute(f"UPDATE company_records SET {k} = ?", (v,))


def test_lookup_hangs_the_owner_under_the_company_and_names_the_person(tmp_path: Path, no_http) -> None:  # noqa: F811
    """simeonmedical.com: 50% EZH Beteiligungs GmbH, owner not known; a click asks the register."""
    p, _ = _ready(tmp_path, {"owners": []})
    cache = _cache(_sub(tmp_path, "c2"), {"owners:DE-HRB-9": {"owners": [_person("Eva Muster", 100)]}, "owners:DE-HRB-8": {"not_found": True}})
    tree = [{"name": "Frowein EZH GmbH", "type": "company", "pct": 100, "id": "DE-HRB-2", "owners": [
        {"name": "EZH Beteiligungs GmbH", "type": "company", "pct": 50, "id": "DE-HRB-9"}, {"name": "Frowein AG", "type": "company", "pct": 50, "id": "DE-HRB-8"}]}]
    _firm_with(p, tree)
    cl = OpenRegisterClient(cache_path=cache, dry_run=True)
    out = rj.lookup_owner(p, "system-helden.de", "DE-HRB-9", "EZH Beteiligungs GmbH", "chris", cl)
    assert out["found"] == "100% Eva Muster" and out["credits"] == 0
    r = _row(p, "system-helden.de")
    assert (r["gesellschafter_name"], r["is_subsidiary"], r["gesellschafter_note"]) == ("Eva Muster", 0, "owns through Frowein EZH GmbH, EZH Beteiligungs GmbH")
    assert r["gesellschafter_age"] and r["gesellschafter_age"] >= 66
    below = register_info(r)["owners"][0]["owners"]
    assert below[0]["owners"][0]["name"] == "Eva Muster" and "owners" not in below[1]
    with sqlite3.connect(p) as c:
        log = c.execute("SELECT actor, field, old_value, new_value FROM activity_log WHERE actor='chris'").fetchall()
    assert ("chris", "owner_lookup", "EZH Beteiligungs GmbH", "100% Eva Muster (0 credits)") in log
    assert ("chris", "gesellschafter_name", "Frowein EZH GmbH", "Eva Muster") in log
    # an AG without a list: the answer is kept, the button does not come back
    assert rj.lookup_owner(p, "system-helden.de", "DE-HRB-8", "Frowein AG", "chris", cl)["found"] == "no owner in the register"
    assert register_info(_row(p, "system-helden.de"))["owners"][0]["owners"][1]["looked_up"]
    # only a company of the firm's own list can be asked
    with pytest.raises(rj.LookupRefused):
        rj.lookup_owner(p, "system-helden.de", "DE-HRB-777", "Fremd GmbH", "chris", cl)


def test_lookup_keeps_a_group_and_a_typed_owner(tmp_path: Path, no_http) -> None:  # noqa: F811
    p, _ = _ready(tmp_path, {"owners": []})
    cache = _cache(_sub(tmp_path, "c3"), {"owners:DE-HRB-9": {"owners": [_person("Eva Muster", 100)]}})
    tree = [{"name": "X Holding GmbH", "type": "company", "pct": 100, "id": "DE-HRB-9"}]
    cl = OpenRegisterClient(cache_path=cache, dry_run=True)
    _firm_with(p, tree, field_edits=json.dumps({"gesellschafter_name": {"by": "roman", "at": "x"}}))
    rj.lookup_owner(p, "system-helden.de", "DE-HRB-9", "X Holding GmbH", "roman", cl)
    assert _row(p, "system-helden.de")["gesellschafter_name"] == "Frowein EZH GmbH"
    _firm_with(p, tree, field_edits=None)
    with sqlite3.connect(p) as c:
        c.execute("UPDATE company_records SET register_json = json_set(register_json, '$.owner_reason', 'group-owned: GESCO SE')")
        c.execute("DELETE FROM activity_log")
    rj.lookup_owner(p, "system-helden.de", "DE-HRB-9", "X Holding GmbH", "roman", cl)
    r = _row(p, "system-helden.de")
    assert r["gesellschafter_name"] == "Frowein EZH GmbH" and register_info(r)["owners"][0]["owners"][0]["name"] == "Eva Muster"


def test_the_owner_list_folds() -> None:
    """v4 (16.12): the owner list sits behind the Owner row on hover (Roman 16.12: "in actionable it just says 100% owner
    but there i cant hover"); a holding nobody looked behind keeps its Look up button there."""
    tpl = TPL.read_text(encoding="utf-8")
    assert "var ownerDd = tree ? '<dd class=\"finhov\"><span class=\"hov\">' + ownerHtml + '</span><div class=\"fin-pop\">' + tree + '</div></dd>'" in tpl
    js = """
    var SERVE_MODE = true; function p2Ed(r, f, shown) { return shown; }
    var P = function(n, p) { return { name: n, type: 'person', pct: p }; };
    var long = { domain: 'a.de', gesellschafter_name: 'Anna A', gesellschafter_share_pct: 60, register_info: { owners: [P('Anna A', 60), P('B B', 10), P('C C', 10), P('D D', 10), P('E E', 10)] } };
    var hold = { domain: 'b.de', gesellschafter_name: 'X Holding GmbH', gesellschafter_share_pct: 100, register_info: { owners: [{ name: 'X Holding GmbH', id: 'DE-HRB-1', type: 'company', pct: 100 }] } };
    var a = [(p2OwnerTree(long, p2View(long)).match(/class="node"/g) || []).length, /data-lookup="DE-HRB-1"/.test(p2OwnerTree(hold, p2View(hold)))];
    a.push(/Look up/.test(p2LookupBtn({ name: 'Demant A/S' })), /Look up/.test(p2LookupBtn({ name: 'Frowein & Co. Beteiligungs AG', id: 'DE-HRB-1' })), /Look up/.test(p2LookupBtn({ name: 'Muster AG & Co. KG', id: 'DE-HRA-1' })));
    console.log(JSON.stringify(a));
    """
    assert _node(js) == [5, True, False, False, True]


def test_the_server_modules_import_with_the_packages_of_the_server() -> None:
    """The look-up worked on the laptop and failed on Fly: enrich imported bs4, which requirements-prod.txt does not have."""
    import subprocess
    import sys as _sys

    root = Path(__file__).resolve().parents[1]
    have = {m.group(1).lower() for m in re.finditer(r"(?m)^([A-Za-z0-9_-]+)", (root / "requirements-prod.txt").read_text(encoding="utf-8"))}
    assert "httpx" in have and "beautifulsoup4" not in have
    code = (
        "import sys\n"
        "class No:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in ('bs4', 'lxml', 'playwright', 'openai', 'anthropic', 'rapidfuzz', 'click', 'selenium', 'pypdf', 'docx'): raise ModuleNotFoundError(name)\n"
        "sys.meta_path.insert(0, No())\n"
        "import src.pipeline.dashboard, src.pipeline.register_job, src.pipeline.openregister_client, src.pipeline.contact_job, src.pipeline.imprint\n"
        "print('ok')"
    )
    out = subprocess.run([_sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=120)
    assert out.stdout.strip() == "ok", out.stderr[-600:]


def test_a_foreign_company_is_no_family() -> None:
    """A/S, S.A.S, B.V., Limited, Stiftung and the long form of GmbH showed as Family with the suggestion to call."""
    firms = ["Demant A/S", "Jiliti S.A.S", "Sequotech SA", "Skills Med Europe B.V.", "Firma All Modul Health IT BV", "Nanos Medical (Shanghai) Limited", "5IVE STIFTUNG",
             "S.M.I. MEDICAL S.R.L.", "Euronda S.P.A.", "Ccs Life Systems, Llc", "FF Fémfeldolgozó ZRT", "WEBSINGER GESELLSCHAFT M.B.H.",
             "MMM Münchener Medizin Mechanik Gesellschaft mit beschränkter Haftung"]
    people = ["Sabine Abel", "Maria Rosa", "Jan Oyen", "Eva Sass", "Klaus Boysen", "Anna Spa\u00dfmann", "Nils Nove", "Lea Sa\u00df", "Erbengemeinschaft nach Manfred M"]
    js = "console.log(JSON.stringify(" + json.dumps(firms + people) + ".map(function(n) { return p2View({ domain: 'x.de', gesellschafter_name: n }).ownership; })));"
    assert _node(js) == ["Holding"] * len(firms) + ["Family"] * len(people)

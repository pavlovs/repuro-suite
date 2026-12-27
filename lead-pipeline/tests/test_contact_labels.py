"""Roman 27.12.2026: "Why is there no filter to look for personal mails: Mail (general / personal)", "Same for phone -
switchboard vs personal phone needs a check", "How do I know which companies got enriched with LUSHA? where you looked up
the information from openregister", "should rather be confirmed or unverified"."""

import json
import sqlite3
from pathlib import Path

import pytest

from src.pipeline import db as pipeline_db
from src.pipeline.dashboard import PHASE2_FIELDS, _load_data, lusha_found, lusha_state, register_info, site_phone
from tests.test_funnel_v2138 import _node
from tests.test_m42_taxo_v2 import db  # noqa: F401
from tests.test_v2157 import _fns

ACTOR = "function actorLabel(a) { return a === 'roman' ? 'Roman' : a === 'chris' ? 'Chris' : a; }"


def _phone(**r: object) -> list | None:
    r = {"domain": "x.de", "full_name": "X GmbH", **r}
    if isinstance(r.get("contact_route_detail"), dict):
        r["contact_route_detail"] = json.dumps(r["contact_route_detail"])
    return _node(ACTOR + f"var i = p2PhoneInfo({json.dumps(r)}); console.log(JSON.stringify(i && [i.n, i.k]));")


# --- which number is shown, and what it is
@pytest.mark.parametrize("rec,want", [
    # the person's own line from the contact search beats an imported number; a typed one beats both
    (dict(gf_phone="030 7654321", contact_route_detail={"phone": "+49 30 1234567", "phone_kind": "direct", "phone_url": "u"}), ["+49 30 1234567", "ok"]),
    (dict(gf_phone="030 7654321", contact_prov={"gf_phone": "chris"}, contact_route_detail={"phone": "+49 30 1234567", "phone_kind": "direct", "phone_url": "u"}), ["030 7654321", "ok"]),
    # amtrion.de: a typed extension stays personal; a typed "-0" or the imprint's own number is the switchboard
    (dict(gf_phone="+49 5731 7607-63", contact_prov={"gf_phone": "roman"}, owner_phone="+49 5731 7607-0", owner_phone_kind="switchboard"), ["+49 5731 7607-63", "ok"]),
    (dict(gf_phone="+49 5731 7607-0", contact_prov={"gf_phone": "roman"}), ["+49 5731 7607-0", "sw"]),
    (dict(gf_phone="05731 76070", contact_prov={"gf_phone": "roman"}, owner_phone="+49 5731 76070", owner_phone_kind="switchboard"), ["05731 76070", "sw"]),
    # an imported number that also stands on the website as the firm's is the switchboard
    (dict(gf_phone="030 1234567", site_phone="+49 (0)30 1234567"), ["030 1234567", "sw"]),
    # a number cut off after its area code never shows; the contact search's full one does, else none
    (dict(owner_phone="+49421", owner_phone_kind="switchboard", contact_route_detail={"phone": "+49 421 5578010", "phone_kind": "switchboard"}), ["+49 421 5578010", "sw"]),
    (dict(owner_phone="+49421", owner_phone_kind="switchboard"), None),
    (dict(owner_phone="+49421", site_phone="0421 5578010"), ["0421 5578010", "sw"]),
    # a mobile is nobody's switchboard: whose it is stays open
    (dict(owner_phone="+491701234567", owner_phone_kind="switchboard"), ["+491701234567", "un"]),
    # the same number is longer on their website: the stored one was cut off
    (dict(gf_phone="0421 55780", site_phone="0421 5578010"), ["0421 5578010", "sw"]),
    (dict(owner_phone="+4942155780", owner_phone_kind="switchboard", site_phone="0421 5578010"), ["0421 5578010", "sw"]),
    # two numbers in one field: the first; a foreign number counts with its country code
    (dict(gf_phone="030 1234567 / 0171 1234567"), ["030 1234567", "un"]),
    (dict(gf_phone="+43 4272 93082240"), ["+43 4272 93082240", "un"]),
    # Lusha's line stays when a later contact search finds the switchboard only
    (dict(owner_phone="+49 170 3100197", owner_phone_kind="direct", contact_source="phone: Lusha (mobile) (direct)", contact_route_detail={"phone": "+49 2131 40080", "phone_kind": "switchboard"}), ["+49 170 3100197", "un"]),
])
def test_which_phone_a_firm_shows(rec: dict, want: list | None) -> None:
    assert _phone(**rec) == want


@pytest.mark.parametrize("text,want", [
    ("Telefon: +49 (0) 421 \u2013 55 78 01 0 Fax", "+49 (0) 421 \u2013 55 78 01 0"),
    ("Tel.: 0361\xa0555\xa0888\xa00", "0361 555 888 0"),
    ("Tel. 030 12 34 Zentrale, Telefon 030 1234567", "030 1234567"),
    ("Telefon 0421 55", None),
    # a second number, opening hours or the postcode behind it are no part of the number; an extension is
    ("Telefon: 0421 557801 \u2013 24h Service", "0421 557801"),
    ("Tel. 0421 55780\xa028195 Bremen", "0421 55780"),
    ("Telefon 030 1234567 \u2013 0171 2345678", "030 1234567"),
    ("Tel. 0421 557801 \u2013 0 Fax", "0421 557801 \u2013 0"),
    ("", None),
])
def test_the_website_number_is_whole_or_none(text: str, want: str | None) -> None:
    assert site_phone(text) == want


FOUND = "found on a page"


@pytest.mark.parametrize("rec,want", [
    (dict(owner_email="e.roth@x.de", contact_confidence=FOUND), ["e.roth@x.de", "ok"]),
    # stored by an earlier search that could not test it, or without a word on it: nobody confirmed it
    (dict(owner_email="e.roth@x.de", contact_confidence="pattern, not verifiable (catch-all)"), ["e.roth@x.de", "un"]),
    (dict(owner_email="e.roth@x.de"), ["e.roth@x.de", "un"]),
    # the last search found another one than the stored one, or a personal one beside the stored general one
    (dict(owner_email="e.roth@alt.de", contact_confidence=FOUND, contact_route_detail={"email": "eva.roth@x.de"}), ["eva.roth@x.de", "ok"]),
    (dict(owner_email="info@x.de", contact_confidence="found in Lusha (A)", contact_route_detail={"email": "e.roth@x.de"}), ["e.roth@x.de", "un"]),
    # a general address somebody typed beats an unconfirmed one, never a confirmed one (Roman 16.12: "you can ignore info@")
    (dict(gf_email="info@x.de", contact_prov={"gf_email": "roman"}, contact_route_detail={"guess": {"email": "e.roth@x.de"}}), ["info@x.de", "gen"]),
    (dict(gf_email="info@x.de", contact_prov={"gf_email": "roman"}, owner_email="e.roth@x.de", contact_confidence="found in Lusha (A)"), ["info@x.de", "gen"]),
    (dict(gf_email="info@x.de", contact_prov={"gf_email": "roman"}, owner_email="e.roth@x.de", contact_confidence=FOUND), ["e.roth@x.de", "ok"]),
])
def test_which_mail_a_firm_shows(rec: dict, want: list) -> None:
    rec = {"domain": "x.de", "full_name": "X GmbH", "gf_name": "Eva Roth", **rec}
    if "contact_route_detail" in rec:
        rec["contact_route_detail"] = json.dumps(rec["contact_route_detail"])
    got = _node(ACTOR + _fns("p2Translit") + f"var r = {json.dumps(rec)}, i = p2MailInfo(r); console.log(JSON.stringify(i && [i.m, i.k]));")
    assert got == want


# --- the filters
def test_phone_and_mail_filter_by_what_the_panel_says() -> None:
    own = json.dumps({"phone": "+49 30 1234567", "phone_kind": "direct", "phone_url": "u"})
    recs = [
        {"domain": "own.de", "contact_route_detail": own, "owner_email": "e.roth@own.de", "contact_confidence": "found on a page", "gf_name": "Eva Roth"},
        {"domain": "sw.de", "owner_phone": "+49 30 7654321", "owner_phone_kind": "switchboard", "gf_email": "info@sw.de"},
        {"domain": "imp.de", "gf_phone": "030 7654321", "gf_email": "e.roth@imp.de"},
        {"domain": "built.de", "contact_route_detail": json.dumps({"guess": {"email": "e.roth@built.de", "label": "Guess, not verifiable (catch-all)"}})},
        {"domain": "no.de"},
    ]
    recs = [{"review_set": "S", "review_decision": "enrich", "act_decision": "call", "full_name": r["domain"], **r} for r in recs]
    got = _node(
        ACTOR + _fns("p2Translit") + f"DATA.records = {json.dumps(recs)}; pf.batch = 'S'; pf.stage = 'actionable'; var o = {{}};"
        "[['ph', ['ok', 'un', 'sw', 'none']], ['ml', ['ok', 'un', 'gen', 'none']]].forEach(function(f) { f[1].forEach(function(k) { pf.f = {}; pf.f[f[0]] = [k]; o[f[0] + ' ' + k] = p2Rows('actionable').map(function(r) { return r.domain; }).sort(); }); });"
        "console.log(JSON.stringify(o));"
    )
    assert got == {
        "ph ok": ["own.de"], "ph un": ["imp.de"], "ph sw": ["sw.de"], "ph none": ["built.de", "no.de"],
        "ml ok": ["own.de"], "ml un": ["built.de", "imp.de"], "ml gen": ["sw.de"], "ml none": ["no.de"],
    }


LOOKS = [
    {"domain": "l.de", "lusha": {"at": "2026-12-17T10:00:00", "found": ["phone"]}, "contact_route": "Own line", "contact_checked_at": "2026-12-17T09:00:00",
     "gesellschafter_name": "Eva Roth", "register_info": {"at": "2026-12-11T08:00:00"}},
    {"domain": "n.de", "lusha": {"at": "2026-12-17T10:00:00", "found": []}, "contact_route": "Switchboard only", "contact_checked_at": "2026-12-17T09:00:00", "enriched_at": "2026-12-11T08:00:00"},
    {"domain": "w.de", "contact_route": "Switchboard only", "contact_checked_at": "2026-12-16T09:00:00", "gesellschafter_name": "Roth Holding GmbH", "register_info": {"at": "2026-03-20"}},
    {"domain": "o.de", "gesellschafter_name": "Eva Roth"},  # an owner from an old list: OpenRegister was never asked
]


def test_who_was_looked_up_where() -> None:
    got = _node(
        _fns("p2LookRow") + f"var R = {json.dumps([{'review_set': 'S', 'review_decision': 'enrich', **r} for r in LOOKS])};"
        "console.log(JSON.stringify(R.map(function(r) { return [P2_F.cs(r), P2_F.reg(r), p2LookRow(r).replace(/<[^>]+>/g, '')]; })));"
    )
    assert got == [
        [["lusha"], ["found"], "Looked upOpenRegister 11.12.26, website 17.12.26, Lusha 17.12.26 (phone)"],
        [["lushano"], ["nomatch"], "Looked upOpenRegister 11.12.26 (not found), website 17.12.26, Lusha 17.12.26 (nothing usable)"],
        [["web"], ["found", "holding"], "Looked upOpenRegister 20.03.26, website 16.12.26"],
        [[""], [""], ""],
    ]


# --- what the server sends for it
def test_lusha_is_read_from_its_call_log(db: Path) -> None:  # noqa: F811
    with pipeline_db.get_connection(db) as c:
        assert lusha_state(c) == {}  # no lookup was ever paid: no table, no error
        c.execute("CREATE TABLE lusha_calls (domain TEXT, at TEXT)")
        c.executemany("INSERT INTO lusha_calls VALUES (?, ?)", [("dealer.de", "2026-12-16T10:00:00"), ("dealer.de", "2026-12-17T10:00:00")])
        c.execute("UPDATE company_records SET contact_confidence = 'found in Lusha (A+)' WHERE domain = 'dealer.de'")
    recs = {r["domain"]: r for r in _load_data(db)["records"]}
    assert recs["dealer.de"]["lusha"] == {"at": "2026-12-17T10:00:00", "found": ["mail"]} and "lusha" not in recs["other.de"]
    assert "lusha" in PHASE2_FIELDS  # Chris sees it too


@pytest.mark.parametrize("rec,want", [
    ({"contact_source": "phone: Lusha (mobile)"}, ["phone"]),
    ({"contact_route_detail": '{"phone_kind": "direct"}', "contact_confidence": "found in Lusha (A)"}, ["mail", "phone"]),
    ({"contact_route_detail": '{"phone_kind": "direct", "phone_url": "https://x.de/team"}'}, []),  # their website gave the line
    ({"contact_route_detail": "[1]"}, []), ({"contact_route_detail": "{broken"}, []), ({}, []),
])
def test_what_lusha_gave(rec: dict, want: list) -> None:
    assert lusha_found(rec) == want


def test_the_register_lookup_carries_its_date(db: Path) -> None:  # noqa: F811
    with pipeline_db.get_connection(db) as c:
        c.execute("UPDATE company_records SET register_json = ? WHERE domain = 'dealer.de'", (json.dumps({"fetched_at": "2026-12-11T08:00:00"}),))
        c.row_factory = sqlite3.Row
        assert register_info(c.execute("SELECT * FROM company_records WHERE domain = 'dealer.de'").fetchone())["at"] == "2026-12-11T08:00:00"


# --- whose number and address it is: the person row names that one (endorepair.de showed Nicole Wildmann over Udo Landsberg's mail)
@pytest.mark.parametrize("rec,want", [
    (dict(gf_name="Nicole Wildmann", contact_name="Udo Landsberg", contact_role="Owner", contact_confidence="found on a page", contact_route_detail={"name": "Udo Landsberg", "email": "u.landsberg@x.de"}), ["Udo Landsberg", "owner"]),
    (dict(gf_name="Patrick Wolff", contact_name="Jens Mascher", contact_role="Owner", contact_route_detail={"name": "Jens Mascher", "guess": {"email": "j.mascher@x.de"}}), ["Jens Mascher", "owner"]),
    # two people of one family name: the contact search says whose address it is
    (dict(gf_name="Bernd Schindler", contact_name="Siegfried Schindler", contact_role="Owner", contact_route_detail={"name": "Siegfried Schindler", "guess": {"email": "siegfried.schindler@x.de"}}), ["Siegfried Schindler", "owner"]),
    # an own line without a personal mail is the search's person too
    (dict(gf_name="Petro Mirci", gf_email="info@x.de", contact_name="Giovanni Mirci", contact_role="Owner", contact_route_detail={"name": "Giovanni Mirci", "phone": "+49 170 1234567", "phone_kind": "direct", "phone_url": "u"}), ["Giovanni Mirci", "owner"]),
    # a general inbox and the switchboard belong to nobody: the managing director, as before
    (dict(gf_name="Eva Roth", gf_email="info@x.de", contact_name="Jan Kern", contact_role="Owner", contact_route_detail={"name": "Jan Kern", "phone": "+49 30 1234567", "phone_kind": "switchboard"}), ["Eva Roth", "managing director"]),
    # the managing director who owns the firm is the owner
    (dict(gf_name="Eva Roth", gesellschafter_name="Eva Roth", gesellschafter_share_pct=100), ["Eva Roth", "owner"]),
    # a mail typed by us names the managing director
    (dict(gf_name="Eva Roth", gf_email="e.roth@x.de", contact_prov={"gf_email": "chris"}, contact_name="Jan Kern", contact_role="Owner"), ["Eva Roth", "managing director"]),
    ({}, ["", ""]),
])
def test_the_person_is_whose_address_it_is(rec: dict, want: list) -> None:
    r = {"domain": "x.de", "full_name": "X GmbH", **rec}
    if isinstance(r.get("contact_route_detail"), dict):
        r["contact_route_detail"] = json.dumps(r["contact_route_detail"])
    got = _node(ACTOR + _fns("p2Translit", "p2Person") + f"var r = {json.dumps(r)}, v = p2View(r), w = p2Person(r, v, p2MailInfo(r, v), p2PhoneInfo(r)); console.log(JSON.stringify([w.name, w.role]));")
    assert got == want

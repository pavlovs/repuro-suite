"""v2.1.42 (Roman 14.12.2026, evening): the priority is set at Enriched and Actionable and groups both lists; the list
filters by the flags under the firm's name (size, ownership, contact)."""

import json
from pathlib import Path

from tests.test_funnel_v2138 import _node, _node_undo
from tests.test_m42_taxo_v2 import _patch, _row, csv_file, db, server  # noqa: F401

RECS = [
    {"domain": "a.de", "full_name": "A", "prio_v2": "2 Add-on", "ma_count": 6, "gesellschafter_name": "Eva Muster", "gf_phone": "030 1"},
    {"domain": "b.de", "full_name": "B", "prio_v2": "1 Platform", "ma_count": 40, "gesellschafter_name": "Muster Holding GmbH", "gf_email": "info@b.de"},
    {"domain": "c.de", "full_name": "C", "prio_v2": "3 Review", "ma_count": 3, "gesellschafter_name": "Jan Muster"},
    {"domain": "d.de", "full_name": "D", "prio_v2": "1 Platform", "gesellschafter_name": "Jan Muster", "is_pe_backed": 1},
]
RECS = [
    {"review_set": "S", "review_decision": "enrich", "register_status": "found", "register_json": "{}", "klass_segment": "DEV", "klass_role": "SER", **r} for r in RECS
]
SETUP = "DATA.records = " + json.dumps(RECS) + "; pf.batch = 'S'; p2RegIn = function() { return true; }; function doms(id) { return p2Rows(id).map(function(r) { return r.domain; }); }"


def test_the_list_is_ordered_by_priority_and_a_changed_firm_keeps_its_place_until_the_next_is_opened() -> None:
    got = _node_undo(
        SETUP + "pf.stage = 'enriched'; p2Select('b.de'); var out = { start: doms('enriched') };"
        "p2SetPrio(DATA.records[1], '3 Review'); out.held = doms('enriched'); out.set = DATA.records[1].prio_v2;"
        "p2Select('d.de'); out.left = doms('enriched'); p2Undo(); out.undone = [DATA.records[1].prio_v2].concat(doms('enriched'));"
        "pf.sort = 'name'; out.name = doms('enriched'); console.log(JSON.stringify(out));"
    )
    assert got["start"] == ["b.de", "d.de", "a.de", "c.de"]
    assert got["held"] == got["start"] and got["set"] == "3 Review"
    assert got["left"] == ["d.de", "a.de", "b.de", "c.de"]
    assert got["undone"] == ["1 Platform", "b.de", "d.de", "a.de", "c.de"]
    assert got["name"] == ["a.de", "b.de", "c.de", "d.de"]


def test_the_priority_row_marks_the_stored_word_and_offers_none_for_an_out_firm() -> None:
    got = _node(
        "console.log(JSON.stringify([p2PrioRow({ prio_v2: '2 Add-on' }), p2PrioRow({ prio_v2: '4 Out' }), p2PrioRow({}), p2PrioRow({ prio_v2: '3 Review', review_decision: 'out' })]));"
    )
    assert got[0].count("<button") == 3 and 'class="on" data-prio-set="2 Add-on"' in got[0] and got[0].count('"on"') == 1
    assert "<button" not in got[1] and "4 Out" in got[1]
    assert got[2].count("<button") == 3 and '"on"' not in got[2]
    assert "<button" not in got[3]  # a 2025 batch firm set Out keeps its priority in the database


def test_the_list_filters_by_the_flags_under_the_name() -> None:
    """v2.1.49 (Roman 15.12): staff in brackets replaces the size filter ("Platform 20-150 is too wide"),
    and the list filters by Call or Mail; ownership and contact filter by the flags under the name."""
    got = _node(
        SETUP + "var out = {}; [['staff', 's1'], ['staff', 's2'], ['staff', 's3'], ['staff', 'none'], ['own', 'Holding (owner unknown)'], ['own', 'PE-owned'], ['contact', 'General inbox only'], ['contact', 'None']]"
        ".forEach(function(x) { pf.f = {}; pf.f[x[0]] = [x[1]]; out[x[1]] = doms('enriched'); });"
        "pf.f = { staff: ['s1', 's2'], own: ['Family'] }; out.both = doms('enriched'); out.on = p2FilterOn();"
        "pf.f = { size: ['Too small'] }; out.oldsize = doms('enriched'); out.oldon = p2FilterOn();"
        "DATA.records[0].act_decision = 'mail'; DATA.records[1].act_decision = 'call';"
        "pf.f = { act: ['mail'] }; out.mail = doms('actionable'); pf.f = { act: ['call', 'mail'] }; out.callmail = doms('actionable'); pf.f = { act: [''] }; out.undecided = doms('enriched');"
        "pf.f = {};"
        "out.same = DATA.records.every(function(r) { var v = p2View(r), x = p2Flags(v, true), h = p2FlagRow(v, true, ''); return ['size', 'own', 'contact'].every(function(k) { return h.indexOf('</span>' + x[k][0] + '</span>') > 0; }); });"
        "console.log(JSON.stringify(out));"
    )
    assert got["s1"] == ["c.de"] and got["s2"] == ["a.de"] and got["s3"] == ["b.de"] and got["none"] == ["d.de"]
    assert got["Holding (owner unknown)"] == ["b.de"] and got["PE-owned"] == ["d.de"]
    assert got["General inbox only"] == ["b.de"] and got["None"] == ["d.de", "c.de"]
    assert got["both"] == ["a.de", "c.de"] and got["on"] is True
    assert got["mail"] == ["a.de"] and sorted(got["callmail"]) == ["a.de", "b.de"] and sorted(got["undecided"]) == ["c.de", "d.de"]
    assert len(got["oldsize"]) == 4 and got["oldon"] is False  # a size filter stored before v2.1.49 no longer filters
    assert got["same"] is True  # the size chip under the name still says the same word as before


def test_a_priority_changes_nothing_else_and_never_reopens_an_out_firm(server: str, db: Path) -> None:  # noqa: F811
    _patch(server, "www.service.de", {"review_decision": "enrich", "act_decision": "call"})
    with_codes = _row(db, "www.service.de")
    st, body = _patch(server, "www.service.de", {"prio_v2": "3 Review"})
    r = _row(db, "www.service.de")
    assert st == 200 and (r["prio_v2"], r["prio_v2_hand"]) == ("3 Review", 1)
    same = ("review_decision", "act_decision", "klass_segment", "klass_role", "taxo2_set_by", "taxo2_set_at", "out_reason")
    assert [r[k] for k in same] == [with_codes[k] for k in same]
    # someone sets it Out; a page that still shows the buttons sends a priority
    assert _patch(server, "www.service.de", {"review_decision": "out"})[0] == 200
    out = _row(db, "www.service.de")
    st, body = _patch(server, "www.service.de", {"prio_v2": "1 Platform"})
    r = _row(db, "www.service.de")
    assert st == 400 and [r[k] for k in (*same, "prio_v2")] == [out[k] for k in (*same, "prio_v2")]


def test_undo_of_a_priority_leaves_what_someone_else_decided_since() -> None:
    got = _node_undo(
        SETUP + "var sent = null; SERVE_MODE = true; pf.stage = 'enriched'; p2Select('a.de'); var r = DATA.records[0]; p2SetPrio(r, '3 Review');"
        "r.act_decision = 'call'; r.manual_note = 'Chris'; patchCompany = function(d, u) { sent = u; return Promise.resolve({}); }; p2Undo();"
        "console.log(JSON.stringify({ sent: sent, r: [r.prio_v2, r.act_decision, r.manual_note] }));"
    )
    assert got["sent"] == {"prio_v2": "2 Add-on", "restore_prio_v2_hand": 0}
    assert got["r"] == ["2 Add-on", "call", "Chris"]


def test_company_forms_and_surnames_that_look_like_one() -> None:
    firms = ["Muster Familienstiftung", "Muster Privatstiftung", "Muster GesmbH", "Muster Ges.m.b.H.", "Foo ApS", "Foo AS", "Foo OHG", "Foo GbR", "Foo eG", "Foo Corp.",
             "Foo Holdings", "Foo d.o.o.", "Foo Sp. z o.o.", "Foo Oy"]
    people = ["Eva Sas", "Jan Sa", "Jan B\u00f6se", "Anna Spa", "Karl Ab", "Dr. Uwe Stifter", "Sven Holdinger"]
    js = "console.log(JSON.stringify(" + json.dumps(firms + people) + ".map(function(n) { return p2View({ domain: 'x.de', gesellschafter_name: n }).ownership; })));"
    assert _node(js) == ["Holding"] * len(firms) + ["Family"] * len(people)

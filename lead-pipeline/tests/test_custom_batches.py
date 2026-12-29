"""Batches out of the Funnel analysis (Roman 27.12.2026): "we need to be able to build custom batches out of it to add so
that we can look at ONLY those", as a fixed list that keeps the firms' stage and old batch. And the rule he set the same
day: "if something is out it should not count as actionable", a firm that said no "counts as Lost / Out"."""

import json
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from src.pipeline import db as pipeline_db
from src.pipeline.dashboard import _load_data, _phase2_payload
from tests.test_funnel_v2138 import _node
from tests.test_m42_taxo_v2 import _patch, csv_file, db, server  # noqa: F401
from tests.test_today_view import _r
from tests.test_v2157 import _fns, _saves


def _call(base: str, method: str, rest: str = "", body: object = None, user: str | None = None) -> tuple[int, dict]:
    head = {"Content-Type": "application/json", **({"X-Remote-User": user} if user else {})}
    req = urllib.request.Request(f"{base}/api/custom-batches{rest}?actor=roman", data=json.dumps(body or {}).encode(), method=method, headers=head)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


# --- saving, adding, deleting
def test_a_batch_is_saved_grows_and_goes_and_the_firms_stay(server: str, db: Path) -> None:  # noqa: F811
    before = {r["domain"]: r["review_set"] for r in _load_data(db)["records"]}
    st, one = _call(server, "POST", body={"name": "  Fit 4   Call ", "domains": ["dealer.de", "www.service.de", "dealer.de"]}, user="roman")
    assert st == 200 and one["added"] == 2
    assert [(b["name"], b["by"], b["domains"]) for b in one["batches"]] == [("Fit 4 Call", "roman", ["dealer.de", "www.service.de"])]
    # Chris sees it, adds to it from another cut, and what is in it already counts once
    st, two = _call(server, "POST", f"/{one['id']}", {"domains": ["dealer.de", "other.de"]}, user="chris")
    assert st == 200 and two["added"] == 1 and two["batches"][0]["domains"] == ["dealer.de", "www.service.de", "other.de"]
    data = _load_data(db)
    assert data["batches"] == two["batches"] == _phase2_payload(data, {})["batches"]
    assert {r["domain"]: r["review_set"] for r in data["records"]} == before  # the firms keep their old batch
    st, gone = _call(server, "DELETE", f"/{one['id']}", user="chris")
    assert st == 200 and gone["batches"] == [] and _load_data(db)["batches"] == []
    with sqlite3.connect(db) as c:  # marked, never erased: who deleted it, and the firms it held
        assert c.execute("SELECT deleted_by FROM custom_batches").fetchall() == [("chris",)]
        assert c.execute("SELECT COUNT(*) FROM custom_batch_firms").fetchone() == (3,)
    assert _call(server, "POST", body={"name": "fit 4 call", "domains": ["dealer.de"]})[0] == 200  # the name is free again


def test_what_cannot_be_saved_says_why_and_saves_nothing(server: str, db: Path) -> None:  # noqa: F811
    assert _call(server, "POST", body={"name": "Mine", "domains": ["dealer.de"]})[0] == 200
    for rest, body, want in (
        ("", {"name": "MINE", "domains": ["other.de"]}, 409),
        ("", {"name": "", "domains": ["other.de"]}, 400),
        ("", {"name": "x" * 61, "domains": ["other.de"]}, 400),
        ("", {"name": "Empty", "domains": []}, 400),
        ("", {"name": "Not a list", "domains": "other.de"}, 400),
        ("", {"name": "Not on the list", "domains": ["other.de", "noset.de"]}, 400),
        ("/99", {"domains": ["other.de"]}, 404),
        ("/x", {"domains": ["other.de"]}, 404),
    ):
        st, got = _call(server, "POST", rest, body)
        assert st == want and got["error"], (rest, body, st)
    assert _call(server, "DELETE", "")[0] == 404 and _call(server, "DELETE", "/99")[0] == 404
    assert [(b["name"], b["domains"]) for b in _load_data(db)["batches"]] == [("Mine", ["dealer.de"])]


def test_a_batch_never_blocks_the_page(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    with sqlite3.connect(db) as c:
        c.execute("DROP TABLE custom_batches")
    assert _load_data(db)["batches"] == []  # the load creates it again

    def broken(_: object) -> list:
        raise sqlite3.OperationalError("no such table: custom_batches")

    monkeypatch.setattr(pipeline_db, "custom_batches", broken)
    got = _load_data(db)
    assert got["batches"] == [] and got["records"]


def test_a_firm_taken_off_the_lists_leaves_the_batch(server: str, db: Path) -> None:  # noqa: F811
    assert _call(server, "POST", "", {"name": "Two", "domains": ["dealer.de", "other.de"]})[0] == 200
    with sqlite3.connect(db) as c:
        c.execute("UPDATE company_records SET review_set = NULL WHERE domain = 'other.de'")
    assert _load_data(db)["batches"][0]["domains"] == ["dealer.de"]


def test_a_data_load_that_started_earlier_keeps_the_saved_batch() -> None:
    got = _saves(
        "DATA.batches = []; p2LocalSaves = []; p2BatchSaved = { at: 100, list: [{ id: 7, name: 'New', domains: [] }] };"
        "p2MergeLocal(50); var o = [DATA.batches.length]; DATA.batches = []; p2MergeLocal(150); o.push(DATA.batches.length); console.log(JSON.stringify(o));"
    )
    assert got == [1, 0]


# --- picking one
def test_a_picked_batch_shows_only_its_firms_on_every_stage() -> None:
    got = _node(
        "DATA.records = [['a.de', 'S', ''], ['b.de', 'S', 'enrich'], ['c.de', 'T', 'enrich'], ['d.de', 'T', 'out']].map(function(x) { return { domain: x[0], full_name: x[0], review_set: x[1], review_decision: x[2], act_decision: x[0] === 'c.de' ? 'call' : '' }; });"
        "DATA.batches = [{ id: 7, name: 'Fit 4', domains: ['b.de', 'c.de', 'd.de', 'gone.de'] }];"
        "function t() { return ['longlist', 'enriched', 'actionable'].map(function(s) { return p2Tally(s).all; }); }"
        "var o = { all: t() }; pf.batch = ['b:7']; o.mine = t(); o.label = p2SetLabel(); o.option = p2SetOption('b:7');"
        "pf.batch = ['b:7', 'S']; o.both = t(); pf.batch = ['b:8']; o.deleted = [p2SetLabel(), t()]; o.ids = p2SetIds(); console.log(JSON.stringify(o));"
    )
    assert got["all"] == [4, 2, 1] and got["mine"] == [3, 2, 1] and got["both"] == [4, 2, 1]
    assert got["label"] == "Fit 4" and got["option"].startswith("Fit 4 (") and got["ids"] == ["b:7", "S", "T"]
    assert got["deleted"] == ["All batches", [4, 2, 1]]  # a batch the other person deleted: every firm again


def test_a_picked_batch_opens_where_its_firms_are() -> None:
    """All 7 firms of a batch were Actionable, the page stayed on Enriched and showed nothing (fresh reader, 27.12)."""
    got = _node(
        _fns("p2LandBatch") + "function p2Persist() {}"
        "DATA.records = [['a.de', 'S', 'enrich', ''], ['b.de', 'S', 'enrich', 'call'], ['c.de', 'S', 'enrich', 'mail'], ['d.de', 'S', '', ''], ['o.de', 'S', 'out', '']].map(function(x) { return { domain: x[0], full_name: x[0], review_set: x[1], review_decision: x[2], act_decision: x[3] }; });"
        "DATA.batches = [{ id: 1, name: 'A', domains: ['b.de', 'c.de', 'd.de'] }, { id: 2, name: 'B', domains: ['a.de', 'b.de'] }, { id: 3, name: 'C', domains: ['o.de'] }];"
        "function land(b, s) { pf.batch = b; pf.stage = s; p2LandBatch(); return pf.stage; }"
        "console.log(JSON.stringify([land(['b:1'], 'enriched'), land(['b:2'], 'enriched'), land(['b:3'], 'enriched'), land(P2_ALL, 'actionable')]));"
    )
    assert got == ["actionable", "enriched", "longlist", "actionable"]


# --- Out and Lost
LEFT = [
    _r("todo.de", review_decision="enrich", act_decision="call"),
    _r("out.de", review_decision="out", act_decision="call"),  # put Out from Actionable
    _r("no.de", review_decision="enrich", act_decision="call", outreach_status="declined"),
    _r("outlater.de", review_decision="out", outreach_status="contact"),
    _r("talk.de", review_decision="enrich", act_decision="call", outreach_status="contact"),
]
LOG = {d: [{"id": i, "at": "2026-12-15T10:00:00", "channel": "Call", "result": "Reached"}] for i, d in enumerate(("no.de", "outlater.de", "talk.de"), 1)}


def test_out_and_lost_firms_count_on_no_later_stage() -> None:
    got = _node(
        f"DATA.records = {json.dumps(LEFT)}; DATA.contact_log = {json.dumps(LOG)}; pf.batch = P2_ALL;"
        "var o = {}; ['longlist', 'enriched', 'actionable', 'crm'].forEach(function(s) { o[s] = DATA.records.filter(function(r) { return p2Entered(s, r); }).map(function(r) { return r.domain; }); });"
        "o.rows = p2StageAll('actionable').map(function(r) { return r.domain; }); o.fell = DATA.records.map(p2Fell); console.log(JSON.stringify(o));"
    )
    assert got["longlist"] == [r["domain"] for r in LEFT]
    assert got["enriched"] == got["actionable"] == ["todo.de", "talk.de"] and got["crm"] == ["talk.de"]
    assert got["rows"] == ["todo.de"] and got["fell"] == ["", "out", "lost", "out", ""]


def test_a_firm_put_out_keeps_no_call_or_mail(server: str, db: Path) -> None:  # noqa: F811
    assert _patch(server, "dealer.de", {"review_decision": "enrich"})[0] == 200
    assert _patch(server, "dealer.de", {"act_decision": "call"})[0] == 200
    st, body = _patch(server, "dealer.de", {"review_decision": "out"})
    assert st == 200 and not body["record"]["act_decision"]  # no Call or Mail stays behind on an Out firm

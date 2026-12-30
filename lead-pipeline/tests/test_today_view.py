"""Today view (Roman 16.12.2026): how the funnel moved on a day or in a week, per person.

Stages of the period: Reviewed (a Long list outcome), Enriched (Enrich), Actionable (Call or Mail),
Reached out (a logged call or mail), Reached, Meeting. Decisions are dated by activity_log (people only),
contacts by contact_log; both stamp UTC without a zone, the page counts Berlin days. The counts run the
page's own functions (tdFunnel with the funnel's data layer) in node. The live-copy test compares the page
with straight SQL when ALLEX_LIVE_DB names a copy of the live database (approach_master.csv next to it).
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import re

import pytest

from src.pipeline import db as pipeline_db
from src.pipeline.dashboard import _build_html, _load_data

BERLIN = ZoneInfo("Europe/Berlin")


def _html() -> str:
    return _build_html({"records": []}, serve_mode=False)


def _node(records: list[dict], log: dict, events: dict, tail: str) -> dict:
    """Run the page's funnel data layer and Today block in node on these records, log and decision events,
    then `tail` (which prints one JSON line)."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    html = _html()
    f = html.index("// ===== PHASE 2 FUNNEL")
    funnel = html[f : html.index("// --- render: the whole funnel view", f)]
    a = html.index("// ===== TODAY (Roman")
    block = html[a : html.index("// ===== END TODAY", a)]
    r = html.index("function p2Rec(domain)")
    rec = html[
        r : html.index("\n", r) + 1
    ]  # the record lookup tdOpen uses, from the saving section
    fa = html.index("function faN(n)")
    rec += html[fa : html.index("\n", fa) + 1]  # the number format, from Funnel analysis
    e = html.index("var P2_EVENT_FIELDS")
    rec += html[e : html.index("\n}\n", html.index("function p2FunnelEvents", e)) + 3]  # the save events
    prelude = (
        "var DATA = { records: [], review_research: {}, review_register: {}, contact_log: {}, funnel_events: {} };"
        "function escapeHtml(s) { return String(s == null ? '' : s); }"
        "var location = { search: '' }; var localStorage = { getItem: function() { return null; }, setItem: function() {} };"
        "function URLSearchParams() { return { get: function() { return null; } }; }"
        "var mode = 'today', activeIdx = 0; function getActor() { return 'roman'; } function persistViewState() {}"
        "var clicked = [], toasts = []; function showToast(m) { toasts.push(m); }"
        "var document = { getElementById: function() { return null; }, querySelector: function(s) { return { click: function() { clicked.push(s); } }; } };"
    )
    src = (
        prelude
        + funnel
        + rec
        + block
        + "DATA.records = "
        + json.dumps(records, ensure_ascii=False, default=str)
        + "; DATA.contact_log = "
        + json.dumps(log, ensure_ascii=False, default=str)
        + "; DATA.funnel_events = "
        + json.dumps(events, ensure_ascii=False, default=str)
        + ";"
        + tail
    )
    out = subprocess.run(
        [node],
        input=src,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,  # stdin: too long for a command line
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _fun(
    records: list[dict],
    log: dict,
    events: dict,
    frm: str,
    to: str,
    who: str = "",
    today: str = "2026-12-16",
) -> dict:
    return _node(
        records,
        log,
        events,
        "var k = tdFunnel(DATA.records, DATA.contact_log, DATA.funnel_events, "
        + ", ".join(json.dumps(x) for x in (frm, to, who, today))
        + "); var n = {}; Object.keys(k.stages).forEach(function(s) { n[s] = k.stages[s].slice().sort(); });"
        "console.log(JSON.stringify({ n: n, sub: k.sub, called: k.called.length, mailed: k.mailed.length, res: k.res, rows: k.rows,"
        " todo: { call: k.todo.call.length, mail: k.todo.mail.length }, cb: { due: k.cb.due.length, overdue: k.cb.overdue.length, nodate: k.cb.nodate.length } }));",
    )


def _e(i: int, at: str, by: str, channel: str | None, result: str) -> dict:
    return {
        "id": i,
        "at": at,
        "by": by,
        "channel": channel,
        "result": result,
        "note": None,
    }


def _d(at: str, by: str, field: str, value: str | None) -> dict:
    return {"at": at, "by": by, "field": field, "value": value}


LOG = {
    # a: Chris's No answer at 23:30 UTC on the 15th is 00:30 on the 16th in Berlin; Roman reached them later
    "a.de": [
        _e(1, "2026-12-16T09:00:00", "Roman", "Call", "Reached"),
        _e(2, "2026-12-15T23:30:00", "Chris", "Call", "No answer"),
    ],
    # b: 22:59:59 UTC on the 15th is still the 15th in Berlin
    "b.de": [_e(3, "2026-12-15T22:59:59", "Roman", "Mail", "Mail sent")],
    "c.de": [_e(4, "2026-12-16T13:00:00", "Chris", "Call", "Call back")],
    "d.de": [_e(5, "2026-12-16T15:00:00", "Roman", "Mail", "Bounced")],
    "e.de": [
        _e(6, "2026-12-14T10:00:00", "Roman", "Call", "Reached"),
        _e(7, "2026-12-16T10:00:00", "Roman", "Call", "No answer"),
    ],
    # a CRM chain step (no channel): a meeting, listed, never a call or mail
    "h.de": [_e(8, "2026-12-16T11:00:00", "Roman", None, "Meeting agreed")],
    # the CRM Reached button logs no channel: a reach-out by call all the same
    "k.de": [_e(9, "2026-12-16T12:00:00", "Roman", None, "Reached")],
}

EVENTS = {
    "r1.de": [
        _d("2026-12-16T08:00:00", "roman", "review_decision", "enrich"),
        _d("2026-12-16T09:00:00", "chris", "act_decision", "call"),
    ],
    # changed twice today: the last value counts
    "r2.de": [
        _d("2026-12-16T08:05:00", "roman", "review_decision", "long list"),
        _d("2026-12-16T08:06:00", "roman", "review_decision", "enrich"),
    ],
    "r3.de": [
        _d("2026-12-15T23:30:00", "chris", "review_decision", "out")
    ],  # 00:30 on the 16th in Berlin
    "r4.de": [
        _d("2026-12-16T08:00:00", "vmaster", "review_decision", "enrich")
    ],  # an import, no review
    "r7.de": [
        _d("2026-12-14T08:00:00", "roman", "review_decision", "enrich")
    ],  # Monday of the same week
    "r8.de": [
        _d("2026-12-16T10:00:00", "roman", "act_decision", "mail"),
        _d("2026-12-16T10:05:00", "roman", "act_decision", None),
    ],  # undone
}


def _r(domain: str, **kw: object) -> dict:
    base = {"domain": domain, "full_name": domain.upper(), "review_set": "vMaster"}
    base.update(kw)
    return base


RECORDS = [
    _r("r1.de", review_decision="enrich", act_decision="call", target_owner="chris"),
    _r("r2.de", review_decision="enrich", act_decision="mail", target_owner="roman"),
    _r(
        "r3.de", review_decision="enrich", act_decision="call"
    ),  # no Responsible: All only
    _r(
        "r4.de",
        review_decision="enrich",
        act_decision="call",
        target_owner="roman",
        outreach_status="noanswer",
    ),  # contacted
    _r(
        "r5.de",
        review_decision="",  # Phase 1, not set back to Enrich (a call-again firm is in the funnel: test_funnel_v2138)
        act_decision="call",
        target_owner="roman",
        outreach_sent_at="2025-06-10",
    ),  # Phase 1
    _r(
        "r6.de",
        review_decision="enrich",
        act_decision="call",
        target_owner="roman",
        review_set=None,
    ),  # no review set
    _r(
        "c.de",
        review_decision="enrich",
        act_decision="call",
        target_owner="roman",
        outreach_status="callback",
    ),  # no date
    _r(
        "f.de",
        outreach_status="callback",
        next_step_at="2026-12-16",
        target_owner="roman",
    ),
    _r(
        "g.de",
        outreach_status="callback",
        next_step_at="2026-12-10",
        target_owner="chris",
    ),
    _r(
        "x.de",
        outreach_status="callback",
        next_step_at="2026-12-16",
        target_owner="roman",
        review_set=None,
    ),  # outside
]


def test_today_rail_item_and_view_exist() -> None:
    html = _html()
    assert 'data-mode="today"' in html and 'id="view-today"' in html
    assert "if (mode === 'today') { renderToday(); return; }" in html
    # one board and the log (Roman 16.12: no assortment of cards, chips and boxes)
    assert 'id="td-fun"' in html and 'id="td-log"' in html
    assert not any(x in html for x in ('id="td-cards"', 'id="td-res"', 'id="td-now"', "tdSankey", "td-sum"))


def test_today_funnel_in_berlin_days() -> None:
    k = _fun(RECORDS, LOG, EVENTS, "2026-12-16", "2026-12-16")
    n = k["n"]
    assert n["reviewed"] == ["r1.de", "r2.de", "r3.de"] and n["enriched"] == [
        "r1.de",
        "r2.de",
    ]  # r4 import, r7 Monday
    assert (k["sub"]["enrich"], k["sub"]["long"], k["sub"]["outd"]) == (2, 0, 1)
    assert n["actionable"] == ["r1.de"] and (k["sub"]["call"], k["sub"]["mail"]) == (
        1,
        0,
    )  # r8 undone
    # reached out: a, c, d, e, k (b was the 15th in Berlin); each firm once, with its last result of the day
    assert n["out"] == ["a.de", "c.de", "d.de", "e.de", "k.de"]
    assert k["res"] == {"Reached": 2, "Call back": 1, "Bounced": 1, "No answer": 1}
    # firms called / mailed and entries count explicit channels only: the CRM Reached of k.de is a reach-out, no call
    assert (k["sub"]["calls"], k["sub"]["mails"], k["called"], k["mailed"]) == (4, 1, 3, 1)
    assert n["reached"] == ["a.de", "h.de", "k.de"] and n["meeting"] == ["h.de"]  # a meeting is a reach too
    # the log: every row of the day, the chain step too, newest first, Berlin times
    assert [r["id"] for r in k["rows"]] == [5, 4, 9, 8, 7, 1, 2]
    assert (k["rows"][0]["time"], k["rows"][-1]["time"]) == ("16:00", "00:30")
    # now: Actionable not tried (r1, r3 Call; r2 Mail), call-backs in the funnel only (x.de has no set)
    assert k["todo"] == {"call": 2, "mail": 1} and k["cb"] == {
        "due": 1,
        "overdue": 1,
        "nodate": 1,
    }


def test_per_person() -> None:
    r = _fun(RECORDS, LOG, EVENTS, "2026-12-16", "2026-12-16", "roman")
    assert r["n"]["reviewed"] == ["r1.de", "r2.de"] and r["n"]["actionable"] == []
    assert (
        r["n"]["out"] == ["a.de", "d.de", "e.de", "k.de"]
        and r["res"]["Reached"] == 2
        and r["n"]["meeting"] == ["h.de"]
    )
    assert r["todo"] == {"call": 0, "mail": 1}  # r2; r3 has no Responsible
    c = _fun(RECORDS, LOG, EVENTS, "2026-12-16", "2026-12-16", "chris")
    assert c["n"]["reviewed"] == ["r3.de"] and c["n"]["actionable"] == ["r1.de"]
    assert (
        c["n"]["out"] == ["a.de", "c.de"]
        and c["res"] == {"No answer": 1, "Call back": 1}
        and c["n"]["reached"] == []
    )
    assert c["cb"] == {
        "due": 0,
        "overdue": 1,
        "nodate": 1,
    }  # g (Responsible), c (Chris logged the Call back)


def test_week_and_yesterday() -> None:
    w = _fun(RECORDS, LOG, EVENTS, "2026-12-14", "2026-12-16")
    assert (
        w["n"]["reviewed"] == ["r1.de", "r2.de", "r3.de", "r7.de"]
        and len(w["n"]["enriched"]) == 3
    )
    assert w["n"]["out"] == ["a.de", "b.de", "c.de", "d.de", "e.de", "k.de"] and w["n"][
        "reached"
    ] == ["a.de", "e.de", "h.de", "k.de"]
    y = _fun(RECORDS, LOG, EVENTS, "2026-12-15", "2026-12-15")
    assert (
        y["n"]["out"] == ["b.de"]
        and y["n"]["reviewed"] == []
        and y["res"] == {"Mail sent": 1}
    )
    rg = _node(
        [],
        {},
        {},
        "var t = '2026-12-16'; console.log(JSON.stringify(['t', 'y', 'w', 'lw'].map(function(p) { return tdRange({ per: p }, t); })"
        ".concat([tdRange({ per: 'd', day: '2026-12-01' }, t), tdRange({ per: 'd', day: '2027-01-01' }, t)])));",
    )
    assert rg == [
        {"from": "2026-12-16", "to": "2026-12-16"},
        {"from": "2026-12-15", "to": "2026-12-15"},
        {"from": "2026-12-14", "to": "2026-12-16"},  # Monday to today
        {"from": "2026-12-07", "to": "2026-12-13"},
        {"from": "2026-12-01", "to": "2026-12-01"},
        {"from": "2026-12-16", "to": "2026-12-16"},  # a future day falls back to today
    ]


def test_summer_time_and_same_time_rows() -> None:
    # summer time: 22:00 UTC on 15.07 is 00:00 on 16.07 in Berlin (+2); two rows at the same second: id decides
    log = {
        "s.de": [
            _e(1, "2026-07-15T22:00:00", "Roman", "Call", "Reached"),
            _e(2, "2026-07-15T21:59:59", "Roman", "Call", "No answer"),
        ],
        "t.de": [
            _e(3, "2026-07-16T08:00:00", "Chris", "Call", "Reached"),
            _e(4, "2026-07-16T08:00:00", "Chris", "Call", "Call back"),
        ],
    }
    k = _fun([], log, {}, "2026-07-16", "2026-07-16", "", "2026-07-20")
    assert [r["id"] for r in k["rows"]] == [4, 3, 1] and k["rows"][-1][
        "time"
    ] == "00:00"
    assert k["res"] == {"Reached": 1, "Call back": 1}  # t.de's last row is id 4


def test_a_click_opens_the_firms_in_the_funnel() -> None:
    out = _node(
        RECORDS,
        LOG,
        {},
        "tdOpen(['c.de', 'r1.de', 'r5.de', 'c.de'], 'Reached out on 16.12.2026', 'c.de');"
        "var a = { only: pf.only, stage: pf.stage, sel: pf.sel[pf.stage], clicked: clicked.slice() };"
        "tdOpen(['r5.de'], 'x');"  # approached in Phase 1, outside the funnel: nothing opens
        "console.log(JSON.stringify({ a: a, toasts: toasts, clicks: clicked.length }));",
    )
    a = out["a"]
    assert a["only"] == {
        "label": "Reached out on 16.12.2026",
        "doms": ["c.de", "r1.de"],
        "f": {},  # his own filters wait here while the list shows
        "fell": {},  # the Out and Lost firms among them when the list was opened
    }
    assert (a["stage"], a["sel"]) == ("crm", "c.de") and a["clicked"] == [  # a Call back is on CRM (Roman 17.12)
        '.side-mode[data-mode="funnel"]'
    ]
    # r5 left out says where it is; a click on r5 alone opens nothing
    assert out["toasts"] == ["1 more was approached in Phase 1", "Not in the funnel"] and out["clicks"] == 1


def test_today_refresh_save_and_list_note_wiring() -> None:
    html = _html()
    assert "if (!SERVE_MODE || !(phase2On() || mode === 'today' || mode === 'analysis')) return;" in html
    assert (
        "if (mode === 'today') renderToday(); else if (mode === 'analysis') renderFunnelAnalysis(); else if (phase2On()) renderP2List();"
        in html
    )
    assert "showMode(m);\n    p2RefreshData();" in html.replace("\r\n", "\n")  # every page: a batch or call the other person saved
    assert "p2Esc(pf.only.label) + ', ' + faN(on)" in html and "Back to all firms" in html  # what the list holds, and the way back
    # a save, an undo and a reload under way keep the decision events (review 16.12)
    assert "p2Remember(r.domain, Object.assign({}, changed, (resp && resp.record) || {}), null, p2FunnelEvents(r.domain, before, live));" in html
    assert "p2FunnelEvents(r.domain, before, r)); p2Rerender();" in html and "    p2AddEvents(x.domain, x.ev);" in html


def test_a_save_adds_an_event_for_every_changed_decision() -> None:
    out = _node(
        [],
        {},
        {"a.de": [_d("2026-12-16T08:00:00", "chris", "review_decision", "enrich")]},
        "var ev = p2FunnelEvents('a.de', { review_decision: 'enrich', act_decision: 'call' }, { review_decision: 'out', act_decision: null });"
        "var none = p2FunnelEvents('a.de', { review_decision: 'out', act_decision: null }, { review_decision: 'out', act_decision: '' });"
        "p2AddEvents('a.de', ev);"  # merged again after a reload: no double entry
        "console.log(JSON.stringify({ ev: ev.map(function(e) { return [e.field, e.value, e.by]; }), none: none.length, all: DATA.funnel_events['a.de'].length }));",
    )
    # Out set here; the server's rule cleared Call: both count, nothing for an unchanged firm
    assert out == {"ev": [["review_decision", "out", "roman"], ["act_decision", None, "roman"]], "none": 0, "all": 3}


def test_phase2_payload_keeps_only_review_set_events() -> None:
    from src.pipeline.dashboard import _phase2_payload

    data = {
        "records": [{"domain": "a.de", "review_set": "vMaster"}, {"domain": "b.de", "review_set": None}],
        "funnel_events": {"a.de": [_d("2026-12-16T08:00:00", "roman", "review_decision", "enrich")], "b.de": [_d("2026-12-16T08:00:00", "roman", "review_decision", "out")], "z.de": []},
    }
    assert list(_phase2_payload(data, {})["funnel_events"]) == ["a.de"]


def test_person_filter_takes_their_own_last_decision() -> None:
    ev = {"p.de": [_d("2026-12-16T08:00:00", "roman", "review_decision", "enrich"), _d("2026-12-16T09:00:00", "chris", "review_decision", "out")]}
    assert _fun([], {}, ev, "2026-12-16", "2026-12-16", "roman")["n"]["enriched"] == ["p.de"]
    k = _fun([], {}, ev, "2026-12-16", "2026-12-16")
    assert k["n"]["enriched"] == [] and k["sub"]["outd"] == 1  # all: the firm's last decision


def test_a_decision_taken_back_counts_nowhere() -> None:
    """Out and Undo on an Actionable firm made it "newly Actionable" on the day (fresh reader, 27.12)."""
    def d(at: str, field: str, old: str | None, new: str | None) -> dict:
        return {**_d(f"2026-12-16T{at}:00", "roman", field, new), "old": old}

    ev = {
        "undone.de": [d("08:00", "review_decision", "enrich", "out"), d("08:00", "act_decision", "mail", None), d("08:01", "review_decision", "out", "enrich"), d("08:01", "act_decision", None, "mail")],
        "new.de": [d("09:00", "review_decision", None, "enrich"), d("09:05", "act_decision", None, "call")],
    }
    k = _fun([], {}, ev, "2026-12-16", "2026-12-16")
    assert (k["n"]["reviewed"], k["n"]["enriched"], k["n"]["actionable"]) == (["new.de"], ["new.de"], ["new.de"]) and k["sub"]["mail"] == 0


def test_clock_change_day_and_channel_rule() -> None:
    log = {
        "q.de": [_e(1, "2026-10-24T22:30:00", "Roman", "Call", "Reached")],  # 00:30 on 25.10, the night the clocks go back
        "l.de": [_e(2, "2026-10-25T09:00:00", "Roman", "Letter", "Mail sent")],  # a letter is no reach-out
        "n.de": [_e(3, "2026-10-25T10:00:00", "Roman", None, "Mail sent")],  # no channel: a mail
    }
    k = _fun([], log, {}, "2026-10-25", "2026-10-25", "", "2026-10-26")
    assert k["n"]["out"] == ["n.de", "q.de"] and (k["sub"]["calls"], k["sub"]["mails"], k["mailed"]) == (1, 0, 0)
    assert [r["time"] for r in k["rows"]] == ["11:00", "10:00", "00:30"]


def test_funnel_events_from_activity_log(tmp_path: Path) -> None:
    db = tmp_path / "pipeline.db"
    pipeline_db.ensure_schema(db)
    with pipeline_db.get_connection(db) as conn:
        pipeline_db.log_activity(
            conn, "a.de", "roman", "review_decision", None, "enrich"
        )
        pipeline_db.log_activity(conn, "a.de", "roman", "act_decision", None, "call")
        pipeline_db.log_activity(
            conn, "a.de", "roman", "street", None, "x"
        )  # not a funnel field
        pipeline_db.log_activity(conn, "b.de", "roman", "review_decision", None, "out")
        conn.execute(
            "UPDATE activity_log SET changed_at = '2020-01-01T00:00:00' WHERE domain = 'b.de'"
        )  # older than the window
        ev = pipeline_db.funnel_events_by_domain(conn)
    assert list(ev) == ["a.de"]
    assert [(e["field"], e["value"], e["by"]) for e in ev["a.de"]] == [
        ("review_decision", "enrich", "roman"),
        ("act_decision", "call", "roman"),
    ]


def _window(day: str) -> tuple[str, str]:
    start = datetime.fromisoformat(day).replace(tzinfo=BERLIN).astimezone(timezone.utc)
    end = (
        (datetime.fromisoformat(day) + timedelta(days=1))
        .replace(tzinfo=BERLIN)
        .astimezone(timezone.utc)
    )
    return start.strftime("%Y-%m-%dT%H:%M:%S"), end.strftime("%Y-%m-%dT%H:%M:%S")


def _sql_day(db: Path, day: str) -> dict:
    """The second path: SQL on contact_log and activity_log, the Berlin day as a UTC window."""
    lo, hi = _window(day)
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT COUNT(*) FROM contact_log WHERE at >= ? AND at < ?", (lo, hi)
        ).fetchone()[0]
        out_firms = conn.execute(
            "SELECT COUNT(DISTINCT domain) FROM contact_log WHERE at >= ? AND at < ? AND (channel IN ('Call', 'Mail') OR (COALESCE(channel, '') = '' AND result IN ('Reached', 'No answer', 'Call back', 'Not interested', 'Mail sent', 'Bounced')))",
            (lo, hi),
        ).fetchone()[0]
        last = (
            "SELECT new_value FROM (SELECT domain, new_value, ROW_NUMBER() OVER (PARTITION BY domain ORDER BY changed_at DESC, id DESC) rn,"
            " FIRST_VALUE(old_value) OVER (PARTITION BY domain ORDER BY changed_at, id) was"
            " FROM activity_log WHERE field = ? AND lower(actor) IN ('roman', 'chris') AND changed_at >= ? AND changed_at < ?)"
            " WHERE rn = 1 AND COALESCE(was, '') != COALESCE(new_value, '')"  # taken back the same day: no decision
        )
        rv = [v for (v,) in conn.execute(last, ("review_decision", lo, hi))]
        ac = [v for (v,) in conn.execute(last, ("act_decision", lo, hi))]
        return {
            "rows": rows,
            "out": out_firms,
            "reviewed": sum(1 for v in rv if v),
            "enriched": sum(1 for v in rv if v == "enrich"),
            "actionable": sum(1 for v in ac if v in ("call", "mail")),
        }
    finally:
        conn.close()


def test_live_copy_matches_sql(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    live = os.environ.get("ALLEX_LIVE_DB")
    if not live or not Path(live).exists():
        pytest.skip("ALLEX_LIVE_DB not set")
    src = Path(live)
    db = tmp_path / "pipeline.db"
    shutil.copy2(
        src, db
    )  # the loader may add indexes; never on the copy taken from Fly
    for n in ("approach_master.csv", "approach_master.meta.json"):
        if (src.parent / n).exists():
            shutil.copy2(src.parent / n, tmp_path / n)
    monkeypatch.setenv("PIPELINE_DB_PATH", str(db))
    data = _load_data(db)
    today = datetime.now(BERLIN).date()
    for i in range(14):  # every day of the last two weeks
        day = (today - timedelta(days=i)).isoformat()
        k = _fun(
            data["records"],
            data["contact_log"],
            data["funnel_events"],
            day,
            day,
            "",
            today.isoformat(),
        )
        got = {
            "rows": len(k["rows"]),
            "out": len(k["n"]["out"]),
            "reviewed": len(k["n"]["reviewed"]),
            "enriched": len(k["n"]["enriched"]),
            "actionable": len(k["n"]["actionable"]),
        }
        assert got == _sql_day(db, day), day


def test_pipeline_now_uses_the_tabs_rules() -> None:
    out = _node(
        RECORDS,
        LOG,
        {},
        "var P = tdPipe(DATA.records, ''); var o = {}; Object.keys(P).forEach(function(k) { o[k] = Array.isArray(P[k]) ? P[k].slice().sort() : P[k]; });"
        "var c = tdPipe(DATA.records, 'chris'); console.log(JSON.stringify({ p: o, chris: c.all.length }));",
    )
    p = out["p"]
    # r5 (Phase 1), r6 and x (no review set) are not in the funnel; f, g were contacted without Call or Mail decided
    assert p["all"] == ["c.de", "f.de", "g.de", "r1.de", "r2.de", "r3.de", "r4.de"] and p["direct"] == ["f.de", "g.de"]
    assert len(p["enriched"]) == 5 and len(p["actionable"]) == 5 and p["todo"] == ["r1.de", "r2.de", "r3.de"]
    assert p["fromAct"] == ["c.de", "r4.de"] and len(p["reachedOut"]) == 4
    # what waits after Reached out never overlaps: c, f, g are call-backs, r4 is not reached yet
    assert p["callback"] == ["c.de", "f.de", "g.de"] and p["waiting"] == ["r4.de"] and not p["bounced"] and not p["lost"]
    # every split adds up to the stage it leaves (a firm sent to Enrich and then reached on CRM is in both)
    assert len(p["all"]) == len(p["enriched"]) + len(p["undecided"]) + len(p["out"]) + len([d for d in p["direct"] if d not in p["enriched"]])
    assert len(p["reachedOut"]) == len(p["direct"]) + len(p["fromAct"])
    assert len(p["reachedOut"]) == len(p["reached"]) + len(p["waiting"]) + len(p["callback"]) + len(p["bounced"]) + len(p["lost"])
    assert out["chris"] == 2  # r1 and g: by Responsible


def _board(records: list[dict], log: dict, events: dict, setup: str, call: str) -> dict:
    """Render tdBoard into a stub element and return its html (with the page's real escapeHtml)."""
    h = _html()
    e = h.index("function escapeHtml(s) {")
    esc = h[e : h.index("\n}\n", e) + 3].replace("function escapeHtml(s)", "escapeHtml = function(s)", 1) + ";"
    tail = esc + (
        "var html = '', el = { clientWidth: 1200, set innerHTML(v) { html = v; }, get innerHTML() { return html; },"
        " querySelectorAll: function() { return []; }, style: {} };"
        "document.getElementById = function() { return el; };" + setup + call + "console.log(JSON.stringify({ html: html }));"
    )
    return _node(records, log, events, tail)


def test_the_board_six_stage_columns_over_one_sankey_with_the_detail_on_hover() -> None:
    # Roman 17.12 approved the Sankey mockup: "all the different reasons why it falls out should only appear on a hover"
    setup = (
        "var k = tdFunnel(DATA.records, DATA.contact_log, DATA.funnel_events, '2026-12-14', '2026-12-16', 'chris', '2026-12-16');"
        "var S = tdInFunnel(k.stages, DATA.records), P = tdPipe(DATA.records, '');"
    )
    now = _board(RECORDS, LOG, EVENTS, setup, "tdBoard(P, k, 'this week', ', Chris', '2026-12-16', P);")["html"]
    after = _board(RECORDS, LOG, EVENTS, setup, "tdBoard(P, k, 'this week', ', Chris', '2026-12-19', P);")["html"]
    P = _node(RECORDS, LOG, EVENTS, "console.log(JSON.stringify(tdPipe(DATA.records, '')));")
    heads = re.findall(r'<div class="h">([^<]+)</div>', now)
    assert heads == ["Long list", "Actionable", "Contacted", "Reached", "Meeting", "Offer or LOI"]
    nums = re.findall(r'class="n" data-o="a\d"[^>]*>([^<]+)</button>', now)
    act = P["actionable"] + P["direct"]  # broker listings count from Actionable on, as on the Funnel (25.12)
    assert nums == [str(len(P["all"])), str(len(act)), str(len(P["reachedOut"])), str(len(P["reached"])), str(len(P["meeting"])), "0"]
    assert '<svg class="td-sk"' in now and 'class="flow"' in now and "data-tip=" in now
    # no legend, no sub line, no step chart; the sprint goals only until their end date
    assert "td-key" not in now and "td-shape" not in now and "100 by 18.12" in now and "100 by 18.12" not in after
    # one line per open part on screen; the split only in the hover card
    assert ">" + str(len(P["todo"])) + "</tspan><tspan> to contact" in now and "by call" not in re.sub(r'data-tip="[^"]*"', "", now)
    assert "NaN" not in now and "undefined" not in now
    # the rates on the flows come from the same sets as the numbers
    pills = re.findall(r'<text x="[^"]+" y="[^"]+">(\d+%)</text>', now)
    pc = lambda a, b: f"{round(len(a) / len(b) * 100)}%" if b else "0%"
    want = [pc(P["actionable"], P["all"]), pc(P["reachedOut"], act), pc(P["reached"], P["reachedOut"])]
    assert pills[: len(want)] == [w for w, a in zip(want, [P["actionable"], P["reachedOut"], P["reached"]]) if a][: len(pills)]


def test_the_hover_card_escapes_firm_names_and_notes() -> None:
    recs = [
        _r("x.de", full_name="<b>Evil</b> GmbH", review_decision="enrich", act_decision="call", outreach_status="declined"),
        _r("y.de", review_decision="enrich", act_decision="call", outreach_status="contact"),
    ]
    log = {"x.de": [_e(1, "2026-12-15T10:00:00", "Roman", "Call", "Not interested")], "y.de": [_e(2, "2026-12-15T11:00:00", "Roman", "Call", "Reached")]}
    log["x.de"][0]["note"] = '"><img src=x onerror=alert(1)>'
    html = _board(recs, log, {}, "var k = tdFunnel(DATA.records, DATA.contact_log, {}, '2026-12-15', '2026-12-15', '', '2026-12-15'), S = tdInFunnel(k.stages, DATA.records);",
                  "tdBoard(tdPipe(DATA.records, ''), k, 'today', '', '2026-12-15', tdPipe(DATA.records, ''));")["html"]
    assert "<img" not in html and "<b>Evil" not in html and "said no" in html


def test_pipeline_counts_a_stage_once_entered() -> None:
    # e: sent to Enrich, then reached on CRM without Call or Mail: still in Enriched (the tab's p2Entered), and direct
    # d: reached, then declined: still Reached, not in talks, not "not interested"
    recs = [
        _r("e.de", review_decision="enrich", outreach_status="noanswer"),
        _r("d.de", review_decision="enrich", act_decision="call", outreach_status="declined"),
        _r("b.de", review_decision="enrich", act_decision="mail", outreach_status="bounced"),
    ]
    log = {"d.de": [_e(1, "2026-12-15T10:00:00", "Roman", "Call", "Reached")]}
    out = _node(recs, log, {}, "var P = tdPipe(DATA.records, ''); console.log(JSON.stringify(P));")
    assert out["enriched"] == ["e.de", "d.de", "b.de"] and out["direct"] == ["e.de"] and out["atEnriched"] == []
    assert out["reached"] == ["d.de"] and out["talking"] == [] and out["lost"] == []
    assert out["bounced"] == ["b.de"] and out["waiting"] == ["e.de"]


def test_a_meeting_that_led_nowhere_still_counts_for_the_rate() -> None:
    recs = [
        _r("met.de", review_decision="enrich", act_decision="call", outreach_status="meetingset"),
        _r("no.de", review_decision="enrich", act_decision="call", outreach_status="declined"),
        _r("talk.de", review_decision="enrich", act_decision="call", outreach_status="contact"),
        _r("bk.de", review_decision="out", outreach_status="mailsent", source="broker listing 15.12.2026"),  # never made Actionable
    ]
    log = {
        "met.de": [_e(1, "2026-12-15T09:00:00", "Roman", "Call", "Meeting agreed")],
        "no.de": [_e(2, "2026-12-15T10:00:00", "Roman", "Call", "Meeting agreed")],
        "talk.de": [_e(3, "2026-12-15T11:00:00", "Roman", "Call", "Reached")],
    }
    P = _node(recs, log, {}, "console.log(JSON.stringify(tdPipe(DATA.records, '')));")
    assert P["met"] == ["met.de", "no.de"] and P["meeting"] == ["met.de"] and len(P["reached"]) == 3
    assert P["direct"] == ["bk.de"] and "bk.de" not in P["actionable"] and P["gone"]["bk.de"] == "out"


def test_every_page_pulls_what_the_other_person_changed() -> None:
    html = _html()
    code = html[html.index("function p2RefreshData()") : html.index("document.addEventListener('visibilitychange', function() { if (document.visibilityState === 'visible') p2RefreshData();")]
    out = _node([], {}, {}, "var SERVE_MODE = true, _p2LastRefresh = 0, _p2DataAt = 0, asked = {}, document = { activeElement: null };"
                "function phase2On() { return mode === 'funnel' || mode === 'rules'; } function fetch() { asked[mode] = 1; return new Promise(function() {}); }" + code +
                "var mode; ['funnel', 'today', 'analysis', 'review'].forEach(function(m) { mode = m; _p2LastRefresh = 0; p2RefreshData(); }); console.log(JSON.stringify(asked));")
    assert out == {"funnel": 1, "today": 1, "analysis": 1}


def test_the_large_numbers_count_only_firms_in_the_funnel() -> None:
    # r5 (approached in Phase 1) and x (no review set) are cut, as the tabs and the totals cut them
    out = _node(RECORDS, LOG, EVENTS, "console.log(JSON.stringify(tdInFunnel({ a: ['r1.de', 'r5.de', 'x.de', 'c.de'] }, DATA.records)));")
    assert out == {"a": ["r1.de", "c.de"]}
    html = _html()
    assert "S = tdInFunnel(k.stages, recs);" in html


def test_regressions_of_the_review_fixes() -> None:
    # a Call row without a result still is a reach-out; a meeting in the period is a reach too
    log = {
        "z.de": [_e(1, "2026-12-16T09:00:00", "Roman", "Call", "")],
        "m.de": [_e(2, "2026-12-16T10:00:00", "Roman", "Call", "Meeting agreed")],
    }
    n = _fun([], log, {}, "2026-12-16", "2026-12-16")["n"]
    assert n["out"] == ["m.de", "z.de"] and n["meeting"] == ["m.de"] and n["reached"] == ["m.de"]
    # totals: declined without a reach is lost; a meeting only in the log counts as Reached and Meeting
    recs = [
        _r("l.de", review_decision="enrich", act_decision="call", outreach_status="declined"),
        _r("m.de", review_decision="enrich", act_decision="call", outreach_status="noanswer"),
    ]
    log = {"l.de": [_e(1, "2026-12-15T10:00:00", "Roman", "Call", "Not interested")], "m.de": log["m.de"]}
    P = _node(recs, log, {}, "console.log(JSON.stringify(tdPipe(DATA.records, '')));")
    assert P["lost"] == ["l.de"] and P["reached"] == ["m.de"] and P["meeting"] == ["m.de"] and P["waiting"] == []
    # a board with an empty funnel past the long list draws no NaN and no flow
    out = _board([], {}, {}, "var P = tdPipe(DATA.records, ''); P.all = ['a', 'b']; P.undecided = ['a', 'b'];"
                 "var k = { sub: { calls: 0, mails: 0 }, todo: { call: [], mail: [] }, cb: { due: [], overdue: [] } }, S = { reviewed: [], enriched: [], actionable: [], out: [], reached: [], meeting: [] };",
                 "tdBoard(P, k, 'today', '', '2026-12-16', P);")
    assert "NaN" not in out["html"] and 'class="flow"' not in out["html"] and "to decide" in out["html"]


def test_the_review_set_firms_already_approached_fall_out_at_the_first_stage() -> None:
    # r5 is in the review set but approached in Phase 1: counted at Reviewed as fallen out, nowhere else
    P = _node(RECORDS, LOG, {}, "console.log(JSON.stringify(tdPipe(DATA.records, '')));")
    assert P["approached"] == ["r5.de"] and "r5.de" not in P["all"] and "r5.de" not in P["enriched"]
    out = _node(RECORDS, LOG, {}, "console.log(JSON.stringify(tdInFunnel({ reviewed: ['r5.de', 'r1.de', 'x.de'], enriched: ['r5.de', 'r1.de'] }, DATA.records)));")
    assert out == {"reviewed": ["r5.de", "r1.de"], "enriched": ["r1.de"]}  # x has no review set

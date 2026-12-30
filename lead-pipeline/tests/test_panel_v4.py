"""The one panel (Roman 16.12.2026, mockup v4 with Codes folded): the stage rule (CRM only once a person is reached),
the CRM result list as funnel steps with the new statuses, the Long list suggestion, the block order, the keys."""

from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

from src.pipeline import approach
from src.pipeline import db as pipeline_db
from src.pipeline import review
from tests.test_funnel_v2138 import _node
from tests.test_m42_taxo_v2 import csv_file, db, server  # noqa: F401  (fixtures)
from tests.test_m43_actionable import _post, _review_firm, _row

TPL = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "pipeline"
    / "templates"
    / "dashboard_v2.html"
).read_text(encoding="utf-8")


def _js_obj(name: str) -> dict:
    """a one-line JS object literal of the template ({ a: 1, 'b c': 'x' }) as a dict"""
    m = re.search(r"^var " + name + r" = (\{.*?\});", TPL, re.M | re.S)
    assert m, name
    body = re.sub(r"([{,]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:", r'\1"\2":', m.group(1))
    return json.loads(body.replace("'", '"'))


# --- the stage rule: any call or mail made moves a firm to CRM (Roman 17.12: "No, when a call was made it should
# move to CRM"; it reverses the 16.12 rule "it stays inactionable until we fucking reach it")
STATUS_STAGE = {
    "noanswer": "crm",
    "callback": "crm",
    "mailsent": "crm",
    "bounced": "crm",
    "contact": "crm",
    "meetingset": "crm",
    "meeting": "crm",
    "nda": "crm",
    "financials": "crm",
    "offer": "crm",
    "loi": "crm",
    "deal": "crm",
    "hold": "crm",
    "declined": "crm",
}


def test_a_firm_reaches_crm_once_a_call_or_mail_was_made() -> None:
    recs = [
        {
            "domain": f"{st}.de",
            "review_set": "S",
            "review_decision": "enrich",
            "act_decision": "call",
            "outreach_status": st,
            "full_name": st,
        }
        for st in STATUS_STAGE
    ]
    recs.append(
        {
            "domain": "broker.de",
            "review_set": "S",
            "outreach_status": "mailsent",
            "full_name": "Broker",
        }
    )  # an enquiry, no decision
    log = {r["domain"]: [{"id": i, "result": "x"}] for i, r in enumerate(recs)}
    got = _node(
        "DATA.records = "
        + json.dumps(recs)
        + "; DATA.contact_log = "
        + json.dumps(log)
        + "; pf.batch = 'S';"
        "console.log(JSON.stringify({ stage: DATA.records.map(function(r) { return [r.domain, p2StageOf(r)]; }),"
        " open: p2Tally('actionable'), crm: p2Tally('crm'),"
        " todo: p2FunnelRows().filter(function(r) { return p2InStage('crm', r) && p2Open('crm', r); }).length }));"
    )
    stage = dict(got["stage"])
    for st, want in STATUS_STAGE.items():
        assert stage[f"{st}.de"] == want, st
    assert stage["broker.de"] == "crm"  # an enquiry made: CRM
    assert got["open"] == {"open": 0, "all": len(recs) - 1} and got["crm"] == {
        "open": 0,
        "all": 14,
    }  # the tab counts what is due (Roman 30.12), nothing here has a date; Lost does not count (Roman 27.12)
    assert got["todo"] == 13  # Lost and Deal are not to do; a contacted firm counts as having passed Actionable


def test_the_crm_statuses_are_known_statuses() -> None:
    assert set(pipeline_db.OUTREACH_STATUSES) <= approach.CONTACT_STATUSES
    assert {"meetingset", "nda", "loi"} <= set(pipeline_db.OUTREACH_STATUSES)


# --- the CRM result list: each result is the next step of the funnel and sets the status of the same name
def test_every_result_of_the_form_sets_its_status() -> None:
    mirror = _js_obj("P2_RESULT_STATUS")
    for res, st in mirror.items():
        assert pipeline_db.CONTACT_RESULT_STATUS[res] == st, res
    offered = _node(
        "function l(st, ch) { return p2ResultList({ domain: 'a.de', outreach_status: st }, ch).map(function(x) { return x[0]; }); }"
        "console.log(JSON.stringify({ call: l('', 'Call'), mail: l('callback', 'Mail'), reached: l('contact', 'Call'), set: l('meetingset', 'Call'), met: l('meeting', 'Mail'), loi: l('loi', 'Call') }));"
    )
    # Roman 23.12 ("why ... so many options? does this even make sense?"): what a call or a mail can end with, the deal
    # steps only once a meeting is set, never more than seven
    assert offered["call"] == offered["reached"] == ["No answer", "Call back", "Reached", "Meeting arranged", "Not interested"]
    assert offered["mail"] == ["Mail sent", "Replied", "Meeting arranged", "Not interested", "Bounced"]
    assert offered["set"] == ["Meeting held", "No answer", "Call back", "Lost"]
    assert offered["met"] == ["NDA signed", "Financials received", "Offer sent", "LOI signed", "Mail sent", "Replied", "Lost"]
    assert offered["loi"] == ["No answer", "Call back", "Lost"]
    for res in {x for lst in offered.values() for x in lst}:
        assert res in pipeline_db.CONTACT_RESULT_STATUS, res
    assert pipeline_db.CONTACT_RESULT_STATUS["Meeting held"] == "meeting"  # the 2025 chain's meeting stays the held one
    assert "var P2_RESULT_NEEDS = { 'Lost': 'note', 'Call back': 'date' };" in TPL
    # the funnel table: a booked meeting is no meeting done
    assert (
        review._STATUS_STAGE["meetingset"] == 8
        and review._STATUS_STAGE["meeting"] == 9
        and review._STATUS_STAGE["loi"] == 12
    )
    assert _js_obj("P2_STATUS_STAGE") == review._STATUS_STAGE


def test_crm_results_write_the_new_statuses(server: str, db: Path) -> None:  # noqa: F811
    _review_firm(db)
    seq = [
        ("Reached", "contact"),
        ("Meeting arranged", "meetingset"),
        ("Meeting held", "meeting"),
        ("NDA signed", "nda"),
        ("Follow-up", "nda"),
        ("Financials received", "financials"),
        ("Offer sent", "offer"),
        ("LOI signed", "loi"),
    ]
    for res, st in seq:
        code, body = _post(
            server,
            "/api/contact-log",
            {"domain": "dealer.de", "channel": "Call", "result": res, "note": ""},
        )
        assert code == 200 and body["record"]["outreach_status"] == st, (res, body)
    assert _row(db, "dealer.de")["outreach_status"] == "loi"
    code, body = _post(
        server,
        "/api/contact-log",
        {"domain": "dealer.de", "channel": "Mail", "result": "Replied"},
    )
    assert code == 200 and body["record"]["outreach_status"] == "loi"  # a reply never takes a firm back


def test_a_call_or_mail_never_takes_a_firm_back() -> None:
    """Roman 23.12: No answer, Call back and Mail sent are on the CRM list now; server and page share the rule."""
    sts = [None, "noanswer", "callback", "mailsent", "followup1", "bounced", "declined", "hold", *pipeline_db._CONTACT_RANK]
    cases = [(st, res) for st in sts for res in pipeline_db.CONTACT_RESULT_STATUS]
    page = _node(
        "console.log(JSON.stringify(" + json.dumps(cases) + ".map(function(c) { return p2StatusAfter(c[0], c[1]); })));"
    )
    server = [pipeline_db.status_after(st, res) or st for st, res in cases]
    mirrored = set(_js_obj("P2_RESULT_STATUS")) | {"Follow-up", "Note"}
    assert [x for c, x in zip(cases, page) if c[1] in mirrored] == [x for c, x in zip(cases, server) if c[1] in mirrored]
    after = pipeline_db.status_after
    assert after("contact", "No answer") is None and after("meetingset", "Mail sent") is None and after("meeting", "Reached") is None
    assert after("callback", "Mail sent") == "mailsent" and after("mailsent", "Reached") == "contact"
    assert after("contact", "Not interested") == "declined" and after("declined", "Reached") == "contact"
    assert after("nda", "Meeting arranged") is None  # a stale page cannot take an NDA back


def test_undo_restores_the_status_the_activity_log_holds(server: str, db: Path) -> None:  # noqa: F811
    """Review 23.12: a 2025 firm at Reached, No answer (keeps it), Reached (changes nothing), Back: still Reached,
    whatever the page sends. A row that did change the status goes back to the one before."""
    _review_firm(db)
    with pipeline_db.get_connection(db) as conn:
        conn.execute("UPDATE company_records SET outreach_status = 'contact' WHERE domain = 'dealer.de'")

    def log(result: str) -> int:
        code, body = _post(server, "/api/contact-log", {"domain": "dealer.de", "channel": "Call", "result": result})
        assert code == 200, body
        return body["entry"]["id"]

    def undo(row: int, status: str | None) -> str | None:
        req = urllib.request.Request(
            f"{server}/api/contact-log/{row}", method="DELETE", headers={"Content-Type": "application/json"},
            data=json.dumps({"restore": {"outreach_status": status}}).encode(),
        )
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read())["record"]["outreach_status"]

    log("No answer")
    assert undo(log("Reached"), "noanswer") == "contact"
    assert undo(log("Meeting arranged"), "noanswer") == "contact"
    assert _row(db, "dealer.de")["outreach_status"] == "contact"


def test_last_result_is_the_newest_logged_one() -> None:
    got = _node(
        "DATA.contact_log = { 'a.de': [{ id: 1, at: '2026-12-16T10:00:00', result: 'Reached' }, { id: 2, at: '2026-12-18T10:00:00', result: 'Call back' }],"
        " 'b.de': [{ id: 3, at: '2026-12-16T10:00:00', result: 'Reached' }, { id: 4, at: '2026-12-18T10:00:00', result: 'Follow-up' }] };"
        "console.log(JSON.stringify([p2LastRes({ domain: 'a.de', outreach_status: 'contact' }), p2LastRes({ domain: 'b.de', outreach_status: 'contact' }), p2LastRes({ domain: 'c.de' })]));"
    )
    assert got == ["callback", "mailsent", ""]  # Follow-up: how Chris logged his mails until 18.12


# --- the Long list suggestion: the rule checked against Roman's decisions, as a line of text
def _rule(role: str | None, cell: str | None, fit: int | None) -> str:
    """the reference: rule L of the review of 16.12 (211 of Roman's decisions, 120 matched, 57%)"""
    if not role or not cell:
        return "Out"
    if fit and fit >= 3:
        return "Enrich"
    if cell.startswith("1") and fit != 1:
        return "Enrich"
    if fit == 1 and role not in ("OEM", "CDM") and not cell.startswith("1"):
        return "Out"
    return "Long list"


def test_the_long_list_suggestion_follows_the_checked_rule() -> None:
    cells = [None, "1 Platform", "2 Add-on", "3 Review", "4 Out"]
    cases = [
        (role, cell, fit)
        for role in (None, "DST", "SER", "OEM", "CDM")
        for cell in cells
        for fit in (None, 1, 2, 3, 4)
    ]
    recs = [
        {"domain": f"f{i}.de", "klass_role": role, "taxo_cell": cell, "full_name": "F"}
        for i, (role, cell, fit) in enumerate(cases)
    ]
    research = {
        f"f{i}.de": {"fit": {"fit": fit}}
        for i, (_, _, fit) in enumerate(cases)
        if fit is not None
    }
    got = _node(
        "DATA.review_research = "
        + json.dumps(research)
        + "; var R = "
        + json.dumps(recs)
        + ";"
        "console.log(JSON.stringify(R.map(function(r) { var s = p2SuggestLl(r, p2View(r)); return [s.act, s.why]; })));"
    )
    for (role, cell, fit), (act, why) in zip(cases, got):
        assert act == _rule(role, cell, fit), (role, cell, fit, act)
        assert "of 4" not in why and (why or act == "Enrich"), (role, cell, fit, why)  # the badges show the fits; a reason only when it decides
    panel = TPL[
        TPL.index("function p2PanelLonglist") : TPL.index("function p2PanelEnriched")
    ]
    assert (
        "p2DecRow([['Long list', 'l'], ['Enrich', 'e']], d === 'Out' ? '' : d, '', 'c2')"
        in panel
    )  # both white: 57% is under 3 of 4
    assert ": p2SuggLine(s);" in panel


# --- the one panel: blocks, folds, keys, filters
def test_one_head_one_block_order_codes_folded() -> None:
    body = TPL[TPL.index("function p2PanelBody(") :][:400]
    at = [
        body.index(x)
        for x in (
            "p2HistBlk(",
            "p2ContactBlk(",
            "p2CompanyBlk(",
            "p2FinBlk(",
            "p2TalkBlk(",
            "p2CodesBlk(",
            "p2ResearchBlk(",
        )
    ]
    assert at == sorted(at)  # facts first, research last (Roman 16.12); "talking points should be below financials" (27.12)
    opened = _js_obj("P2_BLK_OPEN")
    assert all(
        "codes" not in v for v in opened.values()
    )  # Codes folded on every stage ("fold codes")
    assert opened["actionable"] == {"hist": 1, "contact": 1, "talk": 1, "research": 1}
    assert opened["crm"] == {"hist": 1, "contact": 1, "talk": 1}
    assert (
        "return p2Blk('company', 'Company', '', body, true);" in TPL
        and "return p2Blk('fin', 'Financials', '', body, true);" in TPL
    )  # always open
    for name in (
        "p2PanelLonglist",
        "p2PanelEnriched",
        "p2PanelActionable",
        "p2PanelCrm",
    ):
        fn = TPL[TPL.index("function " + name + "(") :][:1200]
        assert (
            "p2PanelHead(r, v, id) + p2PanelBody(r, v, id)" in fn
            and "p2Moves(r, id" in fn
        ), name


def test_one_type_size_and_keys_hidden() -> None:
    css = TPL[TPL.index("/* ===== THE ONE PANEL") : TPL.index("/* ===== ACTIVITY")]
    sizes = set(re.findall(r"font-size:\s*(\d+)px", css))
    assert sizes == {"13", "17"}, sizes
    weights = set(re.findall(r"font-weight:\s*(\d+)", css))
    assert weights <= {"400", "700"}, weights
    assert ".pf:not(.keys-on) .k { display: none; }" in css and "Show shortcut keys" in TPL


def test_one_letter_one_meaning() -> None:
    """Roman 16.12 ("b is bound double"): a result key is no other key on any stage."""
    lists = TPL[TPL.index("var P2_RESULTS = ") : TPL.index("var P2_STEPS = ")]
    named = dict((k, v) for v, k in re.findall(r"\['([^']+)', '(\w)'\]", lists))
    assert len({v: k for k, v in named.items()}) == len(named)  # one result, one letter, on calls and mails
    results = list(named)
    keys = TPL[TPL.index("// --- keys (Roman 16.12: one letter") :]
    keys = keys[: keys.index("\n});") ]
    handled = set(re.findall(r"k === '(\w)'", keys))  # every letter the handler acts on by itself
    assert len(results) == len(set(results)) and set(results) == {"r", "n", "b", "i", "s", "y", "x", "g"}
    assert not set(results) & handled, set(results) & handled
    assert "if (id === 'enriched' && k === 'p')" in keys  # the Impressum, i is Not interested
    assert "if (fa && fa !== document.body && fa.id !== 'pf-panel') return;" in keys  # a focused button never logs


def test_priority_and_responsible_in_the_head() -> None:
    got = _node(
        "function p2Ed(r, f, shown) { return shown; }"
        "function head(r) { return p2PanelHead(Object.assign({ domain: 'a.de', full_name: 'A GmbH' }, r), p2View(Object.assign({ domain: 'a.de', full_name: 'A GmbH' }, r)), 'enriched'); }"
        "var h = [head({ prio_v2: '2 Add-on', target_owner: 'chris' }), head({ prio_v2: '4 Out' }), head({ prio_v2: '3 Review', review_decision: 'out' }), head({ ma_count: 3 })];"
        "console.log(JSON.stringify(h.map(function(x) { return [(x.match(/data-prio-set/g) || []).length, (x.match(/data-who-set/g) || []).length, /class=\"on\" data-prio-set=\"2 Add-on\"/.test(x), /class=\"on\" data-who-set=\"chris\"/.test(x), />4 Out</.test(x), /class=\"bdg bad\">3 staff, too small/.test(x)]; })));"
    )
    assert got[0] == [3, 2, True, True, False, False]
    assert got[1][0] == 0 and got[1][4] and got[2][0] == 0 and got[2][4]  # Out: 4 Out, no buttons
    assert got[3][5] is True  # 3 staff breaks an Out rule: a red badge in the head


def test_badges_show_the_thesis_fit_at_one_look() -> None:
    """Roman 16.12 18:55: colored badges on top; red only for a real red flag (PE-owned, a group, an Out rule)."""
    got = _node(
        "function p2Ed(r, f, shown) { return shown; }"
        "function badges(r) { r = Object.assign({ domain: 'a.de', full_name: 'A GmbH' }, r); var h = p2Badges(r, p2View(r), 'enriched');"
        "  return (h.match(/class=\"bdg(?: [^\"]*)?\"[^>]*>[^<]*/g) || []).map(function(x) { return x.replace(/class=\"bdg ?([^\"]*)\"[^>]*>/, '$1|'); }); }"
        "console.log(JSON.stringify([badges({ taxo_cell: '1 Platform', ma_count: 40, gesellschafter_name: 'Hans Meier', gesellschafter_share_pct: 100 }),"
        "  badges({ taxo_cell: '3 Review', ma_count: 200, is_pe_backed: 1 }), badges({ ma_count: 12 })]));"
    )
    fam, pe, small = got
    assert fam == ["good|Thesis fit 4", "good|40 staff", "good|Family-owned"]
    assert pe == ["|Thesis fit 2", "bad|200 staff, too large", "bad|PE-owned"]
    assert small == ["|No thesis fit", "good|12 staff"]  # what is not known gets no badge (Roman 24.12)
    assert not any(b.startswith("bad|") for b in fam + small)  # no red without a red flag
    css = TPL[TPL.index("/* ===== THE ONE PANEL") : TPL.index("/* ===== ACTIVITY")]
    assert ".pf .flags2 li::marker { color: var(--ink-3); }" in css  # research points, no red bullets
    assert ".pf .blk { border-top: 1px solid var(--line); padding: 11px 0; }" in css  # more space between blocks


def test_four_filters_in_a_row_and_counts_follow_the_selection() -> None:
    fn = TPL[
        TPL.index("function renderP2Filters()") : TPL.index("function p2CloseMs()")
    ]
    fronts = _js_obj("P2_FRONT")
    # Roman 18.12 stage filters: Actionable and CRM put Responsible, Last result, Next try, Owner age in front
    assert fronts["crm"][:4] == ["who", "res", "next", "age"] and fronts["longlist"] == fronts["enriched"] == ["who", "tf", "staff", "own"]
    assert "P2_FRONT[id].filter(useful).slice(0, 4)" in fn  # four in a row on every stage, only those that can cut the list
    assert "base = stageAll.filter(function(r) { return p2Match(r, id, k); })" in fn
    assert (
        "if (p2FilterOn()) rows = rows.filter(function(r) { return p2Match(r, id); });"
        in TPL
    )  # the tabs count the filtered firms
    got = _node(
        "DATA.records = [{ domain: 'a.de', review_set: 'S', target_owner: 'roman', taxo_cell: '1 Platform', full_name: 'A' },"
        " { domain: 'b.de', review_set: 'S', target_owner: 'chris', taxo_cell: '1 Platform', full_name: 'B' },"
        " { domain: 'c.de', review_set: 'S', target_owner: 'roman', taxo_cell: '3 Review', full_name: 'C' }]; pf.batch = 'S';"
        "pf.f = { who: ['roman'] }; var t1 = p2Tally('longlist'); pf.f = {}; var t0 = p2Tally('longlist');"
        "pf.f = { who: ['roman'], tf: ['4'] }; var skipWho = DATA.records.filter(function(r) { return p2Match(r, 'longlist', 'who'); }).map(function(r) { return r.domain; });"
        "console.log(JSON.stringify({ t1: t1, t0: t0, skipWho: skipWho }));"
    )
    assert (
        got["t0"]["all"] == 3 and got["t1"]["all"] == 2
    )  # RD on: the tab counts Roman's firms
    assert got["skipWho"] == [
        "a.de",
        "b.de",
    ]  # the RD / CS counts follow the thesis-fit filter, not their own


def test_stage_filters_owner_age_last_result_next_try() -> None:
    """Roman 18.12: "I am missing some helpful filtering features across teh stages - e. g. by owner age etc.", then
    "Build all three". Owner age on every stage (Long list only with data), Last result and Next try on Actionable and
    CRM, which also lead the front row there. Age brackets are the Market page's."""
    got = _node(
        "function day(n) { var d = new Date(p2Today() + 'T12:00:00'); d.setDate(d.getDate() + n); return d.getFullYear() + '-' + ('0' + (d.getMonth() + 1)).slice(-2) + '-' + ('0' + d.getDate()).slice(-2); }"
        "var sunday = (7 - new Date(p2Today() + 'T12:00:00').getDay()) % 7;"
        "function nb(at) { return p2NextBracket({ next_step_at: at }); }"
        "function ab(r) { return p2AgeBracket(Object.assign({ domain: 'x.de', full_name: 'X GmbH' }, r)); }"
        "var a = { domain: 'a.de', review_set: 'S', full_name: 'A', gesellschafter_name: 'Hans Meier', gesellschafter_age: 66, outreach_status: 'callback', next_step_at: day(-1) };"
        "var b = { domain: 'b.de', review_set: 'S', full_name: 'B', gesellschafter_name: 'Eva Roth', gesellschafter_age: 45, outreach_status: 'sent' };"
        "pf.f = { age: ['60 to 69'], res: ['callback'], next: ['overdue'] };"
        "var act = [a, b].filter(function(r) { return p2Match(r, 'actionable'); }).map(function(r) { return r.domain; });"
        "pf.f = { res: ['noanswer'], next: ['today'] }; var enr = [a, b].filter(function(r) { return p2Match(r, 'enriched'); }).length;"
        "pf.f = { res: [''] }; var nores = [a, b].filter(function(r) { return p2Match(r, 'crm'); }).map(function(r) { return r.domain; });"
        "console.log(JSON.stringify({ over: nb(day(-3)), today: nb(day(0)), week: sunday ? nb(day(sunday)) : 'week', after: nb(day(sunday + 1)),"
        " none: nb(''), junk: nb('next week'), stamp: nb(day(0) + 'T09:00:00'),"
        " ages: [ab({ gesellschafter_name: 'Hans Meier', gesellschafter_age: 39 }), ab({ gesellschafter_name: 'Hans Meier', gesellschafter_age: 60 }),"
        "  ab({ gesellschafter_name: 'Hans Meier', gesellschafter_age: 70 }), ab({ gesellschafter_name: 'Muster Holding GmbH', gesellschafter_age: 70 }), ab({})],"
        " act: act, enr: enr, nores: nores, label: [p2ResLabel(''), p2ResLabel('callback'), p2ResLabel('declined')] }));"
    )
    assert got["over"] == "overdue" and got["today"] == "today" and got["stamp"] == "today"
    assert got["week"] == "week" and got["after"] == "later" and got["none"] == "none" and got["junk"] == "none"
    assert got["ages"] == ["Under 40", "60 to 69", "70 and over", "70 and over", "Unknown"]  # the age the panel and Market show
    assert got["act"] == ["a.de"]  # all three on Actionable
    assert got["enr"] == 2  # Last result and Next try are not shown on Enriched, so they never hide a firm there
    assert got["nores"] == ["b.de"]  # a Phase 1 letter ('sent') has no logged result yet
    assert got["label"] == ["None", "Call back", "Lost"]
    tpl = TPL
    assert "of: function(f) { return p2AgeWord(f.age); }, order: P2_AGE }" in tpl  # the analysis counts the same brackets

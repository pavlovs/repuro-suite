"""v2.1.57 (Roman 24.12.2026): "think about how Chris and I will use the tool from every stage"; on the texts: "you
corrected the ones I mentioned but did not look at the "style of the mistake" so similar things around the whole tool"."""

import json
import re
import sqlite3
from pathlib import Path

import pytest

from src.pipeline import review
from src.pipeline.dashboard import _phase2_payload
from tests.test_funnel_v2138 import _node
from tests.test_today_view import _board, _r

TPL = (Path(__file__).resolve().parents[1] / "src" / "pipeline" / "templates" / "dashboard_v2.html").read_text(encoding="utf-8")
DAY = "function day(n) { var d = new Date(p2Today() + 'T12:00:00'); d.setDate(d.getDate() + n); return d.getFullYear() + '-' + ('0' + (d.getMonth() + 1)).slice(-2) + '-' + ('0' + d.getDate()).slice(-2); }"


def _fns(*names: str) -> str:
    out = []
    for n in names:
        a = TPL.index(f"\nfunction {n}(") + 1
        out.append(TPL[a : TPL.index("\n}\n", a) + 3] if "\n" in TPL[a : TPL.index("}\n", a)] else TPL[a : TPL.index("\n", a) + 1])
    return "\n".join(out)


# the page's own save, log and undo code against a small stand-in for the server: `db` is the stored record
SAVES = (
    DAY + "var SERVE_MODE = true, p2LogBusy = false, toasts = [], down = false, F = {}, db = { domain: 'a.de', review_set: 'S', review_decision: 'enrich', act_decision: 'call', next_step_at: null, outreach_status: null, target_owner: null, manual_note: null };"
    "function showToast(t) { toasts.push(t); } function p2Rerender() {} function renderP2Queue() {} function p2LogButtons() {} function p2LogKey() { return 'k'; } function p2FunnelEvents() { return []; }"
    "var document = { getElementById: function(id) { return id in F ? { value: F[id], focus: function() {} } : null; } };"
    "function store(u) { if (down) return Promise.reject(new Error('down')); Object.keys(u).forEach(function(f) { if (f in db) db[f] = u[f] === '' ? null : u[f]; }); return Promise.resolve({ record: Object.assign({}, db) }); }"
    "var sent = {}; function patchCompany(d, u) { sent = u; return store(u); }"
    "function fetch(url, o) { var b = JSON.parse(o.body), del = o.method === 'DELETE'; if (down) return Promise.resolve({ ok: false, text: function() { return Promise.resolve('down'); }, json: function() { return Promise.resolve({ ok: false, error: 'down' }); } });"
    " db.outreach_status = del ? b.restore.outreach_status : P2_RESULT_STATUS[b.result]; var rec = { outreach_status: db.outreach_status, next_step_at: db.next_step_at };"
    " return Promise.resolve({ ok: true, json: function() { return Promise.resolve({ ok: true, entry: { id: 7, result: b.result, channel: b.channel, at: '2026-12-25' }, record: rec }); } }); }"
    "function wait() { return new Promise(function(ok) { setTimeout(ok, 5); }); }"
    "var r; function load() { r = Object.assign({}, db); DATA.records = [r]; DATA.contact_log = {}; p2UndoStack = []; p2Ui.nextWas = null; pf.batch = P2_ALL; }"
    "function type(d) { p2Ui.nextWas = p2Ui.nextWas || { d: 'a.de', at: r.next_step_at || '' }; p2SetFields(r, { next_step_at: d }, true); F['pf-nextat'] = d; return wait(); }"
    "function log(res) { pf.stage = p2StageOf(r); F['pf-res'] = res; F['pf-callnote'] = 'note'; p2LogNow(r); return wait(); }"
    "function undo() { p2Undo(); return wait(); }"
    "function same() { return ['next_step_at', 'outreach_status', 'target_owner', 'manual_note'].every(function(f) { return (r[f] || null) === (db[f] || null); }); }"
)


def _saves(js: str) -> object:
    code = TPL[TPL.index("var P2_UNDO_FIELDS = [") : TPL.index("// a code button: Segment / Role")] + _fns("p2Who", "p2LogCh", "p2LastCh")
    return _node(code + SAVES + "(async function() { " + js + " })().catch(function(e) { console.error(e); process.exit(1); });")


# a data load that lands between the Undo click and its answer replaces the page's records: the undone state still shows
def test_undo_shows_after_the_data_was_reloaded_meanwhile() -> None:
    got = _saves(
        "var o = []; load(); p2SetFields(r, { act_decision: 'mail' }); await wait(); o.push([db.act_decision, r.act_decision]);"
        "p2Undo(); r = Object.assign({}, db, { act_decision: 'mail' }); DATA.records = [r]; await wait(); o.push([db.act_decision, r.act_decision]);"
        "db.next_step_at = null; load(); F['pf-nextat'] = ''; await log('No answer'); var was = db.outreach_status;"
        "p2Undo(); r = Object.assign({}, db, { outreach_status: was }); DATA.records = [r]; await wait(); o.push([was, db.outreach_status, r.outreach_status || null]);"
        "console.log(JSON.stringify(o));"
    )
    assert got == [["mail", "mail"], ["call", "call"], ["noanswer", None, None]]


def test_one_undo_takes_back_the_result_and_its_date() -> None:
    got = _saves(
        "var o = []; db.next_step_at = day(-3); load(); F['pf-nextat'] = ''; await log('No answer'); o.push([db.outreach_status, db.next_step_at, same()]); await undo(); o.push([db.outreach_status, db.next_step_at === day(-3), same()]);"
        "db.next_step_at = null; load(); await type(day(5)); await log('Not interested'); o.push([db.outreach_status, db.next_step_at, same()]); await undo(); o.push([db.outreach_status, db.next_step_at, same(), p2UndoStack.length]);"
        "db.next_step_at = null; load(); await type(day(5)); await log('Call back'); o.push([db.outreach_status, db.next_step_at === day(5), same()]); await undo(); o.push([db.outreach_status, db.next_step_at, same()]);"
        "console.log(JSON.stringify(o));"
    )
    assert got == [["noanswer", None, True], [None, True, True], ["declined", None, True], [None, None, True, 0], ["callback", True, True], [None, None, True]]


def test_a_date_someone_else_set_since_stays() -> None:
    got = _saves(
        "var o = []; db.next_step_at = day(-3); load(); F['pf-nextat'] = ''; db.next_step_at = day(12); await log('No answer'); o.push([db.next_step_at === day(12), same()]); await undo(); o.push([db.next_step_at === day(12), same()]);"
        "db.next_step_at = day(-3); load(); F['pf-nextat'] = ''; await log('No answer'); db.next_step_at = day(12); await undo(); o.push([db.next_step_at === day(12), same()]);"
        "db.manual_note = 'old'; load(); await p2SetFields(r, { manual_note: 'new' }); await wait(); db.target_owner = 'roman'; r.target_owner = 'roman'; await undo(); o.push([db.manual_note, db.target_owner, same()]);"
        "console.log(JSON.stringify(o));"
    )
    assert got == [[True, True], [True, True], [True, True], ["old", "roman", True]]


def test_undo_never_touches_what_somebody_else_decided() -> None:
    got = _saves(
        "var o = []; Object.assign(db, { klass_segment: 'MIT', prio_v2: '1 Platform', prio_v2_hand: 0 }); load();"
        # Chris changes the segment, Roman marks the firm Out, the page has not refreshed: only the segment goes back
        "await p2SetFields(r, { klass_segment: 'POC' }); await wait(); db.review_decision = 'out'; await undo(); o.push([db.klass_segment, db.review_decision]);"
        # a priority Roman set since stays, whether Chris undoes a date or his own priority
        "db.review_decision = 'enrich'; load(); await type(day(5)); db.prio_v2 = r.prio_v2 = '3 Review'; sent = {}; await undo(); o.push([db.next_step_at, db.prio_v2, 'restore_prio_v2_hand' in sent]);"
        "db.prio_v2 = '1 Platform'; load(); await p2SetFields(r, { prio_v2: '2 Add-on' }); await wait(); db.prio_v2 = r.prio_v2 = '3 Review'; await undo(); o.push([db.prio_v2, r.prio_v2]); console.log(JSON.stringify(o));"
    )
    assert got == [["MIT", "out"], [None, "3 Review", False], ["3 Review", "3 Review"]]


def test_undo_waits_for_the_log_it_would_take_back() -> None:
    got = _saves("load(); F['pf-nextat'] = ''; var saving = log('Reached'); p2Undo(); await saving; console.log(JSON.stringify([db.outreach_status, r.outreach_status, toasts]));")
    assert got == ["contact", "contact", ["Still saving"]]


def test_a_date_typed_and_taken_back_is_no_typed_date() -> None:
    got = _node(
        DAY + _fns("p2LogForm", "p2LogCh", "p2LastCh") + "var r = { domain: 'a.de', review_decision: 'enrich', act_decision: 'call', outreach_status: 'callback', next_step_at: day(-3) };"
        "p2Ui.nextWas = { d: 'a.de', at: day(-3) }; console.log(JSON.stringify(/id=\"pf-nextat\"[^>]*value=\"([^\"]*)\"/.exec(p2LogForm(r, 'crm'))[1]));"
    )
    assert got == ""  # the overdue date is not filled in, so the next log uses it up


def test_a_failed_save_or_undo_leaves_the_screen_as_the_database() -> None:
    got = _saves(
        "var o = []; db.manual_note = 'old'; load(); await p2SetFields(r, { manual_note: 'new' }); await wait(); down = true; await undo(); o.push([r.manual_note, db.manual_note, p2UndoStack.length]);"
        "down = false; await undo(); o.push([r.manual_note, db.manual_note, p2UndoStack.length]); down = true; await p2SetFields(r, { manual_note: 'x' }); await wait(); o.push([r.manual_note, db.manual_note, p2UndoStack.length]);"
        "down = false; await log('Reached'); down = true; await undo(); o.push([r.outreach_status, db.outreach_status, p2UndoStack.length]); console.log(JSON.stringify(o));"
    )
    assert got == [["new", "new", 1], ["old", "old", 0], ["old", "old", 0], ["contact", "contact", 1]]


# --- CRM: whom to call next
def test_crm_lists_what_is_due_first() -> None:
    got = _node(
        DAY + "function f(d, st, at, x) { return Object.assign({ domain: d, full_name: d, review_set: 'S', outreach_status: st, next_step_at: at }, x || {}); }"
        "DATA.records = [f('later.de', 'callback', day(30)), f('lost.de', 'declined', day(-9)), f('none.de', 'callback', null), f('today.de', 'mailsent', day(0)),"
        " f('over2.de', 'mailsent', day(-2)), f('over9.de', 'contact', day(-9)), f('out.de', 'callback', day(-3), { review_decision: 'out' })];"
        "DATA.contact_log = {}; DATA.records.forEach(function(r, i) { DATA.contact_log[r.domain] = [{ id: i + 1, at: '2026-12-01', result: 'Call back', channel: 'Call' }]; });"
        "pf.batch = 'S'; console.log(JSON.stringify(p2Rows('crm').map(function(r) { return r.domain + ' ' + p2CrmGroup(r); })));"
    )
    assert got == ["over9.de overdue", "over2.de overdue", "today.de today", "none.de none", "later.de later", "lost.de declined", "out.de out"]


def test_a_logged_call_uses_up_its_date() -> None:
    """The date in the form is the date that gets logged: a due one is not filled in again (cold read of 25.12: "Next try" stood on a day nine days ago)."""
    got = _node(
        DAY + _fns("p2LogForm", "p2LogCh", "p2LastCh") + "function shown(at, res, typed) { var r = { domain: 'a.de', review_decision: 'enrich', act_decision: 'call', outreach_status: 'callback', next_step_at: at };"
        " p2Ui.res = { 'a.de': res }; p2Ui.nextWas = typed ? { d: 'a.de', at: '' } : null; return /id=\"pf-nextat\"[^>]*value=\"([^\"]*)\"/.exec(p2LogForm(r, 'crm'))[1]; }"
        "var d = [day(-3), day(0), day(9)]; console.log(JSON.stringify([shown(d[0], ''), shown(d[1], 'No answer'), shown(d[2], 'No answer') === p2Date(d[2]), shown(d[1], 'No answer', true) === p2Date(d[1]), shown(d[2], 'Call back')]));"
    )
    assert got == ["", "", True, True, ""]  # due: used up; later: stays; typed just now: stays; Call back always asks for its date
    assert "next = P2_RESULT_STATUS[res] === 'declined' ? '' : iso;" in TPL  # a no needs no date


# --- filters: one table for matching, counting and showing
def test_every_filter_has_its_reader_its_name_and_its_place() -> None:
    fn = TPL[TPL.index("function p2FilterDefs()") : TPL.index("function p2CloseMs()")]
    ids = re.findall(r"(\w+): (?=function|t2Flags)", TPL[TPL.index("var P2_F = {") : TPL.index("var P2_FILTER_IDS")])
    got = _node("console.log(JSON.stringify(P2_FILTER_IDS));")
    assert ids == got and len(got) == 19
    for k in got:
        assert re.search(r"\b" + k + r": \['", fn), k  # a name and options
    rest = re.search(r"var rest = \[([^\]]+)\]", fn).group(1)
    assert set(re.findall(r"'(\w+)'", rest)) == set(got)  # none is lost when it does not make the front row
    use = TPL[TPL.index("function useful(k)") :][:600]
    assert "return n[o[0]] && n[o[0]] < stageAll.length;" in use  # a filter that cuts nothing on the stage is not drawn


def test_ownership_on_the_long_list_falls_back_to_the_website() -> None:
    got = _node(
        "DATA.review_research = { 'a.de': { fit: { fit: 3, ownership: 'independent' } }, 'b.de': { fit: { fit: 3, ownership: 'independent' } }, 'c.de': { fit: { fit: 3, ownership: 'independent' } } };"
        "function o(r) { return p2FlagsOf(Object.assign({ review_set: 'S', full_name: 'X' }, r)).own[0]; }"
        "console.log(JSON.stringify([o({ domain: 'a.de' }), o({ domain: 'b.de', gesellschafter_name: 'Anna Muster' }), o({ domain: 'c.de', review_decision: 'enrich', enriched_at: 'x' })]));"
    )
    assert got == ["Independent", "Family", "Unknown"]  # the register wins; past the Long list only the register counts


# --- texts
def test_a_flag_that_only_repeats_unknown_is_dropped() -> None:
    flags = ["Staff size not stated", "Ownership not disclosed on the website", "Staff size and ownership not stated", "Ownership and independence not stated in the text.",
             "Staff size not stated; likely a small firm", "Healthcare customers not named", "Heavy reliance on one vendor"]
    got = _node("console.log(JSON.stringify(" + json.dumps(flags) + ".filter(function(x) { return !p2OnlyGap(x); })));")
    assert got == flags[4:]


def test_amounts_follow_the_house_format() -> None:
    tpl = TPL[TPL.index("function p2Eur(e) {") :]
    fn = tpl[: tpl.index("\n}\n") + 3]
    got = _node(fn + "console.log(JSON.stringify([5231000, 1000000, 360000, 99600, 40000, 79400, 0].map(p2Eur)));")
    assert got == ["5.2 M€", "1.0 M€", "0.36 M€", "0.10 M€", "40 K€", "79 K€", "0 K€"]


PHASE2 = TPL[TPL.index("// ===== PHASE 2 FUNNEL") : TPL.index("function renderReviewList()")] + TPL[TPL.index("// ===== FUNNEL ANALYSIS (Roman") : TPL.index("// ===== END TODAY")]
CODE = re.sub(r"(?m)^\s*//.*$|\s//\s[^'\n]*$", "", PHASE2)


@pytest.mark.parametrize(
    "gone",
    ["Taxonomy cell", " of 4'", "approach master", "No approach record", "Not known", "No contact known", "No personal mail", "No website research", "per the website", "from the register'", "by the contact search'",
     "Best route", "register estimate", ", assumed", "to do of ", "Not yet reviewed", "Not decided or Dig deeper", "platform size", "add-on size", "old v1 code", "'TF '", "'RF '", "Notes on this firm",
     "What to find out before Call", "4 is the best fit", "axis from secondary activity'", "personal or a colleague", "loading the"],
)
def test_no_machine_text_comes_back(gone: str) -> None:
    left = [line.strip()[:160] for line in CODE.splitlines() if gone in line and "P2_FLAG_WORD" not in line and "'consumables trade': 'Sells" not in line]
    assert not left, left


def test_phase1_pages_carry_no_explaining_lines() -> None:
    for gone in ("Wo der Operator", "Welche Felder wurden", "Was passiert mit den", "hint: 'Every record", "panel-hint", "'The 2025 letter campaign'"):
        assert gone not in TPL, gone


# --- talking points (Roman 17.12: "good to go")
def _research(p: Path) -> Path:
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE talking_points (domain, prompt_version, fit, hook, problem, loesung, sources, quotes_verified, flags)")
    prob = json.dumps([{"text": "Kauft PCs zu", "quote": "Wir kaufen PCs", "url": "https://a.de", "verified": True}])
    row = lambda d, v, fit="yes", ok=1, flags="[]", hook="Hook": (d, v, fit, json.dumps([hook]), prob, '["Loesung"]', '[{"label": "Start", "url": "https://a.de"}]', ok, flags)
    c.executemany("INSERT INTO talking_points VALUES (?,?,?,?,?,?,?,?,?)", [
        row("www.a.de", "tp-v2", hook="alt"), row("a.de", "tp-v10", hook="neu"), row("b.de", "tp-v2"), row("b.de", "tp-v3", fit="no"),
        row("c.de", "tp-v2", ok=0), row("d.de", "tp-v2", flags='["quote not on site"]')])
    c.commit()
    c.close()
    return p


def test_talking_points_newest_version_verified_only(tmp_path: Path, monkeypatch) -> None:
    out = tmp_path / "talking_points.json"
    assert review.write_talking_points(out, _research(tmp_path / "research.db")) == 1
    monkeypatch.setattr(review.settings, "PIPELINE_DB_PATH", tmp_path / "pipeline.db")
    got = review.load_talking_points(["www.a.de", "b.de", "c.de", "d.de"])
    assert list(got) == ["www.a.de"] and got["www.a.de"]["hook"] == ["neu"] and got["www.a.de"]["problem"][0]["quote"] == "Wir kaufen PCs"
    out.write_text("{broken", encoding="utf-8")
    assert review.load_talking_points(["a.de"]) == {}  # never breaks the page


def test_talking_points_reach_chris_and_stand_below_financials() -> None:
    data = {"records": [{"domain": "a.de", "review_set": "S"}, {"domain": "z.de"}], "talking_points": {"a.de": {"hook": ["x"]}, "z.de": {"hook": ["y"]}}}
    assert _phase2_payload(data, {})["talking_points"] == {"a.de": {"hook": ["x"]}}
    body = TPL[TPL.index("function p2PanelBody(") :][:420]
    # Roman 27.12: "financials and company are both fixed and very important to decide if we even need talking points"
    assert "p2ContactBlk(r, v, id) + p2CompanyBlk(r, v, id) + p2FinBlk(r, v, id) + (id === 'longlist' ? '' : p2TalkBlk(r))" in body


# --- Activity: Long list = to decide + Out + Actionable (Roman 18.12: "numbers of the firms should fit together all together")
def test_the_activity_chart_adds_up_to_the_long_list() -> None:
    recs = [_r("new.de"), _r("kept.de", review_decision="long list"), _r("enr.de", review_decision="enrich"), _r("out.de", review_decision="out"),
            _r("act.de", review_decision="enrich", act_decision="call")]
    out = _board(recs, {}, {}, "var P = tdPipe(DATA.records, '');"
                 "var k = { sub: { calls: 0, mails: 0 }, todo: { call: [], mail: [] }, cb: { due: [], overdue: [] } }, S = { reviewed: [], enriched: [], actionable: [], out: [], reached: [], meeting: [] };",
                 "tdBoard(P, k, 'all', '', '2026-12-16', P);")["html"]
    text = re.sub(r"<[^>]+>", "", out)
    for part in ("2 to decide", "1 kept", "1 to contact", "1 out"):
        assert part in text, part


# --- the lists
def test_a_row_says_whose_call_it_is_and_the_last_result() -> None:
    got = _node(
        "DATA.contact_log = { 'a.de': [{ id: 1, at: '2026-12-15', result: 'Call back', channel: 'Call' }, { id: 2, at: '2026-12-18', result: 'Follow-up', channel: 'Mail' }],"
        " 'b.de': [{ id: 3, at: '2026-12-15', result: 'Reached', channel: 'Call' }, { id: 4, at: '2026-12-18', result: 'No answer', channel: 'Call' }] };"
        "var a = { domain: 'a.de', full_name: 'DUB-Inserat (anonym): Dienstleister', target_owner: 'chris', outreach_status: 'callback' }, b = { domain: 'b.de', full_name: 'B GmbH', target_owner: 'roman', outreach_status: 'contact' };"
        + _fns("p2RowHtml") + "function t(r) { return p2RowHtml('crm', r).replace(/<[^>]+>/g, '|').replace(/[|]+/g, '|'); }"
        "pf.f = {}; var o = [t(a), t(b)]; pf.f = { who: ['chris'] }; o.push(t(a)); console.log(JSON.stringify(o));"
    )
    assert got == ["|Dienstleister|Mail sent|CS|", "|B GmbH|Reached|RD|", "|Dienstleister|Mail sent|"]


@pytest.mark.parametrize("raw,shown", [
    ("+4921528925448", "+49 2152 8925448"), ("+493012345678", "+49 30 12345678"), ("+4915123456789", "+49 151 23456789"), ("+493320312345", "+49 33203 12345"),
    ("+499417886215", "+49 941 7886215"), ("+436503867417", "+43 650 3867417"), ("02922 / 877 22 71", "02922 / 877 22 71")])
def test_phone_numbers_keep_the_area_code_together(raw: str, shown: str) -> None:
    assert _node(f"console.log(JSON.stringify(p2FmtPhone({raw!r})));") == shown


def test_every_colour_the_popup_uses_exists() -> None:
    # the Got it button was white on white: --accent was never defined
    css = TPL[TPL.index("/* ===== WHAT'S NEW MODAL") :][:2500]
    for v in set(re.findall(r"var\((--[\w-]+)\)", css[: css.index(".wn-modal .wn-btn:hover")])):
        assert f"{v}:" in css, v

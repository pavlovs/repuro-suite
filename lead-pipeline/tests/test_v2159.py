"""v2.1.59 (Roman 30.12.2026): "Why is MedCare Visions only in history with 2025 Phase 1, Batch 9? I asked you like a
trillion times if you are sure id did not contact anyone and you said yes?"; and his three approved cuts: the first look of
a day starts on the firms that are due, CRM counts only those (the one red number), no codes in the Actionable rows."""

import json
import re
import sys
from pathlib import Path

from src.pipeline import approach as A
from src.pipeline.approach import Evidence
from src.pipeline.dashboard import PHASE2_FIELDS
from tests.test_approach import LETTER, _firm, _master
from tests.test_funnel_v2138 import _node

LP = Path(__file__).resolve().parents[1]
TPL = (LP / "src" / "pipeline" / "templates" / "dashboard_v2.html").read_text(encoding="utf-8")

# one mailing of 24.09.2026 as five sources record it
MAILING = [
    Evidence("2026-09-24", "letter", "vMaster Letter sent (letter or mail)", "vMaster:Targets"),
    Evidence("2026-09-24", "mail", "BA9 mail, first contact", "Flo BA9/BA10 mails:261208"),
    Evidence("2026-09", "mail", "September 2026 mail", "tracker v6:Serienbriefe"),
    Evidence("2026-09-24", "mail", "mail to the firm", "mailbox scan 08.12.2026"),
    Evidence("2026-09-24", "mail", "2 mails sent to the firm, 0 received, 2026-09-24 to 2026-09-24", "mailboxes live"),
]
REPLY = Evidence("2026-09-24", "reply", "interested, offered a call (Claude from the mail 30.12.2026)", "manual")
CALL = Evidence("2026-09-29", "call", "open to a second talk (Claude from the note 30.12.2026)", "manual")
MEETING = Evidence("2026-09-29", "meeting", "call or meeting not_x", "Granola")


def _contacts(tmp_path: Path, ev: list, rec: dict | None = None, logs: tuple = ()) -> list:
    reg = _master(tmp_path, [_firm("mcv.de", "Visionshaus GmbH", ev)] if ev else [])
    return A.assess({"domain": "mcv.de", "full_name": "Visionshaus GmbH", "briefaktion": "BA9", **(rec or {})}, reg, logs).contacts


def _rows(cs: list) -> list:
    return [(c["date"], c["what"], c["n"]) for c in cs]


# --- one row per contact ---------------------------------------------------------------------


def test_one_mailing_in_five_sources_is_one_contact(tmp_path):
    cs = _contacts(tmp_path, [*MAILING, REPLY, CALL, MEETING])
    assert _rows(cs) == [("2026-09-29", "Call", 1), ("2026-09-24", "Reply by mail", 0), ("2026-09-24", "Mail sent", 1)]
    assert cs[0]["note"] == "open to a second talk" and cs[0]["src"] == ["manual", "Granola"]
    assert cs[1]["note"] == "interested, offered a call"  # who wrote the record stays out
    assert len(cs[2]["src"]) == 5  # every source sits on the hover


def test_a_batch_tag_alone_says_no_record_of_a_send_and_no_year(tmp_path):
    for tag, words in (("BA9", "On the list for batch 9, no record of a send"), ("testbatch", "On the list for the test batch, no record of a send")):
        assert _rows(_contacts(tmp_path, [], {"briefaktion": tag})) == [("", words, 0)]
    for tag in ("BA11", None):  # never a letter list
        assert _contacts(tmp_path, [], {"briefaktion": tag}) == []


def test_the_letter_two_sources_date_differently_is_one_letter_with_our_date(tmp_path):
    tracker = Evidence("2026-05-12", "letter", "letter (Serienbriefe Sent)", "tracker v6:Serienbriefe")
    master = Evidence("2026-05-20", "letter", "vMaster Letter sent (letter or mail)", "vMaster:Targets")
    cs = _contacts(tmp_path, [tracker, master], {"briefaktion": "BA8", "outreach_sent_at": "2026-05-20"})
    assert _rows(cs) == [("2026-05-20", "Letter sent, batch 8", 1)]
    assert set(cs[0]["src"]) == {"ALLEX", "tracker v6", "vMaster"}
    far = Evidence("2025-06-17", "letter", "letter", "longlist v3:Sent_BA1-7")  # eleven months earlier is another letter
    assert len(_contacts(tmp_path, [tracker, far])) == 2


def test_hubspots_copy_of_a_mail_is_not_a_second_mail(tmp_path):
    ours = Evidence("2025-06-18", "mail", "3 mails sent to the firm, 2 received, 2025-06-18 to 2025-07-16", "mailboxes live")
    hub = Evidence("2025-06-19", "crm", "HubSpot 4 email(s) 2025-06-19 to 2025-07-16", "HubSpot")
    assert _rows(_contacts(tmp_path, [ours, hub])) == [("2025-06-18", "Mail sent, 2 mails back, last mail 16.07.2025", 1)]
    assert _rows(_contacts(tmp_path, [hub])) == [("2025-06-19", "Mail, last mail 16.07.2025", 1)]


def test_a_logged_contact_is_left_to_the_log_and_an_undone_one_does_not_come_back(tmp_path):
    seen = Evidence("2026-12-16", "contact", "Call Call back", "ALLEX live copy:contact log")
    mail = Evidence("2026-12-15", "mail", "1 mails sent to the firm, 0 received, 2026-12-15 to 2026-12-15", "mailboxes live")
    logs = ({"at": "2026-12-16T12:00:00", "channel": "Call", "result": "Call back"}, {"at": "2026-12-15T12:00:00", "channel": "Mail", "result": "Mail sent"})
    assert _contacts(tmp_path, [seen, mail], {"briefaktion": None}, logs) == []
    assert _contacts(tmp_path, [seen], {"briefaktion": None}) == []  # the log row was taken back in ALLEX
    enquiry = Evidence("2026-12-15", "broker", "DUB Projekt X via Y: enquired by Roman; title", "broker list 2026")
    assert _contacts(tmp_path, [enquiry], {"briefaktion": None}, logs) == []  # the enquiry is the mail logged that day
    undated = Evidence("", "broker", "DUB Projekt X via Y: enquired by Roman; title", "broker list 2025")
    assert _contacts(tmp_path, [enquiry, undated], {"briefaktion": None}, logs) == []


def test_a_linked_firm_comes_with_its_last_dated_contact(tmp_path):
    sister = _firm("sister.de", "Sister GmbH", [Evidence("", "status", "outreach status callback", "ALLEX live copy"), Evidence("2026-12-18", "contact", "Mail Follow-up", "ALLEX live copy:contact log")], addrs={"97230|roentgenstr14"})
    a = A.assess({"domain": "novetec.de", "full_name": "Novetec GmbH", "openregister_address": "Röntgenstr. 14, 97230 Estenfeld", "briefaktion": "testbatch"}, _master(tmp_path, [sister]))
    assert a.state == "related" and [x.split(": ", 1)[1] for x in a.links] == [
        "2026-12-18 contact: Mail Follow-up [ALLEX live copy:contact log]",
        "status: outreach status callback [ALLEX live copy]",
    ]


def test_what_is_listed_but_not_counted(tmp_path):
    nda = Evidence("2025-11-04", "status", "NDA signed 04.11.2025, Repuro and X (Claude NDA sweep 15.12.2026)", "manual")
    folder = Evidence("2025-07-11", "deal", "deal folder opened (X)", "3_Targets")
    enquiry = Evidence("2026-08-24", "broker", "DUB Projekt X via Y: enquired by Flo; title", "broker list 2026")
    listed = Evidence("2026-08-20", "broker", "DUB Projekt X via Y: on Repuro broker list, contact not logged there; title", "broker list 2026")
    assert _rows(_contacts(tmp_path, [nda, folder, enquiry, listed])) == [
        ("2026-08-24", "Broker enquiry", 1),
        ("2026-08-20", "On a broker list, no contact logged", 0),
        ("2025-11-04", "NDA signed", 0),
        ("2025-07-11", "Deal folder opened", 0),
    ]
    stage = Evidence("", "stage", "vMaster stage Contact Made", "vMaster:Targets")
    assert _rows(_contacts(tmp_path, [stage])) == [("", "Marked as approached, no date on record", 0)]


def test_a_phase2_login_sees_that_and_when_never_how_it_went(tmp_path):
    nda = Evidence("2025-11-04", "status", "NDA signed 04.11.2025, Repuro and X (Claude NDA sweep 15.12.2026)", "manual")
    back = Evidence("2025-06-18", "mail", "3 mails sent to the firm, 2 received, 2025-06-18 to 2025-07-16", "mailboxes live")
    safe = A.safe_contacts(_contacts(tmp_path, [*MAILING, REPLY, CALL, nda, back]))
    assert [(c["date"], c["what"]) for c in safe] == [("2026-09-29", "Call"), ("2026-09-24", "Mail sent"), ("2025-06-18", "Mail sent, last mail 16.07.2025")]
    assert all(not c["note"] and not c["src"] for c in safe)
    assert "appr_contacts" in PHASE2_FIELDS
    src = (LP / "src" / "pipeline" / "dashboard.py").read_text(encoding="utf-8")
    assert '"appr_contacts": approach.safe_contacts(' in src  # the full rows never reach a Phase 2 login


# --- the builder: Granola and single contacts --------------------------------------------------


def test_the_builder_reads_granola_calls_and_single_contacts(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(LP / "tools"))
    sys.modules.pop("approach_master_build", None)
    import approach_master_build as B

    g = tmp_path / "261230_granola_meetings.json"
    g.write_text(
        json.dumps(
            {
                "exported_at": "2026-12-30T10:00:00",
                "meetings": [
                    {"id": "not_a", "at": "2026-09-29T11:00:00+02:00", "domains": ["mcv.de", "repuro.de"]},
                    {"id": "not_b", "at": "2026-10-01T11:00:00+02:00", "domains": ["investor.com", "gmail.com"]},
                    {"id": "not_c", "at": "2026-10-02T11:00:00+02:00", "domains": ["repuro.de"]},
                    {"id": "not_d", "at": "2099-01-01T11:00:00+02:00", "domains": ["mcv.de"]},
                ],
            }
        ),
        encoding="utf-8",
    )
    m = tmp_path / "manual.csv"
    m.write_text('domain,name,kind,date,detail,by,at\nmcv.de,Visionshaus,reply,2026-09-24,interested,Claude,30.12.2026\n', encoding="utf-8")
    monkeypatch.setitem(B.SRC, "granola", g)
    monkeypatch.setitem(B.SRC, "manual", m)
    b = B.Builder()
    b.manual()
    b.granola({"mcv.de"})
    ev = [(e.date, e.kind, e.source, e.proof) for e in b.firms["mcv.de"].evidence]
    assert ev == [("2026-09-24", "reply", "manual", True), ("2026-09-29", "meeting", "Granola", True)]
    assert "investor.com" not in b.firms  # only firms we know
    assert any("1 of 4 meetings have no outside invitee" in n for n in b.notes)


# --- the page ----------------------------------------------------------------------------------


def _fns(*names: str) -> str:
    out = []
    for n in names:
        a = TPL.index(f"\nfunction {n}(") + 1
        line = TPL[a : TPL.index("\n", a) + 1]
        out.append(line if line.rstrip().split("  //")[0].rstrip().endswith("}") else TPL[a : TPL.index("\n}\n", a) + 3])
    return "\n".join(out)


PAGE = (
    "function p2Esc(s) { return String(s == null ? '' : s); } function actorLabel(a) { return a || ''; } function p2Ed(r, f, h) { return h; }"
    "function p2Blk(k, t, sum, body) { return { sum: sum, text: body.replace(/<br>/g, ' / ').replace(/<[^>]+>/g, '|').replace(/\\|+/g, '|') }; }"
)


def test_history_and_badge_read_the_same_contacts():
    got = _node(
        PAGE
        + _fns("p2HistBlk", "p2ApprWord")
        + "var c = [{ date: '2026-09-29', what: 'Call', note: 'open to a second talk', src: ['Granola'], n: 1 }, { date: '2026-09-24', what: 'Reply by mail', note: '', src: [], n: 0 }, { date: '2026-09-24', what: 'Mail sent', note: '', src: ['vMaster', 'mailboxes'], n: 1 }];"
        "var m = { domain: 'mcv.de', briefaktion: 'BA9', appr: 'approached', appr_phase: '1', appr_recontact: 'x', appr_contacts: c };"
        "var t = { domain: 't.de', briefaktion: 'BA9', appr: 'check', appr_contacts: [{ date: '', what: 'On the list for batch 9, no record of a send', note: '', src: [], n: 0 }] };"
        "var l = { domain: 'l.de', appr: 'approached', appr_phase: '1', appr_contacts: [{ date: '2026-03', what: 'Follow-up mail sent', src: [], n: 1 }] };"
        "DATA.contact_log = { 'l.de': [{ id: 1, at: '2026-12-16T10:00:00', channel: 'Call', result: 'Call back', by: 'roman', note: 'in January' }] };"
        "console.log(JSON.stringify({ m: p2HistBlk(m, {}, 'actionable'), mw: p2ApprWord(m), t: p2HistBlk(t, {}, 'longlist'), tw: p2ApprWord(t), l: p2HistBlk(l, {}, 'crm'), lw: p2ApprWord(l) }));"
    )
    assert got["m"]["sum"] == "Call 29.09.2026"
    assert got["m"]["text"].strip("|") == "29.09.2026|Call / open to a second talk|24.09.2026|Reply by mail|24.09.2026|Mail sent"
    assert got["mw"]["t"] == "Approached twice, cleared to call again"
    assert got["mw"]["tip"].split("\n") == ["29.09.2026: Call (Granola)", "24.09.2026: Reply by mail", "24.09.2026: Mail sent (vMaster, mailboxes)"]
    assert got["t"]["sum"] == "Batch 9, no record of a send" and "202" not in got["t"]["text"]
    assert got["tw"]["t"] == "Approached before?" and got["tw"]["tip"] == "On the list for batch 9, no record of a send"
    assert got["l"]["sum"] == "Call back, 16.12.2026" and "03.2026|Follow-up mail sent" in got["l"]["text"]
    assert got["lw"]["t"] == "Approached twice"


def test_the_badge_dates_the_contact_with_a_linked_firm():
    got = _node(
        PAGE
        + _fns("p2ApprWord")
        + "var r = { domain: 'n.de', appr: 'related', appr_phase: '1', appr_contacts: [], appr_lines: ['related to Sister GmbH (sister.de), address: 2026-12-18 contact: Mail Follow-up [ALLEX live copy:contact log]', 'related to Sister GmbH (sister.de), address: status: outreach status callback [ALLEX live copy]'] };"
        "var u = Object.assign({}, r, { appr_lines: [r.appr_lines[1]] }); console.log(JSON.stringify([p2ApprWord(r), p2ApprWord(u)]));"
    )
    assert got[0]["t"] == "Linked firm approached" and got[0]["bad"] is True
    assert "18.12.2026: Mail Follow-up" in got[0]["tip"] and "no date" not in got[0]["tip"]
    assert "Marked as approached, no date on record" in got[1]["tip"]


def test_no_year_is_written_into_the_page():
    code = "\n".join(re.sub(r"(^|\s)//.*", "", x) for x in TPL[TPL.index("// --- state: batch, stage") :].splitlines())
    assert not re.search(r"'[^'\n]*\b2025\b[^'\n]*'", code)  # a hard-coded 2025 hid the mailing of September 2026


DAY = (
    "var store = {}; localStorage.setItem = function(k, v) { store[k] = v; };"
    "function day(n) { var d = new Date(p2Today() + 'T12:00:00'); d.setDate(d.getDate() + n); return d.getFullYear() + '-' + ('0' + (d.getMonth() + 1)).slice(-2) + '-' + ('0' + d.getDate()).slice(-2); }"
    "var document = { getElementById: function() { return null; } };"
    "function crm(d, who, n, o) { return Object.assign({ domain: d, review_set: 'S', review_decision: 'enrich', act_decision: 'call', outreach_status: 'callback', target_owner: who, next_step_at: n == null ? null : day(n) }, o); }"
    "function act(d, who) { return { domain: d, review_set: 'T', review_decision: 'enrich', act_decision: 'call', target_owner: who }; }"
    "function start(rows, set) { DATA.records = rows; DATA.contact_log = {}; rows.forEach(function(r) { if (r.outreach_status) DATA.contact_log[r.domain] = [{ id: 1, at: '2026-12-16', channel: 'Call', result: 'Call back' }]; });"
    " p2MeKnown = true; p2Day = day(-1); p2DayTried = p2DayFresh = p2LinkDay = ''; pf.stage = 'longlist'; pf.batch = P2_ALL; pf.f = {}; if (set) set(); p2DayStart(true); return [pf.stage, pf.batch, Object.keys(pf.f).length]; }"
)


def test_the_first_look_of_a_day_starts_where_something_waits():
    got = _node(
        DAY
        + "var due = crm('a.de', 'roman', -3), today = crm('t.de', 'roman', 0), later = crm('b.de', 'roman', 4), theirs = crm('c.de', 'chris', -1), no = crm('n.de', 'roman', -3, { outreach_status: 'declined' });"
        "var o = {}; o.due = start([due, act('x.de', 'roman')]); o.day = store.allex_p2day === p2Today();"
        "o.today = start([today]); o.later = start([later, act('x.de', 'roman')]); o.theirs = start([theirs, act('x.de', 'roman')]); o.lost = start([no]); o.none = start([theirs]);"
        "pf.stage = 'enriched'; p2DayStart(true); o.same = pf.stage;"  # the same day: a reload or a refresh stays
        "o.link = start([due], function() { p2LinkDay = p2Today(); });"
        "o.hidden = start([due, act('x.de', 'roman')], function() { pf.batch = ['T']; pf.f = { who: ['chris'] }; });"
        "o.kept = start([due, act('x.de', 'roman')], function() { pf.batch = ['S']; pf.f = { who: ['roman'] }; });"
        "console.log(JSON.stringify(o));"
    )
    assert got["due"][0] == got["today"][0] == "crm" and got["day"] is True
    assert got["later"][0] == got["theirs"][0] == "actionable"
    assert got["lost"][0] == got["none"][0] == "enriched"
    assert got["same"] == "enriched" and got["link"][0] == "longlist"
    assert got["hidden"] == ["crm", "*", 0]  # yesterday's batch and filter would hide the due firm
    assert got["kept"] == ["crm", ["S"], 1]


def test_the_day_starts_on_the_data_in_hand_and_never_moves_under_the_hands():
    got = _node(
        DAY
        + "var due = crm('a.de', 'roman', -3), open = act('x.de', 'roman'), o = {}; function wait(touch) { start([due]); p2Day = day(-1); p2DayTried = p2DayFresh = ''; p2MeKnown = true;"
        " store = {}; DATA.records = [open]; DATA.contact_log = {}; pf.stage = 'longlist'; var a = [p2DayStart(), pf.stage, store.allex_p2day || ''];"  # what the page came with
        " p2Touched = !!touch; DATA.records = [due, open]; DATA.contact_log = { 'a.de': [{ id: 1, at: '2026-12-16', channel: 'Call', result: 'Call back' }] };"
        " return a.concat([p2DayStart(), p2DayStart(true), pf.stage, store.allex_p2day === p2Today()]); }"
        "o.still = wait(false); o.busy = wait(true);"
        "p2Day = day(-1); p2DayTried = p2DayFresh = ''; p2MeKnown = false; pf.stage = 'longlist'; o.who = [p2DayStart(true), pf.stage]; p2MeKnown = true; o.who.push(p2DayStart(), pf.stage, p2Day === p2Today());"
        "console.log(JSON.stringify(o));"
    )
    # at once on the data in hand, not again until the fresh data is in, then the due firm counts
    assert got["still"] == [True, "actionable", "", False, True, "crm", True]
    assert got["busy"] == [True, "actionable", "", False, False, "actionable", True]  # clicked meanwhile: stays, the day has started
    assert got["who"] == [False, "longlist", True, "crm", True]  # not before the page knows who is signed in


def test_crm_counts_what_is_due_and_is_the_one_red_number():
    got = _node(
        DAY
        + "DATA.records = [crm('a.de', 'roman', -3), crm('t.de', 'chris', 0), crm('b.de', 'roman', 4), crm('n.de', 'roman', null), crm('o.de', 'roman', -3, { review_decision: 'out' }), act('x.de', 'roman')];"
        "DATA.records.forEach(function(r) { if (r.outreach_status) DATA.contact_log[r.domain] = [{ id: 1, at: '2026-12-16', channel: 'Call', result: 'Call back' }]; }); pf.batch = P2_ALL;"
        "console.log(JSON.stringify([p2Tally('crm').open, p2Tally('actionable').open]));"
    )
    assert got == [2, 1]
    assert "'<span class=\"n' + (crm && t.open ? ' duen' : '')" in TPL.replace("+ '<span", "'<span").replace("s.label + ", "")
    assert " with the next step due today or earlier, " in TPL
    css = TPL[TPL.index(".pf .funnel button .n {") : TPL.index(".pf .funnel button.on::after")]
    assert "font-weight: 700; color: var(--ink-3); line-height" in css and ".n.duen { color: var(--ci-alert); }" in css


def test_no_codes_in_the_actionable_rows():
    row = TPL[TPL.index("function p2RowHtml(") : TPL.index("function renderP2Queue(")]
    assert "if (id === 'actionable') codes = '';" in row


def test_a_tab_left_open_overnight_starts_its_day():
    assert "assignRefIds(DATA.records); _p2DataAt = at; p2DayStart(true);" in TPL  # every data load
    assert "window.addEventListener('focus', function() { if (p2Day !== p2Today()) p2Wake(); });" in TPL
    assert "if (document.visibilityState === 'visible') p2Wake(); });" in TPL
    assert ".then(function(){ p2MeKnown = true; if (p2DayStart() && phase2On()) renderP2List(); });" in TPL

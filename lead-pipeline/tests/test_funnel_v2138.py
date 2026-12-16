"""Roman's funnel fixes of 11.12.2026 (v2.1.38, dashboard v2.1.54): "All batches" in the batch dropdown, the
review list's filter controls and the "Not yet reviewed" box, stage tabs "<to do> / <reached the stage>" (since 15.12), each
firm in exactly one stage (Longlist = every firm that did not go to Enrich), Phase 1 approached firms out of
the funnel (proof only: a sent date, a Phase 1 status or the master; a batch tag alone is nothing), CRM =
Phase 2 contacts only, the funnel analysis as the first page of Review, "No register match" as one state,
notes authoritative once set, no helper sentences."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from src.pipeline import site_frame as sf
from src.pipeline.dashboard import _build_html
from tests.test_m42_taxo_v2 import _patch, csv_file, db, server  # noqa: F401  (fixtures)
from tests.test_m43_actionable import _review_firm, _row

TPL = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "pipeline"
    / "templates"
    / "dashboard_v2.html"
)


# --- node harness on the funnel's own code (the data layer, no DOM)
def _block() -> str:
    html = _build_html({"records": []}, serve_mode=False)
    a = html.index("// ===== PHASE 2 FUNNEL")
    parts = [html[a : html.index("// --- render: the whole funnel view", a)]]
    for start, end in (
        ("function p2NotesText(r)", "// owner first, managing director if the owner is no person"),
        ("function p2General(mail)", "function p2Translit("),
        ("function p2NameTokens(n)", "// firm -> every owner with share and age"),
        ("function p2SizeFlag(n)", "function p2Evidence(r)"),
        ("function p2SameFirm(a, b)", "// opens the Impressum in the website pane"),
        ("// firm -> every owner with share and age", "// size flag: thresholds"),
        ("// --- the one panel (Roman 16.12", "// History: every logged call"),  # the panel's words and head (16.12)
        ("// Company: owner (the full owner list on hover)", "function p2CompanyBlk("),
    ):
        parts.append(html[html.index(start) : html.index(end)])
    return "\n".join(parts)


def _node(js: str) -> object:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    prelude = (
        "var DATA = { records: [], review_research: {}, review_register: {}, contact_log: {} };"
        "function escapeHtml(s) { return String(s == null ? '' : s); }"
        "var location = { search: '' }; var localStorage = { getItem: function() { return null; }, setItem: function() {} };"
        "function URLSearchParams() { return { get: function() { return null; } }; }"
        "var mode = 'funnel', activeIdx = 0; function getActor() { return 'roman'; } function persistViewState() {}"
    )
    out = subprocess.run(
        [node],
        input=prelude + _block() + js,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


RECS = [
    # Phase 1 approached with proof: a sent date and a 2025 status -> not in the funnel at all
    {
        "domain": "p1.de",
        "review_set": "S",
        "review_decision": "long list",
        "briefaktion": "BA3",
        "outreach_sent_at": "2025-05-01",
        "outreach_status": "followup1",
        "full_name": "P1",
    },
    # the master says Phase 1 -> out as well
    {
        "domain": "m.de",
        "review_set": "S",
        "master_approached": "Phase 1",
        "full_name": "M",
    },
    # a batch tag alone is not approached: the firm stays in the funnel
    {
        "domain": "tag.de",
        "review_set": "S",
        "review_decision": "enrich",
        "briefaktion": "BA9",
        "gesellschafter_name": "X",
        "full_name": "Tag",
    },
    {
        "domain": "a.de",
        "review_set": "S",
        "review_decision": "enrich",
        "gesellschafter_name": "X",
        "full_name": "A",
    },
    {"domain": "b.de", "review_set": "S", "full_name": "B"},
    {
        "domain": "c.de",
        "review_set": "S",
        "review_decision": "enrich",
        "gesellschafter_name": "X",
        "act_decision": "call",
        "full_name": "C",
    },
    {"domain": "o.de", "review_set": "S", "review_decision": "out", "full_name": "O"},
    # register pull done, nothing found: one state, still open for a decision
    {
        "domain": "n.de",
        "review_set": "S",
        "review_decision": "enrich",
        "enriched_at": "2026-12-11T14:52:01",
        "full_name": "N",
    },
    # still waiting for the register pull
    {
        "domain": "w.de",
        "review_set": "S",
        "review_decision": "enrich",
        "full_name": "W",
    },
    # another batch
    {
        "domain": "t1.de",
        "review_set": "T",
        "klass_segment": "DEV",
        "klass_role": "DST",
        "full_name": "T1",
    },
    {
        "domain": "t2.de",
        "review_set": "T",
        "review_decision": "out",
        "klass_segment": "MIT",
        "full_name": "T2",
    },
]


def _run(js: str) -> object:
    return _node(
        "DATA.records = "
        + json.dumps(RECS)
        + "; pf.batch = 'S'; var R = {}; DATA.records.forEach(function(r) { R[r.domain] = r; });"
        + js
    )


def test_each_firm_sits_in_one_stage_and_phase1_firms_are_out() -> None:
    got = _run(
        "console.log(JSON.stringify({"
        " stages: ['p1.de', 'tag.de', 'a.de', 'b.de', 'c.de', 'o.de', 'n.de', 'w.de'].map(function(d) { return p2StageOf(R[d]); }),"
        " inFunnel: ['p1.de', 'm.de', 'tag.de', 'b.de'].map(function(d) { return p2InFunnel(R[d]); }),"
        " phase1: ['p1.de', 'm.de', 'tag.de'].map(function(d) { return p2Phase1(R[d]); }),"
        " funnelRows: p2FunnelRows().map(function(r) { return r.domain; }).sort(),"
        " waiting: p2FunnelRows().filter(p2Waiting).map(function(r) { return r.domain; }) }));"
    )
    assert got["stages"] == [
        "longlist",
        "enriched",
        "enriched",
        "longlist",
        "actionable",
        "longlist",
        "enriched",
        "enriched",
    ]
    assert got["inFunnel"] == [False, False, True, True] and got["phase1"] == [
        True,
        True,
        False,
    ]
    assert got["funnelRows"] == [
        "a.de",
        "b.de",
        "c.de",
        "n.de",
        "o.de",
        "tag.de",
        "w.de",
    ]
    assert got["waiting"] == ["w.de"]


def test_tabs_count_to_do_of_reached_per_stage() -> None:
    got = _run(
        "console.log(JSON.stringify({ ll: p2Tally('longlist'), en: p2Tally('enriched'), ac: p2Tally('actionable'), crm: p2Tally('crm') }));"
    )
    # Longlist: b.de open of the 7 funnel firms (p1 and m are not in the funnel)
    assert got["ll"] == {"open": 1, "all": 7}
    # Enriched: tag, a, n open (n = no register match) of the 5 Enrich firms (c went on to Call; w waits for the register)
    assert got["en"] == {"open": 3, "all": 5}
    assert got["ac"] == {"open": 1, "all": 1} and got["crm"] == {"open": 0, "all": 0}


def test_phase2_contact_makes_a_firm_crm_even_after_phase1() -> None:
    # Roman 16.12: CRM only once a person is reached; a No answer keeps the firm on Actionable with its next try
    got = _run(
        "DATA.contact_log = { 'p1.de': [{ id: 1, result: 'Reached' }], 'c.de': [{ id: 2, result: 'No answer' }] };"
        "R['p1.de'].outreach_status = 'contact'; R['c.de'].outreach_status = 'noanswer';"
        "console.log(JSON.stringify({ p1: [p2InFunnel(R['p1.de']), p2StageOf(R['p1.de'])], c: p2StageOf(R['c.de']),"
        " crm: p2Tally('crm'), ac: p2Tally('actionable'), rows: p2StageAll('crm').map(function(r) { return r.domain; }).sort() }));"
    )
    assert got["p1"] == [True, "crm"] and got["c"] == "actionable"
    assert got["crm"] == {"open": 1, "all": 1} and got["ac"] == {"open": 1, "all": 2}  # a CRM firm passed Actionable
    assert got["rows"] == ["p1.de"]


def test_not_yet_reviewed_box_lists_open_or_every_firm_of_the_stage() -> None:
    got = _run(
        "var ticked = p2StageAll('longlist').map(function(r) { return r.domain; });"
        "p2OpenOnly.longlist = false; var all = p2StageAll('longlist').map(function(r) { return r.domain; });"
        "var words = all.map(function(d) { return p2Word('longlist', R[d]); });"
        "var en = p2StageAll('enriched').map(function(r) { return r.domain + ':' + p2Word('enriched', R[r.domain]); });"
        "p2OpenOnly.enriched = false; var enAll = p2StageAll('enriched').map(function(r) { return r.domain; });"
        "console.log(JSON.stringify({ ticked: ticked, all: all, words: words, en: en, enAll: enAll, box: [p2OpenOnlyOn('longlist'), p2OpenOnlyOn('actionable')] }));"
    )
    assert got["ticked"] == ["b.de"]
    assert got["all"] == ["b.de", "o.de"] and got["words"] == [
        "",
        "Out",
    ]  # Enrich firms sit in Enriched, not here
    assert sorted(got["en"]) == ["a.de:", "n.de:No match", "tag.de:"]
    assert sorted(got["enAll"]) == ["a.de", "n.de", "tag.de"]
    assert got["box"] == [False, False]


def test_all_batches_filters_and_sort() -> None:
    got = _run(
        "pf.batch = '*'; var n = p2SetRows().length, label = p2SetLabel();"
        "pf.f = { seg: ['DEV'] }; var seg = p2Rows('longlist').map(function(r) { return r.domain; });"
        "pf.f = { dec: ['out'] }; p2OpenOnly.longlist = false; var out = p2Rows('longlist').map(function(r) { return r.domain; }).sort();"
        "pf.f = {}; pf.sort = 'name'; var byName = p2Rows('longlist').map(function(r) { return r.domain; });"
        "console.log(JSON.stringify({ n: n, label: label, seg: seg, out: out, byName: byName, on: p2FilterOn() }));"
    )
    assert got["n"] == len(RECS) and got["label"] == "All batches"
    assert got["seg"] == ["t1.de"] and got["out"] == ["o.de", "t2.de"]
    assert got["byName"] == ["b.de", "o.de", "t1.de", "t2.de"] and got["on"] is False


def test_no_register_match_is_one_state() -> None:
    got = _run(
        "console.log(JSON.stringify([p2RegNoMatch(R['n.de']), p2RegNoMatch(R['a.de']), p2RegNoMatch(R['w.de']), p2Open('enriched', R['n.de']),"
        " p2Flags({ staff: 30, ownership: '', red_flags: [] }, true).own[0] === 'Unknown',"
        " p2MdTag({ managing_director: 'Muster Anna', owner: 'Dr. Anna Muster', owner_is_person: false }),"
        " p2MdTag({ managing_director: 'Jan Kurz', owner: 'Eva Lang' })]));"
    )
    assert got == [
        True,
        False,
        False,
        True,
        True,
        '<span class="tag2">name in the owner firm</span>',  # a qualifier is a tag (16.12)
        "",
    ]


# --- notes: manual_note is authoritative once set (also empty)
def test_notes_show_manual_note_once_set_even_empty() -> None:
    got = _node(
        "console.log(JSON.stringify([p2NotesText({ review_comment: 'old', manual_note: null }),"
        " p2NotesText({ review_comment: 'old', manual_note: '' }), p2NotesText({ review_comment: 'old', manual_note: 'mine' })]));"
    )
    assert got == ["old", "", "mine"]


def test_emptied_note_is_stored_empty_not_null(server: str, db: Path) -> None:  # noqa: F811
    _review_firm(db)
    assert _patch(server, "dealer.de", {"manual_note": "old comment plus"})[0] == 200
    st, body = _patch(server, "dealer.de", {"manual_note": ""})
    assert (
        st == 200
        and body["record"]["manual_note"] == ""
        and _row(db, "dealer.de")["manual_note"] == ""
    )


# --- the template: analysis under Review, the batch dropdown, no helper sentences
def test_analysis_is_a_rail_item_and_phase1_holds_the_old_pages() -> None:
    # Roman 12.12 (C6): Funnel, Fit rules, Funnel analysis, Phase 1; no German rail or sub nav; no stored sub page decides the analysis
    tpl = TPL.read_text(encoding="utf-8")
    rail = tpl[tpl.index('<div class="side-modes">') : tpl.index('<div class="side-foot"')]
    assert len(re.findall(r'class="side-mode(?: active)?" data-mode', rail)) == 5  # Today since v2.1.52
    for s in ('data-mode="funnel" title="Funnel"', 'data-mode="today" title="Activity log"', 'data-mode="rules" title="Fit rules"', 'data-mode="analysis" title="Funnel analysis"', 'data-mode="phase1" title="Phase 1"'):
        assert s in rail, s
    assert "fanalysis" not in tpl and 'data-mode="review"' not in tpl
    assert "if (mode === 'analysis') { renderFunnelAnalysis(); return; }" in tpl
    assert "if (el.dataset.mode === 'phase1') el.style.display = 'none';" in tpl  # Phase 2 logins: no Phase 1 item
    items = tpl[tpl.index("var P1_ITEMS = [") : tpl.index("var SUBNAV = {")]
    assert items.count("{ id: '") == 12 and "group: 'map'" in items
    for w in ("Auswertung", "Karte", "Lead-Liste", "Batch-Übersicht", "Änderungslog", "Nachfassen"):
        assert w not in items and w not in tpl[tpl.index("var TITLES = {") : tpl.index("var P1_ITEMS = [")], w
    assert "'Target 5'" not in tpl
    fa = tpl[tpl.index(".fa {") : tpl.index(".fa * {")]
    assert "overflow-x: auto" in fa


def test_batch_dropdown_tabs_and_box_markup() -> None:
    tpl = TPL.read_text(encoding="utf-8")
    assert "> All batches</label>" in tpl and "var P2_ALL = '*';" in tpl
    assert "'<span class=\"w\"> / ' + t.all.toLocaleString('en') + '</span></span></button>'" in tpl and "funnel-total" not in tpl
    assert "ms('who', 'RD / CS'" in tpl and "who.indexOf(r.target_owner || '') < 0" in tpl  # Responsible filter (Roman 12.12)
    assert "'Not yet reviewed' : 'Not decided or Dig deeper'" in tpl
    for s in (
        "ms('seg', 'Segment'",
        "ms('role', 'Role'",
        "ms('tf', 'Thesis fit'",
        "ms('rf', 'Research fit'",
        "ms('flag', 'Site flags'",
        "ms('dec', 'Outcome'",
        "ms('src', 'Source'",
        "'priority, then thesis fit' : 'thesis fit, then research fit'",  # Enriched and Actionable : Long list (14.12)
    ):
        assert s in tpl, s


def test_no_helper_sentences_in_the_funnel_screens() -> None:
    tpl = TPL.read_text(encoding="utf-8")
    for s in (
        "No firm in this stage.",
        "Decide in Enriched",
        " reviewed</div>'",
        "It is pulled automatically",
        "Type what you know about this firm",
        "Found by the research agent",
        "An agent tests the usual mail patterns",
        "1. Mail patterns",
        "Changes of shareholders, managing directors",
        "Granola notes land here later",
        "Not recorded before this tool",
        "the register pull resolves it",
        "not listed in the register data yet",
        'title="What to find out"',
        "Street unknown",
    ):
        assert s not in tpl, s
    assert "Copy of the site without scripts" not in Path(sf.__file__).read_text(
        encoding="utf-8"
    )
    assert "How the two fits are decided" in tpl  # the fit-rules lookup screen stays


# --- undo of a Notes edit puts back exactly the stored value (review finding 1); Phase 1 firms in a cell (finding 2)
def _node_undo(js: str) -> object:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    html = _build_html({"records": []}, serve_mode=False)
    undo = html[html.index("var P2_UNDO_FIELDS = ") : html.index("// one contact_log row (+ the status it stands for)")]
    prelude = (
        "var DATA = { records: [], review_research: {}, review_register: {}, contact_log: {} };"
        "function escapeHtml(s) { return String(s == null ? '' : s); }"
        "var location = { search: '' }; var localStorage = { getItem: function() { return null; }, setItem: function() {} };"
        "function URLSearchParams() { return { get: function() { return null; } }; }"
        "var mode = 'funnel', activeIdx = 0, SERVE_MODE = false; function getActor() { return 'roman'; } function persistViewState() {}"
        "var document = { getElementById: function() { return null; }, querySelectorAll: function() { return []; }, activeElement: null, addEventListener: function() {} };"
        "function showToast() {} function patchCompany() { return Promise.resolve({}); } function renderP2Queue() {} function renderP2Record() {}"
    )
    out = subprocess.run([node], input=prelude + _block() + undo + js, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_undo_of_a_notes_edit_restores_null_or_empty_exactly() -> None:
    got = _node_undo(
        "var a = { domain: 'a.de', review_set: 'S', review_comment: 'old', manual_note: null }; DATA.records = [a]; pf.batch = 'S';"
        "p2SetFields(a, { manual_note: '' }); var cleared = [a.manual_note, p2NotesText(a)];"
        "p2Undo(); var back = [a.manual_note, p2NotesText(a)];"
        "var b = { domain: 'b.de', review_set: 'S', review_comment: 'old', manual_note: '' }; DATA.records = [b];"
        "p2SetFields(b, { manual_note: 'mine' }); p2Undo(); var emptied = [b.manual_note, p2NotesText(b)];"
        "console.log(JSON.stringify({ cleared: cleared, back: back, emptied: emptied }));"
    )
    assert got["cleared"] == ["", ""]          # the seed is gone once the note is emptied
    assert got["back"] == [None, "old"]        # undo puts the NULL back: the seed shows again
    assert got["emptied"] == ["", ""]          # undo of a typed note puts '' back, never NULL


def test_phase1_firm_in_an_analysis_cell_is_not_listed_or_counted() -> None:
    got = _run(
        "pf.only = { label: 'All firms', doms: ['p1.de', 'b.de', 'o.de'] };"
        "console.log(JSON.stringify({ ll: p2Tally('longlist'), rows: p2StageAll('longlist').map(function(r) { return r.domain; }).sort() }));"
    )
    # pf.only lists every cell firm on every stage, except a Phase 1 approached one: no stage, no count
    assert got["ll"] == {"open": 1, "all": 2} and got["rows"] == ["b.de", "o.de"]


# --- Roman's points of 11.12 (evening): marks, Phase 1 list, several batches, editable red flags, the Actionable flow
def test_manual_work_marks_and_register_filter() -> None:
    recs = [
        {"domain": "h.de", "review_set": "S", "review_decision": "enrich", "gesellschafter_name": "Muster Holding GmbH", "full_name": "H"},
        {"domain": "f.de", "review_set": "S", "review_decision": "enrich", "gesellschafter_name": "Anna Muster", "full_name": "F"},
        {"domain": "n.de", "review_set": "S", "review_decision": "enrich", "enriched_at": "2026-12-11T14:52:01", "full_name": "N"},
        {"domain": "w.de", "review_set": "S", "review_decision": "enrich", "full_name": "W"},
    ]
    got = _node(
        "DATA.records = " + json.dumps(recs) + "; pf.batch = 'S'; var R = {}; DATA.records.forEach(function(r) { R[r.domain] = r; });"
        "var states = ['h.de', 'f.de', 'n.de', 'w.de'].map(function(d) { return p2RegState(R[d]); });"
        "var words = ['h.de', 'f.de', 'n.de'].map(function(d) { return p2Word('enriched', R[d]); });"
        "pf.f = { reg: ['holding', 'nomatch'] }; var rows = p2Rows('enriched').map(function(r) { return r.domain; }).sort();"
        "console.log(JSON.stringify({ states: states, words: words, rows: rows }));"
    )
    assert got["states"] == ["holding", "found", "nomatch", "waiting"]
    assert got["words"] == ["Holding", "", "No match"]
    assert got["rows"] == ["h.de", "n.de"]


def test_phase1_firms_listed_on_request_and_several_batches() -> None:
    got = _run(
        "var before = p2StageAll('longlist').map(function(r) { return r.domain; });"
        "p2Ui.p1Open = true; var after = p2StageAll('longlist').map(function(r) { return r.domain; });"
        "var p1 = p2Phase1Rows().map(function(r) { return r.domain; }).sort();"
        "pf.batch = ['S', 'T']; var two = p2SetRows().length, label = p2SetLabel();"
        "pf.batch = ['gone']; var fallback = p2SetLabel();"
        "console.log(JSON.stringify({ before: before, after: after, p1: p1, two: two, label: label, fallback: fallback }));"
    )
    assert got["before"] == ["b.de"] and got["after"] == ["b.de", "m.de", "p1.de"] and got["p1"] == ["m.de", "p1.de"]
    assert got["two"] == len(RECS) and got["label"] == "S, T"
    assert got["fallback"] == "T"  # the newest set when the stored one is gone (no vMaster set in the test data)


def test_red_flags_edited_list_wins_and_group_rule_from_the_website() -> None:
    got = _node(
        "DATA.review_research = { 'g.de': { fit: { fit: 3, red_flags: ['Research flag'], ownership: 'subsidiary' } } };"
        "var g = { domain: 'g.de', review_set: 'S', gesellschafter_name: 'United MedTec Holding GmbH', full_name: 'G' };"
        "var e = { domain: 'e.de', review_set: 'S', red_flags: 'Mine 1\\nMine 2\\n', full_name: 'E' };"
        "var vg = p2View(g), ve = p2View(e);"
        "console.log(JSON.stringify({ gown: vg.ownership, ggroup: vg.group, gsugg: vg.suggestion, eflags: ve.red_flags }));"
    )
    assert got["gown"] == "Group" and got["ggroup"] == "a group (per the website)"
    assert got["gsugg"] == {"act": "Out", "why": "group-owned per the website"}
    assert got["eflags"] == ["Mine 1", "Mine 2"]


def test_red_flags_stored_as_typed_and_empty_stays_empty(server: str, db: Path) -> None:  # noqa: F811
    _review_firm(db)
    st, body = _patch(server, "dealer.de", {"red_flags": "Flag a\nFlag b"})
    assert st == 200 and _row(db, "dealer.de")["red_flags"] == "Flag a\nFlag b"
    st, body = _patch(server, "dealer.de", {"red_flags": ""})
    assert st == 200 and _row(db, "dealer.de")["red_flags"] == ""


def test_actionable_flow_markup_and_crm_next_steps() -> None:
    tpl = TPL.read_text(encoding="utf-8")
    # the channel switch and the moves (v4, 16.12): Call / Mail on the log form, Back, Dig deeper, Out in one row
    assert "'data-ch=\"' + c.toLowerCase() + '\"'" in tpl and "' data-t=\"deeper\"'" in tpl
    assert "else if (t === 'deeper' && r)" in tpl
    assert "contact: 'Meeting arranged', meetingset: 'Meeting held'" in tpl  # the CRM list starts on the next step
    assert "(id !== 'longlist' && p2Target(v) && !r.contact_route ? '<dt>Direct contact</dt><dd>' + p2ResearchBlock(r, v)" in tpl  # until the job ran (Roman 16.12)
    assert "Why it fits" not in tpl
    assert "id=\"pf-filter-more\"" in tpl and "ms('reg', 'Register'" in tpl
    assert "Approached in Phase 1 (' + (p2Ui.p1Open" in tpl
    assert "grid-template-columns: repeat(4, 1fr)" in tpl
    assert "Then three caps apply" not in tpl and "Hard rules first" not in tpl


def test_red_flags_undo_exact_and_pe_verdict() -> None:
    got = _node_undo(
        "var a = { domain: 'a.de', review_set: 'S', red_flags: null, full_name: 'A' }; DATA.records = [a]; pf.batch = 'S';"
        "p2SetFields(a, { red_flags: 'one' }); p2Undo(); var backNull = a.red_flags;"
        "var b = { domain: 'b.de', review_set: 'S', red_flags: '', full_name: 'B' }; DATA.records = [b];"
        "p2SetFields(b, { red_flags: 'two' }); p2Undo(); var backEmpty = b.red_flags;"
        "DATA.review_research = { 'p.de': { fit: { fit: 3, ownership: 'pe' } }, 'f.de': { fit: { fit: 3, ownership: 'subsidiary' } } };"
        "var vp = p2View({ domain: 'p.de', gesellschafter_name: 'Some Capital GmbH', full_name: 'P' }), vf = p2View({ domain: 'f.de', gesellschafter_name: 'Anna Muster', full_name: 'F' });"
        "console.log(JSON.stringify({ backNull: backNull, backEmpty: backEmpty, pe: [vp.ownership, vp.suggestion.act], fam: vf.ownership }));"
    )
    assert got["backNull"] is None and got["backEmpty"] == ""
    assert got["pe"] == ["PE", "Out"] and got["fam"] == "Family"  # a register person beats the website verdict


def test_phase2_login_edits_red_flags_and_sees_them(server: str, db: Path) -> None:  # noqa: F811
    import json as _json
    import urllib.request
    from tests.test_m42_taxo_v2 import _patch_as
    _review_firm(db)
    st, body = _patch_as(server, "dealer.de", {"red_flags": "Chris flag"}, "chris", "chris")
    assert st == 200, body
    assert body["record"]["red_flags"] == "Chris flag"
    req = urllib.request.Request(server + "/api/data", headers={"X-Remote-User": "chris"})
    with urllib.request.urlopen(req) as resp:
        recs = _json.loads(resp.read())["records"]
    assert [r for r in recs if r["domain"] == "dealer.de"][0]["red_flags"] == "Chris flag"
    assert _patch(server, "dealer.de", {"red_flags": 5})[0] == 400


def test_phase1_firm_set_back_to_enrich_is_in_the_funnel_again() -> None:
    # Roman 14.12: a Phase 1 firm without an answer that is set back to Enrich is called again (MedCare Visions among 30)
    got = _run(
        "R['p1.de'].review_decision = 'enrich';"
        "console.log(JSON.stringify({ p1: [p2InFunnel(R['p1.de']), p2StageOf(R['p1.de'])], m: p2InFunnel(R['m.de']) }));"
    )
    assert got["p1"] == [True, "enriched"] and got["m"] is False

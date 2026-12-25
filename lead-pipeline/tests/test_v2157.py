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

TPL = (Path(__file__).resolve().parents[1] / "src" / "pipeline" / "templates" / "dashboard_v2.html").read_text(encoding="utf-8")
DAY = "function day(n) { var d = new Date(p2Today() + 'T12:00:00'); d.setDate(d.getDate() + n); return d.getFullYear() + '-' + ('0' + (d.getMonth() + 1)).slice(-2) + '-' + ('0' + d.getDate()).slice(-2); }"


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
    got = _node(
        DAY + "console.log(JSON.stringify([p2NextAfter(day(-3), day(-3), 'Mail sent'), p2NextAfter(day(0), day(0), 'No answer'), p2NextAfter(day(9), day(9), 'Mail sent') === day(9),"
        " p2NextAfter(day(-3), day(4), 'No answer') === day(4), p2NextAfter(day(0), day(0), 'Call back') === day(0), p2NextAfter(day(9), day(9), 'Not interested'), p2NextAfter('', '', 'Reached')]));"
    )
    assert got == ["", "", True, True, True, "", ""]
    # one Undo takes back the result and its date
    assert "if (l && l.log) { l.next = was; l.set = next; }" in TPL and "=== u.set) p2SetFields(r, { next_step_at: u.next }, true, true);" in TPL
    assert "if (!noUndo) p2UndoStack.push(entry);" in TPL
    assert "p2UndoStack = p2UndoStack.filter(function(u) { return u !== entry; });" in TPL  # a failed save drops its own entry only


# --- filters: one table for matching, counting and showing
def test_every_filter_has_its_reader_its_name_and_its_place() -> None:
    fn = TPL[TPL.index("function p2FilterDefs()") : TPL.index("function p2CloseMs()")]
    ids = re.findall(r"^  (?:.*?[ ,])?(\w+): (?=function|t2Flags)", TPL[TPL.index("var P2_F = {") : TPL.index("var P2_FILTER_IDS")], re.M)
    got = _node("console.log(JSON.stringify(P2_FILTER_IDS));")
    assert set(ids) <= set(got) and len(got) == 17
    for k in got:
        assert re.search(r"\b" + k + r": \['", fn), k  # a name and options
    rest = re.search(r"var rest = \[([^\]]+)\]", fn).group(1)
    assert set(re.findall(r"'(\w+)'", rest)) == set(got)  # none is lost when it does not make the front row
    assert "Object.keys(seen).length > 1" in fn  # a filter with one option left cuts nothing and is not drawn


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
    ["Taxonomy cell", " of 4'", "approach master", "No approach record", "Not known", "No contact known", "No personal mail", "No website research", "per the website", "from the register'", "contact search'",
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


def test_talking_points_reach_chris_and_stand_under_the_contact() -> None:
    data = {"records": [{"domain": "a.de", "review_set": "S"}, {"domain": "z.de"}], "talking_points": {"a.de": {"hook": ["x"]}, "z.de": {"hook": ["y"]}}}
    assert _phase2_payload(data)["talking_points"] == {"a.de": {"hook": ["x"]}}
    body = TPL[TPL.index("function p2PanelBody(") :][:420]
    assert "p2ContactBlk(r, v, id) + (id === 'longlist' ? '' : p2TalkBlk(r)) + p2CompanyBlk(r, v, id)" in body

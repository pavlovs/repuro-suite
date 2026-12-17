"""v2.1.43 (Roman 15.12.2026): the stage tabs read "to do / reached the stage", Dig deeper is still to do at
Enriched, no Phase 1 line under the tabs, and Dig deeper never stores a placeholder as its question."""

import json

from tests.test_funnel_v2138 import _node

RECS = [
    {"domain": "a.de", "review_decision": "", "review_set": "S"},
    {"domain": "b.de", "review_decision": "out", "review_set": "S"},
    {"domain": "c.de", "review_decision": "enrich", "act_decision": "deeper", "act_note": "What to find out before the call", "gesellschafter_name": "Eva Muster", "review_set": "S"},
    {"domain": "d.de", "review_decision": "enrich", "act_decision": "call", "gesellschafter_name": "Jan Muster", "review_set": "S"},
    {"domain": "e.de", "review_decision": "enrich", "act_decision": "mail", "gesellschafter_name": "Jan Muster", "review_set": "S"},
    {"domain": "f.de", "review_decision": "enrich", "act_decision": "", "gesellschafter_name": "Ute Muster", "review_set": "S"},
    {"domain": "g.de", "review_decision": "", "outreach_sent_at": "2025-03-01", "master_approached": "Phase 1", "review_set": "S"},
]
SETUP = "DATA.records = " + json.dumps(RECS) + "; pf.batch = 'S';"


def test_tabs_count_to_do_of_reached_and_dig_deeper_is_to_do() -> None:
    got = _node(SETUP + "console.log(JSON.stringify(['longlist', 'enriched', 'actionable', 'crm'].map(p2Tally)));")
    # g.de (approached in Phase 1, no Phase 2 contact, not set back to Enrich) is in no tab; Long list = every other firm
    assert got == [{"open": 1, "all": 6}, {"open": 2, "all": 4}, {"open": 2, "all": 2}, {"open": 0, "all": 0}]


def test_dig_deeper_firms_are_listed_with_the_box_ticked() -> None:
    got = _node(SETUP + "pf.stage = 'enriched'; console.log(JSON.stringify([p2OpenOnlyOn('enriched'), p2StageAll('enriched').map(function(r) { return r.domain; }).sort()]));")
    assert got == [True, ["c.de", "f.de"]]


def test_the_placeholder_is_never_a_question() -> None:
    got = _node("console.log(JSON.stringify([p2FindOut({ act_note: 'What to find out before the call' }), p2FindOut({ act_note: ' Who owns the holding? ' }), p2FindOut({})]));")
    assert got == ["", "Who owns the holding?", ""]


def test_dig_deeper_stores_only_a_typed_question() -> None:
    from pathlib import Path

    tpl = (Path(__file__).resolve().parents[1] / "src" / "pipeline" / "templates" / "dashboard_v2.html").read_text(encoding="utf-8")
    # Enriched: the typed question or nothing; Actionable: the call notes typed, else the stored question
    assert "{ act_decision: 'deeper', act_note: p2FindOut(r) }" in tpl
    assert "p2SetFields(r, { act_decision: 'deeper', act_note: q || p2FindOut(r) });" in tpl
    assert "v.suggestion.why }" not in tpl and "v.suggestion.q || ''" not in tpl


def test_the_question_field_is_empty_with_a_prompt_and_the_export_drops_the_placeholder() -> None:
    from pathlib import Path

    from src.pipeline.review import _next_step

    tpl = (Path(__file__).resolve().parents[1] / "src" / "pipeline" / "templates" / "dashboard_v2.html").read_text(encoding="utf-8")
    assert "placeholder=\"' + p2Esc(s.q || 'What to find out before Call or Mail?') + '\" value=\"' + p2Esc(p2FindOut(r)) + '\">'" in tpl
    assert "'What to find out before the call' });" not in tpl
    base = {"review_decision": "enrich", "act_decision": "deeper"}
    assert _next_step({**base, "act_note": "What to find out before the call"}) == "Dig deeper"
    assert _next_step({**base, "act_note": "Who owns it?"}) == "Dig deeper: Who owns it?"
